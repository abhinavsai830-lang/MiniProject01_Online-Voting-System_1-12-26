from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import get_db
from app.models.entities import Organization, OrganizationMembership, Profile
from app.schemas.organizations import (
    MembershipCreate,
    MembershipResponse,
    MembershipRoleUpdate,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationRole,
    OrganizationUpdate,
)
from app.security.auth import Principal, get_current_principal
from app.services.audit import record_event
from app.services.authorization import (
    ensure_profile,
    get_membership,
    is_platform_admin,
    require_org_admin,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


def lock_active_organization_for_admin(
    db: Session,
    organization_id: UUID,
    principal: Principal,
) -> Organization:
    require_org_admin(db, organization_id, principal)
    organization = db.scalar(
        select(Organization)
        .where(Organization.id == organization_id)
        .with_for_update()
    )
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    require_org_admin(db, organization_id, principal)
    return organization


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    if not is_platform_admin(principal, settings):
        raise HTTPException(status_code=403, detail="Controlled platform provisioning required")
    ensure_profile(db, principal)
    organization = Organization(name=payload.name, timezone=payload.timezone)
    db.add(organization)
    db.flush()
    db.add(
        OrganizationMembership(
            organization_id=organization.id,
            user_id=principal.user_id,
            role=OrganizationRole.ORG_ADMIN.value,
        )
    )
    record_event(
        db,
        organization_id=organization.id,
        actor_id=principal.user_id,
        event_type="organization.created",
        resource_type="organization",
        resource_id=organization.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    db.refresh(organization)
    return OrganizationResponse.model_validate(organization)


@router.patch("/{organization_id}", response_model=OrganizationResponse)
def update_organization(
    organization_id: UUID,
    payload: OrganizationUpdate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    organization = lock_active_organization_for_admin(db, organization_id, principal)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(organization, field, value)
    record_event(
        db,
        organization_id=organization_id,
        actor_id=principal.user_id,
        event_type="organization.updated",
        resource_type="organization",
        resource_id=organization_id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"fields": sorted(changes)},
    )
    db.commit()
    db.refresh(organization)
    return OrganizationResponse.model_validate(organization)


@router.get("", response_model=list[OrganizationResponse])
def list_organizations(
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> list[OrganizationResponse]:
    if is_platform_admin(principal, settings):
        organizations = db.scalars(
            select(Organization).where(Organization.is_active.is_(True)).order_by(Organization.name)
        ).all()
    else:
        organizations = db.scalars(
            select(Organization)
            .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
            .where(
                OrganizationMembership.user_id == principal.user_id,
                OrganizationMembership.is_active.is_(True),
                Organization.is_active.is_(True),
            )
            .order_by(Organization.name)
        ).all()
    return [OrganizationResponse.model_validate(organization) for organization in organizations]


@router.get("/{organization_id}", response_model=OrganizationResponse)
def get_organization(
    organization_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    get_membership(db, organization_id, principal)
    organization = db.get(Organization, organization_id)
    if organization is None or not organization.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    return OrganizationResponse.model_validate(organization)


def _membership_response(
    member: OrganizationMembership,
    profile: Profile | None,
) -> MembershipResponse:
    return MembershipResponse(
        id=member.id,
        organization_id=member.organization_id,
        user_id=member.user_id,
        role=OrganizationRole(member.role),
        is_active=member.is_active,
        email=profile.email if profile is not None else None,
        display_name=profile.display_name if profile is not None else None,
    )


@router.get("/{organization_id}/members", response_model=list[MembershipResponse])
def list_members(
    organization_id: UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[MembershipResponse]:
    membership = get_membership(db, organization_id, principal)
    if membership.role not in {
        OrganizationRole.ORG_ADMIN.value,
        OrganizationRole.ELECTION_MANAGER.value,
        OrganizationRole.AUDITOR.value,
    }:
        raise HTTPException(status_code=403, detail="Member directory access required")
    rows = db.execute(
        select(OrganizationMembership, Profile)
        .outerjoin(Profile, Profile.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.is_active.is_(True),
        )
        .order_by(OrganizationMembership.created_at)
    ).all()
    return [_membership_response(member, profile) for member, profile in rows]


@router.post(
    "/{organization_id}/members",
    response_model=MembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    organization_id: UUID,
    payload: MembershipCreate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MembershipResponse:
    lock_active_organization_for_admin(db, organization_id, principal)
    if payload.user_id is not None:
        target_profile = db.get(Profile, payload.user_id)
    else:
        target_profile = db.scalar(
            select(Profile).where(func.lower(Profile.email) == payload.email)
        )
    if target_profile is None or not target_profile.is_active:
        raise HTTPException(status_code=404, detail="Active user profile not found")
    existing = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == target_profile.id,
        )
    )
    if existing is not None:
        if existing.is_active:
            raise HTTPException(status_code=409, detail="User is already an organization member")
        existing.role = payload.role.value
        existing.is_active = True
        member = existing
        event_type = "membership.reactivated"
    else:
        member = OrganizationMembership(
            organization_id=organization_id,
            user_id=target_profile.id,
            role=payload.role.value,
        )
        db.add(member)
        event_type = "membership.created"
    db.flush()
    record_event(
        db,
        organization_id=organization_id,
        actor_id=principal.user_id,
        event_type=event_type,
        resource_type="membership",
        resource_id=member.id,
        request_id=getattr(request.state, "request_id", None),
        metadata={"role": payload.role.value},
    )
    db.commit()
    db.refresh(member)
    return _membership_response(member, target_profile)


@router.patch(
    "/{organization_id}/members/{user_id}",
    response_model=MembershipResponse,
)
def update_member_role(
    organization_id: UUID,
    user_id: UUID,
    payload: MembershipRoleUpdate,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MembershipResponse:
    lock_active_organization_for_admin(db, organization_id, principal)
    member = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Active organization membership not found")
    if member.role == OrganizationRole.ORG_ADMIN.value and payload.role != OrganizationRole.ORG_ADMIN:
        admin_count = db.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == OrganizationRole.ORG_ADMIN.value,
                OrganizationMembership.is_active.is_(True),
            )
        )
        if admin_count is not None and admin_count <= 1:
            raise HTTPException(
                status_code=409,
                detail="The last organization administrator cannot be demoted",
            )
    if member.role != payload.role.value:
        member.role = payload.role.value
        record_event(
            db,
            organization_id=organization_id,
            actor_id=principal.user_id,
            event_type="membership.role_updated",
            resource_type="membership",
            resource_id=member.id,
            request_id=getattr(request.state, "request_id", None),
            metadata={"role": payload.role.value},
        )
        db.commit()
        db.refresh(member)
    profile = db.get(Profile, user_id)
    return _membership_response(member, profile)


@router.delete("/{organization_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_member(
    organization_id: UUID,
    user_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Response:
    lock_active_organization_for_admin(db, organization_id, principal)
    member = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Active organization membership not found")
    if member.role == OrganizationRole.ORG_ADMIN.value:
        admin_count = db.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == OrganizationRole.ORG_ADMIN.value,
                OrganizationMembership.is_active.is_(True),
            )
        )
        if admin_count is not None and admin_count <= 1:
            raise HTTPException(status_code=409, detail="The last organization administrator cannot be removed")
    member.is_active = False
    record_event(
        db,
        organization_id=organization_id,
        actor_id=principal.user_id,
        event_type="membership.deactivated",
        resource_type="membership",
        resource_id=member.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
