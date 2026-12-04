from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.common import APIModel

AiSourceKind = Literal["election", "candidates", "results", "policy", "faq"]
AiDraftType = Literal[
    "announcement",
    "voter_notification",
    "faq",
    "policy_summary",
    "candidate_summary",
]


class AiSourceReference(APIModel):
    title: str
    kind: AiSourceKind
    reference: str


class AiHistoryTurn(APIModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Conversation turn cannot be blank")
        return normalized


class AiAssistantRequest(APIModel):
    question: str = Field(min_length=2, max_length=1000)
    organization_id: UUID | None = None
    election_id: UUID | None = None
    history: list[AiHistoryTurn] = Field(default_factory=list, max_length=6)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 2:
            raise ValueError("Question must be at least 2 characters")
        return normalized


class AiAssistantResponse(APIModel):
    answer: str
    sources: list[AiSourceReference]
    grounded: bool
    fallback_used: bool
    refused_reason: str | None = None


class AiAdminDraftRequest(APIModel):
    election_id: UUID
    draft_type: AiDraftType
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class AiAdminDraftResponse(APIModel):
    draft_type: AiDraftType
    title: str
    content: str
    sources: list[AiSourceReference]
    requires_admin_review: Literal[True] = True
    fallback_used: bool


class AiStatusResponse(APIModel):
    enabled: bool
    admin_drafting_enabled: bool
    provider_configured: bool

