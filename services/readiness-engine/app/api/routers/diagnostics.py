import re
from typing import Annotated, Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AdminPrincipal, get_db_session, require_admin_user
from app.config.settings import get_settings
from app.models.analysis import Analysis, CandidateDiscoveryRun
from app.models.profiles import IndustryProfile, IndustryProfileRequirement
from app.repositories.common import UpstreamQueryError
from app.repositories.ssks_repo import SSKSRepository
from app.schemas.diagnostics import (
    DiscoveryDiagnosticRunOut,
    DiscoveryDiagnosticsResponse,
    DiscoveryDiagnosticsSummaryOut,
    EmbeddingConsumptionDiagnosticsOut,
    ExcludedEmbeddingSkillOut,
)

router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
_ssks_repo = SSKSRepository()

_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s]+")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/(?:readiness|ssks|app|service|var|home)/)[^\s]+")


def sanitize_diagnostic_error(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if "Traceback" in cleaned:
        cleaned = cleaned.split("Traceback", 1)[0].strip() or "Unexpected discovery failure."
    cleaned = _URL_RE.sub("[redacted-url]", cleaned)
    cleaned = _PATH_RE.sub("[redacted-path]", cleaned)
    return cleaned[:400]


@router.get(
    "/embeddings",
    response_model=EmbeddingConsumptionDiagnosticsOut,
    summary="Inspect C03 read-only embedding consumption health across SSKS skills (admin only)",
)
async def get_embedding_consumption_diagnostics(
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
    scope: str = Query("all", pattern="^(all|profiles)$"),
    reason: str | None = Query(None),
    limit: int = Query(10, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Any:
    settings = get_settings()
    skill_ids: list[str] | None = None

    if scope == "profiles":
        stmt = (
            select(IndustryProfileRequirement.skill_id)
            .join(
                IndustryProfile,
                IndustryProfile.id == IndustryProfileRequirement.industry_profile_id,
            )
            .where(IndustryProfile.profile_status == "PUBLISHED")
            .distinct()
        )
        skill_ids = [sid for sid in (await session.execute(stmt)).scalars().all() if sid]

    try:
        diag = await _ssks_repo.get_embedding_consumption_diagnostics(
            session,
            embedding_model=settings.candidate_discovery_embedding_model,
            skill_ids=skill_ids,
            reason_filter=reason,
            limit=limit,
            offset=offset,
        )
    except UpstreamQueryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="C03 cannot inspect SSKS embedding consumption health right now because SSKS tables are unavailable.",
        ) from exc

    return EmbeddingConsumptionDiagnosticsOut(
        scope=scope,
        limit=limit,
        offset=offset,
        excluded_skills=[ExcludedEmbeddingSkillOut(**item) for item in diag["excluded_skills"]],
        **{k: v for k, v in diag.items() if k != "excluded_skills"},
    )


@router.get(
    "/discovery",
    response_model=DiscoveryDiagnosticsResponse,
    summary="Get aggregated and paginated C03 candidate discovery diagnostics (admin only)",
)
async def get_discovery_diagnostics(
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
    run_status: str | None = Query(None, alias="status"),
    analysis_id: uuid.UUID | None = Query(None),
    limit: int = Query(10, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Any:
    filters = []
    if run_status:
        filters.append(CandidateDiscoveryRun.status == run_status.strip().upper())
    if analysis_id is not None:
        filters.append(CandidateDiscoveryRun.analysis_id == analysis_id)

    agg_stmt = select(
        func.count(CandidateDiscoveryRun.id).label("total_runs"),
        func.coalesce(
            func.sum(case((CandidateDiscoveryRun.status == "COMPLETED", 1), else_=0)), 0
        ).label("completed_runs"),
        func.coalesce(
            func.sum(case((CandidateDiscoveryRun.status == "PARTIAL", 1), else_=0)), 0
        ).label("partial_runs"),
        func.coalesce(
            func.sum(case((CandidateDiscoveryRun.status == "FAILED", 1), else_=0)), 0
        ).label("failed_runs"),
        func.coalesce(func.sum(CandidateDiscoveryRun.skills_requested_count), 0).label(
            "total_skills_requested"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.skills_missing_embedding_count), 0).label(
            "total_missing_embeddings"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.skills_unready_embedding_count), 0).label(
            "total_unready_embeddings"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.pairs_evaluated_count), 0).label(
            "total_pairs_evaluated"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.pairs_above_threshold_count), 0).label(
            "total_pairs_above_threshold"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.candidates_submitted_count), 0).label(
            "total_candidates_submitted"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.already_exists_count), 0).label(
            "total_duplicates_suppressed"
        ),
        func.coalesce(func.sum(CandidateDiscoveryRun.failed_submissions_count), 0).label(
            "total_failed_submissions"
        ),
    )
    if filters:
        agg_stmt = agg_stmt.where(*filters)

    agg = (await session.execute(agg_stmt)).one()
    total_evaluated = int(agg.total_pairs_evaluated or 0)
    total_above = int(agg.total_pairs_above_threshold or 0)
    summary = DiscoveryDiagnosticsSummaryOut(
        total_runs=int(agg.total_runs or 0),
        completed_runs=int(agg.completed_runs or 0),
        partial_runs=int(agg.partial_runs or 0),
        failed_runs=int(agg.failed_runs or 0),
        total_skills_requested=int(agg.total_skills_requested or 0),
        total_missing_embeddings=int(agg.total_missing_embeddings or 0),
        total_unready_embeddings=int(agg.total_unready_embedding_count if hasattr(agg, "total_unready_embedding_count") else agg.total_unready_embeddings or 0),
        total_pairs_evaluated=total_evaluated,
        total_pairs_above_threshold=total_above,
        total_pairs_below_threshold=max(0, total_evaluated - total_above),
        total_candidates_submitted=int(agg.total_candidates_submitted or 0),
        total_duplicates_suppressed=int(agg.total_duplicates_suppressed or 0),
        total_failed_submissions=int(agg.total_failed_submissions or 0),
    )

    list_stmt = (
        select(
            CandidateDiscoveryRun,
            IndustryProfile.role_id,
            IndustryProfile.primary_observed_title,
            IndustryProfile.career_level,
        )
        .outerjoin(Analysis, Analysis.analysis_id == CandidateDiscoveryRun.analysis_id)
        .outerjoin(
            IndustryProfile,
            IndustryProfile.id == Analysis.industry_profile_id,
        )
        .order_by(CandidateDiscoveryRun.started_at.desc(), CandidateDiscoveryRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if filters:
        list_stmt = list_stmt.where(*filters)

    rows = (await session.execute(list_stmt)).all()
    items: list[DiscoveryDiagnosticRunOut] = []
    for run, role_id, role_name, career_level in rows:
        evaluated = int(run.pairs_evaluated_count or 0)
        above = int(run.pairs_above_threshold_count or 0)
        items.append(
            DiscoveryDiagnosticRunOut(
                id=run.id,
                analysis_id=run.analysis_id,
                role_id=role_id,
                role_name=role_name,
                career_level=career_level,
                embedding_model=run.embedding_model,
                similarity_threshold=float(run.similarity_threshold),
                max_submissions=run.max_submissions,
                status=run.status,
                candidates_submitted_count=int(run.candidates_submitted_count or 0),
                skills_requested_count=int(run.skills_requested_count or 0),
                skills_missing_embedding_count=int(run.skills_missing_embedding_count or 0),
                skills_unready_embedding_count=int(run.skills_unready_embedding_count or 0),
                pairs_evaluated_count=evaluated,
                pairs_above_threshold_count=above,
                pairs_below_threshold_count=max(0, evaluated - above),
                already_exists_count=int(run.already_exists_count or 0),
                failed_submissions_count=int(run.failed_submissions_count or 0),
                started_at=run.started_at,
                completed_at=run.completed_at,
                error_summary=sanitize_diagnostic_error(run.error_summary),
            )
        )

    return DiscoveryDiagnosticsResponse(
        summary=summary,
        items=items,
        total=summary.total_runs,
        limit=limit,
        offset=offset,
    )
