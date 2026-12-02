from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event, current_thread
from uuid import UUID

import pytest
from fastapi import HTTPException, Request
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.elections import (
    assign_manager,
    list_elections,
    remove_voter,
    update_candidate,
    update_election,
)
from app.models.entities import (
    AuditEvent,
    Ballot,
    Candidate,
    Election,
    ElectionManager,
    ElectionResult,
    ElectionVoter,
    IdempotencyRecord,
    Organization,
    OrganizationMembership,
    Profile,
    VoterParticipation,
)
from app.schemas.elections import CandidateUpdate, ElectionUpdate
from app.schemas.voting import ResultSnapshot, VoteReceipt
from app.security.auth import Principal
from app.services.elections import (
    cast_ballot,
    is_duplicate_participation_integrity_error,
    publish_results,
)


@pytest.fixture
def postgres_case(postgres_engine, ids: dict[str, UUID]):
    session_factory = sessionmaker(
        bind=postgres_engine,
        autoflush=False,
        expire_on_commit=False,
    )
    now = datetime.now(UTC)
    with session_factory() as db:
        db.add_all(
            [
                Organization(id=ids["organization"], name="Test institution"),
                Profile(id=ids["admin"], email="admin@example.test"),
                Profile(id=ids["manager"], email="manager@example.test"),
                Profile(id=ids["voter"], email="voter@example.test"),
            ]
        )
        db.flush()
        db.add_all(
            [
                OrganizationMembership(
                    organization_id=ids["organization"],
                    user_id=ids["admin"],
                    role="org_admin",
                ),
                OrganizationMembership(
                    organization_id=ids["organization"],
                    user_id=ids["manager"],
                    role="election_manager",
                ),
                OrganizationMembership(
                    organization_id=ids["organization"],
                    user_id=ids["voter"],
                    role="voter",
                ),
            ]
        )
        db.add(
            Election(
                id=ids["election"],
                organization_id=ids["organization"],
                title="Test election",
                timezone="UTC",
                starts_at=now - timedelta(minutes=5),
                ends_at=now + timedelta(minutes=30),
                status="active",
                created_by=ids["admin"],
            )
        )
        db.flush()
        db.add_all(
            [
                Candidate(
                    id=ids["candidate"],
                    election_id=ids["election"],
                    name="Candidate A",
                ),
                Candidate(
                    id=ids["other_candidate"],
                    election_id=ids["election"],
                    name="Candidate B",
                ),
            ]
        )
        db.add(ElectionVoter(election_id=ids["election"], voter_id=ids["voter"]))
        db.commit()
    return session_factory, Principal(user_id=ids["voter"], email="voter@example.test")


def _submit_concurrently(
    session_factory: sessionmaker[Session],
    barrier: Barrier,
    principal: Principal,
    election_id: UUID,
    candidate_id: UUID,
    idempotency_key: str,
) -> VoteReceipt | int:
    with session_factory() as db:
        barrier.wait(timeout=20)
        try:
            return cast_ballot(
                db,
                principal=principal,
                election_id=election_id,
                candidate_id=candidate_id,
                idempotency_key=idempotency_key,
                request_id=None,
            )
        except HTTPException as error:
            return error.status_code


def _publish_concurrently(
    session_factory: sessionmaker[Session],
    barrier: Barrier,
    election_id: UUID,
    actor_id: UUID,
) -> ResultSnapshot | int:
    with session_factory() as db:
        election = db.get(Election, election_id)
        assert election is not None
        barrier.wait(timeout=20)
        try:
            return publish_results(
                db,
                election=election,
                actor_id=actor_id,
                request_id=None,
            )
        except HTTPException as error:
            return error.status_code


def _is_election_row_lock(statement: str) -> bool:
    normalized = " ".join(statement.lower().split())
    return "from elections" in normalized and "for update" in normalized


