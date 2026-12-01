from enum import StrEnum
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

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


class OrganizationResponse(APIModel):
    id: UUID
    name: str
    timezone: str
    is_active: bool


class MyOrganizationResponse(OrganizationResponse):
    role: OrganizationRole


class MembershipCreate(APIModel):
    user_id: UUID
    role: OrganizationRole


class MembershipResponse(APIModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    role: OrganizationRole
    is_active: bool
