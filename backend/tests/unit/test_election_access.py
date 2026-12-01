from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.db import get_db
from app.models.entities import (
    Ballot,
    Candidate,
    Election,
    ElectionManager,
    ElectionResult,
    Organization,
    OrganizationMembership,
    Profile,
)
from app.schemas.elections import ElectionStatus
from app.security.auth import Principal, get_current_principal
from app.services.authorization import require_election_manager, require_org_admin


@pytest.fixture
def election_workspace(db_session, ids):
    now = datetime.now(UTC)
    organization = Organization(id=ids["organization"], name="Test institution")
    election = Election(
        id=ids["election"],
        organization_id=ids["organization"],
        title="Test election",
        timezone="UTC",
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=1),
        status=ElectionStatus.CLOSED.value,
        created_by=ids["admin"],
    )
    db_session.add_all(
        [
            organization,
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["manager"], email="manager@example.test"),
            Profile(id=ids["unassigned_manager"], email="other-manager@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
            Profile(id=ids["auditor"], email="auditor@example.test"),
            Profile(id=ids["outsider"], email="outsider@example.test"),
        ]
    )
    db_session.flush()
    db_session.add(election)
    db_session.flush()
    db_session.add_all(
        [
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["admin"],
                role="org_admin",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["manager"],
                role="election_manager",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["unassigned_manager"],
                role="election_manager",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["voter"],
                role="voter",
            ),
            OrganizationMembership(
                organization_id=ids["organization"],
                user_id=ids["auditor"],
                role="auditor",
            ),
            ElectionManager(election_id=ids["election"], user_id=ids["manager"]),
            Candidate(id=ids["candidate"], election_id=ids["election"], name="Candidate A"),
        ]
    )
    db_session.flush()
    db_session.add(Ballot(election_id=ids["election"], candidate_id=ids["candidate"]))
    db_session.commit()
    return election


def test_manager_and_admin_permissions_are_enforced(db_session, election_workspace, ids):
    election = election_workspace

    assert require_election_manager(
        db_session, election, Principal(user_id=ids["manager"], email=None)
    ).user_id == ids["manager"]
    assert require_election_manager(
        db_session, election, Principal(user_id=ids["admin"], email=None)
    ).user_id == ids["admin"]

    with pytest.raises(HTTPException) as manager_error:
        require_election_manager(
            db_session, election, Principal(user_id=ids["voter"], email=None)
        )
    assert manager_error.value.status_code == 403

    with pytest.raises(HTTPException) as org_admin_error:
        require_org_admin(
            db_session,
            ids["organization"],
            Principal(user_id=ids["manager"], email=None),
        )
    assert org_admin_error.value.status_code == 403

    with pytest.raises(HTTPException) as tenant_error:
        require_election_manager(
            db_session, election, Principal(user_id=ids["outsider"], email=None)
        )
    assert tenant_error.value.status_code == 403


def test_unassigned_manager_cannot_read_election_reports(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["unassigned_manager"], email=None),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    turnout = client.get(f"/api/v1/elections/{ids['election']}/turnout")
    audit = client.get(f"/api/v1/elections/{ids['election']}/audit")

    assert turnout.status_code == 403
    assert audit.status_code == 403


def test_election_access_describes_each_members_role(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)
    expected_access = {
        "admin": {"can_manage": True, "can_view_turnout": True},
        "manager": {"can_manage": True, "can_view_turnout": True},
        "unassigned_manager": {"can_manage": False, "can_view_turnout": False},
        "auditor": {"can_manage": False, "can_view_turnout": True},
        "voter": {"can_manage": False, "can_view_turnout": False},
    }

    for role, expected in expected_access.items():
        user_id = ids[role]
        monkeypatch.setitem(
            main.app.dependency_overrides,
            get_current_principal,
            lambda user_id=user_id: Principal(user_id=user_id, email=None),
        )
        response = client.get(f"/api/v1/elections/{ids['election']}/access")

        assert response.status_code == 200
        assert response.json() == expected


def test_results_are_hidden_until_published(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    response = client.get(f"/api/v1/elections/{ids['election']}/results")

    assert response.status_code == 404
    assert response.json() == {"detail": "Published results are not available"}


def test_my_organizations_include_the_callers_role(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["voter"], email="voter@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    response = client.get("/api/v1/users/me/organizations")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(ids["organization"]),
            "name": "Test institution",
            "timezone": "UTC",
            "is_active": True,
            "role": "voter",
        }
    ]


def test_published_results_are_available_to_organization_members(
    db_session, election_workspace, ids, monkeypatch
):
    snapshot = {
        "election_id": str(ids["election"]),
        "version": 1,
        "published_at": datetime.now(UTC).isoformat(),
        "candidate_totals": [
            {
                "candidate_id": str(ids["candidate"]),
                "candidate_name": "Candidate A",
                "votes": 1,
            }
        ],
        "valid_ballots": 1,
        "eligible_voters": 1,
        "turnout_percentage": 100.0,
        "tied_candidate_ids": [str(ids["candidate"])],
    }
    election_workspace.status = ElectionStatus.RESULTS_PUBLISHED.value
    db_session.add(
        ElectionResult(
            election_id=ids["election"],
            version=1,
            snapshot=snapshot,
            published_by=ids["admin"],
        )
    )
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["voter"], email="voter@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    response = client.get(f"/api/v1/elections/{ids['election']}/results")

    assert response.status_code == 200
    assert response.json() == snapshot
