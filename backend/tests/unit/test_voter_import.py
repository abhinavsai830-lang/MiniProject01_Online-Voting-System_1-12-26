from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import main
from app.db import get_db
from app.models.entities import (
    AuditEvent,
    Election,
    ElectionVoter,
    Organization,
    OrganizationMembership,
    Profile,
    UserNotification,
)
from app.security.auth import Principal, get_current_principal


@pytest.fixture
def voter_import_workspace(db_session, ids):
    now = datetime.now(UTC)
    db_session.add_all(
        [
            Organization(id=ids["organization"], name="Test institution"),
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
        ]
    )
    db_session.flush()
    db_session.add_all(
        [
            Election(
                id=ids["election"],
                organization_id=ids["organization"],
                title="Test election",
                timezone="UTC",
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=2),
                status="draft",
                created_by=ids["admin"],
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["admin"],
                role="org_admin",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["voter"],
                role="voter",
            ),
        ]
    )
    db_session.commit()
    return TestClient(main.app)


def use_admin(db_session, ids, monkeypatch):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)


def test_voter_csv_preview_and_confirm_import_real_profiles(
    db_session, voter_import_workspace, ids, monkeypatch
):
    use_admin(db_session, ids, monkeypatch)
    csv_contents = "email\r\n Voter@Example.Test \r\n"
    preview = voter_import_workspace.post(
        f"/api/v1/elections/{ids['election']}/voters/import/preview",
        content=csv_contents,
        headers={"content-type": "text/csv"},
    )
    imported = voter_import_workspace.post(
        f"/api/v1/elections/{ids['election']}/voters/import",
        content=csv_contents,
        headers={"content-type": "text/csv"},
    )

    assert preview.status_code == 200
    assert preview.json()["ready_count"] == 1
    assert preview.json()["rows"][0]["email"] == "Voter@Example.Test"
    assert imported.status_code == 200
    assert imported.json() == {
        "imported_count": 1,
        "reactivated_count": 0,
        "already_assigned_count": 0,
    }
    assert db_session.scalar(
        select(ElectionVoter.id).where(
            ElectionVoter.election_id == ids["election"],
            ElectionVoter.voter_id == ids["voter"],
            ElectionVoter.is_eligible.is_(True),
        )
    )
    assert db_session.scalar(
        select(AuditEvent.id).where(AuditEvent.event_type == "voter.eligibility_assigned")
    )
    assert db_session.scalar(
        select(UserNotification.id).where(
            UserNotification.recipient_id == ids["voter"],
            UserNotification.event_type == "voter.eligibility_assigned",
        )
    )


def test_voter_import_rejects_all_rows_without_partial_changes(
    db_session, voter_import_workspace, ids, monkeypatch
):
    use_admin(db_session, ids, monkeypatch)
    response = voter_import_workspace.post(
        f"/api/v1/elections/{ids['election']}/voters/import",
        content="email\nmissing@example.test\n",
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["invalid_count"] == 1
    assert db_session.scalar(
        select(func.count()).select_from(ElectionVoter).where(
            ElectionVoter.election_id == ids["election"]
        )
    ) == 0


@pytest.mark.parametrize(
    ("contents", "expected_status", "expected_result"),
    [
        (
            "name\nvoter@example.test\n",
            422,
            "CSV must contain exactly one header column named email",
        ),
        ("email\ninvalid-email\n", 200, 1),
        ("email\n", 422, "CSV must contain at least one voter row"),
    ],
)
def test_voter_import_validates_headers_and_rows(
    db_session,
    voter_import_workspace,
    ids,
    monkeypatch,
    contents,
    expected_status,
    expected_result,
):
    use_admin(db_session, ids, monkeypatch)
    response = voter_import_workspace.post(
        f"/api/v1/elections/{ids['election']}/voters/import/preview",
        content=contents,
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == expected_status
    if expected_status == 200:
        assert response.json()["invalid_count"] == expected_result
    else:
        assert response.json()["detail"] == expected_result


def test_only_election_managers_can_preview_voter_import(
    db_session, voter_import_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["voter"], email="voter@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    response = voter_import_workspace.post(
        f"/api/v1/elections/{ids['election']}/voters/import/preview",
        content="email\nvoter@example.test\n",
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 403
