from collections.abc import Callable, Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import get_db
from app.main import app
from app.models.entities import Organization, OrganizationMembership, Profile
from app.schemas.organizations import OrganizationRole
from app.security.auth import Principal, get_current_principal


@pytest.fixture
def organization_data(db_session: Session, ids: dict[str, UUID]) -> UUID:
    organization = Organization(id=ids["organization"], name="First organization", timezone="UTC")
    other_organization = Organization(name="Second organization", timezone="UTC")
    db_session.add_all(
        [
            organization,
            other_organization,
            Profile(id=ids["admin"], email="admin@example.test"),
            Profile(id=ids["voter"], email="voter@example.test"),
            Profile(id=ids["outsider"], email="outsider@example.test"),
        ]
    )
    db_session.flush()
    db_session.add_all(
        [
            OrganizationMembership(
                organization_id=organization.id,
                user_id=ids["admin"],
                role=OrganizationRole.ORG_ADMIN.value,
            ),
            OrganizationMembership(
                organization_id=organization.id,
                user_id=ids["voter"],
                role=OrganizationRole.VOTER.value,
            ),
            OrganizationMembership(
                organization_id=other_organization.id,
                user_id=ids["outsider"],
                role=OrganizationRole.ORG_ADMIN.value,
            ),
        ]
    )
    db_session.commit()
    return other_organization.id


@pytest.fixture
def organization_clients(
    db_session: Session,
) -> Iterator[Callable[[UUID, Settings | None], TestClient]]:
    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: db_session

    def client_for(user_id: UUID, settings: Settings | None = None) -> TestClient:
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            user_id=user_id,
            email=None,
        )
        if settings is not None:
            app.dependency_overrides[get_settings] = lambda: settings
        else:
            app.dependency_overrides.pop(get_settings, None)
        return TestClient(app)

    yield client_for
    app.dependency_overrides.clear()
    app.dependency_overrides.update(original_overrides)


