from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel


class OrganizationRole(StrEnum):
    ORG_ADMIN = "org_admin"
    ELECTION_MANAGER = "election_manager"
    AUDITOR = "auditor"
    VOTER = "voter"


class OrganizationCreate(APIModel):
    name: str = Field(min_length=2, max_length=120)
    timezone: str = Field(default="UTC", min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Organization name cannot be blank")
        return normalized

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Timezone must be a valid IANA timezone") from exc
        return value


class OrganizationUpdate(APIModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Organization name cannot be blank")
        return normalized

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Timezone must be a valid IANA timezone") from exc
        return value

    @model_validator(mode="after")
    def require_update_fields(self) -> "OrganizationUpdate":
        if self.name is None and self.timezone is None:
            raise ValueError("At least one organization field must be provided")
        if ("name" in self.model_fields_set and self.name is None) or (
            "timezone" in self.model_fields_set and self.timezone is None
        ):
            raise ValueError("Organization fields cannot be null")
        return self


class OrganizationResponse(APIModel):
    id: UUID
    name: str
    timezone: str
    is_active: bool


class MyOrganizationResponse(OrganizationResponse):
    role: OrganizationRole


class MembershipCreate(APIModel):
    user_id: UUID | None = None
    email: str | None = Field(default=None, max_length=320)
    role: OrganizationRole

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().casefold()
        return normalized or None

    @model_validator(mode="after")
    def require_identifier(self) -> "MembershipCreate":
        if self.user_id is None and self.email is None:
            raise ValueError("Provide either user_id or email")
        return self


class MembershipRoleUpdate(APIModel):
    role: OrganizationRole


class MembershipResponse(APIModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    role: OrganizationRole
    is_active: bool
    email: str | None = None
    display_name: str | None = None
