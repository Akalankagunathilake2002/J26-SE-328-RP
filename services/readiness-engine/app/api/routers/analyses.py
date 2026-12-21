import logging
import re
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Response,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import BaseModel

from app.api.dependencies import (
    AuthenticatedUser,
    ensure_analysis_access,
    get_db_session,
    require_authenticated_user,
)
from app.models.analysis import Analysis, AnalysisReport, CandidateDiscoveryRun
from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisDetailResponse,
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    C04AnalysisResponse,
    CandidateDiscoveryRunOut,
    EducationResultDetailOut,
    ExperienceEvidenceOut,
    ExperienceResultDetailOut,
    PrioritySkillOut,
    SkillResultDetailOut,
)
from app.schemas.report import AnalysisReportResponse
from app.services.analysis_service import (
    AnalysisService,
    UnassessableAnalysisError,
)
from app.services.pdf_report import generate_career_readiness_pdf

from app.services.rag_explanation_service import RagExplanationService
from app.services.rag_retrieval import (
    RagAnalysisNotCompletedError,
    RagAnalysisNotFoundError,
    RagExplanationNotFoundError,
    RagRetrievalError,
    RagTargetNotFoundError,
)
from app.services.rag_validator import RagStructuredResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analyses", tags=["analyses"])
analysis_service = AnalysisService()
rag_explanation_service = RagExplanationService()


class RagExplanationRequest(BaseModel):
    explanation_type: str = "OVERALL"
    target_id: str | None = None
    regenerate: bool = False

DbSession = Annotated[AsyncSession, Depends(get_db_session)]


def _to_float(value: Decimal | float | int | None) -> float | None:
    if value is None:
        return None
    return float(value)


def _find_generated_report(
    reports: list[AnalysisReport], report_type: str
) -> AnalysisReport | None:
    for rep in reports:
        if rep.report_type == report_type and rep.status == "GENERATED":
            return rep
    return None


def _extract_industry_metadata(
    analysis: Any,
) -> tuple[str, str | None, str | None, str | None]:
    ind_prof = getattr(analysis, "industry_profile", None)
    if ind_prof is None:
        return str(analysis.industry_profile_id), None, None, None
    role_id_val = (
        ind_prof.role_id
        or (str(ind_prof.candidate_role_id) if ind_prof.candidate_role_id else None)
        or (str(ind_prof.vacancy_id) if ind_prof.vacancy_id else None)
        or str(ind_prof.id)
    )
    return (
        role_id_val,
        ind_prof.primary_observed_title,
        ind_prof.career_level,
        ind_prof.profile_type,
    )


def _extract_baseline_percentage(reports: list[AnalysisReport]) -> float | None:
    baseline_report = _find_generated_report(reports, "BASELINE")
    if baseline_report and isinstance(baseline_report.report_payload, dict):
        unit_score = baseline_report.report_payload.get("readinessScore")
        if unit_score is not None:
            return round(float(unit_score) * 100.0, 2)
    c04_report = _find_generated_report(reports, "C04_PAYLOAD")
    if c04_report and isinstance(c04_report.report_payload, dict):
        unit_score = c04_report.report_payload.get("baselineReadinessScore")
        if unit_score is not None:
            return round(float(unit_score) * 100.0, 2)
    return None


def _build_incomplete_analysis_detail(analysis: Any) -> str:
    if analysis.failure_code == "NO_ASSESSABLE_REQUIREMENTS":
        msg = (
            analysis.failure_message
            or "No assessable industry requirements found for readiness scoring"
        )
        return (
            f"Analysis is unassessable (status: {analysis.status}, "
            f"failure_code: NO_ASSESSABLE_REQUIREMENTS): {msg}"
        )
    if analysis.failure_code or analysis.failure_message:
        code_part = f"failure_code: {analysis.failure_code}" if analysis.failure_code else ""
        msg_part = analysis.failure_message or ""
        sep = ", " if code_part and msg_part else ""
        return (
            f"Analysis has not completed successfully (current status: {analysis.status}"
            f"{', ' + code_part if code_part else ''})"
            f"{': ' + msg_part if msg_part else ''}"
        )
    return f"Analysis has not completed successfully (current status: {analysis.status})"


