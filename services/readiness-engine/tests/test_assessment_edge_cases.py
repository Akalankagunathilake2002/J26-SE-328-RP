"""Validation tests covering matching exclusions, unassessed edge cases, education/experience checks, and analysis lifecycle."""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock

import pytest
from app.algorithms.education import (
    EducationAssessmentStatus,
    EducationRequirementInput,
    StudentEducationInput,
    assess_education_requirements,
    parse_slqf_level,
)
from app.algorithms.experience import (
    ExperienceAssessmentStatus,
    ExperienceRequirementInput,
    StudentExperienceInput,
    assess_experience_requirements,
)
from app.algorithms.matching import (
    AliasInput,
    MatchingPolicy,
    MatchType,
    RelationshipInput,
    RequirementInput,
    StudentSkillInput,
    build_relationship_index,
    evaluate_relationship_eligibility,
    match_skills,
)
from app.algorithms.readiness import ScoringStatus
from app.schemas.analysis import AnalysisCreateRequest
from app.services.analysis_service import AnalysisService, UnassessableAnalysisError

from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)

# ---------------------------------------------------------------------------
# Section 6: Regression tests for the 3 fixed Phase 6C.3 findings
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("excluded_type", ["RELATED_TO", "PREREQUISITE_OF", "NO_RELATION", "INSUFFICIENT_EVIDENCE"])
def test_finding1_matching_policy_rejects_all_non_coverage_relationship_types(excluded_type: str):
    with pytest.raises(ValueError, match="cannot award direct readiness coverage"):
        MatchingPolicy(partial_coefficients={(excluded_type, "STUDENT_IS_SOURCE"): 0.5})

    rel = RelationshipInput(
        relationship_id="REL-X",
        source_skill_id="SK-STU",
        target_skill_id="SK-REQ",
        relationship_type=excluded_type,
        verification_status="VERIFIED",
    )
    eligible, credit, _, reason = evaluate_relationship_eligibility(
        rel=rel,
        student_canonical_id="SK-STU",
        required_canonical_id="SK-REQ",
        policy=MatchingPolicy(),
    )
    assert eligible is False
    assert credit == 0.0
    assert "no direct readiness coverage" in reason


def test_finding2_build_relationship_index_does_not_duplicate_self_loops():
    self_rel = RelationshipInput(
        relationship_id="REL-SELF",
        source_skill_id="SK-100",
        target_skill_id="SK-100",
        relationship_type="RELATED_TO",
        verification_status="VERIFIED",
    )
    index = build_relationship_index([self_rel])
    assert len(index["SK-100"]) == 1


