import uuid
from types import SimpleNamespace

import pytest

from app.algorithms import (
    AliasInput,
    GapClassification,
    MatchingMethod,
    MatchingPolicy,
    MatchResultStatus,
    MatchType,
    RelationshipDirection,
    RelationshipInput,
    RelationshipType,
    RequirementAssessmentStatus,
    RequirementInput,
    RequirementReadinessInput,
    SkillGapInput,
    StudentSkillInput,
    calculate_learning_priorities,
    calculate_readiness,
    calculate_single_requirement_readiness,
    calculate_single_skill_gap,
    calculate_skill_gaps,
    format_c04_payload,
    match_skills,
    percentage_to_unit_readiness_score,
    prioritize_from_readiness,
    score_readiness,
)
from app.models.profiles import (
    IndustryProfile,
    IndustryProfileRequirement,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.schemas.profile_validation import (
    ProfileValidationError,
    validate_industry_profile,
    validate_industry_profile_data,
    validate_industry_requirement_data,
    validate_user_skill_data,
    validate_user_skill_profile,
)

VALID_DB_MATCH_TYPES = {"EXACT", "EQUIVALENT", "PARTIAL_RELATIONSHIP", "NONE"}
VALID_DB_RESULT_STATUSES = {"MATCHED", "PARTIALLY_COVERED", "MISSING", "UNASSESSED"}


def test_exact_canonical_and_verified_alias_emit_db_valid_exact_with_provenance():
    req_exact = RequirementInput(
        requirement_id=uuid.uuid4(),
        skill_id="SK-000001",
        standard_name="Python",
        mapping_status="VERIFIED",
        required_proficiency="INTERMEDIATE",
        demand_weight=0.80,
    )
    req_alias = RequirementInput(
        requirement_id=uuid.uuid4(),
        skill_id="SK-000458",
        standard_name="JavaScript",
        mapping_status="VERIFIED",
        required_proficiency="INTERMEDIATE",
        demand_weight=0.70,
    )

    stu_exact = StudentSkillInput(
        skill_record_id=uuid.uuid4(),
        skill_id="SK-000001",
        standard_name="Python",
        mapping_status="VERIFIED",
    )
    stu_alias = StudentSkillInput(
        skill_record_id=uuid.uuid4(),
        skill_id=None,
        standard_name="JS",
        primary_observed_term="JS",
        observed_terms=["JS"],
        mapping_status="UNMAPPED",
    )
    stu_unverified_alias = StudentSkillInput(
        skill_record_id=uuid.uuid4(),
        skill_id=None,
        standard_name="Py3",
        primary_observed_term="Py3",
        mapping_status="CANDIDATE",
    )

    aliases = [
        AliasInput(
            alias_id="AL-VERIFIED",
            skill_id="SK-000458",
            alias_text="JS",
            normalized_alias="js",
            verification_status="VERIFIED",
        ),
        AliasInput(
            alias_id="AL-UNVERIFIED",
            skill_id="SK-000999",
            alias_text="Unverified",
            normalized_alias="unverified",
            verification_status="CANDIDATE",
        ),
    ]

    results = match_skills(
        [req_exact, req_alias],
        [stu_exact, stu_alias, stu_unverified_alias],
        aliases=aliases,
    )

    exact_res, alias_res = results
    assert exact_res.match_type == MatchType.EXACT.value
    assert exact_res.result_status == MatchResultStatus.MATCHED.value
    assert exact_res.coverage_credit == 1.0
    assert exact_res.matched_via_alias is False
    assert exact_res.matched_alias_id is None
    assert exact_res.relationship_coefficient is None

    assert alias_res.match_type == MatchType.EXACT.value
    assert alias_res.match_type != "ALIAS"
    assert alias_res.result_status == MatchResultStatus.MATCHED.value
    assert alias_res.coverage_credit == 1.0
    assert alias_res.matched_via_alias is True
    assert alias_res.matched_alias_id == "AL-VERIFIED"
    assert alias_res.matched_alias_text == "JS"
    assert "alias" in alias_res.explanation.lower()
    assert alias_res.candidate_diagnostics[0]["match_origin"] == "VERIFIED_ALIAS"
    assert alias_res.candidate_diagnostics[0]["matched_via_alias"] is True

    # Verify canonical Enum avoids unsupported legacy values
    assert {m.value for m in MatchType} == VALID_DB_MATCH_TYPES
    assert {g.value for g in GapClassification} == VALID_DB_RESULT_STATUSES


def test_equivalent_and_directional_partial_relationships_expose_v1_2_fields():
    req_equiv = RequirementInput(
        requirement_id="REQ-EQ",
        skill_id="SK-000100",
        standard_name="PostgreSQL",
        mapping_status="VERIFIED",
    )
    req_narrow = RequirementInput(
        requirement_id="REQ-NAR",
        skill_id="SK-000458",
        standard_name="JavaScript",
        mapping_status="VERIFIED",
    )
    req_broad = RequirementInput(
        requirement_id="REQ-BRO",
        skill_id="SK-000500",
        standard_name="Databases",
        mapping_status="VERIFIED",
    )
    req_part_whole = RequirementInput(
        requirement_id="REQ-PW",
        skill_id="SK-000600",
        standard_name="MongoDB",
        mapping_status="VERIFIED",
    )
    req_part_comp = RequirementInput(
        requirement_id="REQ-PC",
        skill_id="SK-000700",
        standard_name="MERN Stack",
        mapping_status="VERIFIED",
    )
    req_inverse = RequirementInput(
        requirement_id="REQ-INV",
        skill_id="SK-000800",
        standard_name="React",
        mapping_status="VERIFIED",
    )

    students = [
        StudentSkillInput("S-PG", "SK-000101", "Postgres"),
        StudentSkillInput("S-REACT", "SK-000800", "React"),
        StudentSkillInput("S-NOSQL", "SK-000501", "Document DB"),
        StudentSkillInput("S-FULLSTACK", "SK-000700", "MERN Stack"),
    ]

    rel_eq = "11111111-1111-1111-1111-111111111111"
    rel_nar = "22222222-2222-2222-2222-222222222222"
    rel_bro = "33333333-3333-3333-3333-333333333333"
    rel_pw = "44444444-4444-4444-4444-444444444444"
    rel_pc = "55555555-5555-5555-5555-555555555555"

    relationships = [
        RelationshipInput(
            rel_eq, "SK-000100", "SK-000101", RelationshipType.EQUIVALENT_TO.value
        ),
        RelationshipInput(
            rel_nar, "SK-000800", "SK-000458", RelationshipType.NARROWER_THAN.value
        ),
        RelationshipInput(
            rel_bro, "SK-000500", "SK-000501", RelationshipType.BROADER_THAN.value
        ),
        RelationshipInput(
            rel_pw, "SK-000600", "SK-000700", RelationshipType.PART_OF.value
        ),
        # Also test PART_OF where student holds component (React) and requirement is composite (MERN)
        RelationshipInput(
            rel_pc, "SK-000800", "SK-000700", RelationshipType.PART_OF.value
        ),
    ]

    # Note: SK-000800 matches REQ-INV exactly; separate inverse check cleanly below
    results = {
        r.industry_requirement_id: r
        for r in match_skills(
            [req_equiv, req_narrow, req_broad, req_part_whole, req_part_comp],
            students,
            relationships=relationships,
        )
    }

    assert results["REQ-EQ"].match_type == "EQUIVALENT"
    assert results["REQ-EQ"].result_status == "MATCHED"
    assert results["REQ-EQ"].relationship_id == rel_eq
    assert results["REQ-EQ"].relationship_type == "EQUIVALENT_TO"
    assert results["REQ-EQ"].relationship_direction == RelationshipDirection.STUDENT_IS_TARGET.value
    assert results["REQ-EQ"].relationship_coefficient == 1.0

    assert results["REQ-NAR"].match_type == "PARTIAL_RELATIONSHIP"
    assert results["REQ-NAR"].result_status == "PARTIALLY_COVERED"
    assert results["REQ-NAR"].relationship_id == rel_nar
    assert results["REQ-NAR"].relationship_direction == "STUDENT_IS_SOURCE"
    assert results["REQ-NAR"].relationship_coefficient == 0.75

    assert results["REQ-BRO"].match_type == "PARTIAL_RELATIONSHIP"
    assert results["REQ-BRO"].relationship_id == rel_bro
    assert results["REQ-BRO"].relationship_direction == "STUDENT_IS_TARGET"
    assert results["REQ-BRO"].relationship_coefficient == 0.75

    assert results["REQ-PW"].match_type == "PARTIAL_RELATIONSHIP"
    assert results["REQ-PW"].relationship_id == rel_pw
    assert results["REQ-PW"].relationship_direction == "STUDENT_IS_TARGET"
    assert results["REQ-PW"].relationship_coefficient == 0.75

    assert results["REQ-PC"].match_type == "EXACT"

    # Separate test specifically for component -> whole PART_OF (0.50) and invalid inverse direction
    comp_only_results = match_skills(
        [req_part_comp],
        [StudentSkillInput("S-REACT", "SK-000800", "React")],
        relationships=relationships,
    )
    assert comp_only_results[0].match_type == "PARTIAL_RELATIONSHIP"
    assert comp_only_results[0].relationship_direction == "STUDENT_IS_SOURCE"
    assert comp_only_results[0].relationship_coefficient == 0.50

    # Student knows JavaScript (broad); requirement asks for React (narrow) via NARROWER_THAN(React -> JS) -> invalid inverse
    inverse_results = match_skills(
        [req_inverse],
        [StudentSkillInput("S-JS", "SK-000458", "JavaScript")],
        relationships=[
            RelationshipInput(
                rel_nar, "SK-000800", "SK-000458", RelationshipType.NARROWER_THAN.value
            )
        ],
    )
    assert inverse_results[0].match_type == "NONE"
    assert inverse_results[0].result_status == "MISSING"
    assert inverse_results[0].coverage_credit == 0.0
    assert inverse_results[0].relationship_coefficient is None


def test_excluded_and_unverified_relationships_yield_none_and_missing():
    reqs = [
        RequirementInput("R-REL", "SK-000010", "Kubernetes", "VERIFIED"),
        RequirementInput("R-PRE", "SK-000020", "System Design", "VERIFIED"),
        RequirementInput("R-UNV", "SK-000030", "FastAPI", "VERIFIED"),
    ]
    students = [StudentSkillInput("S-1", "SK-000099", "Docker")]
    relationships = [
        RelationshipInput("REL-1", "SK-000099", "SK-000010", "RELATED_TO", "VERIFIED"),
        RelationshipInput("REL-2", "SK-000099", "SK-000020", "PREREQUISITE_OF", "VERIFIED"),
        RelationshipInput("REL-3", "SK-000099", "SK-000030", "EQUIVALENT_TO", "CANDIDATE"),
    ]

    results = match_skills(reqs, students, relationships=relationships)
    for res in results:
        assert res.match_type == "NONE"
        assert res.result_status == "MISSING"
        assert res.coverage_credit == 0.0
        assert res.selected_relationship_id is None
        assert res.relationship_coefficient is None


def test_c01_null_required_proficiency_uses_coverage_scoring_across_pipeline():
    req_null = {
        "id": str(uuid.uuid4()),
        "skill_id": "SK-000001",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "demand_weight": 0.90,
        "required_proficiency_level": None,
        "required_proficiency_score": None,
    }
    req_scored = {
        "id": str(uuid.uuid4()),
        "skill_id": "SK-000002",
        "standard_name": "SQL",
        "mapping_status": "VERIFIED",
        "demand_weight": 0.60,
        "required_proficiency_level": "INTERMEDIATE",
        "required_proficiency_score": 0.80,
    }

    matching_results = match_skills(
        [
            RequirementInput(
                req_null["id"],
                "SK-000001",
                "Python",
                "VERIFIED",
                required_proficiency=None,
                demand_weight=0.90,
            ),
            RequirementInput(
                req_scored["id"],
                "SK-000002",
                "SQL",
                "VERIFIED",
                required_proficiency="INTERMEDIATE",
                demand_weight=0.60,
            ),
        ],
        [
            StudentSkillInput("STU-PY", "SK-000001", "Python", mapping_status="VERIFIED"),
            StudentSkillInput("STU-SQL", "SK-000002", "SQL", mapping_status="VERIFIED"),
        ],
    )

    assert matching_results[0].match_type == "EXACT"
    assert matching_results[0].result_status == "MATCHED"
    assert matching_results[1].match_type == "EXACT"
    assert matching_results[1].result_status == "MATCHED"

    # Mixed profile includes Path B coverage item (0.90*1.0) + Path A item (0.60*0.5) = 1.20 / 1.50 = 80.0%
    overall = score_readiness(
        requirements=[req_null, req_scored],
        matching_results=matching_results,
        student_skills=[
            {"id": "STU-PY", "proficiency_score": 0.80, "evidence_confidence": 1.0},
            {"id": "STU-SQL", "proficiency_score": 0.40, "evidence_confidence": 1.0},
        ],
    )

    assert overall.is_calculated is True
    assert overall.assessable_requirements_count == 2
    assert overall.unassessed_requirements_count == 0
    assert overall.total_included_demand_weight == pytest.approx(1.50, rel=1e-5)
    assert overall.overall_readiness == pytest.approx(80.0, rel=1e-4)

    null_res, scored_res = overall.requirement_results
    assert null_res.assessment_status == RequirementAssessmentStatus.ASSESSED.value
    assert null_res.required_proficiency is None
    assert null_res.proficiency_alignment is None
    assert null_res.capability_coverage == pytest.approx(1.0)
    assert null_res.weighted_contribution == pytest.approx(0.90)

    # Skill gaps & priorities mark matched coverage requirement as MATCHED with zero gap
    gaps = calculate_skill_gaps(overall.requirement_results)
    assert gaps[0].gap_classification == GapClassification.MATCHED.value
    assert gaps[0].capability_gap == 0.0
    assert gaps[0].is_actionable is False
    assert gaps[1].gap_classification == GapClassification.PARTIALLY_COVERED.value
    assert gaps[1].required_proficiency_level == "INTERMEDIATE"

    priorities = calculate_learning_priorities(gaps)
    assert len(priorities) == 1
    assert priorities[0].required_canonical_skill_id == "SK-000002"
    assert priorities[0].required_proficiency_level == "INTERMEDIATE"

    # Direct single-requirement helpers evaluate NULL required_proficiency via Path B coverage
    direct_readiness = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-DIRECT-NULL",
            demand_weight=0.80,
            required_proficiency=None,
            coverage_credit=1.0,
            student_proficiency=0.80,
            evidence_confidence=1.0,
            match_type="EXACT",
        )
    )
    assert direct_readiness.assessment_status == "ASSESSED"
    assert direct_readiness.required_proficiency is None
    assert direct_readiness.proficiency_alignment is None
    assert direct_readiness.weighted_contribution == pytest.approx(0.80)

    direct_gap = calculate_single_skill_gap(
        SkillGapInput(
            requirement_id="R-DIRECT-NULL",
            required_proficiency=None,
            capability_coverage=0.0,
        )
    )
    assert direct_gap.gap_classification == "MISSING"
    assert direct_gap.capability_gap == 1.0
    assert direct_gap.is_actionable is True