def _race_configuration_against_ballot(
    postgres_engine,
    session_factory: sessionmaker[Session],
    *,
    principal: Principal,
    election_id: UUID,
    candidate_id: UUID,
    mutate,
) -> tuple[VoteReceipt | int, object | int]:
    ballot_lock_acquired = Event()
    mutation_lock_attempted = Event()
    allow_ballot_to_finish = Event()
    start_barrier = Barrier(2)

    def before_cursor_execute(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if (
            current_thread().name == "configuration-request"
            and _is_election_row_lock(statement)
        ):
            mutation_lock_attempted.set()

    def after_cursor_execute(
        _connection,
        _cursor,
        statement,
        _parameters,
        _context,
        _executemany,
    ) -> None:
        if current_thread().name == "ballot-request" and _is_election_row_lock(statement):
            ballot_lock_acquired.set()
            if not allow_ballot_to_finish.wait(timeout=20):
                raise TimeoutError("Test did not release the ballot transaction")

    def cast_in_separate_session() -> VoteReceipt:
        current_thread().name = "ballot-request"
        with session_factory() as db:
            start_barrier.wait(timeout=20)
            return cast_ballot(
                db,
                principal=principal,
                election_id=election_id,
                candidate_id=candidate_id,
                idempotency_key="configuration-race-ballot-123456",
                request_id=None,
            )

    def mutate_in_separate_session() -> object | int:
        current_thread().name = "configuration-request"
        with session_factory() as db:
            try:
                return mutate(db)
            except HTTPException as error:
                db.rollback()
                return error.status_code

    event.listen(postgres_engine, "before_cursor_execute", before_cursor_execute)
    event.listen(postgres_engine, "after_cursor_execute", after_cursor_execute)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            ballot_future = executor.submit(cast_in_separate_session)
            start_barrier.wait(timeout=20)
            assert ballot_lock_acquired.wait(timeout=20)
            mutation_future = executor.submit(mutate_in_separate_session)
            assert mutation_lock_attempted.wait(timeout=20)
            allow_ballot_to_finish.set()
            ballot_result = ballot_future.result(timeout=30)
            mutation_result = mutation_future.result(timeout=30)
            return ballot_result, mutation_result
    finally:
        allow_ballot_to_finish.set()
        event.remove(postgres_engine, "before_cursor_execute", before_cursor_execute)
        event.remove(postgres_engine, "after_cursor_execute", after_cursor_execute)


def _set_scheduled_election_past_start(
    session_factory: sessionmaker[Session], election_id: UUID
) -> None:
    with session_factory() as db:
        election = db.get(Election, election_id)
        assert election is not None
        now = datetime.now(UTC)
        election.status = "scheduled"
        election.starts_at = now - timedelta(seconds=1)
        election.ends_at = now + timedelta(minutes=30)
        db.commit()


def _counts(session_factory: sessionmaker[Session], election_id: UUID) -> tuple[int, int, int]:
    with session_factory() as db:
        return (
            db.scalar(
                select(func.count()).select_from(Ballot).where(Ballot.election_id == election_id)
            )
            or 0,
            db.scalar(
                select(func.count())
                .select_from(VoterParticipation)
                .where(VoterParticipation.election_id == election_id)
            )
            or 0,
            db.scalar(
                select(func.count())
                .select_from(IdempotencyRecord)
                .where(IdempotencyRecord.election_id == election_id)
            )
            or 0,
        )


def _test_request() -> Request:
    return Request({"type": "http", "headers": [], "state": {}})


def test_concurrent_result_publication_creates_one_snapshot(postgres_case, ids) -> None:
    session_factory = postgres_case[0]
    with session_factory() as db:
        election = db.get(Election, ids["election"])
        assert election is not None
        election.status = "closed"
        db.commit()

    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _publish_concurrently,
                session_factory,
                barrier,
                ids["election"],
                ids["admin"],
            )
            for _ in range(2)
        ]
        results = [future.result(timeout=30) for future in futures]

    assert sum(isinstance(result, ResultSnapshot) for result in results) == 1
    assert sum(result == 409 for result in results if isinstance(result, int)) == 1
    with session_factory() as db:
        assert db.scalar(
            select(func.count())
            .select_from(ElectionResult)
            .where(ElectionResult.election_id == ids["election"])
        ) == 1


