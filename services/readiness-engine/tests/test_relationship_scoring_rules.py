"""Validation tests for relationship directionality, exclusions, coverage coefficients, and readiness score propagation."""

from __future__ import annotations

import uuid

import pytest
from app.algorithms.matching import (
    DEFAULT_PARTIAL_COEFFICIENTS,
    MatchingMethod,
    MatchingPolicy,
    MatchResultStatus,
    MatchType,
    RelationshipDirection,
    RelationshipInput,
    RelationshipType,
    RequirementInput,
    StudentSkillInput,
    match_skills,
)
from app.algorithms.priorities import calculate_learning_priorities, format_c04_payload
from app.algorithms.readiness import score_readiness
from app.algorithms.skill_gaps import calculate_skill_gaps


def _single_flow(
    *,
    req_skill: str,
    stu_skill: str,
    relationships: list[RelationshipInput],
    demand_weight: float = 0.80,
    req_prof: float | None = 0.80,
    stu_prof: float | None = 0.60,
    confidence: float = 0.90,
    extra_students: list[StudentSkillInput] | None = None,
    extra_scoring: list[dict] | None = None,
    method: MatchingMethod = MatchingMethod.RELATIONSHIP_AWARE,
):
    req_id = uuid.UUID("10000000-0000-4000-8000-000000000001")
    stu_id = uuid.UUID("20000000-0000-4000-8000-000000000001")
    req = RequirementInput(
        requirement_id=req_id,
        skill_id=req_skill,
        standard_name=f"Skill {req_skill}",
        mapping_status="VERIFIED",
        required_proficiency="INTERMEDIATE" if req_prof is not None else None,
        demand_weight=demand_weight,
        required_proficiency_score=req_prof,
    )
    stu = StudentSkillInput(
        skill_record_id=stu_id,
        skill_id=stu_skill,
        standard_name=f"Skill {stu_skill}",
        mapping_status="VERIFIED",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=confidence,
        proficiency_score=stu_prof,
    )
    all_students = [stu, *(extra_students or [])]
    matches = match_skills(
        [req],
        all_students,
        relationships=relationships,
        policy=MatchingPolicy(method=method),
    )
    req_scoring = [
        {
            "id": req_id,
            "demand_weight": demand_weight,
            "required_proficiency": req_prof,
            "required_proficiency_level": "INTERMEDIATE" if req_prof is not None else None,
            "skill_id": req_skill,
            "standard_name": f"Skill {req_skill}",
            "mapping_status": "VERIFIED",
        }
    ]
    stu_scoring = [
        {
            "id": stu_id,
            "student_proficiency": stu_prof,
            "evidence_confidence": confidence,
            "proficiency_source": "ASSESSMENT" if stu_prof is not None else "NOT_ASSESSED",
        },
        *(extra_scoring or []),
    ]
    overall = score_readiness(
        requirements=req_scoring,
        matching_results=matches,
        student_skills=stu_scoring,
        matching_method=method.value,
        scoring_version="1.0",
    )
    gaps = calculate_skill_gaps(overall.requirement_results)
    prios = calculate_learning_priorities(gaps, include_covered=False)
    c04 = format_c04_payload(
        priority_skills=prios,
        role_name="Backend Engineer",
        readiness_percentage=overall.overall_readiness,
        analysis_id=uuid.UUID("30000000-0000-4000-8000-000000000001"),
        user_id=uuid.UUID("40000000-0000-4000-8000-000000000001"),
        role_id="RL-000001",
    )
    return matches[0], overall, overall.requirement_results[0], gaps[0], prios, c04


def test_01_policy_defaults_match_approved_coefficients():
    assert DEFAULT_PARTIAL_COEFFICIENTS == {
        ("NARROWER_THAN", "STUDENT_IS_SOURCE"): 0.75,
        ("BROADER_THAN", "STUDENT_IS_TARGET"): 0.75,
        ("PART_OF", "STUDENT_IS_TARGET"): 0.75,
        ("PART_OF", "STUDENT_IS_SOURCE"): 0.50,
    }