# List analysis history with pagination, deterministic ordering, and optional filters
@router.get(
    "",
    response_model=AnalysisHistoryResponse,
    summary="List analysis history",
)
async def list_analyses(
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    user_id: Annotated[
        uuid.UUID | None,
        Query(description="Filter analyses by student user UUID"),
    ] = None,
    x_user_id: Annotated[
        uuid.UUID | None,
        Header(alias="X-User-Id", description="Authenticated student user UUID"),
    ] = None,
    status_filter: Annotated[
        str | None,
        Query(alias="status", description="Filter by status: PENDING, PROCESSING, COMPLETED, or FAILED"),
    ] = None,
    role_id: Annotated[
        str | None,
        Query(description="Filter by canonical role ID or candidate/vacancy UUID"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100, description="Maximum number of records to return (1-100)"),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0, description="Number of initial records to skip (>= 0)"),
    ] = 0,
) -> Any:
    effective_user_id = user_id or x_user_id
    if current_user.role != "admin":
        if effective_user_id is not None and effective_user_id != current_user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorized to list another student's readiness analyses",
            )
        effective_user_id = current_user.user_id
    records, total = await analysis_service.list_analyses(
        session=session,
        user_id=effective_user_id,
        status=status_filter,
        role_id=role_id,
        limit=limit,
        offset=offset,
    )

    items = []
    for a in records:
        role_id_val, role_name_val, career_level_val, profile_type_val = (
            _extract_industry_metadata(a)
        )
        readiness_pct = _to_float(a.readiness_percentage)
        baseline_pct = _extract_baseline_percentage(list(a.reports))

        # Expose v1.2 UI 0-100 percentages alongside documented camelCase aliases
        items.append(
            AnalysisHistoryItem(
                analysis_id=a.analysis_id,
                analysisId=str(a.analysis_id),
                user_id=a.user_id,
                user_skill_profile_id=a.user_skill_profile_id,
                industry_profile_id=a.industry_profile_id,
                ssks_knowledge_version=a.ssks_knowledge_version,
                role_id=role_id_val,
                roleId=role_id_val,
                role_name=role_name_val,
                roleName=role_name_val,
                profile_type=profile_type_val,
                career_level=career_level_val,
                matching_method=a.matching_method,
                scoring_config_version=a.scoring_config_version,
                readiness_percentage=readiness_pct,
                readinessScore=readiness_pct,
                baseline_readiness_percentage=baseline_pct,
                baselineReadinessScore=baseline_pct,
                status=a.status,
                failure_code=a.failure_code,
                failure_message=a.failure_message,
                started_at=a.started_at,
                createdAt=a.started_at,
                completed_at=a.completed_at,
                completedAt=a.completed_at,
            )
        )

    return AnalysisHistoryResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


# Execute complete analysis pipeline and return C04 target payload
@router.post(
    "",
    response_model=C04AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate career readiness analysis",
)
async def create_analysis(
    request: AnalysisCreateRequest,
    session: DbSession,
    background_tasks: BackgroundTasks,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    if current_user.role != "admin":
        if request.user_id is not None and request.user_id != current_user.user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorized to initiate an analysis for another student",
            )
        request = request.model_copy(update={"user_id": current_user.user_id})
    try:
        analysis, c04_payload = await analysis_service.run_analysis(
            session=session,
            request=request,
            background_tasks=background_tasks,
        )
        ensure_analysis_access(analysis.user_id, current_user)
        return c04_payload
    except PermissionError as perm_err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(perm_err),
        ) from perm_err
    except UnassessableAnalysisError as unassessable_err:
        error_code = unassessable_err.analysis.failure_code or "NO_ASSESSABLE_REQUIREMENTS"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": error_code,
                "message": str(unassessable_err),
                "analysis_id": str(unassessable_err.analysis.analysis_id),
                "status": unassessable_err.analysis.status,
                "readiness_percentage": None,
            },
        ) from unassessable_err
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        ) from val_err
    except Exception as exc:
        logger.exception("Unexpected error in analysis execution")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis execution failed due to an unexpected internal error.",
        ) from exc