def test_candidate_update_waits_for_ballot_then_rejects(postgres_test_schema, postgres_case, ids):
    session_factory, voter = postgres_case
    _set_scheduled_election_past_start(session_factory, ids["election"])

    ballot, mutation = _race_configuration_against_ballot(
        postgres_test_schema.engine,
        session_factory,
        principal=voter,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        mutate=lambda db: update_candidate(
            election_id=ids["election"],
            candidate_id=ids["candidate"],
            payload=CandidateUpdate(name="Changed after opening"),
            request=_test_request(),
            principal=Principal(user_id=ids["admin"], email="admin@example.test"),
            db=db,
        ),
    )

    assert isinstance(ballot, VoteReceipt)
    assert mutation == 409
    assert _counts(session_factory, ids["election"]) == (1, 1, 1)
    with session_factory() as db:
        candidate = db.get(Candidate, ids["candidate"])
        election = db.get(Election, ids["election"])
        assert candidate is not None and candidate.name == "Candidate A"
        assert election is not None and election.status == "active"


def test_voter_revocation_waits_for_ballot_then_rejects(postgres_test_schema, postgres_case, ids):
    session_factory, voter = postgres_case
    _set_scheduled_election_past_start(session_factory, ids["election"])

    ballot, mutation = _race_configuration_against_ballot(
        postgres_test_schema.engine,
        session_factory,
        principal=voter,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        mutate=lambda db: remove_voter(
            election_id=ids["election"],
            user_id=ids["voter"],
            request=_test_request(),
            principal=Principal(user_id=ids["admin"], email="admin@example.test"),
            db=db,
        ),
    )

    assert isinstance(ballot, VoteReceipt)
    assert mutation == 409
    assert _counts(session_factory, ids["election"]) == (1, 1, 1)
    with session_factory() as db:
        eligibility = db.scalar(
            select(ElectionVoter).where(
                ElectionVoter.election_id == ids["election"],
                ElectionVoter.voter_id == ids["voter"],
            )
        )
        assert eligibility is not None and eligibility.is_eligible


def test_election_update_waits_for_ballot_then_rejects(postgres_test_schema, postgres_case, ids):
    session_factory, voter = postgres_case
    _set_scheduled_election_past_start(session_factory, ids["election"])

    ballot, mutation = _race_configuration_against_ballot(
        postgres_test_schema.engine,
        session_factory,
        principal=voter,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        mutate=lambda db: update_election(
            election_id=ids["election"],
            payload=ElectionUpdate(title="Changed after opening"),
            request=_test_request(),
            principal=Principal(user_id=ids["admin"], email="admin@example.test"),
            db=db,
        ),
    )

    assert isinstance(ballot, VoteReceipt)
    assert mutation == 409
    assert _counts(session_factory, ids["election"]) == (1, 1, 1)
    with session_factory() as db:
        election = db.get(Election, ids["election"])
        assert election is not None and election.title == "Test election"


def test_manager_assignment_waits_for_scheduled_open_then_rejects(
    postgres_test_schema, postgres_case, ids
):
    session_factory, voter = postgres_case
    _set_scheduled_election_past_start(session_factory, ids["election"])

    ballot, mutation = _race_configuration_against_ballot(
        postgres_test_schema.engine,
        session_factory,
        principal=voter,
        election_id=ids["election"],
        candidate_id=ids["candidate"],
        mutate=lambda db: assign_manager(
            election_id=ids["election"],
            user_id=ids["manager"],
            request=_test_request(),
            principal=Principal(user_id=ids["admin"], email="admin@example.test"),
            db=db,
        ),
    )

    assert isinstance(ballot, VoteReceipt)
    assert mutation == 409
    with session_factory() as db:
        assert db.scalar(
            select(func.count())
            .select_from(ElectionManager)
            .where(
                ElectionManager.election_id == ids["election"],
                ElectionManager.user_id == ids["manager"],
            )
        ) == 0


