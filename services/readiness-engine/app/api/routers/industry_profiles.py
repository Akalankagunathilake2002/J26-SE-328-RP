import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AdminPrincipal, get_db_session, require_admin_user
from app.models.profiles import IndustryProfile
from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.schemas.profiles import IndustryProfileListItem, IndustryProfileSyncSummary
from app.services.industry_sync_service import IndustryProfileSyncService

router = APIRouter(prefix="/industry-profiles", tags=["industry-profiles"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
_readiness_repo = ReadinessSnapshotRepository()
_sync_service = IndustryProfileSyncService(readiness_repo=_readiness_repo)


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
        source_profile_id=profile.source_profile_id,
        profile_type=profile.profile_type,
        role_id=role_identifier,
        role_name=resolved_title,
        career_level=profile.career_level,
        domain_id=profile.domain_id,
        domain_name=None,
        domain=profile.sector or profile.domain_id,
        primary_observed_title=profile.primary_observed_title,
        profile_version=profile.profile_version,
        profile_status=profile.profile_status,
        published_at=profile.published_at,
    )


@router.post(
    "/sync",
    response_model=IndustryProfileSyncSummary,
    summary="Manually synchronize published industry profiles from C01",
    description="Admin-only explicit synchronization from job_market.role_profiles into immutable C03 snapshots.",
)
async def sync_industry_profiles(
    session: DbSession,
    admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    """Explicitly synchronize currently published eligible C01 industry profiles."""
    actor = admin.email or str(admin.user_id)
    return await _sync_service.sync_published_profiles(session, triggered_by=actor)


@router.get(
    "",
    response_model=list[IndustryProfileListItem],
    summary="List available industry profiles",
    description="Retrieve synchronized C03 industry profiles filtered by live C01 publication and eligibility.",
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
            description="Filter profiles by current C01 source status: PUBLISHED (default), ARCHIVED, or DRAFT",
        ),
    ] = "PUBLISHED",
    latest_only: Annotated[
        bool,
        Query(description="Return only the latest version per role/vacancy and career level"),
    ] = True,
) -> Any:
    # Read-only intersection with live C01 status ensures GET never triggers sync or surfaces archived versions.
    records = await _readiness_repo.list_synchronized_industry_catalogue(
        session,
        domain_id=domain_id,
        career_level=career_level,
        status_filter=status_filter,
        latest_only=latest_only,
    )
    return [_to_list_item(p) for p in records]


@router.get(
    "/{industry_profile_id}",
    response_model=IndustryProfileListItem,
    summary="Get industry profile by ID",
    description="Retrieve a stored C03 industry profile snapshot by its unique UUID (including historical references).",
)
async def get_industry_profile(
    industry_profile_id: uuid.UUID,
    session: DbSession,
) -> Any:
    profile = await _readiness_repo.get_industry_snapshot_by_id(
        session, industry_profile_id
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Industry profile with ID '{industry_profile_id}' not found",
        )
    return _to_list_item(profile)