def test_all_unmapped_analysis_produces_none_and_no_assessable_requirements():
    reqs = [
        {
            "id": str(uuid.uuid4()),
            "skill_id": None,
            "standard_name": "Unmapped Skill A",
            "mapping_status": "UNMAPPED",
            "demand_weight": 0.90,
            "required_proficiency_level": None,
            "required_proficiency_score": None,
        },
        {
            "id": str(uuid.uuid4()),
            "skill_id": None,
            "standard_name": "Candidate Skill B",
            "mapping_status": "CANDIDATE",
            "demand_weight": 0.70,
            "required_proficiency_level": None,
            "required_proficiency_score": None,
        },
    ]
    matching_results = match_skills(
        [
            RequirementInput(r["id"], r["skill_id"], r["standard_name"], r["mapping_status"])
            for r in reqs
        ],
        [StudentSkillInput("STU-1", "SK-000001", "Python", mapping_status="VERIFIED")],
    )

    overall = score_readiness(
        requirements=reqs,
        matching_results=matching_results,
        student_skills=[
            {"id": "STU-1", "proficiency_score": 0.90, "evidence_confidence": 0.90}
        ],
    )
    assert overall.is_calculated is False
    assert overall.overall_readiness is None
    assert overall.status == "NO_ASSESSABLE_REQUIREMENTS"
    assert overall.assessable_requirements_count == 0
    assert overall.unassessed_requirements_count == 2

    priorities = prioritize_from_readiness(overall)
    assert priorities == []

    c04 = format_c04_payload(
        priority_skills=priorities,
        role_name="Software Engineer",
        readiness_percentage=overall.overall_readiness,
        analysis_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        role_id="RL-000001",
    )
    assert c04["readinessScore"] is None
    assert c04["prioritySkills"] == []


