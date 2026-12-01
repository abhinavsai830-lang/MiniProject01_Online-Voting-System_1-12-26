from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.entities import AuditEvent


def record_event(
    db: Session,
    *,
    organization_id: UUID | None,
    actor_id: UUID | None,
    event_type: str,
    resource_type: str,
    resource_id: UUID | None,
    request_id: str | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            organization_id=organization_id,
            actor_id=actor_id,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
            event_data=metadata or {},
        )
    )
