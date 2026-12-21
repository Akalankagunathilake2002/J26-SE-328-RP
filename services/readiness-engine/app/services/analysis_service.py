import asyncio
import hashlib
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.algorithms import (
    AliasInput,
    MatchingMethod,
    MatchingPolicy,
    RelationshipInput,
    RequirementInput,
    StudentSkillInput,
    assess_education_requirements,
    assess_experience_requirements,
    calculate_learning_priorities,
    calculate_skill_gaps,
    format_c04_payload,
    match_skills,
    percentage_to_unit_readiness_score,
    score_readiness,
)
from app.algorithms.core_selection import select_analysis_requirements
from app.models.analysis import (
    Analysis,
    AnalysisEducationResult,
    AnalysisExperienceEvidence,
    AnalysisExperienceResult,
    AnalysisPrioritySkill,
    AnalysisReport,
    AnalysisSkillResult,
    AnalysisStatus,
)
from app.models.profiles import IndustryProfile, UserSkillProfile
from app.repositories import (
    C02ProfileAvailability,
    IngestionStatus,
    ReadinessSnapshotRepository,
    SSKSAliasRecord,
    SSKSRelationshipRecord,
    SSKSRepository,
    UpstreamC01Repository,
    UpstreamC02Repository,
)
from app.repositories.upstream_c01_repo import is_c01_profile_eligible
from app.schemas.analysis import AnalysisCreateRequest
from app.schemas.profile_validation import (
    validate_industry_profile,
    validate_user_skill_profile,
)
from app.schemas.report import AnalysisReportResponse
from app.services.candidate_discovery_service import CandidateDiscoveryService
from app.services.explanation_service import build_analysis_explanation_report
from app.services.profile_loader import ProfileNotFoundError
from app.services.settings_service import ReadinessSettingsService

logger = logging.getLogger(__name__)


class UnavailableUpstreamProfileError(ProfileNotFoundError):
    """Raised when an upstream C02 structured student profile is unavailable."""


class UnassessableAnalysisError(ValueError):
    """Raised when all requirements in an analysis are UNASSESSED and completion is blocked."""

    def __init__(
        self,
        message: str,
        *,
        analysis: Analysis,
        overall_readiness: Any,
        c04_payload: dict[str, Any],
    ) -> None:
        super().__init__(message)
        self.analysis = analysis
        self.overall_readiness = overall_readiness
        self.c04_payload = c04_payload


def _to_decimal(value: float | Decimal | None, places: int = 4) -> Decimal | None:
    if value is None:
        return None
    quant = Decimal("1") if places <= 0 else Decimal(f"1e-{places}")
    dec = value if isinstance(value, Decimal) else Decimal(str(float(value)))
    return dec.quantize(quant, rounding=ROUND_HALF_UP)


def _to_uuid_or_none(value: uuid.UUID | str | None) -> uuid.UUID | None:
    if value is None or value == "":
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _normalize_matching_method(raw_method: str | None) -> str:
    if raw_method is None:
        return MatchingMethod.RELATIONSHIP_AWARE.value
    normalized = raw_method.strip().upper()
    if normalized not in (
        MatchingMethod.RELATIONSHIP_AWARE.value,
        MatchingMethod.EXACT_BASELINE.value,
    ):
        raise ValueError(
            f"Unsupported matching_method '{raw_method}'; expected 'RELATIONSHIP_AWARE' or 'EXACT_BASELINE'"
        )
    return normalized


def _build_ssks_provenance_descriptor(
    aliases: list[SSKSAliasRecord],
    relationships: list[SSKSRelationshipRecord],
    queried_at: datetime,
) -> str:
    """Create an analysis-scoped metadata label without implying global SSKS versioning."""
    hasher = hashlib.sha256()
    for a in sorted(aliases, key=lambda x: str(x.alias_id)):
        hasher.update(f"A:{a.alias_id}:{a.skill_id}:{a.normalized_alias};".encode())
    for r in sorted(relationships, key=lambda x: str(x.relationship_id)):
        hasher.update(
            f"R:{r.relationship_id}:{r.source_skill_id}:{r.target_skill_id}:{r.relationship_type}:{r.updated_at.isoformat()};".encode()
        )
    digest = hasher.hexdigest()[:12]
    ts = queried_at.strftime("%Y%m%dT%H%M%SZ")
    descriptor = f"ssks-live:{ts}:a={len(aliases)}:r={len(relationships)}:{digest}"
    return descriptor[:100]


