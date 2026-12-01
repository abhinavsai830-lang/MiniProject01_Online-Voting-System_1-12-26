from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import Candidate, Election, ElectionVoter, OrganizationMembership
from app.schemas.elections import CandidateResponse, ElectionStatus
from app.schemas.organizations import OrganizationRole
from app.schemas.voting import VoteReceipt, VoteRequest
from app.security.auth import Principal, get_current_principal
from app.services.elections import cast_ballot, to_utc, utc_now

router = APIRouter(tags=["voting"])


def _require_eligible_voter(
    db: Session,
    election: Election,
    principal: Principal,
) -> None:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == election.organization_id,
            OrganizationMembership.user_id == principal.user_id,
            OrganizationMembership.role == OrganizationRole.VOTER.value,
            OrganizationMembership.is_active.is_(True),
        )
    )
    eligibility = db.scalar(
        select(ElectionVoter.id).where(
            ElectionVoter.election_id == election.id,
            ElectionVoter.voter_id == principal.user_id,
            ElectionVoter.is_eligible.is_(True),
        )
    )
    if membership is None or eligibility is None:
        raise HTTPException(status_code=403, detail="Voter is not eligible for this election")


@router.get("/elections/{election_id}/ballot", response_model=list[CandidateResponse])
def get_ballot(
    election_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[CandidateResponse]:
    election = db.get(Election, election_id)
    if election is None:
        raise HTTPException(status_code=404, detail="Election not found")
    _require_eligible_voter(db, election, principal)
    if election.status not in {
        ElectionStatus.SCHEDULED.value,
        ElectionStatus.ACTIVE.value,
    }:
        raise HTTPException(status_code=409, detail="Ballot is not available")
    if election.status == ElectionStatus.ACTIVE.value and (
        utc_now() < to_utc(election.starts_at) or utc_now() >= to_utc(election.ends_at)
    ):
        raise HTTPException(status_code=409, detail="Election is not accepting votes")
    candidates = db.scalars(
        select(Candidate)
        .where(
            Candidate.election_id == election_id,
            Candidate.is_active.is_(True),
        )
        .order_by(Candidate.name, Candidate.id)
    ).all()
    return [CandidateResponse.model_validate(candidate) for candidate in candidates]


@router.post("/elections/{election_id}/votes", response_model=VoteReceipt)
def submit_vote(
    election_id: UUID,
    payload: VoteRequest,
    request: Request,
    idempotency_key: str = Header(alias="Idempotency-Key"),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> VoteReceipt:
    return cast_ballot(
        db,
        principal=principal,
        election_id=election_id,
        candidate_id=payload.candidate_id,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
    )
