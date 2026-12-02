from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Election, ElectionVoter, UserNotification
from app.schemas.notifications import NotificationPage, NotificationResponse


def notify_user(
    db: Session,
    *,
    recipient_id: UUID,
    election: Election,
    event_type: str,
    title: str,
    body: str,
) -> None:
    db.add(
        UserNotification(
            recipient_id=recipient_id,
            organization_id=election.organization_id,
            election_id=election.id,
            event_type=event_type,
            title=title,
            body=body,
        )
    )


def notify_election_voters(
    db: Session,
    *,
    election: Election,
    event_type: str,
    title: str,
    body: str,
) -> None:
    voter_ids = db.scalars(
        select(ElectionVoter.voter_id).where(
            ElectionVoter.election_id == election.id,
            ElectionVoter.is_eligible.is_(True),
        )
    ).all()
    for voter_id in voter_ids:
        notify_user(
            db,
            recipient_id=voter_id,
            election=election,
            event_type=event_type,
            title=title,
            body=body,
        )


def list_notifications(
    db: Session,
    *,
    recipient_id: UUID,
    limit: int,
    offset: int,
    unread_only: bool,
) -> NotificationPage:
    base = select(UserNotification).where(UserNotification.recipient_id == recipient_id)
    if unread_only:
        base = base.where(UserNotification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    unread_count = db.scalar(
        select(func.count())
        .select_from(UserNotification)
        .where(
            UserNotification.recipient_id == recipient_id,
            UserNotification.read_at.is_(None),
        )
    ) or 0
    notifications = db.scalars(
        base.order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [NotificationResponse.model_validate(item) for item in notifications]
    return NotificationPage(
        items=items,
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


def mark_notification_read(
    db: Session,
    *,
    notification: UserNotification,
) -> UserNotification:
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(notification)
    return notification