# Retrieve full analysis details and per-requirement scoring results
@router.get(
    "/{analysis_id}",
    response_model=AnalysisDetailResponse,
    summary="Get analysis execution details",
)
async def get_analysis(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    ensure_analysis_access(analysis.user_id, current_user)

    skill_results_out = []
    for sr in analysis.skill_results:
        req_obj = getattr(sr, "industry_requirement", None)
        stu_obj = getattr(sr, "user_skill_profile_skill", None)
        req_name = (
            req_obj.standard_name
            if req_obj is not None
            else str(sr.industry_requirement_id)
        )
        req_level = (
            req_obj.required_proficiency_level if req_obj is not None else None
        )
        matched_name = stu_obj.standard_name if stu_obj is not None else None
        user_level = stu_obj.proficiency_level if stu_obj is not None else None
        prof_source = stu_obj.proficiency_source if stu_obj is not None else None

        skill_results_out.append(
            SkillResultDetailOut(
                id=sr.id,
                industry_requirement_id=sr.industry_requirement_id,
                user_skill_profile_skill_id=sr.user_skill_profile_skill_id,
                required_skill_name=req_name,
                matched_skill_name=matched_name,
                match_type=sr.match_type,
                relationship_id=sr.relationship_id,
                relationship_type=sr.relationship_type,
                relationship_direction=sr.relationship_direction,
                relationship_coefficient=_to_float(sr.relationship_coefficient),
                industry_weight=float(sr.industry_weight),
                required_proficiency_level=req_level,
                required_proficiency_score=_to_float(sr.required_proficiency_score),
                user_proficiency_level=user_level,
                user_proficiency_score=_to_float(sr.user_proficiency_score),
                proficiency_source=prof_source,
                coverage_coefficient=_to_float(sr.coverage_coefficient),
                proficiency_alignment=_to_float(sr.proficiency_alignment),
                evidence_confidence=_to_float(sr.evidence_confidence),
                capability_coverage=_to_float(sr.capability_coverage),
                readiness_satisfaction=_to_float(sr.readiness_satisfaction),
                gap=_to_float(sr.gap),
                weighted_contribution=_to_float(sr.weighted_contribution),
                result_status=sr.result_status,
            )
        )

    priority_skills_out = [
        PrioritySkillOut(
            skillId=ps.skill_id,
            skillName=ps.skill_name,
            priorityRank=ps.priority_rank,
            learningPriority=float(ps.learning_priority),
            gap=float(ps.gap),
            requiredProficiencyLevel=ps.required_proficiency_level,
        )
        for ps in sorted(analysis.priority_skills, key=lambda p: p.priority_rank)
    ]

    reports_list = list(analysis.reports)
    c04_report = _find_generated_report(reports_list, "C04_PAYLOAD")
    c04_payload = c04_report.report_payload if c04_report else None
    baseline_pct = _extract_baseline_percentage(reports_list)

    role_id_val, role_name_val, career_level_val, profile_type_val = (
        _extract_industry_metadata(analysis)
    )

    education_results_out = []
    for er in getattr(analysis, "education_results", []) or []:
        edu_req = getattr(er, "education_requirement", None)
        stu_edu = getattr(er, "matched_user_education", None)
        education_results_out.append(
            EducationResultDetailOut(
                id=er.id,
                education_requirement_id=er.education_requirement_id,
                matched_user_education_id=er.matched_user_education_id,
                required_qualification_level=(
                    edu_req.qualification_level if edu_req is not None else None
                ),
                accepted_fields=(
                    list(edu_req.accepted_fields or [])
                    if edu_req is not None
                    else []
                ),
                completion_requirement=(
                    edu_req.completion_requirement if edu_req is not None else None
                ),
                is_mandatory=(edu_req.is_mandatory if edu_req is not None else None),
                student_qualification_level=(
                    stu_edu.qualification_level if stu_edu is not None else None
                ),
                student_field_of_study=(
                    stu_edu.field_of_study if stu_edu is not None else None
                ),
                student_completion_status=(
                    stu_edu.completion_status if stu_edu is not None else None
                ),
                assessment_status=er.assessment_status,
                qualification_match=er.qualification_match,
                field_match=er.field_match,
                completion_match=er.completion_match,
                assessment_notes=er.assessment_notes,
            )
        )

    experience_results_out = []
    for xr in getattr(analysis, "experience_results", []) or []:
        exp_req = getattr(xr, "experience_requirement", None)
        evidence_out = []
        for ev in getattr(xr, "evidence", []) or []:
            stu_exp = getattr(ev, "user_experience", None)
            evidence_out.append(
                ExperienceEvidenceOut(
                    id=ev.id,
                    user_experience_id=ev.user_experience_id,
                    position=(stu_exp.position if stu_exp is not None else None),
                    experience_type=(
                        stu_exp.experience_type if stu_exp is not None else None
                    ),
                    organisation=(
                        stu_exp.organisation if stu_exp is not None else None
                    ),
                    start_date=(stu_exp.start_date if stu_exp is not None else None),
                    end_date=(stu_exp.end_date if stu_exp is not None else None),
                    is_current=(stu_exp.is_current if stu_exp is not None else None),
                    counted_months=int(ev.counted_months),
                    is_excluded=bool(ev.is_excluded),
                    exclusion_reason=ev.exclusion_reason,
                    relevance_notes=ev.relevance_notes,
                )
            )
        experience_results_out.append(
            ExperienceResultDetailOut(
                id=xr.id,
                experience_requirement_id=xr.experience_requirement_id,
                minimum_years=(
                    _to_float(exp_req.minimum_years) if exp_req is not None else None
                ),
                relevant_experience_required=(
                    exp_req.relevant_experience_required
                    if exp_req is not None
                    else None
                ),
                accepted_experience_types=(
                    list(exp_req.accepted_experience_types or [])
                    if exp_req is not None
                    else []
                ),
                assessment_status=xr.assessment_status,
                required_months=xr.required_months,
                qualifying_months=xr.qualifying_months,
                experience_type_match=xr.experience_type_match,
                relevance_match=xr.relevance_match,
                assessment_notes=xr.assessment_notes,
                evidence=evidence_out,
            )
        )

    user_prof_obj = getattr(analysis, "user_skill_profile", None)
    ind_prof_obj = getattr(analysis, "industry_profile", None)

    selection_diagnostics_out: dict[str, Any] | None = None
    extended_requirements_out: list[dict[str, Any]] = []
    questionnaire_summary_out: dict[str, Any] | None = None
    for rep in getattr(analysis, "reports", []) or []:
        if (
            rep.report_type == "EXPLANATION"
            and rep.status == "GENERATED"
            and not str(getattr(rep, "report_version", "") or "").startswith("rag:")
            and isinstance(rep.report_payload, dict)
        ):
            raw_diag = rep.report_payload.get("selectionDiagnostics")
            if isinstance(raw_diag, dict):
                selection_diagnostics_out = raw_diag
            raw_ext = rep.report_payload.get("extendedRequirements")
            if isinstance(raw_ext, list):
                extended_requirements_out = raw_ext
            raw_q = rep.report_payload.get("questionnaireSummary")
            if isinstance(raw_q, dict):
                questionnaire_summary_out = raw_q
            break

    return AnalysisDetailResponse(
        analysis_id=analysis.analysis_id,
        user_id=analysis.user_id,
        user_skill_profile_id=analysis.user_skill_profile_id,
        user_profile_version=(
            user_prof_obj.profile_version if user_prof_obj is not None else None
        ),
        industry_profile_id=analysis.industry_profile_id,
        industry_profile_version=(
            ind_prof_obj.profile_version if ind_prof_obj is not None else None
        ),
        ssks_knowledge_version=analysis.ssks_knowledge_version,
        role_id=role_id_val,
        role_name=role_name_val,
        profile_type=profile_type_val,
        career_level=career_level_val,
        matching_method=analysis.matching_method,
        scoring_config_version=analysis.scoring_config_version,
        readiness_percentage=_to_float(analysis.readiness_percentage),
        baseline_readiness_percentage=baseline_pct,
        total_demand_weight=_to_float(analysis.total_demand_weight),
        status=analysis.status,
        started_at=analysis.started_at,
        completed_at=analysis.completed_at,
        failure_code=analysis.failure_code,
        failure_message=analysis.failure_message,
        skill_results=skill_results_out,
        priority_skills=priority_skills_out,
        education_results=education_results_out,
        experience_results=experience_results_out,
        c04_payload=c04_payload,
        selection_diagnostics=selection_diagnostics_out,
        extended_requirements=extended_requirements_out,
        questionnaire_summary=questionnaire_summary_out,
    )


def _set_if_missing(target: dict[str, Any], key: str, value: Any) -> None:
    if key not in target:
        target[key] = value
    elif target[key] is None and value is not None:
        target[key] = value


def _round_optional_decimal(value: Decimal | float | int | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 4)


def _match_skill_result_for_priority(
    item: dict[str, Any],
    by_skill_id: dict[str, list[Any]],
    by_skill_name: dict[str, list[Any]],
) -> Any | None:
    skill_id = str(item.get("skillId") or "").strip()
    skill_name = str(item.get("skillName") or "").strip().lower()

    if skill_id:
        candidates = by_skill_id.get(skill_id, [])
        if len(candidates) == 1:
            return candidates[0]
        if len(candidates) > 1 and skill_name:
            narrowed = [
                sr
                for sr in candidates
                if (getattr(getattr(sr, "industry_requirement", None), "standard_name", "") or "")
                .strip()
                .lower()
                == skill_name
            ]
            if len(narrowed) == 1:
                return narrowed[0]
        return None

    if skill_name:
        candidates = by_skill_name.get(skill_name, [])
        if len(candidates) == 1:
            return candidates[0]
    return None


def _enrich_legacy_c04_payload(payload: dict[str, Any], analysis: Any) -> dict[str, Any]:
    """Backfill additive C04 fields on read from eager-loaded analysis snapshots without mutating stored JSON."""
    enriched = dict(payload)

    ind_prof = getattr(analysis, "industry_profile", None)
    stu_prof = getattr(analysis, "user_skill_profile", None)
    completed_at = getattr(analysis, "completed_at", None)

    top_level_defaults = {
        "analysisType": getattr(ind_prof, "profile_type", None) if ind_prof is not None else None,
        "vacancyId": (
            str(ind_prof.vacancy_id)
            if ind_prof is not None and getattr(ind_prof, "vacancy_id", None) is not None
            else None
        ),
        "careerLevel": getattr(ind_prof, "career_level", None) if ind_prof is not None else None,
        "industryProfileId": (
            str(analysis.industry_profile_id)
            if getattr(analysis, "industry_profile_id", None) is not None
            else None
        ),
        "userSkillProfileId": (
            str(analysis.user_skill_profile_id)
            if getattr(analysis, "user_skill_profile_id", None) is not None
            else None
        ),
        "profileVersionId": getattr(stu_prof, "profile_version", None) if stu_prof is not None else None,
        "industryProfileVersion": (
            getattr(ind_prof, "profile_version", None) if ind_prof is not None else None
        ),
        "scoringConfigVersion": getattr(analysis, "scoring_config_version", None),
        "generatedAt": completed_at.isoformat() if completed_at is not None else None,
    }
    for key, val in top_level_defaults.items():
        _set_if_missing(enriched, key, val)

    by_skill_id: dict[str, list[Any]] = {}
    by_skill_name: dict[str, list[Any]] = {}
    for sr in getattr(analysis, "skill_results", None) or []:
        req = getattr(sr, "industry_requirement", None)
        if req is None:
            continue
        req_skill_id = str(getattr(req, "skill_id", "") or "").strip()
        if req_skill_id:
            by_skill_id.setdefault(req_skill_id, []).append(sr)
        req_name = str(getattr(req, "standard_name", "") or "").strip().lower()
        if req_name:
            by_skill_name.setdefault(req_name, []).append(sr)

    raw_skills = enriched.get("prioritySkills")
    if isinstance(raw_skills, list):
        enriched_skills: list[Any] = []
        for item in raw_skills:
            if not isinstance(item, dict):
                enriched_skills.append(item)
                continue
            skill_copy = dict(item)
            matched_sr = _match_skill_result_for_priority(skill_copy, by_skill_id, by_skill_name)
            if matched_sr is not None:
                matched_stu = getattr(matched_sr, "user_skill_profile_skill", None)
                skill_defaults = {
                    "gapLevel": getattr(matched_sr, "result_status", None),
                    "currentProficiencyLevel": (
                        getattr(matched_stu, "proficiency_level", None)
                        if matched_stu is not None
                        else None
                    ),
                    "evidenceSource": (
                        getattr(matched_stu, "proficiency_source", None)
                        if matched_stu is not None
                        else None
                    ),
                    "confidence": _round_optional_decimal(
                        getattr(matched_sr, "evidence_confidence", None)
                        if getattr(matched_sr, "evidence_confidence", None) is not None
                        else (
                            getattr(matched_stu, "evidence_confidence", None)
                            if matched_stu is not None
                            else None
                        )
                    ),
                    "demandWeight": _round_optional_decimal(
                        getattr(matched_sr, "industry_weight", None)
                    ),
                    "studentProficiency": _round_optional_decimal(
                        getattr(matched_sr, "user_proficiency_score", None)
                    ),
                    "requiredProficiency": _round_optional_decimal(
                        getattr(matched_sr, "required_proficiency_score", None)
                    ),
                }
            else:
                skill_defaults = {
                    "gapLevel": None,
                    "currentProficiencyLevel": None,
                    "evidenceSource": None,
                    "confidence": None,
                    "demandWeight": None,
                    "studentProficiency": None,
                    "requiredProficiency": None,
                }
            for key, val in skill_defaults.items():
                _set_if_missing(skill_copy, key, val)
            enriched_skills.append(skill_copy)
        enriched["prioritySkills"] = enriched_skills

    return enriched


# Retrieve external C04 payload for completed analysis
@router.get(
    "/{analysis_id}/c04",
    response_model=C04AnalysisResponse,
    summary="Get downstream C04 payload",
)
async def get_analysis_c04(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    ensure_analysis_access(analysis.user_id, current_user)

    if analysis.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_incomplete_analysis_detail(analysis),
        )

    c04_report = _find_generated_report(list(analysis.reports), "C04_PAYLOAD")
    if c04_report:
        return _enrich_legacy_c04_payload(c04_report.report_payload, analysis)

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No C04 report payload found for this completed analysis",
    )


