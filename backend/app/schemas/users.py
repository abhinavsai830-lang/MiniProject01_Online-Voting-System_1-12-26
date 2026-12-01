from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel


class ProfileResponse(APIModel):
    id: UUID
    email: str | None
    display_name: str | None
    is_active: bool


class CurrentProfileResponse(ProfileResponse):
    is_platform_admin: bool


class ProfileUpdate(APIModel):
    display_name: str | None = Field(default=None, max_length=120)