@pytest.mark.parametrize(
    ("rel_src", "rel_tgt", "expected_direction"),
    [
        ("SK-STU", "SK-REQ", RelationshipDirection.STUDENT_IS_SOURCE.value),
        ("SK-REQ", "SK-STU", RelationshipDirection.STUDENT_IS_TARGET.value),
    ],
)
def test_02_equivalent_to_both_directions_awards_full_credit_and_flows_math(
    rel_src: str, rel_tgt: str, expected_direction: str
):
    rel = RelationshipInput(
        relationship_id="REL-EQ",
        source_skill_id=rel_src,
        target_skill_id=rel_tgt,
        relationship_type=RelationshipType.EQUIVALENT_TO.value,
        verification_status="VERIFIED",
    )
    m, ov, rr, gap, prios, c04 = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        demand_weight=0.80,
        req_prof=0.80,
        stu_prof=0.60,
        confidence=0.90,
    )
    # Path A math: cov=1.0, alignment=min(1, 0.6/0.8)=0.75, cap_cov=0.75, sat=0.75*0.9=0.675
    assert m.match_type == MatchType.EQUIVALENT.value
    assert m.coverage_credit == 1.0
    assert m.relationship_direction == expected_direction
    assert m.relationship_coefficient == 1.0
    assert rr.proficiency_alignment == pytest.approx(0.75)
    assert rr.capability_coverage == pytest.approx(0.75)
    assert rr.readiness_satisfaction == pytest.approx(0.675)
    assert rr.demand_weight == pytest.approx(0.80)
    assert rr.weighted_contribution == pytest.approx(0.80 * 0.675)
    assert ov.overall_readiness == pytest.approx(67.5)
    assert c04["readinessScore"] == pytest.approx(0.675)
    assert gap.capability_gap == pytest.approx(0.80 * (1.0 - 0.75))
    assert len(prios) == 1
    assert prios[0].learning_priority == pytest.approx(0.80 * 0.20)


@pytest.mark.parametrize(
    ("rel_type", "rel_src", "rel_tgt", "expected_coeff", "expected_dir"),
    [
        # Valid positive directions
        ("NARROWER_THAN", "SK-STU", "SK-REQ", 0.75, "STUDENT_IS_SOURCE"),
        ("BROADER_THAN", "SK-REQ", "SK-STU", 0.75, "STUDENT_IS_TARGET"),
        ("PART_OF", "SK-REQ", "SK-STU", 0.75, "STUDENT_IS_TARGET"),
        ("PART_OF", "SK-STU", "SK-REQ", 0.50, "STUDENT_IS_SOURCE"),
    ],
)
def test_03_valid_directional_partial_relationships_and_single_coefficient_math(
    rel_type: str,
    rel_src: str,
    rel_tgt: str,
    expected_coeff: float,
    expected_dir: str,
):
    rel = RelationshipInput(
        relationship_id="REL-PARTIAL",
        source_skill_id=rel_src,
        target_skill_id=rel_tgt,
        relationship_type=rel_type,
        verification_status="VERIFIED",
    )
    # Path B (req_prof=None) verifies coefficient is applied once: cap_cov = coeff, sat = coeff * conf
    m, ov, rr, gap, prios, c04 = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        demand_weight=0.50,
        req_prof=None,
        stu_prof=0.80,
        confidence=0.80,
    )
    assert m.match_type == MatchType.PARTIAL_RELATIONSHIP.value
    assert m.result_status == MatchResultStatus.PARTIALLY_COVERED.value
    assert m.relationship_direction == expected_dir
    assert m.relationship_coefficient == pytest.approx(expected_coeff)
    assert m.coverage_credit == pytest.approx(expected_coeff)
    assert rr.proficiency_alignment is None
    assert rr.capability_coverage == pytest.approx(expected_coeff)
    assert rr.readiness_satisfaction == pytest.approx(expected_coeff * 0.80)
    assert rr.weighted_contribution == pytest.approx(0.50 * expected_coeff * 0.80)
    assert ov.overall_readiness == pytest.approx(expected_coeff * 0.80 * 100.0)
    assert c04["readinessScore"] == pytest.approx(expected_coeff * 0.80)
    assert gap.capability_gap == pytest.approx(1.0 - expected_coeff)
    assert prios[0].learning_priority == pytest.approx(0.50 * (1.0 - expected_coeff))


