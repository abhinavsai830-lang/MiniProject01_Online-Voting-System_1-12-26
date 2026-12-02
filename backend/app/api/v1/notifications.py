from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import UserNotification
from app.schemas.notifications import NotificationPage, NotificationResponse
from app.security.auth import Principal, get_current_principal
from app.services.notifications import list_notifications, mark_notification_read

router = APIRouter(prefix="/users/me/notifications", tags=["notifications"])


@router.get("", response_model=NotificationPage)
def get_my_notifications(
    unread_only: bool = False,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> NotificationPage:
    return list_notifications(
        db,
        recipient_id=principal.user_id,
        limit=limit,
        offset=offset,
        unread_only=unread_only,
    )


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def read_my_notification(
    notification_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> NotificationResponse:
    notification = db.scalar(
        select(UserNotification).where(
            UserNotification.id == notification_id,
            UserNotification.recipient_id == principal.user_id,
        )
    )
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return NotificationResponse.model_validate(
        mark_notification_read(db, notification=notification)
    )
