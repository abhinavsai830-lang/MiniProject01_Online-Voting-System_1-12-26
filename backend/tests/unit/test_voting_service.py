from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.v1.voting import get_ballot
from app.models.entities import (
    AuditEvent,
    Ballot,
    Candidate,
    Election,
    ElectionVoter,
    IdempotencyRecord,
    Organization,
    OrganizationMembership,
    Profile,
    VoterParticipation,
)
from app.schemas.voting import VoteReceipt
from app.security.auth import Principal
from app.services.elections import cast_ballot


def _participation_unique_violation() -> IntegrityError:
    original = SimpleNamespace(
        sqlstate="23505",
        diag=SimpleNamespace(constraint_name="uq_participation_election_voter"),
    )
    return IntegrityError("insert participation", {}, original)


@pytest.fixture
def active_election(db_session, ids):
    now = datetime.now(UTC)
    db_session.add_all(
        [
            Organization(id=ids["organization"], name="Test institution"),
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
        ]
    )
    db_session.flush()
    db_session.add_all(
        [
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["admin"],
                role="org_admin",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["voter"],
                role="voter",
            ),
            Election(
                id=ids["election"],
                organization_id=ids["organization"],
                title="Test election",
                timezone="UTC",
                starts_at=now - timedelta(minutes=5),
                ends_at=now + timedelta(minutes=30),
                status="active",
                created_by=ids["admin"],
            ),
        ]
    )
    db_session.flush()
    db_session.add_all(
        [
            Candidate(id=ids["candidate"], election_id=ids["election"], name="Candidate A"),
            Candidate(
                id=ids["other_candidate"],
                election_id=ids["election"],
                name="Candidate B",
            ),
            ElectionVoter(election_id=ids["election"], voter_id=ids["voter"]),
        ]
    )
    db_session.commit()
    return Principal(user_id=ids["voter"], email="voter@example.test")


def test_accepted_vote_returns_nonrevealing_receipt_and_separates_identity(
    db_session, ids, active_election
) -> None:
    receipt = cast_ballot(
        db_session,
        principal=active_election,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        idempotency_key="vote-key-12345678",
        request_id="request-test",
    )

    assert isinstance(receipt, VoteReceipt)
    assert receipt.accepted is True
    assert not hasattr(receipt, "candidate_id")
    assert "voter_id" not in Ballot.__table__.columns
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 1
    assert db_session.scalar(select(func.count()).select_from(VoterParticipation)) == 1
    accepted_event = db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "ballot.accepted")
    )
    assert accepted_event is not None
    assert accepted_event.actor_id is None
    assert accepted_event.event_data == {}


def test_same_idempotency_key_returns_same_receipt_without_duplicate_ballot(
    db_session, ids, active_election
) -> None:
    first = cast_ballot(
        db_session,
        principal=active_election,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        idempotency_key="stable-key-12345678",
        request_id=None,
    )
    retry = cast_ballot(
        db_session,
        principal=active_election,
        election_id=ids["election"],
        candidate_id=ids["other_candidate"],
        idempotency_key="stable-key-12345678",
        request_id=None,
    )

    assert retry.receipt_id == first.receipt_id
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 1
    assert db_session.scalar(select(func.count()).select_from(VoterParticipation)) == 1


def test_second_vote_with_new_key_is_rejected(db_session, ids, active_election) -> None:
    cast_ballot(
        db_session,
        principal=active_election,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        idempotency_key="first-key-12345678",
        request_id=None,
    )

    with pytest.raises(HTTPException) as error:
        cast_ballot(
            db_session,
            principal=active_election,
            election_id=ids["election"],
            candidate_id=ids["other_candidate"],
            idempotency_key="second-key-12345678",
            request_id=None,
        )

    assert error.value.status_code == 409
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 1


def test_invalid_candidate_does_not_claim_participation(db_session, ids, active_election) -> None:
    with pytest.raises(HTTPException) as error:
        cast_ballot(
            db_session,
            principal=active_election,
            election_id=ids["election"],
            candidate_id=ids["admin"],
            idempotency_key="invalid-key-12345678",
            request_id=None,
        )

    assert error.value.status_code == 422
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 0
    assert db_session.scalar(select(func.count()).select_from(VoterParticipation)) == 0


