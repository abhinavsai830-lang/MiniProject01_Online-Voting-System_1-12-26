from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import Election
from app.schemas.audit import AuditEventPage
from app.schemas.organizations import OrganizationRole
from app.security.auth import Principal, get_current_principal
from app.services.audit import list_organization_events
from app.services.authorization import get_membership

router = APIRouter(prefix="/organizations", tags=["audit"])


@router.get("/{organization_id}/audit", response_model=AuditEventPage)
def get_organization_audit(
    organization_id: UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    event_type: str | None = Query(default=None, min_length=1, max_length=80),
    actor_id: UUID | None = None,
    election_id: UUID | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AuditEventPage:
    membership = get_membership(db, organization_id, principal)
    if membership.role not in {OrganizationRole.ORG_ADMIN.value, OrganizationRole.AUDITOR.value}:
        raise HTTPException(status_code=403, detail="Audit access required")
    if start_at is not None and (start_at.tzinfo is None or start_at.utcoffset() is None):
        raise HTTPException(status_code=422, detail="start_at must include a time zone")
    if end_at is not None and (end_at.tzinfo is None or end_at.utcoffset() is None):
        raise HTTPException(status_code=422, detail="end_at must include a time zone")
    if start_at is not None and end_at is not None and start_at > end_at:
        raise HTTPException(status_code=422, detail="start_at must be before or equal to end_at")
    if election_id is not None and db.scalar(
        select(Election.id).where(
            Election.id == election_id,
            Election.organization_id == organization_id,
        )
    ) is None:
        raise HTTPException(status_code=404, detail="Election not found")

    return list_organization_events(
        db,
        organization_id=organization_id,
        limit=limit,
        offset=offset,
        start_at=start_at,
        end_at=end_at,
        event_type=event_type,
        actor_id=actor_id,
        election_id=election_id,
    )