@pytest.mark.usefixtures("organization_data")
def test_admin_can_edit_organization_and_manage_members(
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    with organization_clients(ids["admin"]) as client:
        organization_id = ids["organization"]
        updated = client.patch(
            f"/api/v1/organizations/{organization_id}",
            json={"name": "Updated organization", "timezone": "America/Chicago"},
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Updated organization"
        assert updated.json()["timezone"] == "America/Chicago"

        members = client.get(f"/api/v1/organizations/{organization_id}/members")
        assert members.status_code == 200
        assert {member["user_id"] for member in members.json()} == {
            str(ids["admin"]),
            str(ids["voter"]),
        }


@pytest.mark.usefixtures("organization_data")
@pytest.mark.parametrize("role", ["voter", "outsider"])
def test_organization_mutation_rejects_unprivileged_and_cross_tenant_users(
    role: str,
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    user_id = ids["voter"] if role == "voter" else ids["outsider"]

    with organization_clients(user_id) as client:
        response = client.patch(
            f"/api/v1/organizations/{ids['organization']}",
            json={"name": "Unauthorized rename"},
        )

    assert response.status_code == 403


def test_platform_admin_can_create_organization_with_admin_membership(
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    settings = Settings(_env_file=None, platform_admin_user_id=ids["admin"])
    with organization_clients(ids["admin"], settings) as client:
        response = client.post(
            "/api/v1/organizations",
            json={"name": "Provisioned organization", "timezone": "UTC"},
        )
        assert response.status_code == 201
        organization_id = response.json()["id"]
        members = client.get(f"/api/v1/organizations/{organization_id}/members")
        assert members.status_code == 200
        assert members.json()[0]["user_id"] == str(ids["admin"])
        assert members.json()[0]["role"] == "org_admin"


@pytest.mark.usefixtures("organization_data")
def test_admin_can_add_reactivate_and_assign_member_role(
    db_session: Session,
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    new_member_id = uuid4()
    db_session.add(Profile(id=new_member_id, email="new-member@example.test"))
    db_session.commit()
    organization_id = ids["organization"]

    with organization_clients(ids["admin"]) as client:
        member_path = f"/api/v1/organizations/{organization_id}/members/{new_member_id}"
        added = client.post(
            f"/api/v1/organizations/{organization_id}/members",
            json={"user_id": str(new_member_id), "role": "voter"},
        )
        assert added.status_code == 201

        changed = client.patch(member_path, json={"role": "auditor"})
        assert changed.status_code == 200
        assert changed.json()["role"] == "auditor"

        assert client.delete(member_path).status_code == 204
        reactivated = client.post(
            f"/api/v1/organizations/{organization_id}/members",
            json={"user_id": str(new_member_id), "role": "election_manager"},
        )
        assert reactivated.status_code == 201
        assert reactivated.json()["id"] == added.json()["id"]
        assert reactivated.json()["role"] == "election_manager"


@pytest.mark.usefixtures("organization_data")
def test_admin_can_change_and_remove_membership(
    db_session: Session,
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    with organization_clients(ids["admin"]) as client:
        organization_id = ids["organization"]
        user_id = ids["voter"]

        changed = client.patch(
            f"/api/v1/organizations/{organization_id}/members/{user_id}",
            json={"role": "election_manager"},
        )
        assert changed.status_code == 200
        assert changed.json()["role"] == "election_manager"

        removed = client.delete(f"/api/v1/organizations/{organization_id}/members/{user_id}")
        assert removed.status_code == 204
        membership = db_session.get(OrganizationMembership, UUID(changed.json()["id"]))
        assert membership is not None
        assert membership.is_active is False


@pytest.mark.usefixtures("organization_data")
def test_last_organization_admin_cannot_be_demoted_or_removed(
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    with organization_clients(ids["admin"]) as client:
        organization_id = ids["organization"]
        member_url = f"/api/v1/organizations/{organization_id}/members/{ids['admin']}"

        demoted = client.patch(member_url, json={"role": "voter"})
        assert demoted.status_code == 409

        removed = client.delete(member_url)
        assert removed.status_code == 409


def test_non_admin_and_cross_organization_user_cannot_manage_organization(
    ids: dict[str, UUID],
    organization_data: UUID,
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    organization_id = ids["organization"]
    member_url = f"/api/v1/organizations/{organization_id}/members/{ids['voter']}"

    with organization_clients(ids["voter"]) as voter:
        assert voter.patch(
            f"/api/v1/organizations/{organization_id}",
            json={"name": "Unauthorized edit"},
        ).status_code == 403
        assert voter.patch(member_url, json={"role": "org_admin"}).status_code == 403
        assert voter.get(f"/api/v1/organizations/{organization_id}/members").status_code == 403

    with organization_clients(ids["outsider"]) as outsider:
        assert outsider.get(f"/api/v1/organizations/{organization_id}").status_code == 403
        assert outsider.delete(member_url).status_code == 403
        assert outsider.get(f"/api/v1/organizations/{organization_data}").status_code == 200


def test_organization_update_rejects_empty_and_null_fields(
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    with organization_clients(ids["admin"]) as client:
        path = f"/api/v1/organizations/{ids['organization']}"
        assert client.patch(path, json={}).status_code == 422
        assert client.patch(path, json={"name": None}).status_code == 422
        assert client.patch(path, json={"timezone": "Not/A_Timezone"}).status_code == 422


@pytest.mark.usefixtures("organization_data")
def test_admin_can_add_member_by_email_and_see_member_emails(
    db_session: Session,
    ids: dict[str, UUID],
    organization_clients: Callable[[UUID, Settings | None], TestClient],
) -> None:
    new_user_id = uuid4()
    db_session.add(
        Profile(
            id=new_user_id,
            email="student@example.test",
            display_name="Student One",
        )
    )
    db_session.commit()

    with organization_clients(ids["admin"]) as client:
        organization_id = ids["organization"]
        invalid = client.post(
            f"/api/v1/organizations/{organization_id}/members",
            json={"role": "voter"},
        )
        assert invalid.status_code == 422

        added = client.post(
            f"/api/v1/organizations/{organization_id}/members",
            json={"email": "STUDENT@example.test", "role": "voter"},
        )
        assert added.status_code == 201
        assert added.json()["user_id"] == str(new_user_id)
        assert added.json()["email"] == "student@example.test"
        assert added.json()["display_name"] == "Student One"

        members = client.get(f"/api/v1/organizations/{organization_id}/members")
        assert members.status_code == 200
        by_id = {member["user_id"]: member for member in members.json()}
        assert by_id[str(new_user_id)]["email"] == "student@example.test"
        assert by_id[str(ids["voter"])]["email"] == "voter@example.test"