# Retrieve exact-matching baseline report for completed analysis
@router.get(
    "/{analysis_id}/baseline",
    response_model=C04AnalysisResponse,
    summary="Get exact-baseline comparison payload",
)
async def get_analysis_baseline(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    ensure_analysis_access(analysis.user_id, current_user)

    if analysis.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_incomplete_analysis_detail(analysis),
        )

    baseline_report = _find_generated_report(list(analysis.reports), "BASELINE")
    if baseline_report:
        return baseline_report.report_payload

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="No BASELINE report payload found for this completed analysis",
    )


# Retrieve deterministic explanation report for completed analysis
@router.get(
    "/{analysis_id}/report",
    response_model=AnalysisReportResponse,
    summary="Get analysis explanation report",
)
async def get_analysis_report(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    ensure_analysis_access(analysis.user_id, current_user)

    if analysis.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_incomplete_analysis_detail(analysis),
        )

    (
        _analysis,
        report_response,
    ) = await analysis_service.get_or_generate_explanation_report(session, analysis_id)
    if report_response is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate explanation report for completed analysis",
        )

    return report_response


def _extract_saved_rag_sections_from_rows(raw_reports: list[Any]) -> list[dict[str, Any]]:
    """Collect already-persisted AI explanation reports without invoking Gemini."""
    label_by_prefix = [
        ("rag:ovr", "Overall Assessment"),
        ("rag:vac", "Vacancy Assessment"),
        ("rag:edu", "Education Context"),
        ("rag:exp", "Experience Context"),
    ]
    reports = [
        r
        for r in (raw_reports or [])
        if getattr(r, "report_type", None) == "EXPLANATION"
        and getattr(r, "status", None) == "GENERATED"
        and isinstance(getattr(r, "report_payload", None), dict)
        and str(getattr(r, "report_version", "")).startswith("rag:")
        and not bool(getattr(r, "report_payload", {}).get("is_fallback"))
    ]
    reports.sort(
        key=lambda r: (
            getattr(r, "created_at", None).timestamp() if getattr(r, "created_at", None) else 0.0
        ),
        reverse=True,
    )
    sections: list[dict[str, Any]] = []
    for prefix, label in label_by_prefix:
        match = next(
            (r for r in reports if str(getattr(r, "report_version", "")).startswith(prefix)),
            None,
        )
        if match and isinstance(match.report_payload, dict):
            sections.append({"label": label, **match.report_payload})
    return sections