def test_finding3_alias_resolved_partial_candidate_respects_overlap_penalty():
    # Requirement 1 needs Frontend Frameworks; Requirement 2 needs React (exact).
    # Student holds alias 'ReactJS' -> SK-REACT (overlaps Req 2!) AND SK-VUE (non-overlapping).
    # Both have NARROWER_THAN 0.75 to Frontend Frameworks and equal confidence/proficiency.
    # Because 'ReactJS' resolves to SK-REACT (present in other_exact_skills), SK-VUE must win Req 1!
    req_fw = RequirementInput("REQ-FW", "SK-FW", "Frontend Frameworks", "VERIFIED", demand_weight=0.5)
    req_react = RequirementInput("REQ-REACT", "SK-REACT", "React", "VERIFIED", demand_weight=0.5)

    stu_react_alias = StudentSkillInput(
        skill_record_id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
        skill_id=None,
        standard_name="AngularJS-like Alias ReactJS",  # Sorts alphabetically before 'Vue.js'
        primary_observed_term="ReactJS",
        mapping_status="UNMAPPED",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    stu_vue = StudentSkillInput(
        skill_record_id=uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff"),
        skill_id="SK-VUE",
        standard_name="Vue.js",
        mapping_status="VERIFIED",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    aliases = [
        AliasInput("AL-REACT", "SK-REACT", "ReactJS", "reactjs", "VERIFIED"),
    ]
    rels = [
        RelationshipInput("REL-1", "SK-REACT", "SK-FW", "NARROWER_THAN", "VERIFIED"),
        RelationshipInput("REL-2", "SK-VUE", "SK-FW", "NARROWER_THAN", "VERIFIED"),
    ]
    results = {
        r.industry_requirement_id: r
        for r in match_skills(
            [req_fw, req_react],
            [stu_react_alias, stu_vue],
            aliases=aliases,
            relationships=rels,
        )
    }
    assert results["REQ-REACT"].match_type == MatchType.EXACT.value
    assert results["REQ-REACT"].selected_student_skill_id == stu_react_alias.skill_record_id
    assert results["REQ-FW"].selected_student_skill_id == stu_vue.skill_record_id
    assert results["REQ-FW"].coverage_credit == pytest.approx(0.75)


# ---------------------------------------------------------------------------
# Phase 6C: Zero-assessable guard + Education & Experience edge completeness
# ---------------------------------------------------------------------------


def test_zero_assessable_role_returns_unavailable_score_and_blocks_422(sync_session):
    c01_profile = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-000031",
        requirements=[
            {
                "skill_id": None,
                "standard_name": "Proprietary Internal Framework",
                "mapping_status": "CANDIDATE",
                "demand_weight": 0.6,
                "required_proficiency_score": None,
                "required_proficiency_level": None,
            }
        ],
    )
    c02_profile = create_v1_2_user_profile(
        sync_session,
        user_id=uuid.uuid4(),
        skills=[{"skill_id": "SK-000705", "standard_name": "REST APIs", "mapping_status": "VERIFIED"}],
    )
    ssks_repo = AsyncMock()
    ssks_repo.get_verified_aliases.return_value = []
    ssks_repo.get_verified_relationships.return_value = []

    service = AnalysisService(ssks_repo=ssks_repo)
    req = AnalysisCreateRequest(
        user_skill_profile_id=c02_profile.id,
        industry_profile_id=c01_profile.id,
    )
    with pytest.raises(UnassessableAnalysisError) as exc_info:
        run_coro(
            service.run_analysis(
                SyncSqliteAsyncSession(sync_session), req, enable_candidate_discovery=False
            )
        )
    assert exc_info.value.overall_readiness.status == ScoringStatus.NO_ASSESSABLE_REQUIREMENTS.value
    assert exc_info.value.overall_readiness.overall_readiness is None
    assert exc_info.value.analysis.readiness_percentage is None
    assert exc_info.value.analysis.status == "FAILED"


def test_education_slqf_equivalence_typo_and_in_progress_matrix():
    assert parse_slqf_level("SLFQ-6") == 6
    assert parse_slqf_level("SLQF_5") == 5
    reqs = [
        EducationRequirementInput("EDU-1", "SLQF_5", ("Computer Science",), "COMPLETED", True),
        EducationRequirementInput("EDU-2", "SLQF_6", ("Data Science",), "COMPLETED", False),
    ]
    stus = [
        StudentEducationInput("S-E1", "SLFQ-5", "BSc Computer Science", "IN_PROGRESS"),
        StudentEducationInput("S-E2", "SLQF_6", "History", "NOT_COMPLETED"),
    ]
    res = assess_education_requirements(reqs, stus)
    # IN_PROGRESS vs COMPLETED must yield PARTIAL_OR_IN_PROGRESS (never NOT_MET false failure)
    assert res[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert res[0].qualification_match is True
    assert res[0].field_match is True
    assert res[0].completion_match is False
    # NOT_COMPLETED yields NOT_MET
    assert res[1].assessment_status == EducationAssessmentStatus.NOT_MET

    unavailable = assess_education_requirements(reqs[:1], [])
    assert unavailable[0].assessment_status == EducationAssessmentStatus.STUDENT_DATA_UNAVAILABLE


def test_experience_sub_month_overlap_relevance_and_cutoff():
    req = ExperienceRequirementInput(
        experience_requirement_id="EXP-1",
        minimum_years=1.0,
        relevant_experience_required=True,
        accepted_experience_types=("FULL_TIME_EMPLOYMENT", "INTERNSHIP"),
    )
    exps = [
        # Sub-month span (10 days -> 0 months)
        StudentExperienceInput(
            "E-SUB",
            "Software Engineer",
            "INTERNSHIP",
            role_id="RL-000030",
            mapping_status="VERIFIED",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 1, 10),
        ),
        # Excluded experience type (VOLUNTEERING)
        StudentExperienceInput(
            "E-TYPE",
            "Software Engineer",
            "VOLUNTEERING",
            role_id="RL-000030",
            mapping_status="VERIFIED",
            start_date=date(2023, 1, 1),
            end_date=date(2024, 1, 1),
        ),
        # Non-relevant role
        StudentExperienceInput(
            "E-REL",
            "Accountant",
            "FULL_TIME_EMPLOYMENT",
            role_id="RL-OTHER",
            mapping_status="VERIFIED",
            start_date=date(2022, 1, 1),
            end_date=date(2024, 1, 1),
        ),
        # Current role bounded by cutoff_date (2025-07-01 .. 2026-07-01 -> 12 months)
        StudentExperienceInput(
            "E-CUR",
            "Software Engineer",
            "FULL_TIME_EMPLOYMENT",
            role_id="RL-000030",
            mapping_status="VERIFIED",
            start_date=date(2025, 7, 1),
            end_date=None,
            is_current=True,
        ),
    ]
    res = assess_experience_requirements(
        [req],
        exps,
        target_role_id="RL-000030",
        reference_date=date(2026, 7, 1),
    )[0]
    assert res.assessment_status == ExperienceAssessmentStatus.MET
    assert res.qualifying_months == 12
    assert sum(e.counted_months for e in res.evidence) == res.qualifying_months
    ev_by_id = {str(e.user_experience_id): e for e in res.evidence}
    assert ev_by_id["E-SUB"].counted_months == 0
    assert ev_by_id["E-TYPE"].is_excluded is True
    assert ev_by_id["E-REL"].is_excluded is True
    assert ev_by_id["E-CUR"].counted_months == 12

    unavail = assess_experience_requirements([req], [])
    assert unavail[0].assessment_status == ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE


# ---------------------------------------------------------------------------
# Phase 6D: Historical snapshot immutability & multi-run reproducibility
# ---------------------------------------------------------------------------


def test_historical_snapshot_immutability_and_reproducibility(sync_session):
    c01_v1 = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-000032",
        requirements=[
            {
                "skill_id": "SK-000705",
                "standard_name": "REST APIs",
                "mapping_status": "VERIFIED",
                "demand_weight": 0.6,
                "required_proficiency_score": None,
                "required_proficiency_level": None,
            },
            {
                "skill_id": "SK-000499",
                "standard_name": "SQL",
                "mapping_status": "VERIFIED",
                "demand_weight": 0.4,
                "required_proficiency_score": None,
                "required_proficiency_level": None,
            },
        ],
    )
    c02_v1 = create_v1_2_user_profile(
        sync_session,
        user_id=uuid.uuid4(),
        skills=[
            {
                "skill_id": "SK-000705",
                "standard_name": "REST APIs",
                "mapping_status": "VERIFIED",
                "evidence_confidence": 0.9,
                "proficiency_score": 0.8,
            }
        ],
    )
    ssks_repo = AsyncMock()
    ssks_repo.get_verified_aliases.return_value = []
    ssks_repo.get_verified_relationships.return_value = []

    service = AnalysisService(ssks_repo=ssks_repo)
    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_skill_profile_id=c02_v1.id,
        industry_profile_id=c01_v1.id,
        matching_method="RELATIONSHIP_AWARE",
    )

    a1, p1 = run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))
    a2, p2 = run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    # Reproducibility check
    assert float(a1.readiness_percentage) == float(a2.readiness_percentage) == pytest.approx(54.0)
    assert p1["readinessScore"] == p2["readinessScore"] == pytest.approx(0.54)
    assert len(a1.skill_results) == len(a2.skill_results) == 2

    # Historical consistency: even if a newer C02 version exists later, Analysis 1 report remains invariant
    _c02_v2 = create_v1_2_user_profile(
        sync_session,
        user_id=c02_v1.user_id,
        skills=[
            {
                "skill_id": "SK-000705",
                "standard_name": "REST APIs",
                "mapping_status": "VERIFIED",
                "evidence_confidence": 1.0,
                "proficiency_score": 1.0,
            },
            {
                "skill_id": "SK-000499",
                "standard_name": "SQL",
                "mapping_status": "VERIFIED",
                "evidence_confidence": 1.0,
                "proficiency_score": 1.0,
            },
        ],
    )
    hist_a1, rep_a1 = run_coro(service.get_or_generate_explanation_report(async_session, a1.analysis_id))
    assert hist_a1 is not None and rep_a1 is not None
    assert float(hist_a1.readiness_percentage) == pytest.approx(54.0)
    assert rep_a1.readinessSummary.readinessScore == pytest.approx(54.0)
    assert rep_a1.readinessSummary.missingCount == 1
