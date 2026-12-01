from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel


class EligibilityResponse(APIModel):
    election_id: UUID
    eligible: bool
    has_participated: bool


class VoteRequest(APIModel):
    candidate_id: UUID


class VoteReceipt(APIModel):
    accepted: bool
    receipt_id: UUID


class TurnoutResponse(APIModel):
    election_id: UUID
    eligible_voters: int = Field(ge=0)
    participants: int = Field(ge=0)
    percentage: float = Field(ge=0, le=100)


class ResultCandidate(APIModel):
    candidate_id: UUID
    candidate_name: str
    votes: int = Field(ge=0)


class ResultSnapshot(APIModel):
    election_id: UUID
    version: int
    published_at: str
    candidate_totals: list[ResultCandidate]
    valid_ballots: int
    eligible_voters: int
    turnout_percentage: float
    tied_candidate_ids: list[UUID]
