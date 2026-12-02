from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import AuditEvent, Candidate
from app.schemas.audit import AuditEventPage, AuditEventResponse

_REDACTED = "[redacted]"
_SENSITIVE_METADATA_KEYS = (
    "password",
    "token",
    "secret",
    "authorization",
    "candidate_id",
    "candidate_choice",
    "ballot",
    "vote",
    "idempotency",
)


def sanitize_metadata(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _REDACTED
            if any(marker in key.casefold() for marker in _SENSITIVE_METADATA_KEYS)
            else sanitize_metadata(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize_metadata(item) for item in value]
    return value


def list_organization_events(
    db: Session,
    *,
    organization_id: UUID,
    limit: int,
    offset: int,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    event_type: str | None = None,
    actor_id: UUID | None = None,
    election_id: UUID | None = None,
) -> AuditEventPage:
    filters = [AuditEvent.organization_id == organization_id]
    if start_at is not None:
        filters.append(AuditEvent.created_at >= start_at)
    if end_at is not None:
        filters.append(AuditEvent.created_at <= end_at)
    if event_type is not None:
        filters.append(AuditEvent.event_type == event_type)
    if actor_id is not None:
        filters.append(AuditEvent.actor_id == actor_id)
    if election_id is not None:
        candidate_ids = select(Candidate.id).where(Candidate.election_id == election_id)
        filters.append(
            or_(
                and_(
                    AuditEvent.resource_type == "election",
                    AuditEvent.resource_id == election_id,
                ),
                and_(
                    AuditEvent.resource_type == "candidate",
                    AuditEvent.resource_id.in_(candidate_ids),
                ),
            )
        )

    condition = and_(*filters)
    total = db.scalar(select(func.count()).select_from(AuditEvent).where(condition)) or 0
    events = db.scalars(
        select(AuditEvent)
        .where(condition)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        AuditEventResponse(
            id=event.id,
            actor_id=event.actor_id,
            event_type=event.event_type,
            resource_type=event.resource_type,
            resource_id=event.resource_id,
            created_at=event.created_at,
            metadata=sanitize_metadata(event.event_data),
        )
        for event in events
    ]
    return AuditEventPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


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
