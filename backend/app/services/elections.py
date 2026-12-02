import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import (
    Ballot,
    Candidate,
    Election,
    ElectionResult,
    ElectionVoter,
    IdempotencyRecord,
    OrganizationMembership,
    Profile,
    VoterParticipation,
)
from app.schemas.elections import ElectionStatus
from app.schemas.voting import ResultSnapshot, VoteReceipt
from app.security.auth import Principal
from app.services.audit import record_event
from app.services.notifications import notify_election_voters


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def lock_election(db: Session, election_id: UUID) -> Election:
    election = db.scalar(
        select(Election)
        .where(Election.id == election_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if election is None:
        raise HTTPException(status_code=404, detail="Election not found")
    return election


def sync_lifecycle(db: Session, election: Election, request_id: str | None) -> bool:
    election = lock_election(db, election.id)
    now = utc_now()
    changed = False
    if election.status == ElectionStatus.SCHEDULED.value and now >= to_utc(election.starts_at):
        election.status = ElectionStatus.ACTIVE.value
        election.candidates_frozen_at = now
        election.eligibility_frozen_at = now
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=None,
            event_type="election.opened",
            resource_type="election",
            resource_id=election.id,
            request_id=request_id,
        )
        notify_election_voters(
            db,
            election=election,
            event_type="election.opened",
            title="Voting is open",
            body=f"Voting is now open for {election.title}.",
        )
        changed = True
    if (
        election.status == ElectionStatus.ACTIVE.value
        and now >= to_utc(election.ends_at)
    ):
        election.status = ElectionStatus.CLOSED.value
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=None,
            event_type="election.closed",
            resource_type="election",
            resource_id=election.id,
            request_id=request_id,
        )
        notify_election_voters(
            db,
            election=election,
            event_type="election.closed",
            title="Voting has closed",
            body=f"Voting has closed for {election.title}.",
        )
        changed = True
    return changed


def ensure_configurable(election: Election) -> None:
    if election.status == ElectionStatus.DRAFT.value:
        return
    if election.status != ElectionStatus.SCHEDULED.value or utc_now() >= to_utc(election.starts_at):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Election configuration is frozen",
        )


def is_duplicate_participation_integrity_error(exc: IntegrityError) -> bool:
    original = exc.orig
    diagnostic = getattr(original, "diag", None)
    return (
        getattr(original, "sqlstate", None) == "23505"
        and getattr(diagnostic, "constraint_name", None)
        == "uq_participation_election_voter"
    )


