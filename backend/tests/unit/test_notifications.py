from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.db import get_db
from app.models.entities import (
    Election,
    ElectionVoter,
    Organization,
    Profile,
    UserNotification,
)
from app.security.auth import Principal, get_current_principal
from app.services.elections import sync_lifecycle


def test_notifications_are_private_and_can_be_marked_read(db_session, ids, monkeypatch):
    now = datetime.now(UTC)
    db_session.add_all(
        [
            Organization(id=ids["organization"], name="Test institution"),
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
        ]
    )
    db_session.flush()
    db_session.add(
        Election(
            id=ids["election"],
            organization_id=ids["organization"],
            title="Test election",
            timezone="UTC",
            starts_at=now,
            ends_at=now + timedelta(hours=1),
            status="closed",
            created_by=ids["admin"],
        )
    )
    db_session.flush()
    notification = UserNotification(
        recipient_id=ids["voter"],
        organization_id=ids["organization"],
        election_id=ids["election"],
        event_type="results.published",
        title="Results are published",
        body="Results are available for this election.",
    )
    db_session.add(notification)
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["voter"], email="voter@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    listed = client.get("/api/v1/users/me/notifications", params={"unread_only": True})
    marked = client.post(f"/api/v1/users/me/notifications/{notification.id}/read")
    listed_after_read = client.get(
        "/api/v1/users/me/notifications", params={"unread_only": True}
    )

    assert listed.status_code == 200
    assert listed.json()["unread_count"] == 1
    assert len(listed.json()["items"]) == 1
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None
    assert listed_after_read.status_code == 200
    assert listed_after_read.json()["items"] == []
    assert listed_after_read.json()["unread_count"] == 0

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    inaccessible = client.post(f"/api/v1/users/me/notifications/{notification.id}/read")
    assert inaccessible.status_code == 404
    stored = db_session.scalar(
        select(UserNotification).where(UserNotification.id == notification.id)
    )
    assert stored is not None and stored.read_at is not None


def test_lazy_lifecycle_notifications_only_target_eligible_voters(db_session, ids):
    now = datetime.now(UTC)
    ineligible_voter_id = ids["admin"]
    db_session.add_all(
        [
            Organization(id=ids["organization"], name="Test institution"),
            Profile(id=ids["voter"], email="voter@example.test"),
            Profile(id=ineligible_voter_id, email="admin@example.test"),
        ]
    )
    db_session.flush()
    election = Election(
        id=ids["election"],
        organization_id=ids["organization"],
        title="Test election",
        timezone="UTC",
        starts_at=now - timedelta(minutes=1),
        ends_at=now + timedelta(hours=1),
        status="scheduled",
        created_by=ineligible_voter_id,
    )
    db_session.add_all(
        [
            election,
            ElectionVoter(
                election_id=ids["election"],
                voter_id=ids["voter"],
                is_eligible=True,
            ),
            ElectionVoter(
                election_id=ids["election"],
                voter_id=ineligible_voter_id,
                is_eligible=False,
            ),
        ]
    )
    db_session.flush()

    assert sync_lifecycle(db_session, election, None) is True
    db_session.commit()
    opened_notifications = db_session.scalars(
        select(UserNotification).where(
            UserNotification.election_id == ids["election"],
            UserNotification.event_type == "election.opened",
        )
    ).all()
    assert [item.recipient_id for item in opened_notifications] == [ids["voter"]]

    election.ends_at = now - timedelta(seconds=1)
    assert sync_lifecycle(db_session, election, None) is True
    db_session.commit()
    closed_notifications = db_session.scalars(
        select(UserNotification).where(
            UserNotification.election_id == ids["election"],
            UserNotification.event_type == "election.closed",
        )
    ).all()
    assert [item.recipient_id for item in closed_notifications] == [ids["voter"]]
