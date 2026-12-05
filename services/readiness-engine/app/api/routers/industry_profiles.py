import logging
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db_session
from app.models.profiles import IndustryProfile
from app.schemas.profiles import IndustryProfileListItem

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/industry-profiles", tags=["industry-profiles"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]


# Convert a v1.2 IndustryProfile ORM snapshot to the API response schema
def _to_list_item(profile: IndustryProfile) -> IndustryProfileListItem:
    role_identifier = (
        profile.role_id
        or (str(profile.candidate_role_id) if profile.candidate_role_id else None)
        or (str(profile.vacancy_id) if profile.vacancy_id else None)
    )
    resolved_title = (
        profile.primary_observed_title or role_identifier or str(profile.id)
    )
    return IndustryProfileListItem(
        industry_profile_id=profile.id,
        id=profile.id,
        role_id=role_identifier,
        role_name=resolved_title,
        career_level=profile.career_level,
        domain_id=profile.domain_id,
        domain_name=None,
        domain=profile.sector or profile.domain_id,
        primary_observed_title=profile.primary_observed_title,
        profile_version=profile.profile_version,
        profile_status=profile.profile_status,
    )


# List stored immutable industry snapshots with optional v1.2 filters
@router.get(
    "",
    response_model=list[IndustryProfileListItem],
    summary="List available industry profiles",
    description="Retrieve available industry profiles with role IDs, names, career levels, and domains",
)
async def get_industry_profiles(
    session: DbSession,
    domain_id: Annotated[
        str | None,
        Query(description="Filter profiles by domain ID (e.g., DOM-IT)"),
    ] = None,
    career_level: Annotated[
        str | None,
        Query(description="Filter profiles by career level (e.g., INTERN, JUNIOR, MID_LEVEL)"),
    ] = None,
    status_filter: Annotated[
        str | None,
        Query(
            alias="status",
            description="Filter profiles by v1.2 status: DRAFT, PUBLISHED, or ARCHIVED",
        ),
    ] = "PUBLISHED",
    latest_only: Annotated[
        bool,
        Query(description="Return only the latest version per role/vacancy and career level"),
    ] = True,
) -> Any:
    stmt = select(IndustryProfile)
    if domain_id:
        stmt = stmt.where(IndustryProfile.domain_id == domain_id)
    if career_level:
        stmt = stmt.where(IndustryProfile.career_level == career_level.strip().upper())
    if status_filter:
        stmt = stmt.where(IndustryProfile.profile_status == status_filter.strip().upper())

    stmt = stmt.order_by(
        IndustryProfile.primary_observed_title.asc(),
        IndustryProfile.career_level.asc(),
        IndustryProfile.received_at.desc(),
    )
    records = list((await session.execute(stmt)).scalars().all())

    if latest_only:
        seen: set[tuple[str, str]] = set()
        deduped: list[IndustryProfile] = []
        for r in records:
            role_key = str(
                r.role_id
                or r.candidate_role_id
                or r.vacancy_id
                or r.primary_observed_title
                or r.id
            ).strip().lower()
            level_key = (r.career_level or "").strip().lower()
            key = (role_key, level_key)
            if key not in seen:
                seen.add(key)
                deduped.append(r)
        records = deduped

    return [_to_list_item(p) for p in records]


# Retrieve a single industry profile by unique UUID
@router.get(
    "/{industry_profile_id}",
    response_model=IndustryProfileListItem,
    summary="Get industry profile by ID",
    description="Retrieve a single industry profile by its unique UUID",
)
async def get_industry_profile(
    industry_profile_id: uuid.UUID,
    session: DbSession,
) -> Any:
    stmt = select(IndustryProfile).where(IndustryProfile.id == industry_profile_id)
    profile = (await session.execute(stmt)).scalars().first()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Industry profile with ID '{industry_profile_id}' not found",
        )
    return _to_list_item(profile)
