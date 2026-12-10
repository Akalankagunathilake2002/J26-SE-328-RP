"""Regression tests for deterministic evidence-aware candidate selection and alias tie-breaking."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
from app.algorithms.matching import (
    AliasInput,
    MatchingMethod,
    MatchingPolicy,
    MatchResultStatus,
    MatchType,
    RelationshipInput,
    RelationshipType,
    RequirementInput,
    StudentSkillInput,
    match_skills,
)
from app.algorithms.priorities import calculate_learning_priorities
from app.algorithms.readiness import score_readiness
from app.algorithms.skill_gaps import calculate_skill_gaps
from app.repositories.ssks_repo import SSKSAliasRecord
from app.schemas.analysis import AnalysisCreateRequest
from app.services.analysis_service import AnalysisService

from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)

OOP_REQ_ID = uuid.UUID("dafe23c5-af41-4b27-ab10-3e73cdc90783")
LOW_UUID = uuid.UUID("00000000-0000-4000-8000-000000000001")
MID_UUID = uuid.UUID("55555555-5555-4555-8555-555555555555")
HIGH_UUID = uuid.UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")

OOP_ALIASES = [
    AliasInput(
        alias_id="566921a9-5671-5b1c-aafb-2c99a465ba79",
        skill_id="SK-000257",
        alias_text="OOP",
        normalized_alias="oop",
        verification_status="VERIFIED",
    ),
    AliasInput(
        alias_id="160d770d-0608-5103-a39a-e823ee4e3d9e",
        skill_id="SK-000257",
        alias_text="object oriented programming",
        normalized_alias="object oriented programming",
        verification_status="VERIFIED",
    ),
]


def _make_oop_req(req_prof: float | None = None) -> RequirementInput:
    return RequirementInput(
        requirement_id=OOP_REQ_ID,
        skill_id="SK-000257",
        standard_name="Object-oriented programming",
        mapping_status="VERIFIED",
        required_proficiency="INTERMEDIATE" if req_prof is not None else None,
        demand_weight=0.0769,
        required_proficiency_score=req_prof,
    )


def _run_oop_pipeline(
    *,
    req_prof: float | None,
    stu_inputs: list[StudentSkillInput],
    stu_scoring: list[dict],
):
    matches = match_skills(
        [_make_oop_req(req_prof)],
        stu_inputs,
        aliases=OOP_ALIASES,
        policy=MatchingPolicy(method=MatchingMethod.RELATIONSHIP_AWARE),
    )
    req_scoring = [
        {
            "id": OOP_REQ_ID,
            "demand_weight": 0.0769,
            "required_proficiency": req_prof,
            "required_proficiency_level": "INTERMEDIATE" if req_prof is not None else None,
            "skill_id": "SK-000257",
            "standard_name": "Object-oriented programming",
            "mapping_status": "VERIFIED",
        }
    ]
    overall = score_readiness(
        requirements=req_scoring,
        matching_results=matches,
        student_skills=stu_scoring,
        matching_method=MatchingMethod.RELATIONSHIP_AWARE.value,
        scoring_version="1.0",
    )
    gaps = calculate_skill_gaps(overall.requirement_results)
    prios = calculate_learning_priorities(gaps, include_covered=False)
    return matches[0], overall, gaps[0], prios


@pytest.mark.parametrize(
    ("oop_uuid", "full_uuid"),
    [(HIGH_UUID, LOW_UUID), (LOW_UUID, HIGH_UUID)],
)
def test_01_oop_vs_full_phrase_adversarial_uuid_selects_higher_confidence(
    oop_uuid: uuid.UUID, full_uuid: uuid.UUID
):
    s_oop = StudentSkillInput(
        skill_record_id=oop_uuid,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="ADVANCED",
        evidence_confidence=1.0,
        proficiency_score=0.90,
    )
    s_full = StudentSkillInput(
        skill_record_id=full_uuid,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        observed_terms=["object oriented programming"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=0.50,
        proficiency_score=0.40,
    )
    scoring = [
        {"id": oop_uuid, "student_proficiency": 0.90, "evidence_confidence": 1.0, "proficiency_source": "ASSESSMENT"},
        {"id": full_uuid, "student_proficiency": 0.40, "evidence_confidence": 0.50, "proficiency_source": "SELF_REPORTED"},
    ]

    match_res, overall, gap_res, prios = _run_oop_pipeline(
        req_prof=None, stu_inputs=[s_full, s_oop], stu_scoring=scoring
    )
    assert match_res.selected_student_skill_id == oop_uuid
    assert match_res.matched_skill_name == "OOP"
    assert match_res.matched_via_alias is True
    assert match_res.coverage_credit == 1.0
    assert overall.overall_readiness == pytest.approx(100.0)
    assert gap_res.capability_gap == 0.0
    assert prios == []


def test_02_zero_vs_positive_confidence_selects_positive_confidence():
    s_zero = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        observed_terms=["object oriented programming"],
        mapping_status="UNMAPPED",
        proficiency_level="ADVANCED",
        evidence_confidence=0.0,
        proficiency_score=0.95,
    )
    s_pos = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    scoring = [
        {"id": LOW_UUID, "student_proficiency": 0.95, "evidence_confidence": 0.0, "proficiency_source": "ASSESSMENT"},
        {"id": HIGH_UUID, "student_proficiency": 0.70, "evidence_confidence": 0.80, "proficiency_source": "SELF_REPORTED"},
    ]
    match_res, overall, _, _ = _run_oop_pipeline(
        req_prof=None, stu_inputs=[s_zero, s_pos], stu_scoring=scoring
    )
    assert match_res.selected_student_skill_id == HIGH_UUID
    assert overall.overall_readiness == pytest.approx(80.0)


def test_03_explicit_zero_confidence_ranks_above_missing_confidence():
    s_none = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        observed_terms=["object oriented programming"],
        mapping_status="UNMAPPED",
        proficiency_level="ADVANCED",
        evidence_confidence=None,
        proficiency_score=0.90,
    )
    s_zero = StudentSkillInput(
        skill_record_id=MID_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=0.0,
        proficiency_score=0.40,
    )
    # Between missing and explicit 0.0, explicit 0.0 must win deterministically
    res_zero_vs_none = match_skills(
        [_make_oop_req()], [s_none, s_zero], aliases=OOP_ALIASES
    )[0]
    assert res_zero_vs_none.selected_student_skill_id == MID_UUID

    # Positive 0.50 outranks both explicit 0.0 and missing None
    s_pos = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=0.50,
        proficiency_score=0.40,
    )
    res_all = match_skills(
        [_make_oop_req()], [s_none, s_zero, s_pos], aliases=OOP_ALIASES
    )[0]
    assert res_all.selected_student_skill_id == HIGH_UUID


def test_04_higher_vs_lower_proficiency_score_when_confidence_ties():
    s_low_prof = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        observed_terms=["object oriented programming"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=1.0,
        proficiency_score=0.40,
    )
    s_high_prof = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="ADVANCED",
        evidence_confidence=1.0,
        proficiency_score=0.90,
    )
    scoring = [
        {"id": LOW_UUID, "student_proficiency": 0.40, "evidence_confidence": 1.0, "proficiency_source": "SELF_REPORTED"},
        {"id": HIGH_UUID, "student_proficiency": 0.90, "evidence_confidence": 1.0, "proficiency_source": "ASSESSMENT"},
    ]
    match_res, overall, gap_res, prios = _run_oop_pipeline(
        req_prof=0.80, stu_inputs=[s_low_prof, s_high_prof], stu_scoring=scoring
    )
    assert match_res.selected_student_skill_id == HIGH_UUID
    assert overall.overall_readiness == pytest.approx(100.0)
    assert gap_res.capability_gap == 0.0
    assert prios == []


def test_05_explicit_proficiency_score_including_zero_ranks_above_missing():
    s_missing_prof = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        observed_terms=["object oriented programming"],
        mapping_status="UNMAPPED",
        proficiency_level=None,
        evidence_confidence=1.0,
        proficiency_score=None,
    )
    s_zero_prof = StudentSkillInput(
        skill_record_id=MID_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=1.0,
        proficiency_score=0.0,
    )
    # Explicit 0.0 outranks missing None (prevents Path B fallback from overriding scored evidence)
    res_zero_vs_none = match_skills(
        [_make_oop_req(0.80)], [s_missing_prof, s_zero_prof], aliases=OOP_ALIASES
    )[0]
    assert res_zero_vs_none.selected_student_skill_id == MID_UUID

    s_scored = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        observed_terms=["OOP"],
        mapping_status="UNMAPPED",
        proficiency_level="BEGINNER",
        evidence_confidence=1.0,
        proficiency_score=0.40,
    )
    scoring = [
        {"id": LOW_UUID, "student_proficiency": None, "evidence_confidence": 1.0, "proficiency_source": "NOT_ASSESSED"},
        {"id": HIGH_UUID, "student_proficiency": 0.40, "evidence_confidence": 1.0, "proficiency_source": "SELF_REPORTED"},
    ]
    match_res, overall, _, _ = _run_oop_pipeline(
        req_prof=0.80, stu_inputs=[s_missing_prof, s_scored], stu_scoring=scoring
    )
    assert match_res.selected_student_skill_id == HIGH_UUID
    assert overall.requirement_results[0].proficiency_alignment == pytest.approx(0.50)


def test_06_proficiency_level_fallback_ranking_when_scores_tie():
    candidates = [
        StudentSkillInput(
            skill_record_id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
            skill_id=None,
            standard_name="OOP",
            primary_observed_term="OOP",
            mapping_status="UNMAPPED",
            proficiency_level=None,
            evidence_confidence=0.8,
            proficiency_score=None,
        ),
        StudentSkillInput(
            skill_record_id=uuid.UUID("00000000-0000-4000-8000-000000000002"),
            skill_id=None,
            standard_name="OOP",
            primary_observed_term="OOP",
            mapping_status="UNMAPPED",
            proficiency_level="BEGINNER",
            evidence_confidence=0.8,
            proficiency_score=None,
        ),
        StudentSkillInput(
            skill_record_id=uuid.UUID("00000000-0000-4000-8000-000000000003"),
            skill_id=None,
            standard_name="OOP",
            primary_observed_term="OOP",
            mapping_status="UNMAPPED",
            proficiency_level="INTERMEDIATE",
            evidence_confidence=0.8,
            proficiency_score=None,
        ),
        StudentSkillInput(
            skill_record_id=uuid.UUID("00000000-0000-4000-8000-000000000004"),
            skill_id=None,
            standard_name="OOP",
            primary_observed_term="OOP",
            mapping_status="UNMAPPED",
            proficiency_level="ADVANCED",
            evidence_confidence=0.8,
            proficiency_score=None,
        ),
    ]
    res_adv = match_skills([_make_oop_req()], candidates, aliases=OOP_ALIASES)[0]
    assert res_adv.selected_student_skill_id == candidates[3].skill_record_id

    res_int = match_skills([_make_oop_req()], candidates[:3], aliases=OOP_ALIASES)[0]
    assert res_int.selected_student_skill_id == candidates[2].skill_record_id

    res_beg = match_skills([_make_oop_req()], candidates[:2], aliases=OOP_ALIASES)[0]
    assert res_beg.selected_student_skill_id == candidates[1].skill_record_id


def test_07_equal_coefficient_partial_relationship_candidates_pick_stronger_evidence():
    req = RequirementInput(
        requirement_id=uuid.uuid4(),
        skill_id="SK-000458",
        standard_name="JavaScript",
        mapping_status="VERIFIED",
    )
    s_weak_rel = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id="SK-001606",
        standard_name="React",
        evidence_confidence=0.25,
        proficiency_score=0.40,
    )
    s_strong_rel = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id="SK-001649",
        standard_name="Vue.js",
        evidence_confidence=0.95,
        proficiency_score=0.85,
    )
    rel_weak = RelationshipInput(
        relationship_id="REL-AAA",  # Earlier ASCII order than REL-ZZZ
        source_skill_id="SK-001606",
        target_skill_id="SK-000458",
        relationship_type=RelationshipType.NARROWER_THAN.value,
        verification_status="VERIFIED",
    )
    rel_strong = RelationshipInput(
        relationship_id="REL-ZZZ",
        source_skill_id="SK-001649",
        target_skill_id="SK-000458",
        relationship_type=RelationshipType.NARROWER_THAN.value,
        verification_status="VERIFIED",
    )
    policy = MatchingPolicy(
        method=MatchingMethod.RELATIONSHIP_AWARE,
        partial_coefficients={("NARROWER_THAN", "STUDENT_IS_SOURCE"): 0.75},
    )
    res = match_skills(
        [req],
        [s_weak_rel, s_strong_rel],
        relationships=[rel_weak, rel_strong],
        policy=policy,
    )[0]
    assert res.selected_student_skill_id == HIGH_UUID
    assert res.selected_relationship_id == "REL-ZZZ"
    assert res.coverage_credit == 0.75


def test_08_cross_ingestion_uuid_determinism_on_tied_aliases():
    # Two fresh ingestions flip UUID ordering, yet normalized skill name keeps winner deterministic
    s1_run1 = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    s2_run1 = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )

    s1_run2 = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    s2_run2 = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )

    res1 = match_skills([_make_oop_req()], [s1_run1, s2_run1], aliases=OOP_ALIASES)[0]
    res2 = match_skills([_make_oop_req()], [s1_run2, s2_run2], aliases=OOP_ALIASES)[0]
    assert res1.matched_skill_name == res2.matched_skill_name
    assert res1.matched_skill_name == "object oriented programming"


def test_09_canonical_priority1_still_outranks_higher_confidence_alias_priority2():
    s_canon = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id="SK-000257",
        standard_name="Object-oriented programming",
        mapping_status="VERIFIED",
        proficiency_level="BEGINNER",
        evidence_confidence=0.20,
        proficiency_score=0.30,
    )
    s_alias = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        mapping_status="UNMAPPED",
        proficiency_level="ADVANCED",
        evidence_confidence=1.00,
        proficiency_score=0.95,
    )
    res = match_skills([_make_oop_req()], [s_alias, s_canon], aliases=OOP_ALIASES)[0]
    assert res.selected_student_skill_id == HIGH_UUID
    assert res.matched_via_alias is False
    assert res.match_type == MatchType.EXACT.value


def test_10_single_canonical_coverage_without_double_counting():
    s1 = StudentSkillInput(
        skill_record_id=LOW_UUID,
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
        evidence_confidence=1.0,
        proficiency_score=0.90,
    )
    s2 = StudentSkillInput(
        skill_record_id=HIGH_UUID,
        skill_id=None,
        standard_name="object oriented programming",
        primary_observed_term="object oriented programming",
        evidence_confidence=0.50,
        proficiency_score=0.40,
    )
    scoring = [
        {"id": LOW_UUID, "student_proficiency": 0.90, "evidence_confidence": 1.0, "proficiency_source": "ASSESSMENT"},
        {"id": HIGH_UUID, "student_proficiency": 0.40, "evidence_confidence": 0.50, "proficiency_source": "SELF_REPORTED"},
    ]
    match_res, overall, _, _ = _run_oop_pipeline(
        req_prof=None, stu_inputs=[s1, s2], stu_scoring=scoring
    )
    assert match_res.coverage_credit == 1.0
    assert match_res.result_status == MatchResultStatus.MATCHED.value
    assert overall.requirement_results[0].capability_coverage == 1.0
    assert len([d for d in match_res.candidate_diagnostics if d["is_selected"]]) == 1


def test_11_backward_compatibility_for_legacy_callers():
    legacy_pos = StudentSkillInput("S-1", "SK-000257", "Object-oriented programming")
    legacy_kw = StudentSkillInput(
        skill_record_id="S-2",
        skill_id=None,
        standard_name="OOP",
        primary_observed_term="OOP",
    )
    assert legacy_pos.proficiency_level is None
    assert legacy_pos.evidence_confidence is None
    assert legacy_pos.proficiency_score is None

    res = match_skills([_make_oop_req()], [legacy_kw, legacy_pos], aliases=OOP_ALIASES)[0]
    assert res.selected_student_skill_id == "S-1"


def test_12_orchestration_propagates_evidence_and_uncoerced_proficiency_level(
    sync_session,
):
    c01_profile = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-000030",
        requirements=[
            {
                "skill_id": "SK-000257",
                "standard_name": "Object-oriented programming",
                "mapping_status": "VERIFIED",
                "demand_weight": 1.0,
                "required_proficiency_score": None,
                "required_proficiency_level": None,
            }
        ],
    )
    user_id = uuid.uuid4()
    c02_profile = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {
                "standard_name": "object oriented programming",
                "primary_observed_term": "object oriented programming",
                "observed_terms": ["object oriented programming"],
                "mapping_status": "UNMAPPED",
                "evidence_confidence": 0.50,
                "proficiency_score": 0.40,
                "proficiency_level": "BEGINNER",
            },
            {
                "standard_name": "OOP",
                "primary_observed_term": "OOP",
                "observed_terms": ["OOP"],
                "mapping_status": "UNMAPPED",
                "evidence_confidence": 1.00,
                "proficiency_score": None,
                "proficiency_level": None,
                "proficiency_source": "NOT_ASSESSED",
            },
        ],
    )

    ssks_repo = AsyncMock()
    ssks_repo.get_verified_aliases.return_value = [
        SSKSAliasRecord(
            alias_id=uuid.UUID("566921a9-5671-5b1c-aafb-2c99a465ba79"),
            skill_id="SK-000257",
            alias_text="OOP",
            normalized_alias="oop",
            source_id=None,
            verification_status="VERIFIED",
        ),
        SSKSAliasRecord(
            alias_id=uuid.UUID("160d770d-0608-5103-a39a-e823ee4e3d9e"),
            skill_id="SK-000257",
            alias_text="object oriented programming",
            normalized_alias="object oriented programming",
            source_id=None,
            verification_status="VERIFIED",
        ),
    ]
    ssks_repo.get_verified_relationships.return_value = []

    service = AnalysisService(ssks_repo=ssks_repo)
    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_skill_profile_id=c02_profile.id,
        industry_profile_id=c01_profile.id,
        matching_method="RELATIONSHIP_AWARE",
    )

    analysis, payload = run_coro(
        service.run_analysis(
            async_session, req, enable_candidate_discovery=False
        )
    )
    assert float(analysis.readiness_percentage) == pytest.approx(100.0)
    assert payload["readinessScore"] == pytest.approx(1.0)
    sr = analysis.skill_results[0]
    assert float(sr.evidence_confidence) == pytest.approx(1.0)
    assert sr.user_skill_profile_skill.standard_name == "OOP"
    assert sr.user_skill_profile_skill.proficiency_level is None
