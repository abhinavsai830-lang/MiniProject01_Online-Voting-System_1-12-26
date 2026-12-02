from datetime import UTC
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import (
    AuditEvent,
    Ballot,
    Candidate,
    Election,
    ElectionManager,
    ElectionResult,
    ElectionVoter,
    OrganizationMembership,
    Profile,
    UserNotification,
    VoterParticipation,
)
from app.schemas.elections import (
    CandidateCreate,
    CandidateResponse,
    CandidateUpdate,
    ElectionAccessResponse,
    ElectionCreate,
    ElectionResponse,
    ElectionStatus,
    ElectionUpdate,
    ElectionVoterResponse,
)
from app.schemas.organizations import OrganizationRole
from app.schemas.voter_import import VoterImportPreview, VoterImportResult
from app.schemas.voting import (
    EligibilityResponse,
    ResultSnapshot,
    TurnoutResponse,
)
from app.security.auth import Principal, get_current_principal
from app.services.audit import record_event, sanitize_metadata
from app.services.authorization import (
    ensure_profile,
    get_election,
    get_membership,
    require_election_manager,
    require_election_reader,
    require_org_admin,
)
from app.services.elections import (
    ensure_configurable,
    lock_election,
    publish_results,
    sync_lifecycle,
    to_utc,
    utc_now,
)
from app.services.notifications import notify_election_voters, notify_user
from app.services.voter_import import import_voters_from_csv, inspect_voter_csv

router = APIRouter(tags=["elections"])
MAX_VOTER_CSV_BYTES = 1_048_576


async def read_voter_csv(request: Request) -> str:
    content_type = request.headers.get("content-type", "").split(";", maxsplit=1)[0].strip()
    if content_type.casefold() != "text/csv":
        raise HTTPException(status_code=415, detail="Upload a UTF-8 CSV file")
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_VOTER_CSV_BYTES:
                raise HTTPException(status_code=413, detail="CSV exceeds the 1 MiB upload limit")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header") from exc

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        total_bytes += len(chunk)
        if total_bytes > MAX_VOTER_CSV_BYTES:
            raise HTTPException(status_code=413, detail="CSV exceeds the 1 MiB upload limit")
        chunks.append(chunk)
    try:
        return b"".join(chunks).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV must use UTF-8 encoding") from exc