def _extract_saved_rag_sections(analysis: Analysis) -> list[dict[str, Any]]:
    return _extract_saved_rag_sections_from_rows(list(getattr(analysis, "reports", None) or []))


async def _load_saved_rag_sections(session: AsyncSession, analysis_id: uuid.UUID) -> list[dict[str, Any]]:
    """Query saved AI explanations directly to avoid stale ORM collection caching across requests."""
    stmt = (
        select(AnalysisReport)
        .where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "EXPLANATION",
            AnalysisReport.status == "GENERATED",
            AnalysisReport.report_version.like("rag:%"),
        )
        .order_by(AnalysisReport.created_at.desc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    return _extract_saved_rag_sections_from_rows(list(rows))


@router.get(
    "/{analysis_id}/report/pdf",
    summary="Download or view genuine Career Readiness PDF report",
    responses={200: {"content": {"application/pdf": {}}}},
)
async def get_analysis_report_pdf(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    disposition: Annotated[str, Query()] = "inline",
    student_name: Annotated[str | None, Query()] = None,
) -> Response:
    norm_disp = disposition.strip().lower()
    if norm_disp not in ("inline", "attachment"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="disposition must be 'inline' or 'attachment'.",
        )

    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    ensure_analysis_access(analysis.user_id, current_user)

    if analysis.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_incomplete_analysis_detail(analysis),
        )

    detail_out = await get_analysis(analysis_id, session, current_user)
    loaded_analysis, report_out = await analysis_service.get_or_generate_explanation_report(
        session, analysis_id
    )
    if report_out is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve explanation report for completed analysis",
        )

    saved_rag = await _load_saved_rag_sections(session, analysis_id)
    resolved_student = (student_name or "").strip() or (current_user.full_name or "").strip() or None
    pdf_bytes = generate_career_readiness_pdf(
        detail_out,
        report_out,
        student_name=resolved_student,
        saved_rag_insights=saved_rag,
    )

    safe_role = re.sub(r"[^\w\s-]", "", detail_out.role_name or "Report").strip()
    safe_role = re.sub(r"\s+", "_", safe_role) or "Target_Role"
    short_id = str(analysis_id)[:8]
    filename = f"Skillaro_Career_Readiness_Report_{safe_role}_{short_id}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{norm_disp}; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


