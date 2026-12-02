import csv
import io
from collections import Counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import (
    Election,
    ElectionVoter,
    OrganizationMembership,
    Profile,
)
from app.schemas.voter_import import VoterImportPreview, VoterImportResult, VoterImportRow
from app.services.audit import record_event
from app.services.notifications import notify_user

MAX_IMPORT_ROWS = 5_000


def _is_valid_email(value: str) -> bool:
    if len(value) > 320 or any(character.isspace() for character in value):
        return False
    if value.count("@") != 1:
        return False
    local, domain = value.split("@")
    return bool(local and domain and "." in domain and not domain.startswith("."))


def _read_rows(contents: str) -> list[tuple[int, str | None, str | None]]:
    try:
        reader = csv.DictReader(io.StringIO(contents, newline=""))
        headers = [header.strip().casefold() for header in (reader.fieldnames or [])]
        if headers != ["email"]:
            raise HTTPException(
                status_code=422,
                detail="CSV must contain exactly one header column named email",
            )
        reader.fieldnames = headers
        rows = []
        for row_number, row in enumerate(reader, start=2):
            email = row.get("email")
            if None in row:
                rows.append((row_number, email.strip() if email else None, "Unexpected extra column"))
            else:
                rows.append((row_number, email.strip() if email else None, None))
            if len(rows) > MAX_IMPORT_ROWS:
                raise HTTPException(
                    status_code=413,
                    detail=f"CSV may contain at most {MAX_IMPORT_ROWS} data rows",
                )
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail="CSV could not be parsed") from exc
    if not rows:
        raise HTTPException(status_code=422, detail="CSV must contain at least one voter row")
    return rows


def inspect_voter_csv(
    db: Session,
    *,
    election: Election,
    contents: str,
) -> tuple[VoterImportPreview, dict[str, Profile], dict[str, ElectionVoter]]:
    rows = _read_rows(contents)
    normalized_emails = [
        email.casefold()
        for _, email, parse_error in rows
        if email and parse_error is None and _is_valid_email(email)
    ]
    duplicate_emails = {
        email for email, occurrences in Counter(normalized_emails).items() if occurrences > 1
    }
    profiles = db.scalars(
        select(Profile).where(func.lower(Profile.email).in_(set(normalized_emails)))
    ).all() if normalized_emails else []
    profiles_by_email = {
        (profile.email or "").casefold(): profile for profile in profiles
    }
    user_ids = [profile.id for profile in profiles]
    memberships = db.scalars(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == election.organization_id,
            OrganizationMembership.user_id.in_(user_ids),
        )
        .with_for_update()
    ).all() if user_ids else []
    memberships_by_user = {membership.user_id: membership for membership in memberships}
    existing_rows = db.scalars(
        select(ElectionVoter).where(
            ElectionVoter.election_id == election.id,
            ElectionVoter.voter_id.in_(user_ids),
        )
    ).all() if user_ids else []
    eligibility_by_user = {voter.voter_id: voter for voter in existing_rows}

    results: list[VoterImportRow] = []
    for row_number, email, parse_error in rows:
        normalized_email = email.casefold() if email else ""
        profile = profiles_by_email.get(normalized_email)
        message = parse_error
        status = "ready"
        if message is None and not _is_valid_email(email or ""):
            message = "Enter a valid email address"
        elif message is None and normalized_email in duplicate_emails:
            message = "Email appears more than once in this CSV"
        elif message is None and profile is None:
            message = "No signed-in profile matches this email"
        elif message is None and profile is not None and not profile.is_active:
            message = "User profile is inactive"
        elif message is None and profile is not None:
            membership = memberships_by_user.get(profile.id)
            if membership is None or not membership.is_active or membership.role != "voter":
                message = "User must be an active voter in this organization"
            elif eligibility_by_user.get(profile.id) is not None and eligibility_by_user[
                profile.id
            ].is_eligible:
                status = "already_assigned"
                message = "Voter is already eligible"
        if message is not None and status != "already_assigned":
            status = "invalid"
        results.append(
            VoterImportRow(
                row_number=row_number,
                email=email[:320] if email else None,
                status=status,
                message=message,
            )
        )

    preview = VoterImportPreview(
        rows=results,
        ready_count=sum(row.status == "ready" for row in results),
        already_assigned_count=sum(row.status == "already_assigned" for row in results),
        invalid_count=sum(row.status == "invalid" for row in results),
    )
    return preview, profiles_by_email, eligibility_by_user


def import_voters_from_csv(
    db: Session,
    *,
    election: Election,
    actor_id: UUID,
    request_id: str | None,
    contents: str,
) -> VoterImportResult:
    preview, profiles_by_email, eligibility_by_user = inspect_voter_csv(
        db, election=election, contents=contents
    )
    if preview.invalid_count:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Import was not applied; correct all invalid rows and retry",
                "invalid_count": preview.invalid_count,
            },
        )

    imported_count = 0
    reactivated_count = 0
    for row in preview.rows:
        if row.status != "ready" or row.email is None:
            continue
        profile = profiles_by_email[row.email.casefold()]
        eligibility = eligibility_by_user.get(profile.id)
        if eligibility is None:
            db.add(
                ElectionVoter(
                    election_id=election.id,
                    voter_id=profile.id,
                    is_eligible=True,
                )
            )
            event_type = "voter.eligibility_assigned"
            imported_count += 1
        else:
            eligibility.is_eligible = True
            event_type = "voter.eligibility_reactivated"
            reactivated_count += 1
        record_event(
            db,
            organization_id=election.organization_id,
            actor_id=actor_id,
            event_type=event_type,
            resource_type="election",
            resource_id=election.id,
            request_id=request_id,
            metadata={"voter_id": str(profile.id), "source": "csv_import"},
        )
        notify_user(
            db,
            recipient_id=profile.id,
            election=election,
            event_type="voter.eligibility_assigned",
            title="You are eligible to vote",
            body=f"You have been assigned to vote in {election.title}.",
        )
    db.commit()
    return VoterImportResult(
        imported_count=imported_count,
        reactivated_count=reactivated_count,
        already_assigned_count=preview.already_assigned_count,
    )