class AnalysisService:
    def __init__(
        self,
        candidate_discovery_service: CandidateDiscoveryService | None = None,
        c01_repo: UpstreamC01Repository | None = None,
        c02_repo: UpstreamC02Repository | None = None,
        ssks_repo: SSKSRepository | None = None,
        readiness_repo: ReadinessSnapshotRepository | None = None,
        settings_service: ReadinessSettingsService | None = None,
    ) -> None:
        self.candidate_discovery_service = (
            candidate_discovery_service or CandidateDiscoveryService()
        )
        self.c01_repo = c01_repo or UpstreamC01Repository()
        self.c02_repo = c02_repo or UpstreamC02Repository()
        self.ssks_repo = ssks_repo or SSKSRepository()
        self.readiness_repo = readiness_repo or ReadinessSnapshotRepository()
        self.settings_service = settings_service or ReadinessSettingsService()

    # Resolve student profile from immutable snapshot or ingest from structured C02 tables
    async def _resolve_student_snapshot(
        self,
        session: AsyncSession,
        request: AnalysisCreateRequest,
    ) -> UserSkillProfile:
        if request.user_skill_profile_id is not None:
            existing = await self.readiness_repo.get_user_snapshot_by_id(
                session, request.user_skill_profile_id
            )
            if existing is not None:
                if request.user_id is not None and existing.user_id != request.user_id:
                    raise PermissionError(
                        "Requested user_skill_profile_id does not belong to the authenticated user"
                    )
                return existing

            by_source = await self.readiness_repo.get_user_snapshot_by_source_profile_id(
                session, request.user_skill_profile_id
            )
            if by_source is not None:
                if request.user_id is not None and by_source.user_id != request.user_id:
                    raise PermissionError(
                        "Requested user_skill_profile_id does not belong to the authenticated user"
                    )
                return by_source

            lookup = await self.c02_repo.get_profile_by_id(
                session, request.user_skill_profile_id
            )
        elif request.user_id is not None:
            lookup = await self.c02_repo.get_latest_profile_for_user(
                session, request.user_id
            )
        else:
            raise ProfileNotFoundError(
                "Ambiguous student selection: specify user_skill_profile_id or user_id",
                profile_type="user_skill_profile",
            )

        if lookup.status == C02ProfileAvailability.UNAVAILABLE or lookup.profile is None:
            raise UnavailableUpstreamProfileError(
                lookup.reason
                or "Structured C02 student profile is unavailable for snapshot ingestion",
                profile_type="user_skill_profile",
                identifier=str(request.user_skill_profile_id or request.user_id),
            )

        if request.user_id is not None and lookup.profile.header.user_id != request.user_id:
            raise PermissionError(
                "Requested user_skill_profile_id does not belong to the authenticated user"
            )

        ingestion = await self.readiness_repo.ingest_student_profile_snapshot(
            session, lookup
        )
        if ingestion.status == IngestionStatus.UNAVAILABLE or ingestion.snapshot is None:
            raise UnavailableUpstreamProfileError(
                ingestion.reason or "Failed to ingest C02 student profile snapshot",
                profile_type="user_skill_profile",
                identifier=str(request.user_skill_profile_id or request.user_id),
            )
        return ingestion.snapshot

    @staticmethod
    def _validate_resolved_industry_profile(
        profile: IndustryProfile,
        request: AnalysisCreateRequest,
    ) -> None:
        if request.target_type is not None:
            expected_type = request.target_type.strip().upper()
            if profile.profile_type != expected_type:
                raise ValueError(
                    f"Target type mismatch: requested '{expected_type}' but resolved profile '{profile.id}' has type '{profile.profile_type}'"
                )
        if request.career_level is not None:
            expected_level = request.career_level.strip().upper()
            actual_level = (profile.career_level or "").strip().upper()
            if actual_level != expected_level:
                raise ValueError(
                    f"Career level mismatch: requested '{expected_level}' but resolved profile '{profile.id}' has career level '{profile.career_level}'"
                )
        if request.domain_id is not None:
            expected_domain = request.domain_id.strip()
            if (profile.domain_id or "").strip() != expected_domain:
                raise ValueError(
                    f"Domain mismatch: requested '{expected_domain}' but resolved profile '{profile.id}' has domain '{profile.domain_id}'"
                )
        if request.industry_profile_id is not None and request.role_id is not None:
            req_role = request.role_id.strip()
            matches_role = (
                profile.role_id == req_role
                or (profile.candidate_role_id is not None and str(profile.candidate_role_id) == req_role)
                or (profile.vacancy_id is not None and str(profile.vacancy_id) == req_role)
            )
            if not matches_role:
                raise ValueError(
                    f"Role mismatch: requested '{req_role}' does not match resolved profile '{profile.id}'"
                )

    # Resolve industry profile from immutable snapshot or ingest from published C01 tables
    async def _resolve_industry_snapshot(
        self,
        session: AsyncSession,
        request: AnalysisCreateRequest,
    ) -> IndustryProfile:
        if request.industry_profile_id is not None:
            existing = await self.readiness_repo.get_industry_snapshot_by_id(
                session, request.industry_profile_id
            )
            if existing is None:
                existing = await self.readiness_repo.get_industry_snapshot_by_source_profile_id(
                    session, request.industry_profile_id
                )
            if existing is not None:
                live_hdr = await self.c01_repo.get_profile_header(
                    session, existing.source_profile_id, published_only=False
                )
                if live_hdr is None or not is_c01_profile_eligible(live_hdr):
                    raise ProfileNotFoundError(
                        f"Industry profile '{request.industry_profile_id}' is archived or no longer eligible in C01 and cannot be used for a new analysis",
                        profile_type="industry_profile",
                        identifier=str(request.industry_profile_id),
                    )
                self._validate_resolved_industry_profile(existing, request)
                return existing

            bundle = await self.c01_repo.get_profile_bundle_by_id(
                session, request.industry_profile_id, published_only=True
            )
            if bundle is None or not is_c01_profile_eligible(bundle.header):
                raise ProfileNotFoundError(
                    f"Industry profile '{request.industry_profile_id}' not found in eligible published C01 profiles",
                    profile_type="industry_profile",
                    identifier=str(request.industry_profile_id),
                )
            ingestion = await self.readiness_repo.ingest_industry_profile_snapshot(
                session, bundle
            )
            assert ingestion.snapshot is not None
            self._validate_resolved_industry_profile(ingestion.snapshot, request)
            return ingestion.snapshot

        if request.role_id is None:
            raise ProfileNotFoundError(
                "Ambiguous industry selection: specify industry_profile_id or role_id",
                profile_type="industry_profile",
            )

        target = request.role_id.strip()
        req_level = request.career_level.strip().upper() if request.career_level else None
        req_domain = request.domain_id.strip() if request.domain_id else None
        req_type = request.target_type.strip().upper() if request.target_type else None
        parsed_uuid = None
        try:
            parsed_uuid = uuid.UUID(target)
        except ValueError:
            parsed_uuid = None

        headers = []
        if parsed_uuid is not None:
            if req_type != "VACANCY":
                headers = await self.c01_repo.list_published_profiles(
                    session,
                    candidate_role_id=parsed_uuid,
                    career_level=req_level,
                    domain_id=req_domain,
                    profile_type=req_type,
                    eligible_only=True,
                    limit=1,
                )
            if not headers and req_type != "ROLE":
                headers = await self.c01_repo.list_published_profiles(
                    session,
                    vacancy_id=parsed_uuid,
                    domain_id=req_domain,
                    profile_type="VACANCY",
                    eligible_only=True,
                    limit=1,
                )
        else:
            headers = await self.c01_repo.list_published_profiles(
                session,
                role_id=target,
                career_level=req_level,
                domain_id=req_domain,
                profile_type=req_type,
                eligible_only=True,
                limit=1,
            )

        if not headers:
            raise ProfileNotFoundError(
                f"No published C01 industry profile found for target '{target}'",
                profile_type="industry_profile",
                identifier=target,
            )

        bundle = await self.c01_repo.get_profile_bundle_by_id(
            session, headers[0].profile_id, published_only=True
        )
        if bundle is None or not is_c01_profile_eligible(bundle.header):
            raise ProfileNotFoundError(
                f"Published C01 industry profile '{headers[0].profile_id}' could not be loaded",
                profile_type="industry_profile",
                identifier=str(headers[0].profile_id),
            )
        ingestion = await self.readiness_repo.ingest_industry_profile_snapshot(
            session, bundle
        )
        assert ingestion.snapshot is not None
        self._validate_resolved_industry_profile(ingestion.snapshot, request)
        return ingestion.snapshot

    # Load verified SSKS aliases and relationships directly from live authoritative schema
    async def _load_ssks_knowledge(
        self,
        session: AsyncSession,
        industry_profile: IndustryProfile,
        user_profile: UserSkillProfile,
    ) -> tuple[list[AliasInput], list[RelationshipInput], str]:
        queried_at = datetime.now(UTC)
        alias_records = await self.ssks_repo.get_verified_aliases(session)

        involved_skill_ids: set[str] = {
            r.skill_id.strip()
            for r in industry_profile.requirements
            if r.skill_id and r.skill_id.strip()
        }
        involved_skill_ids.update(
            s.skill_id.strip()
            for s in user_profile.skills
            if s.skill_id and s.skill_id.strip()
        )
        # Include canonical IDs reachable via student alias terms so alias-plus-relationship chains resolve
        alias_norm_map = {a.normalized_alias.strip().lower(): a.skill_id for a in alias_records}
        for s in user_profile.skills:
            terms = [s.primary_observed_term, s.standard_name, *(s.observed_terms or [])]
            for term in terms:
                if term:
                    mapped_id = alias_norm_map.get(term.strip().lower())
                    if mapped_id:
                        involved_skill_ids.add(mapped_id)

        rel_records = (
            await self.ssks_repo.get_verified_relationships(
                session, skill_ids=sorted(involved_skill_ids)
            )
            if involved_skill_ids
            else []
        )

        aliases = [
            AliasInput(
                alias_id=str(a.alias_id),
                skill_id=a.skill_id,
                alias_text=a.alias_text,
                normalized_alias=a.normalized_alias,
                verification_status=a.verification_status,
            )
            for a in alias_records
        ]
        relationships = [
            RelationshipInput(
                relationship_id=str(r.relationship_id),
                source_skill_id=r.source_skill_id,
                target_skill_id=r.target_skill_id,
                relationship_type=r.relationship_type,
                verification_status=r.verification_status,
                evidence_note=r.evidence_note,
            )
            for r in rel_records
        ]
        provenance_version = _build_ssks_provenance_descriptor(
            alias_records, rel_records, queried_at
        )
        return aliases, relationships, provenance_version

    # Orchestrate the complete C03 Career Readiness Analysis Pipeline
    async def run_analysis(
        self,
        session: AsyncSession,
        request: AnalysisCreateRequest,
        background_tasks: Any | None = None,
        enable_candidate_discovery: bool = True,
    ) -> tuple[Analysis, dict[str, Any]]:
        primary_method = _normalize_matching_method(request.matching_method)

        # 1. Load and validate persisted scoring & discovery configuration
        runtime_config = await self.settings_service.load_runtime_config(session)
        effective_scoring_version = (
            runtime_config.config_version
            if request.scoring_config_version == "1.0"
            else request.scoring_config_version
        )

        # 2. Resolve or create immutable student and industry snapshots
        user_profile = await self._resolve_student_snapshot(session, request)
        industry_profile = await self._resolve_industry_snapshot(session, request)

        # 3. Load verified aliases and relationships directly from SSKS
        aliases, relationships, ssks_knowledge_version = await self._load_ssks_knowledge(
            session=session,
            industry_profile=industry_profile,
            user_profile=user_profile,
        )

        # 4. Create persistent analysis record in PENDING status
        analysis_id = uuid.uuid4()
        start_time = datetime.now(UTC)
        analysis = Analysis(
            analysis_id=analysis_id,
            user_id=user_profile.user_id,
            user_skill_profile_id=user_profile.id,
            industry_profile_id=industry_profile.id,
            ssks_knowledge_version=ssks_knowledge_version,
            matching_method=primary_method,
            scoring_config_version=effective_scoring_version,
            status=AnalysisStatus.PENDING.value,
            readiness_percentage=None,
            total_demand_weight=None,
            started_at=start_time,
        )
        session.add(analysis)
        await session.commit()

        try:
            # Transition PENDING -> PROCESSING (v1.2 lifecycle)
            transition_res = await session.execute(
                update(Analysis)
                .where(
                    Analysis.analysis_id == analysis_id,
                    Analysis.status == AnalysisStatus.PENDING.value,
                )
                .values(status=AnalysisStatus.PROCESSING.value)
                .execution_options(synchronize_session=False)
            )
            if getattr(transition_res, "rowcount", 1) == 0:
                raise RuntimeError(
                    f"Analysis {analysis_id} could not transition from PENDING to PROCESSING"
                )
            await session.commit()
            analysis = (
                await session.execute(
                    select(Analysis)
                    .where(Analysis.analysis_id == analysis_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()

            # 4. Validate immutable snapshot inputs before algorithm execution
            validate_industry_profile(industry_profile)
            validate_user_skill_profile(user_profile)

            # 5. Select ROLE core requirements (or all requirements for VACANCY) and prepare inputs
            req_skill_ids = [r.skill_id for r in industry_profile.requirements if r.skill_id]
            inactive_skill_ids = await self.ssks_repo.get_inactive_skill_ids(
                session, skill_ids=req_skill_ids
            )
            selection_result = select_analysis_requirements(
                industry_profile.requirements,
                profile_type=industry_profile.profile_type,
                inactive_skill_ids=inactive_skill_ids,
            )

            req_inputs = [
                RequirementInput(
                    requirement_id=r.id,
                    skill_id=r.skill_id,
                    standard_name=r.standard_name,
                    mapping_status=r.mapping_status,
                    required_proficiency=r.required_proficiency_level,
                    demand_weight=float(r.demand_weight),
                    required_proficiency_score=(
                        float(r.required_proficiency_score)
                        if r.required_proficiency_score is not None
                        else None
                    ),
                )
                for r in selection_result.core_requirements
            ]

            stu_inputs = [
                StudentSkillInput(
                    skill_record_id=s.id,
                    skill_id=s.skill_id,
                    standard_name=s.standard_name,
                    primary_observed_term=s.primary_observed_term or "",
                    observed_terms=list(s.observed_terms or []),
                    mapping_status=s.mapping_status,
                    proficiency_level=s.proficiency_level,
                    evidence_confidence=(
                        float(s.evidence_confidence)
                        if s.evidence_confidence is not None
                        else None
                    ),
                    proficiency_score=(
                        float(s.proficiency_score)
                        if s.proficiency_score is not None
                        else None
                    ),
                )
                for s in user_profile.skills
            ]

            req_scoring_data = [
                {
                    "id": r.id,
                    "demand_weight": float(r.demand_weight),
                    "required_proficiency": (
                        float(r.required_proficiency_score)
                        if r.required_proficiency_score is not None
                        else None
                    ),
                    "required_proficiency_level": r.required_proficiency_level,
                    "skill_id": r.skill_id,
                    "standard_name": r.standard_name,
                    "mapping_status": r.mapping_status,
                }
                for r in selection_result.core_requirements
            ]
            stu_scoring_data = [
                {
                    "id": s.id,
                    "student_proficiency": (
                        float(s.proficiency_score)
                        if s.proficiency_score is not None
                        else None
                    ),
                    "evidence_confidence": (
                        float(s.evidence_confidence)
                        if s.evidence_confidence is not None
                        else None
                    ),
                    "proficiency_source": s.proficiency_source,
                }
                for s in user_profile.skills
            ]

            # Step 1: Dual matching & Phase 3A scoring
            baseline_policy = MatchingPolicy(
                method=MatchingMethod.EXACT_BASELINE,
                version=effective_scoring_version,
                exact_credit=runtime_config.exact_credit,
                equivalent_credit=runtime_config.equivalent_credit,
                partial_coefficients=runtime_config.to_partial_coefficients(),
            )
            baseline_matching_results = match_skills(
                req_inputs,
                stu_inputs,
                aliases=aliases,
                relationships=relationships,
                policy=baseline_policy,
            )
            baseline_readiness = score_readiness(
                requirements=req_scoring_data,
                matching_results=baseline_matching_results,
                student_skills=stu_scoring_data,
                matching_method=MatchingMethod.EXACT_BASELINE.value,
                scoring_version=effective_scoring_version,
            )

            rel_policy = MatchingPolicy(
                method=MatchingMethod.RELATIONSHIP_AWARE,
                version=effective_scoring_version,
                exact_credit=runtime_config.exact_credit,
                equivalent_credit=runtime_config.equivalent_credit,
                partial_coefficients=runtime_config.to_partial_coefficients(),
            )
            rel_matching_results = match_skills(
                req_inputs,
                stu_inputs,
                aliases=aliases,
                relationships=relationships,
                policy=rel_policy,
            )

            if primary_method == MatchingMethod.EXACT_BASELINE.value:
                matching_results = baseline_matching_results
                overall_readiness = baseline_readiness
            else:
                matching_results = rel_matching_results
                overall_readiness = score_readiness(
                    requirements=req_scoring_data,
                    matching_results=matching_results,
                    student_skills=stu_scoring_data,
                    matching_method=MatchingMethod.RELATIONSHIP_AWARE.value,
                    scoring_version=effective_scoring_version,
                )

            matching_by_req_id = {
                str(m.industry_requirement_id): m for m in matching_results
            }
            student_skill_by_id = {str(s.id): s for s in user_profile.skills}

            # Step 2: Skill Gaps & Priorities
            skill_gaps = calculate_skill_gaps(overall_readiness.requirement_results)
            gaps_by_req_id = {str(g.industry_requirement_id): g for g in skill_gaps}
            readiness_by_req_id = {
                str(r.industry_requirement_id): r
                for r in overall_readiness.requirement_results
            }

            priorities = calculate_learning_priorities(
                skill_gaps, include_covered=False
            )

            # Step 3: C04 & Baseline Payload Assembly (normalized 0-1 C04 readinessScore)
            role_title = (
                industry_profile.primary_observed_title
                or industry_profile.role_id
                or "Target Industry Role"
            )
            resolved_role_id = (
                industry_profile.role_id
                or (
                    str(industry_profile.candidate_role_id)
                    if industry_profile.candidate_role_id
                    else None
                )
                or (
                    str(industry_profile.vacancy_id)
                    if industry_profile.vacancy_id
                    else None
                )
                or str(industry_profile.id)
            )
            c04_skill_evidence_by_req_id: dict[str, dict[str, Any]] = {}
            for p in priorities:
                req_key = str(p.industry_requirement_id)
                match_res = matching_by_req_id.get(req_key)
                readiness_item = readiness_by_req_id.get(req_key)
                matched_stu = (
                    student_skill_by_id.get(str(match_res.selected_student_skill_id))
                    if match_res and match_res.selected_student_skill_id
                    else None
                )
                c04_skill_evidence_by_req_id[req_key] = {
                    "currentProficiencyLevel": (
                        matched_stu.proficiency_level
                        if matched_stu is not None
                        else None
                    ),
                    "evidenceSource": (
                        matched_stu.proficiency_source
                        if matched_stu is not None
                        else None
                    ),
                    "confidence": (
                        float(readiness_item.evidence_confidence)
                        if matched_stu is not None
                        and readiness_item is not None
                        and readiness_item.evidence_confidence is not None
                        else (
                            float(matched_stu.evidence_confidence)
                            if matched_stu is not None
                            and matched_stu.evidence_confidence is not None
                            else None
                        )
                    ),
                }

            c04_payload = format_c04_payload(
                priority_skills=priorities,
                role_name=role_title,
                readiness_percentage=overall_readiness.overall_readiness,
                analysis_id=analysis.analysis_id,
                user_id=user_profile.user_id,
                role_id=resolved_role_id,
                analysis_type=industry_profile.profile_type,
                vacancy_id=industry_profile.vacancy_id,
                career_level=industry_profile.career_level,
                industry_profile_id=industry_profile.id,
                user_skill_profile_id=user_profile.id,
                profile_version_id=user_profile.profile_version,
                industry_profile_version=industry_profile.profile_version,
                scoring_config_version=effective_scoring_version,
                skill_evidence_by_req_id=c04_skill_evidence_by_req_id,
                include_extended=True,
            )
            c04_payload["baselineReadinessScore"] = percentage_to_unit_readiness_score(
                baseline_readiness.overall_readiness
            )

            baseline_gaps = calculate_skill_gaps(baseline_readiness.requirement_results)
            baseline_priorities = calculate_learning_priorities(
                baseline_gaps, include_covered=False
            )
            baseline_payload = format_c04_payload(
                priority_skills=baseline_priorities,
                role_name=role_title,
                readiness_percentage=baseline_readiness.overall_readiness,
                analysis_id=analysis.analysis_id,
                user_id=user_profile.user_id,
                role_id=resolved_role_id,
            )

            # Build per-requirement skill results aligned to v1.2 columns & constraints
            skill_result_rows: list[AnalysisSkillResult] = []
            match_provenance_by_req_id: dict[str, dict[str, Any]] = {}
            for req in industry_profile.requirements:
                req_str_id = str(req.id)
                match_res = matching_by_req_id.get(req_str_id)
                gap_res = gaps_by_req_id.get(req_str_id)
                readiness_item = readiness_by_req_id.get(req_str_id)

                matched_stu = None
                matched_stu_id = None
                if match_res and match_res.selected_student_skill_id:
                    matched_stu = student_skill_by_id.get(
                        str(match_res.selected_student_skill_id)
                    )
                    if matched_stu is not None:
                        matched_stu_id = matched_stu.id

                effective_result_status = (
                    gap_res.gap_classification
                    if gap_res is not None
                    else (
                        "MISSING"
                        if match_res is not None and match_res.result_status != "UNASSESSED"
                        else "UNASSESSED"
                    )
                )
                effective_match_type = (
                    readiness_item.match_type
                    if readiness_item is not None
                    else (match_res.match_type if match_res else "NONE")
                )

                sr = AnalysisSkillResult(
                    id=uuid.uuid4(),
                    analysis_id=analysis.analysis_id,
                    user_skill_profile_id=user_profile.id,
                    industry_profile_id=industry_profile.id,
                    industry_requirement_id=req.id,
                    user_skill_profile_skill_id=matched_stu_id,
                    match_type=effective_match_type,
                    relationship_id=_to_uuid_or_none(
                        match_res.selected_relationship_id if match_res else None
                    ),
                    relationship_type=(
                        match_res.selected_relationship_type if match_res else None
                    ),
                    relationship_direction=(
                        match_res.relationship_direction if match_res else None
                    ),
                    relationship_coefficient=_to_decimal(
                        match_res.relationship_coefficient if match_res else None, 4
                    ),
                    industry_weight=_to_decimal(req.demand_weight, 4)
                    or Decimal("0.0000"),
                    required_proficiency_score=_to_decimal(
                        req.required_proficiency_score, 4
                    ),
                    user_proficiency_score=_to_decimal(
                        matched_stu.proficiency_score if matched_stu is not None else None,
                        4,
                    ),
                    coverage_coefficient=_to_decimal(
                        readiness_item.coverage_credit
                        if readiness_item is not None
                        else (match_res.coverage_credit if match_res else 0.0),
                        4,
                    ),
                    proficiency_alignment=_to_decimal(
                        readiness_item.proficiency_alignment
                        if readiness_item is not None
                        else None,
                        4,
                    ),
                    evidence_confidence=_to_decimal(
                        readiness_item.evidence_confidence
                        if readiness_item is not None
                        else None,
                        4,
                    ),
                    capability_coverage=_to_decimal(
                        readiness_item.capability_coverage
                        if readiness_item is not None
                        else (0.0 if effective_result_status == "UNASSESSED" else None),
                        4,
                    ),
                    readiness_satisfaction=_to_decimal(
                        readiness_item.readiness_satisfaction
                        if readiness_item is not None
                        else (0.0 if effective_result_status == "UNASSESSED" else None),
                        4,
                    ),
                    gap=_to_decimal(
                        gap_res.capability_gap
                        if gap_res is not None
                        else (0.0 if effective_result_status == "UNASSESSED" else None),
                        4,
                    ),
                    weighted_contribution=_to_decimal(
                        readiness_item.weighted_contribution
                        if readiness_item is not None
                        else (0.0 if effective_result_status == "UNASSESSED" else None),
                        4,
                    ),
                    result_status=effective_result_status,
                )
                skill_result_rows.append(sr)
                if match_res is not None:
                    match_provenance_by_req_id[req_str_id] = {
                        "matched_via_alias": match_res.matched_via_alias,
                        "matched_alias_id": match_res.matched_alias_id,
                        "matched_alias_text": match_res.matched_alias_text,
                    }

            # Step 4: Guard non-calculated / all-UNASSESSED analyses before completion
            if (
                not overall_readiness.is_calculated
                or overall_readiness.overall_readiness is None
            ):
                failed_time = datetime.now(UTC)
                failure_code = (overall_readiness.status or "NO_ASSESSABLE_REQUIREMENTS")[
                    :80
                ]
                failure_msg = overall_readiness.explanation
                session.add_all(skill_result_rows)
                await session.flush()
                await session.execute(
                    update(Analysis)
                    .where(
                        Analysis.analysis_id == analysis_id,
                        Analysis.status == AnalysisStatus.PROCESSING.value,
                    )
                    .values(
                        status=AnalysisStatus.FAILED.value,
                        readiness_percentage=None,
                        total_demand_weight=_to_decimal(
                            overall_readiness.total_included_demand_weight, 4
                        ),
                        failure_code=failure_code,
                        failure_message=failure_msg,
                        completed_at=failed_time,
                    )
                    .execution_options(synchronize_session=False)
                )
                await session.commit()
                analysis = (
                    await session.execute(
                        select(Analysis)
                        .where(Analysis.analysis_id == analysis_id)
                        .execution_options(populate_existing=True)
                    )
                ).scalar_one()
                raise UnassessableAnalysisError(
                    failure_msg,
                    analysis=analysis,
                    overall_readiness=overall_readiness,
                    c04_payload=c04_payload,
                )

            # Build priority skill rows
            priority_rows: list[AnalysisPrioritySkill] = []
            for p in priorities:
                priority_rows.append(
                    AnalysisPrioritySkill(
                        id=uuid.uuid4(),
                        analysis_id=analysis.analysis_id,
                        skill_id=p.required_canonical_skill_id,
                        skill_name=p.required_skill_name,
                        priority_rank=p.priority_rank,
                        learning_priority=_to_decimal(p.learning_priority, 4)
                        or Decimal("0.0000"),
                        gap=_to_decimal(p.capability_gap, 4) or Decimal("0.0000"),
                        required_proficiency_level=p.required_proficiency_level,
                    )
                )

            # Persist child results and reports BEFORE transitioning to COMPLETED
            readiness_pct = _to_decimal(overall_readiness.overall_readiness, 2)
            total_weight_dec = _to_decimal(
                overall_readiness.total_included_demand_weight, 4
            )
            complete_time = datetime.now(UTC)
            # Align C04 payload timestamp with the persisted Analysis.completed_at transition
            c04_payload["generatedAt"] = complete_time.isoformat()

            c04_report = AnalysisReport(
                id=uuid.uuid4(),
                analysis_id=analysis.analysis_id,
                report_type="C04_PAYLOAD",
                generation_method="SERIALIZED_PAYLOAD",
                status="GENERATED",
                report_version="1.0",
                report_payload=c04_payload,
            )
            baseline_report = AnalysisReport(
                id=uuid.uuid4(),
                analysis_id=analysis.analysis_id,
                report_type="BASELINE",
                generation_method="RULE_BASED",
                status="GENERATED",
                report_version="exact_baseline_v1.0",
                report_payload=baseline_payload,
            )

            # Evaluate education and experience requirements separately from skill readiness
            edu_assessments = assess_education_requirements(
                industry_profile.education_requirements,
                user_profile.education_records,
            )
            edu_result_rows: list[AnalysisEducationResult] = []
            for edu_res in edu_assessments:
                edu_req_id = _to_uuid_or_none(edu_res.education_requirement_id)
                if edu_req_id is None:
                    continue
                edu_result_rows.append(
                    AnalysisEducationResult(
                        id=uuid.uuid4(),
                        analysis_id=analysis.analysis_id,
                        user_skill_profile_id=user_profile.id,
                        industry_profile_id=industry_profile.id,
                        education_requirement_id=edu_req_id,
                        matched_user_education_id=_to_uuid_or_none(
                            edu_res.matched_user_education_id
                        ),
                        assessment_status=edu_res.assessment_status,
                        qualification_match=edu_res.qualification_match,
                        field_match=edu_res.field_match,
                        completion_match=edu_res.completion_match,
                        assessment_notes=edu_res.assessment_notes,
                    )
                )

            exp_assessments = assess_experience_requirements(
                industry_profile.experience_requirements,
                user_profile.experience_records,
                target_role_id=industry_profile.role_id,
                target_candidate_role_id=industry_profile.candidate_role_id,
                target_role_title=industry_profile.primary_observed_title,
                reference_date=start_time.date(),
            )
            exp_result_rows: list[AnalysisExperienceResult] = []
            exp_evidence_rows: list[AnalysisExperienceEvidence] = []
            exp_evidence_by_result_id: dict[str, list[AnalysisExperienceEvidence]] = {}
            for exp_res in exp_assessments:
                exp_req_id = _to_uuid_or_none(exp_res.experience_requirement_id)
                if exp_req_id is None:
                    continue
                exp_result_id = uuid.uuid4()
                exp_row = AnalysisExperienceResult(
                    id=exp_result_id,
                    analysis_id=analysis.analysis_id,
                    user_skill_profile_id=user_profile.id,
                    industry_profile_id=industry_profile.id,
                    experience_requirement_id=exp_req_id,
                    assessment_status=exp_res.assessment_status,
                    required_months=exp_res.required_months,
                    qualifying_months=exp_res.qualifying_months,
                    experience_type_match=exp_res.experience_type_match,
                    relevance_match=exp_res.relevance_match,
                    assessment_notes=exp_res.assessment_notes,
                )
                exp_result_rows.append(exp_row)
                ev_list: list[AnalysisExperienceEvidence] = []
                for ev in exp_res.evidence:
                    stu_exp_id = _to_uuid_or_none(ev.user_experience_id)
                    if stu_exp_id is None:
                        continue
                    ev_row = AnalysisExperienceEvidence(
                        id=uuid.uuid4(),
                        analysis_experience_result_id=exp_result_id,
                        user_skill_profile_id=user_profile.id,
                        user_experience_id=stu_exp_id,
                        counted_months=ev.counted_months,
                        is_excluded=ev.is_excluded,
                        exclusion_reason=ev.exclusion_reason,
                        relevance_notes=ev.relevance_notes,
                    )
                    ev_list.append(ev_row)
                    exp_evidence_rows.append(ev_row)
                exp_evidence_by_result_id[str(exp_result_id)] = ev_list

            # Pre-generate explanation report without mutating ORM relationship attributes
            req_by_id = {str(r.id): r for r in industry_profile.requirements}
            edu_reqs_by_id = {
                str(e.id): e for e in industry_profile.education_requirements
            }
            user_edus_by_id = {str(e.id): e for e in user_profile.education_records}
            exp_reqs_by_id = {
                str(x.id): x for x in industry_profile.experience_requirements
            }
            user_exps_by_id = {str(x.id): x for x in user_profile.experience_records}

            explanation_response = build_analysis_explanation_report(
                analysis,
                match_provenance_by_req_id=match_provenance_by_req_id,
                industry_profile_override=industry_profile,
                skill_results_override=skill_result_rows,
                priority_skills_override=priority_rows,
                readiness_percentage_override=readiness_pct,
                status_override=AnalysisStatus.COMPLETED.value,
                completed_at_override=complete_time,
                requirements_by_id=req_by_id,
                student_skills_by_id=student_skill_by_id,
                education_results_override=edu_result_rows,
                experience_results_override=exp_result_rows,
                edu_reqs_by_id=edu_reqs_by_id,
                user_edus_by_id=user_edus_by_id,
                exp_reqs_by_id=exp_reqs_by_id,
                user_exps_by_id=user_exps_by_id,
                evidence_by_result_id=exp_evidence_by_result_id,
                selection_result=selection_result,
                questionnaire_responses=request.questionnaire_responses,
            )
            explanation_report = AnalysisReport(
                id=uuid.uuid4(),
                analysis_id=analysis.analysis_id,
                report_type="EXPLANATION",
                generation_method="TEMPLATE",
                status="GENERATED",
                report_version="explanation_v1.2",
                report_payload=explanation_response.model_dump(mode="json"),
            )

            session.add_all(skill_result_rows)
            session.add_all(priority_rows)
            session.add_all(edu_result_rows)
            session.add_all(exp_result_rows)
            session.add_all([c04_report, baseline_report, explanation_report])
            await session.flush()
            if exp_evidence_rows:
                session.add_all(exp_evidence_rows)
                await session.flush()

            finalize_res = await session.execute(
                update(Analysis)
                .where(
                    Analysis.analysis_id == analysis_id,
                    Analysis.status == AnalysisStatus.PROCESSING.value,
                )
                .values(
                    readiness_percentage=readiness_pct,
                    total_demand_weight=total_weight_dec,
                    status=AnalysisStatus.COMPLETED.value,
                    completed_at=complete_time,
                )
                .execution_options(synchronize_session=False)
            )
            if getattr(finalize_res, "rowcount", 1) == 0:
                raise RuntimeError(
                    f"Analysis {analysis_id} could not transition from PROCESSING to COMPLETED"
                )
            await session.commit()

            analysis = (
                await session.execute(
                    select(Analysis)
                    .where(Analysis.analysis_id == analysis_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()

            # Optional non-blocking candidate discovery hook after COMPLETED commit
            if enable_candidate_discovery:
                try:
                    all_req_skill_ids = [
                        r.skill_id.strip()
                        for r in industry_profile.requirements
                        if r.skill_id and r.skill_id.strip()
                    ]
                    all_stu_skill_ids = [
                        s.skill_id.strip()
                        for s in user_profile.skills
                        if s.skill_id and s.skill_id.strip()
                    ]
                    verified_pairs: set[tuple[str, str]] = set()
                    for rel in relationships:
                        if rel.source_skill_id and rel.target_skill_id:
                            verified_pairs.add((rel.source_skill_id, rel.target_skill_id))
                            verified_pairs.add((rel.target_skill_id, rel.source_skill_id))

                    async def _safe_discovery_runner() -> None:
                        try:
                            await self.candidate_discovery_service.run_candidate_discovery(
                                analysis_id=analysis.analysis_id,
                                requirement_skill_ids=all_req_skill_ids,
                                student_skill_ids=all_stu_skill_ids,
                                verified_relationship_pairs=verified_pairs,
                            )
                        except Exception as task_err:  # noqa: BLE001
                            logger.warning(
                                "Candidate discovery background task encountered error: %s",
                                task_err,
                            )

                    if background_tasks is not None and hasattr(
                        background_tasks, "add_task"
                    ):
                        background_tasks.add_task(_safe_discovery_runner)
                    else:
                        asyncio.create_task(_safe_discovery_runner())
                except Exception as disc_err:  # noqa: BLE001
                    logger.warning("Candidate discovery trigger skipped: %s", disc_err)

            return analysis, c04_payload

        except UnassessableAnalysisError:
            raise
        except Exception as exc:
            # Atomic rollback of all uncommitted child rows and failed state transition
            await session.rollback()
            failed_time = datetime.now(UTC)
            clean_error = str(exc)
            err_code = type(exc).__name__[:80]
            await session.execute(
                update(Analysis)
                .where(
                    Analysis.analysis_id == analysis_id,
                    Analysis.status.in_(
                        [AnalysisStatus.PENDING.value, AnalysisStatus.PROCESSING.value]
                    ),
                )
                .values(
                    status=AnalysisStatus.FAILED.value,
                    failure_code=err_code,
                    failure_message=clean_error,
                    completed_at=failed_time,
                )
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            raise

    # Retrieve analysis record along with its child results, snapshot targets, and reports
    async def get_analysis_by_id(
        self,
        session: AsyncSession,
        analysis_id: uuid.UUID,
    ) -> Analysis | None:
        stmt = (
            select(Analysis)
            .options(
                selectinload(Analysis.skill_results).selectinload(
                    AnalysisSkillResult.industry_requirement
                ),
                selectinload(Analysis.skill_results).selectinload(
                    AnalysisSkillResult.user_skill_profile_skill
                ),
                selectinload(Analysis.priority_skills),
                selectinload(Analysis.reports),
                selectinload(Analysis.user_skill_profile),
                selectinload(Analysis.industry_profile),
                selectinload(Analysis.education_results).selectinload(
                    AnalysisEducationResult.education_requirement
                ),
                selectinload(Analysis.education_results).selectinload(
                    AnalysisEducationResult.matched_user_education
                ),
                selectinload(Analysis.experience_results).selectinload(
                    AnalysisExperienceResult.experience_requirement
                ),
                selectinload(Analysis.experience_results)
                .selectinload(AnalysisExperienceResult.evidence)
                .selectinload(AnalysisExperienceEvidence.user_experience),
            )
            .where(Analysis.analysis_id == analysis_id)
        )
        res = await session.execute(stmt)
        return res.scalars().first()

    # Retrieve paginated history of analyses with deterministic sorting and optional filters
    async def list_analyses(
        self,
        session: AsyncSession,
        user_id: uuid.UUID | None = None,
        status: str | None = None,
        role_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Analysis], int]:
        filter_conditions = []
        if user_id is not None:
            user_profile_subquery = select(UserSkillProfile.id).where(
                UserSkillProfile.user_id == user_id
            )
            filter_conditions.append(
                or_(
                    Analysis.user_id == user_id,
                    Analysis.user_skill_profile_id.in_(user_profile_subquery),
                )
            )
        if status is not None:
            filter_conditions.append(Analysis.status == status.strip().upper())

        role_filter_expr = None
        if role_id is not None:
            clean_role = role_id.strip()
            try:
                role_uuid = uuid.UUID(clean_role)
            except ValueError:
                role_uuid = None
            if role_uuid is not None:
                role_filter_expr = or_(
                    IndustryProfile.role_id == clean_role,
                    IndustryProfile.candidate_role_id == role_uuid,
                    IndustryProfile.vacancy_id == role_uuid,
                )
            else:
                role_filter_expr = IndustryProfile.role_id == clean_role

        # Count total matching records
        count_stmt = select(func.count(Analysis.analysis_id))
        if role_filter_expr is not None:
            count_stmt = count_stmt.join(Analysis.industry_profile).where(role_filter_expr)
        if filter_conditions:
            count_stmt = count_stmt.where(*filter_conditions)

        total_res = await session.execute(count_stmt)
        total = total_res.scalar_one()

        # Query paginated analysis records with joined industry profile and reports
        items_stmt = select(Analysis).options(
            selectinload(Analysis.industry_profile),
            selectinload(Analysis.reports),
        )
        if role_filter_expr is not None:
            items_stmt = items_stmt.join(Analysis.industry_profile).where(role_filter_expr)
        if filter_conditions:
            items_stmt = items_stmt.where(*filter_conditions)

        items_stmt = (
            items_stmt.order_by(Analysis.started_at.desc(), Analysis.analysis_id.desc())
            .offset(offset)
            .limit(limit)
        )
        records_res = await session.execute(items_stmt)
        records = list(records_res.scalars().all())

        return records, total

    # Retrieve persisted explanation report or generate deterministically without mutating COMPLETED rows
    async def get_or_generate_explanation_report(
        self,
        session: AsyncSession,
        analysis_id: uuid.UUID,
    ) -> tuple[Analysis | None, AnalysisReportResponse | None]:
        analysis = await self.get_analysis_by_id(session, analysis_id)
        if analysis is None:
            return None, None

        if analysis.status != AnalysisStatus.COMPLETED.value:
            return analysis, None

        for rep in analysis.reports:
            # Skip persisted RAG insight rows so PDF/report retrieval loads the deterministic report
            if (
                rep.report_type == "EXPLANATION"
                and rep.status == "GENERATED"
                and not str(getattr(rep, "report_version", "") or "").startswith("rag:")
            ):
                return analysis, AnalysisReportResponse.model_validate(
                    rep.report_payload
                )

        # Build deterministically from persisted snapshot and child rows without post-COMPLETED INSERT
        return analysis, build_analysis_explanation_report(analysis)
