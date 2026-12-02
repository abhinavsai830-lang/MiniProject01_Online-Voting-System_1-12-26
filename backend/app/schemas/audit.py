from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from app.schemas.common import APIModel


class AuditEventResponse(APIModel):
    id: UUID
    actor_id: UUID | None
    event_type: str
    resource_type: str
    resource_id: UUID | None
    created_at: datetime
    metadata: dict[str, Any]


class AuditEventPage(APIModel):
    items: list[AuditEventResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    has_more: bool