async def _handle_rag_explanation(
    *,
    analysis_id: uuid.UUID,
    session: AsyncSession,
    current_user: AuthenticatedUser,
    explanation_type: str,
    target_id: str | None,
    regenerate: bool,
    saved_only: bool = False,
) -> RagStructuredResponse:
    analysis = await analysis_service.get_analysis_by_id(session, analysis_id)
    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "ANALYSIS_NOT_FOUND",
                "message": f"Analysis with ID '{analysis_id}' not found.",
            },
        )
    ensure_analysis_access(analysis.user_id, current_user)
    try:
        _uid, rag_resp = await rag_explanation_service.get_or_generate_explanation(
            session,
            analysis_id=analysis_id,
            explanation_type=explanation_type,
            target_id=target_id,
            regenerate=regenerate,
            saved_only=saved_only,
        )
        logger.info(
            "rag_explanation_served analysis_id=%s explanation_type=%s is_fallback=%s saved_only=%s regenerate=%s",
            analysis_id,
            explanation_type,
            rag_resp.is_fallback,
            saved_only,
            regenerate,
        )
        return rag_resp
    except RagExplanationNotFoundError as exp_not_found:
        logger.info(
            "rag_explanation_not_found analysis_id=%s explanation_type=%s saved_only=%s",
            analysis_id,
            explanation_type,
            saved_only,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "EXPLANATION_NOT_FOUND", "message": str(exp_not_found)},
        ) from exp_not_found
    except RagAnalysisNotFoundError as ana_not_found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "ANALYSIS_NOT_FOUND", "message": str(ana_not_found)},
        ) from ana_not_found
    except RagTargetNotFoundError as tgt_not_found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error_code": "TARGET_NOT_FOUND", "message": str(tgt_not_found)},
        ) from tgt_not_found
    except RagAnalysisNotCompletedError as not_done_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": "ANALYSIS_NOT_COMPLETED", "message": str(not_done_err)},
        ) from not_done_err
    except RagRetrievalError as bad_req_err:
        msg = str(bad_req_err)
        err_code = (
            "UNSUPPORTED_EXPLANATION_TYPE"
            if "Unsupported explanation_type" in msg
            else "RAG_RETRIEVAL_ERROR"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error_code": err_code, "message": msg},
        ) from bad_req_err


