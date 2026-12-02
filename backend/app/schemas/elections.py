from datetime import datetime
from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel


def _strip_nonblank_title(value: object) -> object:
    if not isinstance(value, str):
        return value
    normalized = value.strip()
    if not normalized:
        raise ValueError("Election title cannot be blank")
    return normalized


class ElectionStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    CLOSED = "closed"
    RESULTS_PUBLISHED = "results_published"
    CANCELLED = "cancelled"


class ElectionCreate(APIModel):
    title: str = Field(min_length=3, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    instructions: str | None = Field(default=None, max_length=5000)
    timezone: str = Field(min_length=1, max_length=64)
    starts_at: datetime
    ends_at: datetime

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: object) -> object:
        return _strip_nonblank_title(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Timezone must be a valid IANA timezone") from exc
        return value

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Election times must include a UTC offset")
        return value

    @model_validator(mode="after")
    def validate_window(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("Election end must be after its start")
        return self


class ElectionUpdate(APIModel):
    title: str | None = Field(default=None, min_length=3, max_length=160)
    description: str | None = Field(default=None, max_length=5000)
    instructions: str | None = Field(default=None, max_length=5000)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @field_validator("title", mode="before")
    @classmethod
    def strip_title(cls, value: object) -> object:
        return _strip_nonblank_title(value)

    @model_validator(mode="after")
    def validate_times(self):
        if self.starts_at is not None and (self.starts_at.tzinfo is None or self.starts_at.utcoffset() is None):
            raise ValueError("Election start must include a UTC offset")
        if self.ends_at is not None and (self.ends_at.tzinfo is None or self.ends_at.utcoffset() is None):
            raise ValueError("Election end must include a UTC offset")
        if self.timezone is not None:
            try:
                ZoneInfo(self.timezone)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("Timezone must be a valid IANA timezone") from exc
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("Election end must be after its start")
        return self


class ElectionResponse(APIModel):
    id: UUID
    organization_id: UUID
    title: str
    description: str | None
    instructions: str | None
    timezone: str
    starts_at: datetime
    ends_at: datetime
    status: ElectionStatus


class ElectionAccessResponse(APIModel):
    can_manage: bool
    can_view_turnout: bool


class CandidateCreate(APIModel):
    name: str = Field(min_length=1, max_length=120)
    biography: str | None = Field(default=None, max_length=5000)
    affiliation: str | None = Field(default=None, max_length=120)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Candidate name cannot be blank")
        return normalized


class CandidateUpdate(APIModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    biography: str | None = Field(default=None, max_length=5000)
    affiliation: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Candidate name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def reject_null_active_state(self) -> "CandidateUpdate":
        if "is_active" in self.model_fields_set and self.is_active is None:
            raise ValueError("Candidate active state cannot be null")
        return self


class CandidateResponse(APIModel):
    id: UUID
    election_id: UUID
    name: str
    biography: str | None
    affiliation: str | None
    is_active: bool


class ElectionVoterResponse(APIModel):
    voter_id: UUID
    email: str | None = None
    display_name: str | None = None
    is_eligible: bool
