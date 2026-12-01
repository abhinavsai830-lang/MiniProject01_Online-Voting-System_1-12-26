from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.entities import (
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
