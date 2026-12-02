from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main
from app.db import get_db
from app.models.entities import (
    AuditEvent,
    Ballot,
    Candidate,
    Election,
    ElectionManager,
    ElectionResult,
    ElectionVoter,
    Organization,
    OrganizationMembership,
    Profile,
)
from app.schemas.elections import ElectionStatus
from app.security.auth import Principal, get_current_principal
from app.services.authorization import require_election_manager, require_org_admin
from app.services.elections import publish_results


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


def test_cross_tenant_election_http_routes_return_403(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["outsider"], email="outsider@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    detail = client.get(f"/api/v1/elections/{ids['election']}")
    access = client.get(f"/api/v1/elections/{ids['election']}/access")
    update = client.patch(
        f"/api/v1/elections/{ids['election']}",
        json={"title": "Unauthorized title"},
    )

    assert detail.status_code == 403
    assert access.status_code == 403
    assert update.status_code == 403


def test_admin_can_edit_draft_election_and_candidate(
    db_session, election_workspace, ids, monkeypatch
):
    now = datetime.now(UTC)
    election_workspace.status = ElectionStatus.DRAFT.value
    election_workspace.starts_at = now + timedelta(hours=1)
    election_workspace.ends_at = now + timedelta(hours=2)
    db_session.add(
        Candidate(
            id=ids["other_candidate"],
            election_id=ids["election"],
            name="Inactive candidate",
            is_active=False,
        )
    )
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    updated_election = client.patch(
        f"/api/v1/elections/{ids['election']}",
        json={"title": "Updated election", "instructions": "Updated voting rules"},
    )
    updated_candidate = client.patch(
        f"/api/v1/elections/{ids['election']}/candidates/{ids['candidate']}",
        json={"biography": "Candidate information", "affiliation": "Independent"},
    )
    active_candidates = client.get(f"/api/v1/elections/{ids['election']}/candidates")
    all_candidates = client.get(
        f"/api/v1/elections/{ids['election']}/candidates?include_inactive=true"
    )

    assert updated_election.status_code == 200
    assert updated_election.json()["title"] == "Updated election"
    assert updated_election.json()["instructions"] == "Updated voting rules"
    assert updated_candidate.status_code == 200
    assert updated_candidate.json()["biography"] == "Candidate information"
    assert active_candidates.status_code == 200
    assert [candidate["name"] for candidate in active_candidates.json()] == ["Candidate A"]
    assert all_candidates.status_code == 200
    assert {candidate["name"] for candidate in all_candidates.json()} == {
        "Candidate A",
        "Inactive candidate",
    }


def test_candidate_update_rejects_empty_payload(db_session, election_workspace, ids, monkeypatch):
    now = datetime.now(UTC)
    election_workspace.status = ElectionStatus.DRAFT.value
    election_workspace.starts_at = now + timedelta(hours=1)
    election_workspace.ends_at = now + timedelta(hours=2)
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    response = client.patch(
        f"/api/v1/elections/{ids['election']}/candidates/{ids['candidate']}",
        json={},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "No candidate fields were provided"}


def test_invalid_election_and_candidate_updates_return_422(
    db_session, election_workspace, ids, monkeypatch
):
    now = datetime.now(UTC)
    election_workspace.status = ElectionStatus.DRAFT.value
    election_workspace.starts_at = now + timedelta(hours=1)
    election_workspace.ends_at = now + timedelta(hours=2)
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    blank_title = client.patch(
        f"/api/v1/elections/{ids['election']}",
        json={"title": "   "},
    )
    null_candidate_state = client.patch(
        f"/api/v1/elections/{ids['election']}/candidates/{ids['candidate']}",
        json={"is_active": None},
    )

    assert blank_title.status_code == 422
    assert null_candidate_state.status_code == 422


def test_manager_cannot_be_assigned_after_scheduled_start(
    db_session, election_workspace, ids, monkeypatch
):
    now = datetime.now(UTC)
    election_workspace.status = ElectionStatus.SCHEDULED.value
    election_workspace.starts_at = now - timedelta(minutes=1)
    election_workspace.ends_at = now + timedelta(hours=1)
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    response = client.post(
        f"/api/v1/elections/{ids['election']}/managers/{ids['unassigned_manager']}"
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Election configuration is frozen"}


def test_draft_election_remains_configurable_when_start_time_is_in_past(
    db_session, election_workspace, ids, monkeypatch
):
    now = datetime.now(UTC)
    election_workspace.status = ElectionStatus.DRAFT.value
    election_workspace.starts_at = now - timedelta(minutes=10)
    election_workspace.ends_at = now + timedelta(hours=1)
    db_session.commit()
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    assigned = client.post(
        f"/api/v1/elections/{ids['election']}/voters/{ids['voter']}"
    )
    assert assigned.status_code == 204


def test_results_cannot_be_published_twice(db_session, election_workspace, ids):
    election_workspace.status = ElectionStatus.CLOSED.value
    db_session.commit()

    snapshot = publish_results(
        db_session,
        election=election_workspace,
        actor_id=ids["admin"],
        request_id=None,
    )

    assert snapshot.version == 1
    with pytest.raises(HTTPException) as error:
        publish_results(
            db_session,
            election=election_workspace,
            actor_id=ids["admin"],
            request_id=None,
        )
    assert error.value.status_code == 409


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


def test_authenticated_profile_is_created_and_synced_from_verified_identity(
    db_session, ids, monkeypatch
):
    principal = Principal(user_id=ids["voter"], email="first@example.test")
    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: principal,
    )
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    created = client.get("/api/v1/users/me")

    assert created.status_code == 200
    assert created.json()["id"] == str(ids["voter"])
    assert created.json()["email"] == "first@example.test"
    assert db_session.get(Profile, ids["voter"]).email == "first@example.test"

    principal = Principal(user_id=ids["voter"], email="updated@example.test")
    synced = client.get("/api/v1/users/me")

    assert synced.status_code == 200
    assert synced.json()["email"] == "updated@example.test"
    assert db_session.get(Profile, ids["voter"]).email == "updated@example.test"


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


def test_admin_can_delete_draft_election_and_candidate_but_not_closed_election(
    db_session, election_workspace, ids, monkeypatch
):
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    closed_delete = client.delete(f"/api/v1/elections/{ids['election']}")
    assert closed_delete.status_code == 409

    now = datetime.now(UTC)
    draft = Election(
        organization_id=ids["organization"],
        title="Disposable draft",
        timezone="UTC",
        starts_at=now + timedelta(hours=2),
        ends_at=now + timedelta(hours=3),
        status=ElectionStatus.DRAFT.value,
        created_by=ids["admin"],
    )
    db_session.add(draft)
    db_session.flush()
    draft_candidate = Candidate(election_id=draft.id, name="Temp Candidate")
    db_session.add(draft_candidate)
    db_session.add(ElectionVoter(election_id=draft.id, voter_id=ids["voter"], is_eligible=True))
    db_session.commit()

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["voter"], email="voter@example.test"),
    )
    assert client.delete(f"/api/v1/elections/{draft.id}").status_code == 403

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_current_principal,
        lambda: Principal(user_id=ids["admin"], email="admin@example.test"),
    )
    del_candidate = client.delete(
        f"/api/v1/elections/{draft.id}/candidates/{draft_candidate.id}"
    )
    assert del_candidate.status_code == 204
    assert db_session.get(Candidate, draft_candidate.id) is None

    del_election = client.delete(f"/api/v1/elections/{draft.id}")
    assert del_election.status_code == 204
    assert db_session.get(Election, draft.id) is None
    deleted_event = db_session.query(AuditEvent).filter(
        AuditEvent.event_type == "election.deleted",
        AuditEvent.resource_id == draft.id,
    ).first()
    assert deleted_event is not None


def test_list_eligible_voters_scopes_access_by_role(
    db_session, election_workspace, ids, monkeypatch
):
    db_session.add(ElectionVoter(election_id=ids["election"], voter_id=ids["voter"], is_eligible=True))
    db_session.commit()
    monkeypatch.setitem(main.app.dependency_overrides, get_db, lambda: db_session)
    client = TestClient(main.app)

    for allowed_role in ("admin", "manager", "auditor"):
        uid = ids[allowed_role]
        monkeypatch.setitem(
            main.app.dependency_overrides,
            get_current_principal,
            lambda uid=uid: Principal(user_id=uid, email=None),
        )
        response = client.get(f"/api/v1/elections/{ids['election']}/voters")
        assert response.status_code == 200
        assert response.json() == [
            {
                "voter_id": str(ids["voter"]),
                "email": "voter@example.test",
                "display_name": None,
                "is_eligible": True,
            }
        ]

    for denied_role in ("voter", "unassigned_manager"):
        uid = ids[denied_role]
        monkeypatch.setitem(
            main.app.dependency_overrides,
            get_current_principal,
            lambda uid=uid: Principal(user_id=uid, email=None),
        )
        assert client.get(f"/api/v1/elections/{ids['election']}/voters").status_code == 403