@pytest.mark.parametrize(
    ("rel_type", "rel_src", "rel_tgt"),
    [
        ("NARROWER_THAN", "SK-REQ", "SK-STU"),  # inverse: student has broad, req needs narrow
        ("BROADER_THAN", "SK-STU", "SK-REQ"),   # inverse: student is source broad, req is narrow target
    ],
)
def test_04_invalid_inverse_directions_award_zero_credit(
    rel_type: str, rel_src: str, rel_tgt: str
):
    rel = RelationshipInput(
        relationship_id="REL-INV",
        source_skill_id=rel_src,
        target_skill_id=rel_tgt,
        relationship_type=rel_type,
        verification_status="VERIFIED",
    )
    m, ov, rr, gap, prios, c04 = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        req_prof=None,
    )
    assert m.match_type == MatchType.NONE.value
    assert m.result_status == MatchResultStatus.MISSING.value
    assert m.coverage_credit == 0.0
    assert m.relationship_coefficient is None
    assert rr.capability_coverage == 0.0
    assert rr.readiness_satisfaction == 0.0
    assert ov.overall_readiness == 0.0
    assert c04["readinessScore"] == 0.0
    assert gap.capability_gap == 1.0
    assert len(prios) == 1


@pytest.mark.parametrize(
    ("rel_type", "rel_src", "rel_tgt", "verification_status"),
    [
        ("RELATED_TO", "SK-STU", "SK-REQ", "VERIFIED"),
        ("RELATED_TO", "SK-REQ", "SK-STU", "VERIFIED"),
        ("PREREQUISITE_OF", "SK-STU", "SK-REQ", "VERIFIED"),
        ("PREREQUISITE_OF", "SK-REQ", "SK-STU", "VERIFIED"),
        ("NO_RELATION", "SK-STU", "SK-REQ", "VERIFIED"),
        ("NO_RELATION", "SK-REQ", "SK-STU", "VERIFIED"),
        ("INSUFFICIENT_EVIDENCE", "SK-STU", "SK-REQ", "VERIFIED"),
        ("INSUFFICIENT_EVIDENCE", "SK-REQ", "SK-STU", "VERIFIED"),
        ("EQUIVALENT_TO", "SK-STU", "SK-REQ", "UNVERIFIED"),
        ("NARROWER_THAN", "SK-STU", "SK-REQ", "CANDIDATE"),
        ("BROADER_THAN", "SK-REQ", "SK-STU", "REJECTED"),
        ("PART_OF", "SK-REQ", "SK-STU", "UNVERIFIED"),
    ],
)
def test_05_excluded_and_unverified_relationships_never_award_credit(
    rel_type: str, rel_src: str, rel_tgt: str, verification_status: str
):
    rel = RelationshipInput(
        relationship_id="REL-EXCL",
        source_skill_id=rel_src,
        target_skill_id=rel_tgt,
        relationship_type=rel_type,
        verification_status=verification_status,
    )
    m, ov, rr, _, _, c04 = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        req_prof=None,
    )
    assert m.match_type == MatchType.NONE.value
    assert m.result_status == MatchResultStatus.MISSING.value
    assert m.coverage_credit == 0.0
    assert rr.readiness_satisfaction == 0.0
    assert ov.overall_readiness == 0.0
    assert c04["readinessScore"] == 0.0


def test_06_multiple_relationships_between_same_pair_pick_highest_tier_without_summing():
    rels = [
        RelationshipInput("REL-1-REL", "SK-STU", "SK-REQ", "RELATED_TO", "VERIFIED"),
        RelationshipInput("REL-2-PART", "SK-STU", "SK-REQ", "PART_OF", "VERIFIED"),       # 0.50
        RelationshipInput("REL-3-NAR", "SK-STU", "SK-REQ", "NARROWER_THAN", "VERIFIED"),  # 0.75
        RelationshipInput("REL-4-EQ", "SK-STU", "SK-REQ", "EQUIVALENT_TO", "VERIFIED"),   # 1.00
    ]
    m, ov, rr, _, _, _ = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=rels,
        req_prof=None,
        confidence=1.0,
    )
    # Must pick EQUIVALENT_TO (1.00) once, never >1.0
    assert m.selected_relationship_id == "REL-4-EQ"
    assert m.coverage_credit == 1.0
    assert rr.capability_coverage == 1.0
    assert ov.overall_readiness == pytest.approx(100.0)

    # Without EQUIVALENT_TO, NARROWER_THAN (0.75) beats PART_OF (0.50) and RELATED_TO (0.00)
    m2, ov2, rr2, _, _, _ = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=rels[:3],
        req_prof=None,
        confidence=1.0,
    )
    assert m2.selected_relationship_id == "REL-3-NAR"
    assert m2.coverage_credit == pytest.approx(0.75)
    assert rr2.capability_coverage == pytest.approx(0.75)
    assert ov2.overall_readiness == pytest.approx(75.0)


