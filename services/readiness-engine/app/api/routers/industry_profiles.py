import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.algorithms.core_selection import select_analysis_requirements
from app.api.dependencies import AdminPrincipal, get_db_session, require_admin_user
from app.models.profiles import IndustryProfile
from app.repositories.common import SyncStorageUnavailableError
from app.repositories.readiness_repo import (
    ReadinessSnapshotRepository,
    SynchronizedCatalogueEntry,
)
from app.repositories.ssks_repo import SSKSRepository
from app.repositories.upstream_c01_repo import (
    UpstreamC01Repository,
    evaluate_c01_profile_eligibility,
)
from app.schemas.profiles import (
    IndustryProfileDetailResponse,
    IndustryProfileEducationOut,
    IndustryProfileExperienceOut,
    IndustryProfileListItem,
    IndustryProfileRequirementOut,
    IndustryProfileSyncStatusOut,
    IndustryProfileSyncSummary,
    IndustryProfileVersionOut,
    IndustrySkillEvidenceOut,
    ProfileGovernanceCapabilitiesOut,
)
from app.services.industry_sync_service import IndustryProfileSyncService

router = APIRouter(prefix="/industry-profiles", tags=["industry-profiles"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
_readiness_repo = ReadinessSnapshotRepository()
_c01_repo = UpstreamC01Repository()
_ssks_repo = SSKSRepository()
_sync_service = IndustryProfileSyncService(
    c01_repo=_c01_repo,
    readiness_repo=_readiness_repo,
)

_MISSING_C01_GOVERNANCE_CONTRACTS = [
    "Job Market Intelligence (C01) does not currently expose admin endpoints to edit profile metadata or recover/clone historical versions in job_market.role_profiles.",
    "Career Readiness Engine (C03) holds read-only access to Job Market Intelligence (C01) and stores immutable snapshots, so metadata editing or version recovery must remain in C01.",
]


def _resolved_role_identifier(profile: IndustryProfile) -> str | None:
    return (
        profile.role_id
        or (str(profile.candidate_role_id) if profile.candidate_role_id else None)
        or (str(profile.vacancy_id) if profile.vacancy_id else None)
    )


def _to_list_item(
    profile: IndustryProfile,
    *,
    live_status: str | None = None,
    live_published_at: Any | None = None,
    is_eligible: bool | None = None,
    domain_name: str | None = None,
) -> IndustryProfileListItem:
    role_identifier = _resolved_role_identifier(profile)
    resolved_title = (
        profile.primary_observed_title or role_identifier or str(profile.id)
    )
    effective_status = live_status or profile.profile_status
    effective_published_at = (
        live_published_at if live_published_at is not None else profile.published_at
    )
    effective_eligible = (
        is_eligible
        if is_eligible is not None
        else (effective_status == "PUBLISHED")
    )
    return IndustryProfileListItem(
        industry_profile_id=profile.id,
        id=profile.id,
        source_profile_id=profile.source_profile_id,
        profile_type=profile.profile_type,
        vacancy_id=profile.vacancy_id,
        role_id=role_identifier,
        candidate_role_id=profile.candidate_role_id,
        role_name=resolved_title,
        career_level=profile.career_level,
        domain_id=profile.domain_id,
        domain_name=domain_name,
        domain=domain_name or profile.sector or profile.domain_id,
        primary_observed_title=profile.primary_observed_title,
        mapping_status=profile.mapping_status,
        profile_version=profile.profile_version,
        profile_status=effective_status,
        is_eligible_for_readiness=effective_eligible,
        job_posting_count=profile.job_posting_count,
        ads_with_text=profile.ads_with_text,
        observation_period_from=profile.observation_period_from,
        observation_period_to=profile.observation_period_to,
        published_at=effective_published_at,
        source_created_at=profile.source_created_at,
        received_at=profile.received_at,
    )


def _entry_to_list_item(
    entry: SynchronizedCatalogueEntry,
    *,
    domain_name: str | None = None,
) -> IndustryProfileListItem:
    return _to_list_item(
        entry.snapshot,
        live_status=entry.live_profile_status,
        live_published_at=entry.live_published_at,
        is_eligible=entry.is_eligible_for_readiness,
        domain_name=domain_name,
    )


@router.get(
    "/sync/status",
    response_model=IndustryProfileSyncStatusOut,
    summary="Get last successful synchronisation checkpoint",
)
async def get_sync_status(
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    """Return the persisted timestamp of the last fully successful C01->C03 sync."""
    try:
        record = await _readiness_repo.get_sync_status(session)
    except SyncStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if record is None:
        return IndustryProfileSyncStatusOut(
            last_successful_sync_at=None,
            last_successful_sync_by=None,
            last_active_catalogue_count=None,
            history_persisted=False,
        )
    return IndustryProfileSyncStatusOut(
        last_successful_sync_at=record.last_successful_sync_at,
        last_successful_sync_by=record.last_successful_sync_by,
        last_active_catalogue_count=record.last_active_catalogue_count,
        history_persisted=False,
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
    profile_type: Annotated[
        Literal["ROLE", "VACANCY"] | None,
        Query(description="Filter profiles by profile type: ROLE or VACANCY"),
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
        Query(description="Return only the latest version per logical role or vacancy identity"),
    ] = True,
) -> Any:
    # Read-only intersection with live C01 status ensures GET never triggers sync or surfaces archived versions.
    entries = await _readiness_repo.list_synchronized_catalogue_entries(
        session,
        domain_id=domain_id,
        career_level=career_level,
        profile_type=profile_type,
        status_filter=status_filter,
        latest_only=latest_only,
    )
    domain_ids = sorted(
        {e.snapshot.domain_id for e in entries if e.snapshot.domain_id}
    )
    domain_map: dict[str, str] = {}
    if domain_ids:
        try:
            domains = await _ssks_repo.get_active_domains(session, domain_ids=domain_ids)
            domain_map = {d.domain_id: d.name for d in domains}
        except Exception:  # noqa: BLE001
            domain_map = {}

    return [
        _entry_to_list_item(
            entry,
            domain_name=(
                domain_map.get(entry.snapshot.domain_id)
                if entry.snapshot.domain_id
                else None
            ),
        )
        for entry in entries
    ]


@router.get(
    "/{industry_profile_id}",
    response_model=IndustryProfileDetailResponse,
    summary="Get industry profile detail and version history",
    description="Retrieve a stored C03 industry profile snapshot with requirements, evidence, education, experience, and version history.",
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

    history_snapshots = await _readiness_repo.list_profile_version_history(
        session, profile
    )
    source_ids = list(
        {
            profile.source_profile_id,
            *(snap.source_profile_id for snap in history_snapshots),
        }
    )
    try:
        c01_headers = await _c01_repo.get_profile_headers_by_ids(session, source_ids)
    except Exception:  # noqa: BLE001
        c01_headers = {}

    live_hdr = c01_headers.get(profile.source_profile_id)
    if live_hdr is not None:
        live_status = live_hdr.profile_status
        live_published_at = live_hdr.published_at
        is_eligible, eligibility_reason = evaluate_c01_profile_eligibility(live_hdr)
    else:
        live_status = profile.profile_status
        live_published_at = profile.published_at
        is_eligible = profile.profile_status == "PUBLISHED"
        eligibility_reason = (
            None if is_eligible else f"PROFILE_STATUS_{profile.profile_status}"
        )

    domain_name: str | None = None
    if profile.domain_id:
        try:
            domains = await _ssks_repo.get_active_domains(
                session, domain_ids=[profile.domain_id]
            )
            if domains:
                domain_name = domains[0].name
        except Exception:  # noqa: BLE001
            domain_name = None

    description: str | None = None
    if profile.role_id and profile.role_id.startswith("RL-"):
        try:
            roles = await _ssks_repo.get_active_roles(
                session, role_ids=[profile.role_id]
            )
            if roles:
                description = roles[0].description
        except Exception:  # noqa: BLE001
            description = None

    base_item = _to_list_item(
        profile,
        live_status=live_status,
        live_published_at=live_published_at,
        is_eligible=is_eligible,
        domain_name=domain_name,
    )

    requirements_out = [
        IndustryProfileRequirementOut(
            id=req.id,
            source_requirement_id=req.source_requirement_id,
            skill_id=req.skill_id,
            candidate_skill_id=req.candidate_skill_id,
            standard_name=req.standard_name,
            primary_observed_term=req.primary_observed_term,
            observed_terms=list(req.observed_terms or []),
            mapping_status=req.mapping_status,
            skill_type=req.skill_type,
            importance=req.importance,
            demand_weight=float(req.demand_weight),
            demand_frequency=(
                float(req.demand_frequency)
                if req.demand_frequency is not None
                else None
            ),
            job_ads_containing_skill=req.job_ads_containing_skill,
            required_proficiency_level=req.required_proficiency_level,
            required_proficiency_score=(
                float(req.required_proficiency_score)
                if req.required_proficiency_score is not None
                else None
            ),
            sample_evidence=[
                IndustrySkillEvidenceOut(
                    id=ev.id,
                    site=ev.site,
                    job_id=ev.job_id,
                    company=ev.company,
                    job_title=ev.job_title,
                    source_date=ev.source_date,
                    text_excerpt=ev.text_excerpt,
                )
                for ev in sorted(
                    req.sample_evidence or [],
                    key=lambda item: (item.site, item.job_id),
                )
            ],
        )
        for req in sorted(
            profile.requirements or [],
            key=lambda item: (-float(item.demand_weight), item.standard_name.lower()),
        )
    ]

    education_out = [
        IndustryProfileEducationOut(
            id=edu.id,
            source_education_req_id=edu.source_education_req_id,
            qualification_level=edu.qualification_level,
            accepted_fields=list(edu.accepted_fields or []),
            completion_requirement=edu.completion_requirement,
            is_mandatory=edu.is_mandatory,
            job_ads_count=edu.job_ads_count,
        )
        for edu in sorted(
            profile.education_requirements or [],
            key=lambda item: item.qualification_level,
        )
    ]

    experience_out = [
        IndustryProfileExperienceOut(
            id=exp.id,
            source_experience_req_id=exp.source_experience_req_id,
            minimum_years=(
                float(exp.minimum_years) if exp.minimum_years is not None else None
            ),
            relevant_experience_required=exp.relevant_experience_required,
            accepted_experience_types=list(exp.accepted_experience_types or []),
            job_ads_count=exp.job_ads_count,
        )
        for exp in (profile.experience_requirements or [])
    ]

    version_history_out: list[IndustryProfileVersionOut] = []
    for snap in history_snapshots:
        hdr = c01_headers.get(snap.source_profile_id)
        snap_status = hdr.profile_status if hdr is not None else snap.profile_status
        snap_pub = hdr.published_at if hdr is not None else snap.published_at
        snap_eligible = (
            evaluate_c01_profile_eligibility(hdr)[0]
            if hdr is not None
            else (snap.profile_status == "PUBLISHED")
        )
        version_history_out.append(
            IndustryProfileVersionOut(
                industry_profile_id=snap.id,
                source_profile_id=snap.source_profile_id,
                profile_version=snap.profile_version,
                profile_status=snap_status,
                is_eligible_for_readiness=snap_eligible,
                published_at=snap_pub,
                source_created_at=snap.source_created_at,
                received_at=snap.received_at,
                is_current=(snap.id == profile.id),
            )
        )

    req_skill_ids = [r.skill_id for r in profile.requirements if r.skill_id]
    inactive_skill_ids: set[str] = set()
    if req_skill_ids:
        try:
            inactive_skill_ids = await _ssks_repo.get_inactive_skill_ids(
                session, skill_ids=req_skill_ids
            )
        except Exception:  # noqa: BLE001
            inactive_skill_ids = set()

    selection_res = select_analysis_requirements(
        profile.requirements,
        profile_type=profile.profile_type,
        inactive_skill_ids=inactive_skill_ids,
    )
    selection_preview_out = {
        "policy_version": selection_res.policy_version,
        "profile_type": selection_res.profile_type,
        "demand_threshold": selection_res.demand_threshold,
        "max_core_count": selection_res.max_core_count,
        "min_fallback_count": selection_res.min_fallback_count,
        "original_requirement_count": selection_res.original_requirement_count,
        "eligible_requirement_count": selection_res.eligible_requirement_count,
        "selected_core_count": selection_res.selected_core_count,
        "extended_requirement_count": selection_res.extended_requirement_count,
        "excluded_invalid_count": selection_res.excluded_invalid_count,
        "extended_requirement_ids": [
            d.requirement_id for d in selection_res.decisions if d.scope == "EXTENDED"
        ],
        "excluded_requirement_ids": [
            d.requirement_id for d in selection_res.decisions if d.scope == "EXCLUDED"
        ],
    }

    return IndustryProfileDetailResponse(
        **base_item.model_dump(),
        description=description,
        observed_titles=list(profile.observed_titles or []),
        snapshot_profile_status=profile.profile_status,
        eligibility_reason=eligibility_reason,
        requirements=requirements_out,
        core_requirement_ids=sorted(selection_res.core_requirement_ids),
        selection_preview=selection_preview_out,
        education_requirements=education_out,
        experience_requirements=experience_out,
        version_history=version_history_out,
        governance_capabilities=ProfileGovernanceCapabilitiesOut(
            owner_component="Job Market Intelligence (C01)",
            snapshot_immutable=True,
            can_publish=True,
            can_unpublish_or_archive=True,
            can_edit_metadata=False,
            can_recover_version=False,
            can_inspect_history=True,
            missing_upstream_contracts=list(_MISSING_C01_GOVERNANCE_CONTRACTS),
        ),
    )
