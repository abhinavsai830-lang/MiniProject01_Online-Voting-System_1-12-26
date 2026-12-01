from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.entities import (
    Election,
    ElectionManager,
    OrganizationMembership,
    Profile,
)
from app.security.auth import Principal


def ensure_profile(db: Session, principal: Principal) -> Profile:
    profile = db.get(Profile, principal.user_id)
    if profile is None:
        profile = Profile(id=principal.user_id, email=principal.email)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    elif not profile.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")
    elif principal.email is not None and principal.email != profile.email:
        profile.email = principal.email
        db.commit()
        db.refresh(profile)
    return profile


def is_platform_admin(principal: Principal, settings: Settings) -> bool:
    return settings.platform_admin_user_id == principal.user_id


def get_membership(
    db: Session,
    organization_id: UUID,
    principal: Principal,
) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == principal.user_id,
            OrganizationMembership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization access denied")
    return membership


def require_org_admin(
    db: Session,
    organization_id: UUID,
    principal: Principal,
) -> OrganizationMembership:
    membership = get_membership(db, organization_id, principal)
    if membership.role != "org_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization administrator required")
    return membership


def get_election(
    db: Session,
    election_id: UUID,
) -> Election:
    election = db.get(Election, election_id)
    if election is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Election not found")
    return election


def require_election_reader(
    db: Session,
    election: Election,
    principal: Principal,
) -> OrganizationMembership:
    return get_membership(db, election.organization_id, principal)


def require_election_manager(
    db: Session,
    election: Election,
    principal: Principal,
) -> OrganizationMembership:
    membership = get_membership(db, election.organization_id, principal)
    if membership.role == "org_admin":
        return membership
    if membership.role != "election_manager":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Election manager required")
    assignment = db.scalar(
        select(ElectionManager.id).where(
            ElectionManager.election_id == election.id,
            ElectionManager.user_id == principal.user_id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Election manager required")
    return membership
