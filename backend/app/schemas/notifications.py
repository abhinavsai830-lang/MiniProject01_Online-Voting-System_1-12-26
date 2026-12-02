from datetime import datetime
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel


class NotificationResponse(APIModel):
    id: UUID
    organization_id: UUID
    election_id: UUID
    event_type: str
    title: str
    body: str
    created_at: datetime
    read_at: datetime | None


class NotificationPage(APIModel):
    items: list[NotificationResponse]
    total: int = Field(ge=0)
    unread_count: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    has_more: bool
