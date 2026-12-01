from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import get_db
from app.models.entities import Organization, OrganizationMembership
from app.schemas.organizations import MyOrganizationResponse, OrganizationResponse
from app.schemas.users import CurrentProfileResponse, ProfileResponse, ProfileUpdate
from app.security.auth import Principal, get_current_principal
from app.services.authorization import ensure_profile, is_platform_admin

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=CurrentProfileResponse)
def get_me(
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> CurrentProfileResponse:
    profile = ensure_profile(db, principal)
    return CurrentProfileResponse(
        **ProfileResponse.model_validate(profile).model_dump(),
        is_platform_admin=is_platform_admin(principal, settings),
    )


@router.patch("/me", response_model=ProfileResponse)
def update_me(
    payload: ProfileUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ProfileResponse:
    profile = ensure_profile(db, principal)
    profile.display_name = payload.display_name.strip() if payload.display_name else None
    db.commit()
    db.refresh(profile)
    return ProfileResponse.model_validate(profile)


@router.get("/me/organizations", response_model=list[MyOrganizationResponse])
def list_my_organizations(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[MyOrganizationResponse]:
    organizations = db.execute(
        select(Organization, OrganizationMembership.role)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(
            OrganizationMembership.user_id == principal.user_id,
            OrganizationMembership.is_active.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(Organization.name)
    ).all()
    return [
        MyOrganizationResponse(
            **OrganizationResponse.model_validate(organization).model_dump(),
            role=role,
        )
        for organization, role in organizations
    ]