def test_scheduled_state_and_audit_event_sync_lazily_on_election_list(
    postgres_case, ids
):
    session_factory, voter = postgres_case
    _set_scheduled_election_past_start(session_factory, ids["election"])

    with session_factory() as db:
        elections = list_elections(
            organization_id=ids["organization"],
            request=_test_request(),
            limit=50,
            offset=0,
            principal=voter,
            db=db,
        )
        assert len(elections) == 1
        assert elections[0].status == "active"

    with session_factory() as db:
        assert db.scalar(
            select(AuditEvent).where(
                AuditEvent.event_type == "election.opened",
                AuditEvent.resource_id == ids["election"],
            )
        ) is not None


def test_revoked_voter_cannot_cast_after_eligibility_change(postgres_case, ids):
    session_factory, voter = postgres_case
    with session_factory() as db:
        election = db.get(Election, ids["election"])
        assert election is not None
        election.status = "draft"
        election.starts_at = datetime.now(UTC) + timedelta(minutes=10)
        election.ends_at = datetime.now(UTC) + timedelta(minutes=40)
        db.commit()

    with session_factory() as db:
        response = remove_voter(
            election_id=ids["election"],
            user_id=ids["voter"],
            request=_test_request(),
            principal=Principal(user_id=ids["admin"], email="admin@example.test"),
            db=db,
        )
        assert response.status_code == 204

    _set_scheduled_election_past_start(session_factory, ids["election"])
    with session_factory() as db:
        with pytest.raises(HTTPException) as error:
            cast_ballot(
                db,
                principal=voter,
                election_id=ids["election"],
                candidate_id=ids["candidate"],
                idempotency_key="revoked-voter-key-123456",
                request_id=None,
            )
        assert error.value.status_code == 403
        db.rollback()

    assert _counts(session_factory, ids["election"]) == (0, 0, 0)


def test_postgresql_participation_constraint_diagnostic_is_specific(postgres_case, ids):
    session_factory, _principal = postgres_case
    with session_factory() as db:
        db.add(VoterParticipation(election_id=ids["election"], voter_id=ids["voter"]))
        db.commit()
        db.add(VoterParticipation(election_id=ids["election"], voter_id=ids["voter"]))
        with pytest.raises(IntegrityError) as duplicate:
            db.flush()
        assert is_duplicate_participation_integrity_error(duplicate.value)
        db.rollback()

        invalid_ballot = Ballot(election_id=ids["election"], candidate_id=ids["admin"])
        db.add(invalid_ballot)
        with pytest.raises(IntegrityError) as unrelated:
            db.flush()
        assert not is_duplicate_participation_integrity_error(unrelated.value)
        db.rollback()


def test_concurrent_retry_with_same_key_returns_same_receipt(postgres_case, ids) -> None:
    session_factory, principal = postgres_case
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _submit_concurrently,
                session_factory,
                barrier,
                principal,
                ids["election"],
                candidate_id,
                "concurrent-same-key-123456",
            )
            for candidate_id in (ids["candidate"], ids["other_candidate"])
        ]
        results = [future.result(timeout=30) for future in futures]

    assert all(isinstance(result, VoteReceipt) for result in results)
    assert len({result.receipt_id for result in results if isinstance(result, VoteReceipt)}) == 1
    assert _counts(session_factory, ids["election"]) == (1, 1, 1)


def test_concurrent_distinct_keys_accept_at_most_one_ballot(postgres_case, ids) -> None:
    session_factory, principal = postgres_case
    barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _submit_concurrently,
                session_factory,
                barrier,
                principal,
                ids["election"],
                candidate_id,
                idempotency_key,
            )
            for candidate_id, idempotency_key in (
                (ids["candidate"], "concurrent-key-first-123456"),
                (ids["other_candidate"], "concurrent-key-second-1234"),
            )
        ]
        results = [future.result(timeout=30) for future in futures]

    assert sum(isinstance(result, VoteReceipt) for result in results) == 1
    assert sum(result == 409 for result in results if isinstance(result, int)) == 1
    assert _counts(session_factory, ids["election"]) == (1, 1, 1)