def test_ballot_insert_failure_rolls_back_participation_and_idempotency(
    db_session, ids, active_election
) -> None:
    db_session.execute(
        text(
            "CREATE TRIGGER reject_ballot BEFORE INSERT ON ballots "
            "BEGIN SELECT RAISE(FAIL, 'test ballot failure'); END"
        )
    )
    db_session.commit()

    with pytest.raises(IntegrityError):
        cast_ballot(
            db_session,
            principal=active_election,
            election_id=ids["election"],
            candidate_id=ids["candidate"],
            idempotency_key="rollback-key-123456",
            request_id=None,
        )

    assert db_session.scalar(select(func.count()).select_from(VoterParticipation)) == 0
    assert db_session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 0
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 0


def test_participation_unique_violation_maps_to_duplicate_response(
    db_session, ids, active_election, monkeypatch
) -> None:
    original_flush = db_session.flush

    def fail_ballot_flush(objects=None) -> None:
        if any(isinstance(item, Ballot) for item in db_session.new):
            raise _participation_unique_violation()
        original_flush(objects)

    monkeypatch.setattr(db_session, "flush", fail_ballot_flush)

    with pytest.raises(HTTPException) as error:
        cast_ballot(
            db_session,
            principal=active_election,
            election_id=ids["election"],
            candidate_id=ids["candidate"],
            idempotency_key="duplicate-key-123456",
            request_id=None,
        )

    assert error.value.status_code == 409
    assert error.value.detail == "A ballot has already been accepted"
    assert db_session.scalar(select(func.count()).select_from(VoterParticipation)) == 0
    assert db_session.scalar(select(func.count()).select_from(IdempotencyRecord)) == 0
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 0


def test_vote_after_close_is_rejected_and_closes_scheduled_state(db_session, ids, active_election) -> None:
    election = db_session.get(Election, ids["election"])
    election.status = "scheduled"
    election.starts_at = datetime.now(UTC) - timedelta(hours=2)
    election.ends_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()

    with pytest.raises(HTTPException) as error:
        cast_ballot(
            db_session,
            principal=active_election,
            election_id=ids["election"],
            candidate_id=ids["candidate"],
            idempotency_key="late-key-12345678",
            request_id=None,
        )

    assert error.value.status_code == 409
    assert db_session.get(Election, ids["election"]).status == "closed"
    assert db_session.scalar(select(func.count()).select_from(Ballot)) == 0


def test_ballot_is_unavailable_before_configured_start(db_session, ids, active_election) -> None:
    election = db_session.get(Election, ids["election"])
    election.status = "scheduled"
    election.starts_at = datetime.now(UTC) + timedelta(minutes=10)
    election.ends_at = datetime.now(UTC) + timedelta(minutes=40)
    db_session.commit()

    with pytest.raises(HTTPException) as error:
        get_ballot(ids["election"], active_election, db_session)

    assert error.value.status_code == 409
    db_session.rollback()
    assert db_session.get(Election, ids["election"]).status == "scheduled"


def test_ballot_access_lazily_opens_scheduled_election_after_start(
    db_session, ids, active_election
) -> None:
    election = db_session.get(Election, ids["election"])
    election.status = "scheduled"
    election.starts_at = datetime.now(UTC) - timedelta(minutes=1)
    election.ends_at = datetime.now(UTC) + timedelta(minutes=30)
    db_session.commit()

    candidates = get_ballot(ids["election"], active_election, db_session)

    assert [candidate.name for candidate in candidates] == ["Candidate A", "Candidate B"]
    assert db_session.get(Election, ids["election"]).status == "active"
    assert db_session.scalar(
        select(AuditEvent).where(AuditEvent.event_type == "election.opened")
    ) is not None


def test_ballot_is_unavailable_after_configured_end(db_session, ids, active_election) -> None:
    election = db_session.get(Election, ids["election"])
    election.ends_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()

    with pytest.raises(HTTPException) as error:
        get_ballot(ids["election"], active_election, db_session)

    assert error.value.status_code == 409
    assert db_session.get(Election, ids["election"]).status == "closed"