def test_student_proficiency_null_uses_coverage_mode_without_coercion():
    req = {
        "id": "REQ-1",
        "skill_id": "SK-000001",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "demand_weight": 1.0,
        "required_proficiency_score": 0.80,
        "required_proficiency_level": "INTERMEDIATE",
    }
    stu_obj = SimpleNamespace(
        id="STU-1",
        proficiency_score=None,
        proficiency_level=None,
        proficiency_source="NOT_ASSESSED",
        evidence_confidence=0.90,
    )

    m_res = match_skills(
        [RequirementInput("REQ-1", "SK-000001", "Python", "VERIFIED")],
        [StudentSkillInput("STU-1", "SK-000001", "Python", mapping_status="VERIFIED")],
    )
    assert m_res[0].match_type == "EXACT"
    assert m_res[0].coverage_credit == 1.0

    overall = score_readiness(
        requirements=[req],
        matching_results=m_res,
        student_skills=[stu_obj],
    )
    item_res = overall.requirement_results[0]
    assert item_res.match_type == "EXACT"
    assert item_res.student_proficiency is None
    assert item_res.student_proficiency_source == "NOT_ASSESSED"
    assert item_res.proficiency_alignment is None
    # Industry requires proficiency (0.80) but student skipped -> 0.0 coverage so skipping cannot beat BEGINNER
    assert item_res.capability_coverage == pytest.approx(0.0)
    assert item_res.readiness_satisfaction == pytest.approx(0.0)
    assert item_res.weighted_contribution == pytest.approx(0.0)
    assert item_res.assessment_status == "ASSESSED"
    assert overall.is_calculated is True
    assert overall.overall_readiness == pytest.approx(0.0)