def cast_ballot(
    db: Session,
    *,
    principal: Principal,
    election_id: UUID,
    candidate_id: UUID,
    idempotency_key: str,
    request_id: str | None,
) -> VoteReceipt:
    if not 16 <= len(idempotency_key) <= 200:
        raise HTTPException(status_code=400, detail="A valid Idempotency-Key is required")
    key_digest = hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()
    result: VoteReceipt | None = None
    late_vote = False

    try:
        with db.begin():
            replay = db.scalar(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.election_id == election_id,
                    IdempotencyRecord.user_id == principal.user_id,
                    IdempotencyRecord.key_digest == key_digest,
                )
            )
            if replay is not None:
                result = VoteReceipt(accepted=True, receipt_id=replay.receipt_id)
            else:
                # Serialize ballots against each other and lifecycle changes for this election.
                election = db.scalar(
                    select(Election)
                    .where(Election.id == election_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if election is None:
                    raise HTTPException(status_code=404, detail="Election not found")
                now = utc_now()

                profile = db.get(Profile, principal.user_id)
                membership = db.scalar(
                    select(OrganizationMembership).where(
                        OrganizationMembership.organization_id == election.organization_id,
                        OrganizationMembership.user_id == principal.user_id,
                        OrganizationMembership.is_active.is_(True),
                        OrganizationMembership.role == "voter",
                    )
                )
                eligibility = db.scalar(
                    select(ElectionVoter)
                    .where(
                        ElectionVoter.election_id == election_id,
                        ElectionVoter.voter_id == principal.user_id,
                        ElectionVoter.is_eligible.is_(True),
                    )
                    .with_for_update()
                )
                if profile is None or not profile.is_active or membership is None or eligibility is None:
                    raise HTTPException(status_code=403, detail="Voter is not eligible for this election")
                replay = db.scalar(
                    select(IdempotencyRecord).where(
                        IdempotencyRecord.election_id == election_id,
                        IdempotencyRecord.user_id == principal.user_id,
                        IdempotencyRecord.key_digest == key_digest,
                    )
                )
                if replay is not None:
                    result = VoteReceipt(accepted=True, receipt_id=replay.receipt_id)
                else:
                    now = utc_now()
                    if now < to_utc(election.starts_at):
                        raise HTTPException(status_code=409, detail="Election has not opened")
                    if now >= to_utc(election.ends_at):
                        if election.status in {
                            ElectionStatus.ACTIVE.value,
                            ElectionStatus.SCHEDULED.value,
                        }:
                            if election.status == ElectionStatus.SCHEDULED.value:
                                election.status = ElectionStatus.ACTIVE.value
                                election.candidates_frozen_at = now
                                election.eligibility_frozen_at = now
                                record_event(
                                    db,
                                    organization_id=election.organization_id,
                                    actor_id=None,
                                    event_type="election.opened",
                                    resource_type="election",
                                    resource_id=election.id,
                                    request_id=request_id,
                                )
                                notify_election_voters(
                                    db,
                                    election=election,
                                    event_type="election.opened",
                                    title="Voting is open",
                                    body=f"Voting is now open for {election.title}.",
                                )
                            election.status = ElectionStatus.CLOSED.value
                            record_event(
                                db,
                                organization_id=election.organization_id,
                                actor_id=None,
                                event_type="election.closed",
                                resource_type="election",
                                resource_id=election.id,
                                request_id=request_id,
                            )
                            notify_election_voters(
                                db,
                                election=election,
                                event_type="election.closed",
                                title="Voting has closed",
                                body=f"Voting has closed for {election.title}.",
                            )
                        late_vote = True
                    else:
                        if election.status == ElectionStatus.SCHEDULED.value:
                            election.status = ElectionStatus.ACTIVE.value
                            election.candidates_frozen_at = now
                            election.eligibility_frozen_at = now
                            record_event(
                                db,
                                organization_id=election.organization_id,
                                actor_id=None,
                                event_type="election.opened",
                                resource_type="election",
                                resource_id=election.id,
                                request_id=request_id,
                            )
                            notify_election_voters(
                                db,
                                election=election,
                                event_type="election.opened",
                                title="Voting is open",
                                body=f"Voting is now open for {election.title}.",
                            )
                        elif election.status != ElectionStatus.ACTIVE.value:
                            raise HTTPException(status_code=409, detail="Election is not accepting votes")

                        candidate = db.scalar(
                            select(Candidate).where(
                                Candidate.id == candidate_id,
                                Candidate.election_id == election_id,
                                Candidate.is_active.is_(True),
                            )
                        )
                        if candidate is None:
                            raise HTTPException(status_code=422, detail="Candidate is not on this ballot")
                        participated = db.scalar(
                            select(VoterParticipation.id).where(
                                VoterParticipation.election_id == election_id,
                                VoterParticipation.voter_id == principal.user_id,
                            )
                        )
                        if participated is not None:
                            raise HTTPException(status_code=409, detail="A ballot has already been accepted")

                        receipt_id = uuid4()
                        db.add(
                            VoterParticipation(
                                election_id=election_id,
                                voter_id=principal.user_id,
                                receipt_id=receipt_id,
                            )
                        )
                        db.flush()
                        db.add(
                            Ballot(
                                election_id=election_id,
                                candidate_id=candidate_id,
                            )
                        )
                        db.add(
                            IdempotencyRecord(
                                election_id=election_id,
                                user_id=principal.user_id,
                                key_digest=key_digest,
                                receipt_id=receipt_id,
                            )
                        )
                        record_event(
                            db,
                            organization_id=election.organization_id,
                            actor_id=None,
                            event_type="ballot.accepted",
                            resource_type="election",
                            resource_id=election_id,
                            request_id=request_id,
                        )
                        result = VoteReceipt(accepted=True, receipt_id=receipt_id)
    except IntegrityError as exc:
        if not is_duplicate_participation_integrity_error(exc):
            raise
        raise HTTPException(status_code=409, detail="A ballot has already been accepted") from exc

    if late_vote:
        raise HTTPException(status_code=409, detail="Election is closed")
    if result is None:
        raise HTTPException(status_code=500, detail="Vote could not be processed")
    return result


def publish_results(
    db: Session,
    *,
    election: Election,
    actor_id: UUID,
    request_id: str | None,
) -> ResultSnapshot:
    election = lock_election(db, election.id)
    sync_lifecycle(db, election, request_id)
    if election.status != ElectionStatus.CLOSED.value:
        raise HTTPException(status_code=409, detail="Results can only be published after closure")

    totals = db.execute(
        select(Candidate.id, Candidate.name, func.count(Ballot.id))
        .outerjoin(
            Ballot,
            (Ballot.candidate_id == Candidate.id)
            & (Ballot.election_id == Candidate.election_id),
        )
        .where(Candidate.election_id == election.id, Candidate.is_active.is_(True))
        .group_by(Candidate.id, Candidate.name)
        .order_by(Candidate.name, Candidate.id)
    ).all()
    valid_ballots = db.scalar(
        select(func.count()).select_from(Ballot).where(Ballot.election_id == election.id)
    ) or 0
    eligible_voters = db.scalar(
        select(func.count())
        .select_from(ElectionVoter)
        .where(ElectionVoter.election_id == election.id, ElectionVoter.is_eligible.is_(True))
    ) or 0
    turnout = (valid_ballots / eligible_voters * 100) if eligible_voters else 0.0
    highest = max((row[2] for row in totals), default=0)
    tied = [row[0] for row in totals if row[2] == highest] if highest > 0 else []
    version = (
        db.scalar(
            select(func.max(ElectionResult.version)).where(
                ElectionResult.election_id == election.id
            )
        )
        or 0
    ) + 1
    published_at = utc_now()
    snapshot_data = {
        "election_id": str(election.id),
        "version": version,
        "published_at": published_at.isoformat(),
        "candidate_totals": [
            {"candidate_id": str(row[0]), "candidate_name": row[1], "votes": row[2]}
            for row in totals
        ],
        "valid_ballots": valid_ballots,
        "eligible_voters": eligible_voters,
        "turnout_percentage": round(turnout, 2),
        "tied_candidate_ids": [str(candidate_id) for candidate_id in tied],
    }
    db.add(
        ElectionResult(
            election_id=election.id,
            version=version,
            snapshot=snapshot_data,
            published_by=actor_id,
            published_at=published_at,
        )
    )
    election.status = ElectionStatus.RESULTS_PUBLISHED.value
    election.results_published_at = published_at
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=actor_id,
        event_type="results.published",
        resource_type="election",
        resource_id=election.id,
        request_id=request_id,
        metadata={"version": version},
    )
    notify_election_voters(
        db,
        election=election,
        event_type="results.published",
        title="Election results are published",
        body=f"Results are now available for {election.title}.",
    )
    db.commit()
    return ResultSnapshot.model_validate(snapshot_data)
