from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.db import get_db
from app.models.entities import (
    AuditEvent,
    Candidate,
    Election,
    Organization,
    OrganizationMembership,
    Profile,
)
from app.security.auth import Principal, get_current_principal


@pytest.fixture
def audit_workspace(db_session, ids):
    organization_id = ids["organization"]
    election_id = ids["election"]
    other_organization_id = uuid4()
    now = datetime.now(UTC)
    db_session.add_all(
        [
            Organization(id=organization_id, name="Test institution"),
            Organization(id=other_organization_id, name="Other institution"),
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["manager"], email="manager@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
        ]
    )
    db_session.flush()
    db_session.add_all(
        [
            Election(
                id=election_id,
                organization_id=organization_id,
                title="Test election",
                timezone="UTC",
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=2),
                status="draft",
                created_by=ids["admin"],
            ),
            OrganizationMembership(
                organization_id=organization_id,
                user_id=ids["admin"],
                role="org_admin",
            ),
            OrganizationMembership(
                organization_id=organization_id,
                user_id=ids["manager"],
                role="election_manager",
            ),
            OrganizationMembership(
                organization_id=organization_id,
                user_id=ids["voter"],
                role="voter",
            ),
        ]
    )
    db_session.flush()
    candidate = Candidate(
        id=ids["candidate"],
        election_id=election_id,
        name="Candidate A",
    )
    db_session.add(candidate)
    db_session.add_all(
        [
            AuditEvent(
                organization_id=organization_id,
                actor_id=ids["admin"],
                event_type="organization.updated",
                resource_type="organization",
                resource_id=organization_id,
                event_data={"fields": ["name"], "password": "must-not-leak"},
                created_at=now - timedelta(minutes=3),
            ),
            AuditEvent(
                organization_id=organization_id,
                actor_id=ids["admin"],
                event_type="election.updated",
                resource_type="election",
                resource_id=election_id,
                event_data={"fields": ["title"]},
                created_at=now - timedelta(minutes=2),
            ),
            AuditEvent(
                organization_id=organization_id,
                actor_id=ids["manager"],
                event_type="candidate.updated",
                resource_type="candidate",
                resource_id=ids["candidate"],
                event_data={"candidate_id": str(ids["candidate"]), "fields": ["name"]},
                created_at=now - timedelta(minutes=1),
            ),
            AuditEvent(
                organization_id=other_organization_id,
                actor_id=ids["admin"],
                event_type="organization.updated",
                resource_type="organization",
                resource_id=other_organization_id,
                event_data={},
            ),
        ]
    )
    db_session.commit()
    return now


def test_organization_audit_filters_paginates_and_redacts(
    db_session, audit_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    first_page = client.get(
        f"/api/v1/organizations/{ids['organization']}/audit",
        params={"limit": 1, "offset": 0},
    )
    filtered = client.get(
        f"/api/v1/organizations/{ids['organization']}/audit",
        params={
            "event_type": "candidate.updated",
            "actor_id": str(ids["manager"]),
            "election_id": str(ids["election"]),
        },
    )
    redacted = client.get(
        f"/api/v1/organizations/{ids['organization']}/audit",
        params={"event_type": "organization.updated"},
    )

    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["has_more"] is True
    assert len(first_page.json()["items"]) == 1
    assert first_page.json()["items"][0]["event_type"] == "candidate.updated"
    assert filtered.status_code == 200
    assert [item["event_type"] for item in filtered.json()["items"]] == ["candidate.updated"]
    assert redacted.status_code == 200
    assert redacted.json()["items"][0]["metadata"]["password"] == "[redacted]"


@pytest.mark.parametrize("role", ["election_manager", "voter"])
def test_organization_audit_requires_admin_or_auditor_role(
    db_session, audit_workspace, ids, monkeypatch, role
):
    user_id = ids["manager"] if role == "election_manager" else ids["voter"]
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=user_id, email=None),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    response = TestClient(main.app).get(
        f"/api/v1/organizations/{ids['organization']}/audit"
    )

    assert response.status_code == 403


def test_organization_audit_rejects_naive_dates(
    db_session, audit_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email=None),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    response = TestClient(main.app).get(
        f"/api/v1/organizations/{ids['organization']}/audit",
        params={"start_at": "2026-01-02T03:04:05"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "start_at must include a time zone"}


def test_organization_audit_rejects_election_from_another_organization(
    db_session, audit_workspace, ids, monkeypatch
):
    other_election_id = uuid4()
    other_organization_id = uuid4()
    db_session.add(Organization(id=other_organization_id, name="Unrelated institution"))
    db_session.flush()
    db_session.add(
        Election(
            id=other_election_id,
            organization_id=other_organization_id,
            title="Unrelated election",
            timezone="UTC",
            starts_at=datetime.now(UTC) + timedelta(days=1),
            ends_at=datetime.now(UTC) + timedelta(days=2),
            status="draft",
            created_by=ids["admin"],
        )
    )
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email=None),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    response = TestClient(main.app).get(
        f"/api/v1/organizations/{ids['organization']}/audit",
        params={"election_id": str(other_election_id)},
    )

    assert response.status_code == 404