def test_demand_weights_and_education_experience_isolation():
    # Role fractional demand_frequency weights control overall readiness and priority order
    reqs = [
        RequirementInput("R-HIGH", "SK-000001", "Python", "VERIFIED", demand_weight=0.80),
        RequirementInput("R-LOW", "SK-000002", "Git", "VERIFIED", demand_weight=0.20),
    ]
    students = [
        StudentSkillInput("S-LOW", "SK-000002", "Git", mapping_status="VERIFIED"),
    ]
    # Include unrequested education and experience attributes on snapshot mocks
    role_reqs_with_extra_context = [
        SimpleNamespace(
            id="R-HIGH",
            skill_id="SK-000001",
            standard_name="Python",
            demand_weight=0.80,
            required_proficiency_score=0.80,
            required_proficiency_level="ADVANCED",
            education_requirements=[{"qualification_level": "BACHELOR"}],
            experience_requirements=[{"minimum_months": 24}],
        ),
        SimpleNamespace(
            id="R-LOW",
            skill_id="SK-000002",
            standard_name="Git",
            demand_weight=0.20,
            required_proficiency_score=0.80,
            required_proficiency_level="BEGINNER",
        ),
    ]
    matches = match_skills(reqs, students)
    overall = score_readiness(
        requirements=role_reqs_with_extra_context,
        matching_results=matches,
        student_skills=[
            SimpleNamespace(
                id="S-LOW",
                proficiency_score=0.80,
                evidence_confidence=1.0,
                education_records=[{"qualification_level": "MASTER"}],
                experience_records=[{"months": 60}],
            )
        ],
    )
    # Readiness depends solely on skill contributions: 100 * (0.20 * 1.0) / (0.80 + 0.20) = 20.0%
    assert overall.overall_readiness == pytest.approx(20.0, rel=1e-5)

    gaps = calculate_skill_gaps(overall.requirement_results)
    assert gaps[0].gap_classification == GapClassification.MISSING.value
    assert gaps[1].gap_classification == GapClassification.MATCHED.value