def test_07_multiple_relationship_candidates_equal_coefficients_pick_single_best():
    stu2_id = uuid.UUID("20000000-0000-4000-8000-000000000002")
    stu2 = StudentSkillInput(
        skill_record_id=stu2_id,
        skill_id="SK-STU-2",
        standard_name="Skill STU-2",
        mapping_status="VERIFIED",
        proficiency_level="ADVANCED",
        evidence_confidence=0.95,
        proficiency_score=0.90,
    )
    rels = [
        RelationshipInput("REL-A", "SK-STU", "SK-REQ", "NARROWER_THAN", "VERIFIED"),    # 0.75
        RelationshipInput("REL-B", "SK-REQ", "SK-STU-2", "BROADER_THAN", "VERIFIED"),   # 0.75
    ]
    m, ov, rr, _, _, _ = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=rels,
        req_prof=None,
        confidence=0.40,
        extra_students=[stu2],
        extra_scoring=[
            {"id": stu2_id, "student_proficiency": 0.90, "evidence_confidence": 0.95, "proficiency_source": "ASSESSMENT"}
        ],
    )
    assert m.selected_student_skill_id == stu2_id
    assert m.coverage_credit == pytest.approx(0.75)
    assert rr.capability_coverage == pytest.approx(0.75)
    assert ov.overall_readiness == pytest.approx(0.75 * 0.95 * 100.0)


def test_08_exact_match_beats_relationship_match_without_double_counting():
    stu_exact_id = uuid.UUID("20000000-0000-4000-8000-000000000099")
    stu_exact = StudentSkillInput(
        skill_record_id=stu_exact_id,
        skill_id="SK-REQ",
        standard_name="Skill REQ Direct",
        mapping_status="VERIFIED",
        proficiency_level="INTERMEDIATE",
        evidence_confidence=0.80,
        proficiency_score=0.70,
    )
    rel = RelationshipInput(
        relationship_id="REL-NAR",
        source_skill_id="SK-STU",
        target_skill_id="SK-REQ",
        relationship_type="NARROWER_THAN",
        verification_status="VERIFIED",
    )
    m, ov, rr, gap, prios, _ = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        req_prof=None,
        confidence=1.0,
        extra_students=[stu_exact],
        extra_scoring=[
            {"id": stu_exact_id, "student_proficiency": 0.70, "evidence_confidence": 0.80, "proficiency_source": "ASSESSMENT"}
        ],
    )
    assert m.match_type == MatchType.EXACT.value
    assert m.selected_student_skill_id == stu_exact_id
    assert m.coverage_credit == 1.0
    assert m.selected_relationship_id is None
    assert rr.capability_coverage == 1.0
    assert ov.overall_readiness == pytest.approx(80.0)
    assert gap.capability_gap == 0.0
    assert prios == []


def test_09_confidence_remains_separate_from_proficiency_under_partial_relationship():
    # Path A with partial relationship (0.75), stu_prof=0.80, req_prof=0.80 -> align=1.0, cap_cov=0.75
    # With confidence=0.0, readiness_satisfaction=0.0 while capability_coverage stays 0.75 and gap stays 0.20!
    rel = RelationshipInput(
        relationship_id="REL-NAR",
        source_skill_id="SK-STU",
        target_skill_id="SK-REQ",
        relationship_type="NARROWER_THAN",
        verification_status="VERIFIED",
    )
    m, ov, rr, gap, prios, _ = _single_flow(
        req_skill="SK-REQ",
        stu_skill="SK-STU",
        relationships=[rel],
        demand_weight=0.60,
        req_prof=0.80,
        stu_prof=0.80,
        confidence=0.0,
    )
    assert m.coverage_credit == pytest.approx(0.75)
    assert rr.proficiency_alignment == pytest.approx(1.0)
    assert rr.capability_coverage == pytest.approx(0.75)
    assert rr.evidence_confidence == 0.0
    assert rr.readiness_satisfaction == 0.0
    assert ov.overall_readiness == 0.0
    assert gap.capability_gap == pytest.approx(0.80 * (1.0 - 0.75))
    assert prios[0].learning_priority == pytest.approx(0.60 * 0.20)