@router.post(
    "/organizations/{organization_id}/elections",
    response_model=ElectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_election(
    organization_id: UUID,
    payload: ElectionCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    require_org_admin(db, organization_id, principal)
    if db.get(Profile, principal.user_id) is None:
        ensure_profile(db, principal)
    election = Election(
        organization_id=organization_id,
        title=payload.title,
        description=payload.description,
        instructions=payload.instructions,
        timezone=payload.timezone,
        starts_at=payload.starts_at.astimezone(UTC),
        ends_at=payload.ends_at.astimezone(UTC),
        status=ElectionStatus.DRAFT.value,
        created_by=principal.user_id,
    )
    db.add(election)
    db.flush()
    record_event(
        db,
        organization_id=organization_id,
        actor_id=principal.user_id,
        event_type="election.created",
        resource_type="election",
        resource_id=election.id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"status": election.status},
    )
    db.commit()
    db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.get(
    "/organizations/{organization_id}/elections",
    response_model=list[ElectionResponse],
)
def list_elections(
    organization_id: UUID,
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ElectionResponse]:
    get_membership(db, organization_id, principal)
    elections = db.scalars(
        select(Election)
        .where(Election.organization_id == organization_id)
        .order_by(Election.starts_at.desc(), Election.id)
        .limit(limit)
        .offset(offset)
    ).all()
    changed = False
    for election in elections:
        if sync_lifecycle(db, election, getattr(request.state, "request_id", None)):
            changed = True
    if changed:
        db.commit()
    return [ElectionResponse.model_validate(election) for election in elections]


@router.get("/elections/{election_id}", response_model=ElectionResponse)
def get_election_detail(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    election = get_election(db, election_id)
    require_election_reader(db, election, principal)
    if sync_lifecycle(db, election, getattr(request.state, "request_id", None)):
        db.commit()
        db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.get("/elections/{election_id}/access", response_model=ElectionAccessResponse)
def get_election_access(
    election_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionAccessResponse:
    election = get_election(db, election_id)
    membership = require_election_reader(db, election, principal)
    assigned_manager = False
    if membership.role == OrganizationRole.ELECTION_MANAGER.value:
        assigned_manager = db.scalar(
            select(ElectionManager.id).where(
                ElectionManager.election_id == election_id,
                ElectionManager.user_id == principal.user_id,
            )
        ) is not None
    can_manage = membership.role == OrganizationRole.ORG_ADMIN.value or assigned_manager
    can_view_turnout = can_manage or membership.role == OrganizationRole.AUDITOR.value
    return ElectionAccessResponse(
        can_manage=can_manage,
        can_view_turnout=can_view_turnout,
    )


@router.patch("/elections/{election_id}", response_model=ElectionResponse)
def update_election(
    election_id: UUID,
    payload: ElectionUpdate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No election fields were provided")
    for field in ("title", "timezone", "starts_at", "ends_at"):
        if field in updates and updates[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
    starts_at = updates.get("starts_at", election.starts_at)
    ends_at = updates.get("ends_at", election.ends_at)
    if to_utc(ends_at) <= to_utc(starts_at):
        raise HTTPException(status_code=422, detail="Election end must be after its start")
    if starts_at and to_utc(starts_at) <= utc_now():
        raise HTTPException(status_code=422, detail="Election start must be in the future")
    for field, value in updates.items():
        if field in {"starts_at", "ends_at"}:
            value = value.astimezone(UTC)
        setattr(election, field, value)
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="election.updated",
        resource_type="election",
        resource_id=election.id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"fields": sorted(updates)},
    )
    db.commit()
    db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.post("/elections/{election_id}/schedule", response_model=ElectionResponse)
def schedule_election(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    if election.status != ElectionStatus.DRAFT.value:
        raise HTTPException(status_code=409, detail="Only draft elections can be scheduled")
    if to_utc(election.starts_at) <= utc_now():
        raise HTTPException(status_code=409, detail="Election start must be in the future")
    candidate_count = db.scalar(
        select(func.count()).select_from(Candidate).where(
            Candidate.election_id == election_id,
            Candidate.is_active.is_(True),
        )
    ) or 0
    eligible_count = db.scalar(
        select(func.count()).select_from(ElectionVoter).where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.is_eligible.is_(True),
        )
    ) or 0
    if candidate_count < 1:
        raise HTTPException(status_code=409, detail="Add at least one active candidate before scheduling")
    if eligible_count < 1:
        raise HTTPException(status_code=409, detail="Assign at least one eligible voter before scheduling")
    election.status = ElectionStatus.SCHEDULED.value
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="election.scheduled",
        resource_type="election",
        resource_id=election.id,
        request_id=getattr(request.state, "request_id", None),
    )
    notify_election_voters(
        db,
        election=election,
        event_type="election.scheduled",
        title="Election scheduled",
        body=f"{election.title} has been scheduled.",
    )
    db.commit()
    db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.post("/elections/{election_id}/close", response_model=ElectionResponse)
def close_election(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    lifecycle_changed = sync_lifecycle(
        db, election, getattr(request.state, "request_id", None)
    )
    if election.status != ElectionStatus.ACTIVE.value:
        if lifecycle_changed:
            db.commit()
        raise HTTPException(status_code=409, detail="Only active elections can be closed")
    election.status = ElectionStatus.CLOSED.value
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="election.closed",
        resource_type="election",
        resource_id=election.id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"early": utc_now() < to_utc(election.ends_at)},
    )
    notify_election_voters(
        db,
        election=election,
        event_type="election.closed",
        title="Voting has closed",
        body=f"Voting has closed for {election.title}.",
    )
    db.commit()
    db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.post("/elections/{election_id}/cancel", response_model=ElectionResponse)
def cancel_election(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ElectionResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    if election.status not in {ElectionStatus.DRAFT.value, ElectionStatus.SCHEDULED.value}:
        raise HTTPException(status_code=409, detail="Only draft or upcoming elections can be cancelled")
    if utc_now() >= to_utc(election.starts_at):
        raise HTTPException(status_code=409, detail="An election cannot be cancelled after opening")
    election.status = ElectionStatus.CANCELLED.value
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="election.cancelled",
        resource_type="election",
        resource_id=election.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(election)
    return ElectionResponse.model_validate(election)


@router.delete("/elections/{election_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_election(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    election = lock_election(db, election_id)
    require_org_admin(db, election.organization_id, principal)
    if election.status != ElectionStatus.DRAFT.value:
        raise HTTPException(
            status_code=409,
            detail="Only draft elections can be deleted; cancel upcoming elections instead",
        )
    has_ballots = db.scalar(
        select(Ballot.id).where(Ballot.election_id == election_id).limit(1)
    )
    has_participation = db.scalar(
        select(VoterParticipation.id).where(VoterParticipation.election_id == election_id).limit(1)
    )
    if has_ballots is not None or has_participation is not None:
        raise HTTPException(status_code=409, detail="Elections with recorded ballots cannot be deleted")

    organization_id = election.organization_id
    title = election.title
    db.execute(delete(UserNotification).where(UserNotification.election_id == election_id))
    db.execute(delete(ElectionVoter).where(ElectionVoter.election_id == election_id))
    db.execute(delete(Candidate).where(Candidate.election_id == election_id))
    db.execute(delete(ElectionManager).where(ElectionManager.election_id == election_id))
    db.delete(election)
    record_event(
        db,
        organization_id=organization_id,
        actor_id=principal.user_id,
        event_type="election.deleted",
        resource_type="election",
        resource_id=election_id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"title": title},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/elections/{election_id}/managers/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def assign_manager(
    election_id: UUID,
    user_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    election = lock_election(db, election_id)
    require_org_admin(db, election.organization_id, principal)
    ensure_configurable(election)
    member = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == election.organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role == OrganizationRole.ELECTION_MANAGER.value,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if member is None:
        raise HTTPException(status_code=422, detail="User must be an active election manager in this organization")
    existing = db.scalar(
        select(ElectionManager).where(
            ElectionManager.election_id == election_id,
            ElectionManager.user_id == user_id,
        )
    )
    if existing is None:
        db.add(ElectionManager(election_id=election_id, user_id=user_id))
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=principal.user_id,
            event_type="election.manager_assigned",
            resource_type="election",
            resource_id=election_id,
            request_id=getattr(request.state, "request_id", None),
            metadata={"manager_id": str(user_id)},
        )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/elections/{election_id}/candidates",
    response_model=CandidateResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_candidate(
    election_id: UUID,
    payload: CandidateCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> CandidateResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    candidate = Candidate(
        election_id=election_id,
        name=payload.name,
        biography=payload.biography,
        affiliation=payload.affiliation,
    )
    db.add(candidate)
    db.flush()
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="candidate.created",
        resource_type="candidate",
        resource_id=candidate.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(candidate)
    return CandidateResponse.model_validate(candidate)


@router.get("/elections/{election_id}/candidates", response_model=list[CandidateResponse])
def list_candidates(
    election_id: UUID,
    request: Request,
    include_inactive: bool = False,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[CandidateResponse]:
    election = get_election(db, election_id)
    if include_inactive:
        require_election_manager(db, election, principal)
    else:
        require_election_reader(db, election, principal)
    if sync_lifecycle(db, election, getattr(request.state, "request_id", None)):
        db.commit()
    query = select(Candidate).where(Candidate.election_id == election_id)
    if not include_inactive:
        query = query.where(Candidate.is_active.is_(True))
    candidates = db.scalars(query.order_by(Candidate.name, Candidate.id)).all()
    return [CandidateResponse.model_validate(candidate) for candidate in candidates]


@router.patch("/elections/{election_id}/candidates/{candidate_id}", response_model=CandidateResponse)
def update_candidate(
    election_id: UUID,
    candidate_id: UUID,
    payload: CandidateUpdate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> CandidateResponse:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.id == candidate_id,
            Candidate.election_id == election_id,
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found")
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No candidate fields were provided")
    if "name" in updates and updates["name"] is None:
        raise HTTPException(status_code=422, detail="Candidate name cannot be null")
    for field, value in updates.items():
        setattr(candidate, field, value)
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="candidate.updated",
        resource_type="candidate",
        resource_id=candidate.id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"fields": sorted(updates)},
    )
    db.commit()
    db.refresh(candidate)
    return CandidateResponse.model_validate(candidate)


@router.delete(
    "/elections/{election_id}/candidates/{candidate_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_candidate(
    election_id: UUID,
    candidate_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    candidate = db.scalar(
        select(Candidate).where(
            Candidate.id == candidate_id,
            Candidate.election_id == election_id,
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidate not found")
    has_ballots = db.scalar(
        select(Ballot.id)
        .where(Ballot.election_id == election_id, Ballot.candidate_id == candidate_id)
        .limit(1)
    )
    if has_ballots is not None:
        raise HTTPException(status_code=409, detail="Candidates with recorded ballots cannot be deleted")
    db.delete(candidate)
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="candidate.deleted",
        resource_type="candidate",
        resource_id=candidate_id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/elections/{election_id}/voters", response_model=list[ElectionVoterResponse])
def list_eligible_voters(
    election_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[ElectionVoterResponse]:
    election = get_election(db, election_id)
    membership = require_election_reader(db, election, principal)
    if membership.role == OrganizationRole.ELECTION_MANAGER.value:
        require_election_manager(db, election, principal)
    if membership.role not in {
        OrganizationRole.ORG_ADMIN.value,
        OrganizationRole.ELECTION_MANAGER.value,
        OrganizationRole.AUDITOR.value,
    }:
        raise HTTPException(status_code=403, detail="Voter eligibility directory access required")
    rows = db.execute(
        select(ElectionVoter, Profile)
        .outerjoin(Profile, Profile.id == ElectionVoter.voter_id)
        .where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.is_eligible.is_(True),
        )
        .order_by(Profile.email, ElectionVoter.voter_id)
    ).all()
    return [
        ElectionVoterResponse(
            voter_id=voter.voter_id,
            email=profile.email if profile is not None else None,
            display_name=profile.display_name if profile is not None else None,
            is_eligible=voter.is_eligible,
        )
        for voter, profile in rows
    ]


@router.post(
    "/elections/{election_id}/voters/import",
    response_model=VoterImportResult,
)
async def import_voters(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> VoterImportResult:
    election = get_election(db, election_id)
    require_election_manager(db, election, principal)
    contents = await read_voter_csv(request)
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    return import_voters_from_csv(
        db,
        election=election,
        actor_id=principal.user_id,
        request_id=getattr(request.state, "request_id", None),
        contents=contents,
    )


@router.post(
    "/elections/{election_id}/voters/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def assign_voter(
    election_id: UUID,
    user_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == election.organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.role == OrganizationRole.VOTER.value,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(status_code=422, detail="User must be an active voter in this organization")
    profile = db.get(Profile, user_id)
    if profile is None or not profile.is_active:
        raise HTTPException(status_code=422, detail="Active user profile not found")
    eligibility = db.scalar(
        select(ElectionVoter).where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.voter_id == user_id,
        )
    )
    if eligibility is None:
        db.add(ElectionVoter(election_id=election_id, voter_id=user_id, is_eligible=True))
        notify_user(
            db,
            recipient_id=user_id,
            election=election,
            event_type="voter.eligibility_assigned",
            title="You are eligible to vote",
            body=f"You have been assigned to vote in {election.title}.",
        )
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=principal.user_id,
            event_type="voter.eligibility_assigned",
            resource_type="election",
            resource_id=election_id,
            request_id=getattr(request.state, "request_id", None),
            metadata={"voter_id": str(user_id)},
        )
    elif not eligibility.is_eligible:
        eligibility.is_eligible = True
        notify_user(
            db,
            recipient_id=user_id,
            election=election,
            event_type="voter.eligibility_assigned",
            title="You are eligible to vote",
            body=f"You have been assigned to vote in {election.title}.",
        )
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=principal.user_id,
            event_type="voter.eligibility_reactivated",
            resource_type="election",
            resource_id=election_id,
            request_id=getattr(request.state, "request_id", None),
            metadata={"voter_id": str(user_id)},
        )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/elections/{election_id}/voters/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_voter(
    election_id: UUID,
    user_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    eligibility = db.scalar(
        select(ElectionVoter).where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.voter_id == user_id,
            ElectionVoter.is_eligible.is_(True),
        )
    )
    if eligibility is None:
        raise HTTPException(status_code=404, detail="Eligible voter not found")
    eligibility.is_eligible = False
    notify_user(
        db,
        recipient_id=user_id,
        election=election,
        event_type="voter.eligibility_revoked",
        title="Election eligibility updated",
        body=f"Your eligibility for {election.title} has changed.",
    )
    record_event(
        db,
        organization_id=election.organization_id,
        actor_id=principal.user_id,
        event_type="voter.eligibility_revoked",
        resource_type="election",
        resource_id=election_id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"voter_id": str(user_id)},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/elections/{election_id}/voters/import/preview",
    response_model=VoterImportPreview,
)
async def preview_voter_import(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> VoterImportPreview:
    election = get_election(db, election_id)
    require_election_manager(db, election, principal)
    contents = await read_voter_csv(request)
    election = lock_election(db, election_id)
    require_election_manager(db, election, principal)
    ensure_configurable(election)
    preview, _, _ = inspect_voter_csv(db, election=election, contents=contents)
    return preview


@router.get("/elections/{election_id}/eligibility", response_model=EligibilityResponse)
def get_eligibility(
    election_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> EligibilityResponse:
    election = get_election(db, election_id)
    membership = get_membership(db, election.organization_id, principal)
    if membership.role != OrganizationRole.VOTER.value:
        raise HTTPException(status_code=403, detail="Voter account required")
    eligible = db.scalar(
        select(ElectionVoter.id).where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.voter_id == principal.user_id,
            ElectionVoter.is_eligible.is_(True),
        )
    ) is not None
    participated = db.scalar(
        select(func.count()).select_from(VoterParticipation).where(
            VoterParticipation.election_id == election_id,
            VoterParticipation.voter_id == principal.user_id,
        )
    ) > 0
    return EligibilityResponse(
        election_id=election_id,
        eligible=eligible,
        has_participated=participated,
    )


@router.get("/elections/{election_id}/turnout", response_model=TurnoutResponse)
def get_turnout(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TurnoutResponse:
    election = get_election(db, election_id)
    membership = require_election_reader(db, election, principal)
    if membership.role == OrganizationRole.ELECTION_MANAGER.value:
        require_election_manager(db, election, principal)
    if membership.role not in {
        OrganizationRole.ORG_ADMIN.value,
        OrganizationRole.ELECTION_MANAGER.value,
        OrganizationRole.AUDITOR.value,
    }:
        raise HTTPException(status_code=403, detail="Turnout report access required")
    if sync_lifecycle(db, election, getattr(request.state, "request_id", None)):
        db.commit()
    eligible = db.scalar(
        select(func.count()).select_from(ElectionVoter).where(
            ElectionVoter.election_id == election_id,
            ElectionVoter.is_eligible.is_(True),
        )
    ) or 0
    participants = db.scalar(
        select(func.count()).select_from(VoterParticipation).where(
            VoterParticipation.election_id == election_id,
        )
    ) or 0
    return TurnoutResponse(
        election_id=election_id,
        eligible_voters=eligible,
        participants=participants,
        percentage=round(participants / eligible * 100, 2) if eligible else 0,
    )


@router.post("/elections/{election_id}/results", response_model=ResultSnapshot)
def publish_election_results(
    election_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ResultSnapshot:
    election = get_election(db, election_id)
    require_election_manager(db, election, principal)
    return publish_results(
        db,
        election=election,
        actor_id=principal.user_id,
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/elections/{election_id}/results", response_model=ResultSnapshot)
def get_published_results(
    election_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ResultSnapshot:
    election = get_election(db, election_id)
    require_election_reader(db, election, principal)
    if election.status != ElectionStatus.RESULTS_PUBLISHED.value:
        raise HTTPException(status_code=404, detail="Published results are not available")
    result = db.scalar(
        select(ElectionResult)
        .where(ElectionResult.election_id == election_id)
        .order_by(ElectionResult.version.desc())
        .limit(1)
    )
    if result is None:
        raise HTTPException(status_code=500, detail="Published result snapshot is missing")
    return ResultSnapshot.model_validate(result.snapshot)


@router.get("/elections/{election_id}/audit")
def get_election_audit(
    election_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[dict]:
    election = get_election(db, election_id)
    membership = require_election_reader(db, election, principal)
    if membership.role == OrganizationRole.ELECTION_MANAGER.value:
        require_election_manager(db, election, principal)
    if membership.role not in {
        OrganizationRole.ORG_ADMIN.value,
        OrganizationRole.ELECTION_MANAGER.value,
        OrganizationRole.AUDITOR.value,
    }:
        raise HTTPException(status_code=403, detail="Audit access required")
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.organization_id == election.organization_id,
            or_(
                AuditEvent.resource_id == election_id,
                and_(
                    AuditEvent.resource_type == "candidate",
                    AuditEvent.resource_id.in_(
                        select(Candidate.id).where(Candidate.election_id == election_id)
                    ),
                ),
            ),
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [
        {
            "id": event.id,
            "actor_id": event.actor_id,
            "event_type": event.event_type,
            "resource_type": event.resource_type,
            "resource_id": event.resource_id,
            "created_at": event.created_at,
            "metadata": sanitize_metadata(event.event_data),
        }
        for event in events
    ]