def test_c04_scale_conversion_and_required_proficiency_level():
    assert percentage_to_unit_readiness_score(None) is None
    assert percentage_to_unit_readiness_score(60.0) == 0.6
    # Small percentage < 1% still converts by /100 (no heuristic threshold ambiguity)
    assert percentage_to_unit_readiness_score(0.5) == 0.005

    with pytest.raises(ValueError, match=r"\[0\.0, 100\.0\]"):
        percentage_to_unit_readiness_score(105.0)

    gap = SkillGapResultProxy = calculate_single_skill_gap(
        SkillGapInput(
            requirement_id="R-1",
            required_proficiency=0.80,
            capability_coverage=0.25,
            coverage_credit=1.0,
            demand_weight=0.90,
            skill_id="SK-000001",
            standard_name="Python",
            required_proficiency_level="ADVANCED",
        )
    )
    priorities = calculate_learning_priorities([SkillGapResultProxy])
    assert len(priorities) == 1
    assert priorities[0].required_proficiency_level == "ADVANCED"

    payload_from_pct = format_c04_payload(
        priority_skills=priorities,
        role_name="Backend Engineer",
        readiness_percentage=60.0,
        analysis_id="AN-1",
        user_id="U-1",
        role_id="RL-000001",
    )
    assert payload_from_pct["readinessScore"] == 0.6
    assert payload_from_pct["prioritySkills"][0]["requiredProficiencyLevel"] == "ADVANCED"

    # Explicit UNIT scale prevents double conversion when score is already in [0, 1]
    payload_unit = format_c04_payload(
        priority_skills=priorities,
        role_name="Backend Engineer",
        readiness_score=0.6,
        score_scale="UNIT",
    )
    assert payload_unit["readinessScore"] == 0.6

    with pytest.raises(ValueError, match="not both"):
        format_c04_payload(
            priority_skills=priorities,
            role_name="Backend Engineer",
            readiness_score=60.0,
            readiness_percentage=60.0,
        )