@router.get(
    "/{analysis_id}/rag-explanation",
    response_model=RagStructuredResponse,
    summary="Get or generate an evidence-grounded RAG explanation",
)
async def get_rag_explanation(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    explanation_type: Annotated[str, Query()] = "OVERALL",
    target_id: Annotated[str | None, Query()] = None,
    saved_only: Annotated[bool, Query()] = False,
) -> Any:
    return await _handle_rag_explanation(
        analysis_id=analysis_id,
        session=session,
        current_user=current_user,
        explanation_type=explanation_type,
        target_id=target_id,
        regenerate=False,
        saved_only=saved_only,
    )


@router.post(
    "/{analysis_id}/rag-explanation",
    response_model=RagStructuredResponse,
    summary="Generate or explicitly regenerate an evidence-grounded RAG explanation",
)
async def create_rag_explanation(
    analysis_id: uuid.UUID,
    request: RagExplanationRequest,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    return await _handle_rag_explanation(
        analysis_id=analysis_id,
        session=session,
        current_user=current_user,
        explanation_type=request.explanation_type,
        target_id=request.target_id,
        regenerate=request.regenerate,
    )


# Retrieve candidate discovery executions for an analysis
@router.get(
    "/{analysis_id}/candidate-discovery",
    response_model=list[CandidateDiscoveryRunOut],
    summary="Get candidate discovery runs for an analysis",
)
async def get_candidate_discovery_runs(
    analysis_id: uuid.UUID,
    session: DbSession,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> Any:
    analysis = (
        await session.execute(select(Analysis).where(Analysis.analysis_id == analysis_id))
    ).scalar_one_or_none()
    if analysis is not None:
        ensure_analysis_access(analysis.user_id, current_user)
    elif current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found",
        )
    stmt = (
        select(CandidateDiscoveryRun)
        .where(CandidateDiscoveryRun.analysis_id == analysis_id)
        .order_by(CandidateDiscoveryRun.started_at.desc())
    )
    res = await session.execute(stmt)
    return res.scalars().all()