def test_profile_validation_enforces_v1_2_enums_and_allows_null_proficiency():
    # Reject EXPERT tier and legacy ENTRY_LEVEL career_level
    with pytest.raises(ProfileValidationError, match="invalid required_proficiency_level"):
        validate_industry_requirement_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "EXPERT",
                "demand_weight": 0.5,
            }
        )

    with pytest.raises(ProfileValidationError, match="invalid career_level"):
        validate_industry_profile_data(
            {
                "profile_type": "ROLE",
                "role_id": "RL-000001",
                "career_level": "ENTRY_LEVEL",
                "profile_version": "v1",
                "mapping_status": "VERIFIED",
                "requirements": [
                    {
                        "skill_id": "SK-000100",
                        "standard_name": "Python",
                        "mapping_status": "VERIFIED",
                        "demand_weight": 0.5,
                    }
                ],
            }
        )

    # Reject mapping_status outside VERIFIED/CANDIDATE/UNMAPPED
    with pytest.raises(ProfileValidationError, match="invalid mapping_status"):
        validate_industry_requirement_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "RESOLVED",
                "demand_weight": 0.5,
            }
        )

    # Accept real C01 snapshot (NULL required_proficiency_level & required_proficiency_score, VACANCY profile)
    validated_vacancy = validate_industry_profile_data(
        {
            "profile_type": "VACANCY",
            "vacancy_id": str(uuid.uuid4()),
            "mapping_status": "UNMAPPED",
            "profile_version": "v2",
            "requirements": [
                {
                    "skill_id": "SK-000100",
                    "standard_name": "Python",
                    "mapping_status": "VERIFIED",
                    "skill_type": "TECHNICAL",
                    "required_proficiency_level": None,
                    "required_proficiency_score": None,
                    "demand_weight": 1.0,
                }
            ],
        }
    )
    assert validated_vacancy.requirements[0].required_proficiency_score is None
    assert validated_vacancy.requirements[0].required_proficiency_level is None

    # Accept real C02 skill with NULL proficiency (NOT_ASSESSED)
    validated_user_skill = validate_user_skill_data(
        {
            "skill_id": "SK-000100",
            "standard_name": "Python",
            "mapping_status": "VERIFIED",
            "proficiency_score": None,
            "proficiency_level": None,
            "proficiency_source": "NOT_ASSESSED",
            "evidence_confidence": 0.85,
        }
    )
    assert validated_user_skill.proficiency_score is None
    assert validated_user_skill.proficiency_source == "NOT_ASSESSED"

    # ORM validation allows NULL proficiency while checking v1.2 career_level and skill_type
    role = IndustryProfile(
        id=uuid.uuid4(),
        source_profile_id=uuid.uuid4(),
        profile_type="ROLE",
        profile_status="PUBLISHED",
        role_id="RL-000001",
        career_level="JUNIOR",
        mapping_status="VERIFIED",
        profile_version="v1",
    )
    role.requirements.append(
        IndustryProfileRequirement(
            id=uuid.uuid4(),
            industry_profile_id=role.id,
            source_requirement_id=uuid.uuid4(),
            skill_id="SK-000100",
            standard_name="Python",
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            demand_weight=0.75,
            required_proficiency_level=None,
            required_proficiency_score=None,
        )
    )
    validate_industry_profile(role)

    user_prof = UserSkillProfile(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        profile_version="v1",
    )
    user_prof.skills.append(
        UserSkillProfileSkill(
            id=uuid.uuid4(),
            user_skill_profile_id=user_prof.id,
            skill_id="SK-000100",
            standard_name="Python",
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            evidence_confidence=0.85,
            proficiency_score=None,
            proficiency_level=None,
            proficiency_source="NOT_ASSESSED",
        )
    )
    validate_user_skill_profile(user_prof)
