"""Profile validation and pipeline pre-check tests aligned with C03 v1.2 contracts."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.algorithms import match_skills
from app.models.analysis import Analysis, AnalysisPrioritySkill, AnalysisSkillResult
from app.models.profiles import (
    IndustryProfile,
    IndustryProfileRequirement,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.schemas.analysis import AnalysisCreateRequest, C04AnalysisResponse
from app.schemas.profile_validation import (
    ProfileValidationError,
    validate_industry_profile,
    validate_industry_profile_data,
    validate_industry_requirement_data,
    validate_user_skill_data,
    validate_user_skill_profile,
    validate_user_skill_profile_data,
)
from app.services.analysis_service import AnalysisService
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    run_coro,
)


def _valid_industry_profile_dict() -> dict[str, Any]:
    return {
        "profile_type": "ROLE",
        "role_id": "RL-000003",
        "primary_observed_title": "Software Engineer",
        "mapping_status": "VERIFIED",
        "career_level": "JUNIOR",
        "profile_version": "2026-10-18T00:00:00Z",
        "requirements": [
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "mapping_status": "VERIFIED",
                "skill_type": "TECHNICAL",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.75,
                "demand_weight": 0.9,
            },
            {
                "skill_id": "SK-000200",
                "standard_name": "Database Design",
                "mapping_status": "VERIFIED",
                "skill_type": "TECHNICAL",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.6,
                "demand_weight": 0.8,
            },
        ],
    }


def _valid_user_skill_profile_dict() -> dict[str, Any]:
    return {
        "user_id": str(uuid.uuid4()),
        "profile_version": "2026-10-18T00:00:00Z",
        "skills": [
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "mapping_status": "VERIFIED",
                "skill_type": "TECHNICAL",
                "proficiency_level": "ADVANCED",
                "proficiency_score": 0.8,
                "evidence_confidence": 0.95,
            },
            {
                "skill_id": "SK-000200",
                "standard_name": "Database Design",
                "mapping_status": "VERIFIED",
                "skill_type": "TECHNICAL",
                "proficiency_level": "INTERMEDIATE",
                "proficiency_score": 0.5,
                "evidence_confidence": 0.85,
            },
        ],
    }


def test_01_valid_v1_2_industry_and_user_payloads_pass_validation():
    ind_data = _valid_industry_profile_dict()
    validated_ind = validate_industry_profile_data(ind_data)
    assert validated_ind.role_id == "RL-000003"
    assert validated_ind.career_level == "JUNIOR"
    assert len(validated_ind.requirements) == 2

    usr_data = _valid_user_skill_profile_dict()
    validated_usr = validate_user_skill_profile_data(usr_data)
    assert validated_usr.user_id is not None
    assert len(validated_usr.skills) == 2


def test_02_industry_profile_missing_required_fields():
    data = _valid_industry_profile_dict()
    data["requirements"] = []
    with pytest.raises(
        ProfileValidationError, match="requirements must be a non-empty list"
    ):
        validate_industry_profile_data(data)

    data2 = _valid_industry_profile_dict()
    data2["role_id"] = None
    with pytest.raises(ProfileValidationError, match="canonical role_id is missing"):
        validate_industry_profile_data(data2)


def test_03_industry_requirement_missing_fields_and_incorrect_types():
    req = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 0.5,
        "demand_weight": "heavy",
    }
    with pytest.raises(ProfileValidationError, match="demand_weight' must be numeric"):
        validate_industry_requirement_data(req)

    # Missing demand_weight must raise
    req_missing_weight = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 0.5,
    }
    with pytest.raises(ProfileValidationError, match="demand_weight' is required"):
        validate_industry_requirement_data(req_missing_weight)

    # Nullable required_proficiency_score is allowed in v1.2 (C01 NULL -> UNASSESSED downstream)
    req_null_prof = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "demand_weight": 0.8,
        "required_proficiency_score": None,
        "required_proficiency_level": None,
    }
    validated_null = validate_industry_requirement_data(req_null_prof)
    assert validated_null.required_proficiency_score is None
    assert validated_null.required_proficiency_level is None


def test_04_industry_canonical_skill_id_and_mapping_status():
    for bad_status in ("UNKNOWN_STATUS", "resolved", "canonical"):
        req = {
            "skill_id": "SK-000100",
            "standard_name": "Python",
            "mapping_status": bad_status,
            "required_proficiency_score": 0.5,
            "demand_weight": 0.8,
        }
        with pytest.raises(ProfileValidationError, match="invalid mapping_status"):
            validate_industry_requirement_data(req)

    # VERIFIED with canonical SK-XXXXXX passes (case-normalized to VERIFIED)
    for raw_status in ("VERIFIED", "verified"):
        valid_req = {
            "skill_id": "SK-000100",
            "standard_name": "Python",
            "mapping_status": raw_status,
            "required_proficiency_score": 0.5,
            "demand_weight": 0.8,
        }
        validated = validate_industry_requirement_data(valid_req)
        assert validated.mapping_status == "VERIFIED"
        assert validated.skill_id == "SK-000100"

    # VERIFIED without canonical skill_id must be rejected
    with pytest.raises(ProfileValidationError, match="canonical skill_id is missing"):
        validate_industry_requirement_data(
            {
                "skill_id": None,
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "required_proficiency_score": 0.5,
                "demand_weight": 0.8,
            }
        )

    # Malformed canonical skill_id
    with pytest.raises(ProfileValidationError, match="must match SK-XXXXXX"):
        validate_industry_requirement_data(
            {
                "skill_id": "INVALID-ID",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "required_proficiency_score": 0.5,
                "demand_weight": 0.8,
            }
        )


def test_05_industry_numeric_boundaries_and_non_finite():
    req = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 0.5,
        "demand_weight": -0.1,
    }
    with pytest.raises(
        ProfileValidationError, match="demand_weight -0.1 cannot be negative"
    ):
        validate_industry_requirement_data(req)

    req2 = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 0.0,
        "demand_weight": 0.8,
    }
    with pytest.raises(
        ProfileValidationError,
        match="required_proficiency_score 0.0 must be strictly > 0.0",
    ):
        validate_industry_requirement_data(req2)

    req3 = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 1.5,
        "demand_weight": 0.8,
    }
    with pytest.raises(
        ProfileValidationError,
        match="required_proficiency_score 1.5 must be strictly > 0.0 and <= 1.0",
    ):
        validate_industry_requirement_data(req3)

    req4 = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": 0.5,
        "demand_weight": float("nan"),
    }
    with pytest.raises(ProfileValidationError, match="demand_weight' must be finite"):
        validate_industry_requirement_data(req4)

    req5 = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "required_proficiency_score": float("inf"),
        "demand_weight": 0.8,
    }
    with pytest.raises(
        ProfileValidationError, match="required_proficiency_score' must be finite"
    ):
        validate_industry_requirement_data(req5)


def test_06_industry_duplicate_skill_entries():
    data = _valid_industry_profile_dict()
    data["requirements"].append(
        {
            "skill_id": "SK-000100",
            "standard_name": "Python Duplicate",
            "mapping_status": "VERIFIED",
            "required_proficiency_score": 0.8,
            "demand_weight": 0.5,
        }
    )
    with pytest.raises(
        ProfileValidationError,
        match="duplicate requirement for canonical skill_id 'SK-000100'",
    ):
        validate_industry_profile_data(data)


def test_07_user_profile_missing_required_fields_and_types():
    sk = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "proficiency_score": 0.5,
        "evidence_confidence": "high",
    }
    with pytest.raises(
        ProfileValidationError, match="evidence_confidence' must be numeric"
    ):
        validate_user_skill_data(sk)

    # Nullable/omitted evidence_confidence is preserved as None in v1.2
    sk_missing_conf = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "proficiency_score": 0.5,
    }
    validated_missing = validate_user_skill_data(sk_missing_conf)
    assert validated_missing.evidence_confidence is None

    # Nullable proficiency_score is allowed on UserSkillInput in v1.2
    sk_null_prof = {
        "skill_id": "SK-000100",
        "standard_name": "Python",
        "mapping_status": "VERIFIED",
        "proficiency_score": None,
        "evidence_confidence": 0.8,
    }
    validated = validate_user_skill_data(sk_null_prof)
    assert validated.proficiency_score is None


def test_08_user_canonical_skill_id_and_mapping_status():
    for bad_status in ("NOT_A_STATUS", "resolved", "canonical"):
        sk = {
            "skill_id": "SK-000100",
            "standard_name": "Python",
            "mapping_status": bad_status,
            "proficiency_score": 0.5,
            "evidence_confidence": 0.8,
        }
        with pytest.raises(ProfileValidationError, match="invalid mapping_status"):
            validate_user_skill_data(sk)

    for raw_status in ("VERIFIED", "verified"):
        validated = validate_user_skill_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": raw_status,
                "proficiency_score": 0.5,
                "evidence_confidence": 0.8,
            }
        )
        assert validated.mapping_status == "VERIFIED"
        assert validated.skill_id == "SK-000100"

    with pytest.raises(ProfileValidationError, match="canonical skill_id is missing"):
        validate_user_skill_data(
            {
                "skill_id": None,
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_score": 0.5,
                "evidence_confidence": 0.8,
            }
        )


def test_09_user_numeric_boundaries_and_non_finite():
    with pytest.raises(
        ProfileValidationError,
        match="proficiency_score -0.2 must be between 0.0 and 1.0",
    ):
        validate_user_skill_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_score": -0.2,
                "evidence_confidence": 0.8,
            }
        )

    with pytest.raises(
        ProfileValidationError,
        match="evidence_confidence 1.2 must be between 0.0 and 1.0",
    ):
        validate_user_skill_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_score": 0.5,
                "evidence_confidence": 1.2,
            }
        )

    with pytest.raises(
        ProfileValidationError, match="proficiency_score' must be finite"
    ):
        validate_user_skill_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_score": float("nan"),
                "evidence_confidence": 0.8,
            }
        )


def test_10_user_duplicate_skill_entries():
    data = _valid_user_skill_profile_dict()
    data["skills"].append(
        {
            "skill_id": "SK-000100",
            "standard_name": "Python Duplicate",
            "mapping_status": "VERIFIED",
            "proficiency_score": 0.9,
            "evidence_confidence": 0.8,
        }
    )
    with pytest.raises(
        ProfileValidationError,
        match="duplicate skill entry for canonical skill_id 'SK-000100'",
    ):
        validate_user_skill_profile_data(data)


def test_11_candidate_and_unmapped_entries_remain_valid():
    cand_req_id = str(uuid.uuid4())
    validated_cand_req = validate_industry_requirement_data(
        {
            "skill_id": None,
            "candidate_skill_id": cand_req_id,
            "standard_name": "Emerging Skill Candidate",
            "mapping_status": "CANDIDATE",
            "required_proficiency_score": 0.5,
            "demand_weight": 0.7,
        }
    )
    assert validated_cand_req.mapping_status == "CANDIDATE"
    assert validated_cand_req.skill_id is None

    validated_unmapped_req = validate_industry_requirement_data(
        {
            "skill_id": None,
            "candidate_skill_id": None,
            "standard_name": "Emerging Skill Unmapped",
            "mapping_status": "UNMAPPED",
            "required_proficiency_score": 0.5,
            "demand_weight": 0.7,
        }
    )
    assert validated_unmapped_req.mapping_status == "UNMAPPED"
    assert validated_unmapped_req.skill_id is None

    cand_user_id = str(uuid.uuid4())
    validated_cand_skill = validate_user_skill_data(
        {
            "skill_id": None,
            "candidate_skill_id": cand_user_id,
            "standard_name": "Emerging User Skill",
            "mapping_status": "CANDIDATE",
            "proficiency_score": 0.4,
            "evidence_confidence": 0.6,
        }
    )
    assert validated_cand_skill.mapping_status == "CANDIDATE"
    assert validated_cand_skill.skill_id is None


def test_12_validation_failure_before_algorithm_1_invoked(monkeypatch, sync_session):
    service = AnalysisService()
    match_invoked = False

    def tracked_match(*args, **kwargs):
        nonlocal match_invoked
        match_invoked = True
        return match_skills(*args, **kwargs)

    monkeypatch.setattr("app.services.analysis_service.match_skills", tracked_match)

    # Create a C01/readiness role whose required_proficiency_score is 0.0 (fails > 0.0 validation)
    bad_role = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-000999",
        role_title="Bad Role",
        requirements=[
            {
                "skill_id": "SK-000999",
                "standard_name": "Bad Skill",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "BEGINNER",
                "required_proficiency_score": 0.0,
                "demand_weight": 1.0,
            }
        ],
    )
    bad_role_id = bad_role.id

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=bad_role_id,
        matching_method="RELATIONSHIP_AWARE",
    )

    with pytest.raises(
        ProfileValidationError,
        match="required_proficiency_score 0.0 must be strictly > 0.0",
    ):
        run_coro(service.run_analysis(async_session, req))

    assert match_invoked is False

    failed_analysis = sync_session.execute(
        select(Analysis).where(Analysis.industry_profile_id == bad_role_id)
    ).scalars().first()
    assert failed_analysis is not None
    assert failed_analysis.status == "FAILED"
    assert "strictly > 0.0" in (failed_analysis.failure_message or "")

    assert (
        sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )
    assert (
        sync_session.execute(
            select(AnalysisPrioritySkill).where(
                AnalysisPrioritySkill.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )


def test_13_c04_contract_compatibility(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id="RL-000003",
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis, c04_payload = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    assert analysis.status == "COMPLETED"
    assert analysis.readiness_percentage is not None
    for key in (
        "analysisId",
        "user_id",
        "roleId",
        "roleName",
        "readinessScore",
        "baselineReadinessScore",
        "prioritySkills",
    ):
        assert key in c04_payload

    assert 0.0 <= c04_payload["readinessScore"] <= 1.0
    validated_c04 = C04AnalysisResponse.model_validate(c04_payload)
    assert validated_c04.roleId == "RL-000003"
    assert len(validated_c04.prioritySkills) > 0

    first_p = c04_payload["prioritySkills"][0]
    for key in (
        "skillId",
        "skillName",
        "priorityRank",
        "learningPriority",
        "gap",
        "requiredProficiencyLevel",
    ):
        assert key in first_p


def test_14_sqlalchemy_model_validation_functions():
    role = IndustryProfile(
        id=uuid.uuid4(),
        source_profile_id=uuid.uuid4(),
        profile_type="ROLE",
        profile_status="PUBLISHED",
        role_id="RL-000001",
        primary_observed_title="Valid Role",
        mapping_status="VERIFIED",
        career_level="MID_LEVEL",
        profile_version="v1",
        raw_payload={},
    )
    req = IndustryProfileRequirement(
        id=uuid.uuid4(),
        industry_profile_id=role.id,
        source_requirement_id=uuid.uuid4(),
        skill_id="SK-000123",
        standard_name="Valid Skill",
        primary_observed_term="Valid Skill",
        observed_terms=[],
        mapping_status="VERIFIED",
        skill_type="TECHNICAL",
        required_proficiency_level="INTERMEDIATE",
        required_proficiency_score=0.7,
        demand_weight=0.8,
    )
    role.requirements.append(req)
    validate_industry_profile(role)

    role.requirements.clear()
    with pytest.raises(ProfileValidationError, match="requirements cannot be empty"):
        validate_industry_profile(role)

    user_prof = UserSkillProfile(
        id=uuid.uuid4(),
        source_profile_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        profile_version="v1",
        raw_payload={},
    )
    skill = UserSkillProfileSkill(
        id=uuid.uuid4(),
        user_skill_profile_id=user_prof.id,
        skill_id="SK-000123",
        standard_name="Valid Skill",
        primary_observed_term="Valid Skill",
        observed_terms=[],
        mapping_status="VERIFIED",
        skill_type="TECHNICAL",
        proficiency_level="INTERMEDIATE",
        proficiency_score=0.75,
        evidence_confidence=0.9,
    )
    user_prof.skills.append(skill)
    validate_user_skill_profile(user_prof)

    skill.proficiency_score = 1.5
    with pytest.raises(
        ProfileValidationError,
        match="proficiency_score 1.5 must be between 0.0 and 1.0",
    ):
        validate_user_skill_profile(user_prof)


def test_15_proficiency_level_validation():
    role = IndustryProfile(
        id=uuid.uuid4(),
        source_profile_id=uuid.uuid4(),
        profile_type="ROLE",
        profile_status="PUBLISHED",
        role_id="RL-000100",
        primary_observed_title="Data Scientist",
        mapping_status="VERIFIED",
        career_level="JUNIOR",
        profile_version="v1",
        raw_payload={},
    )
    req = IndustryProfileRequirement(
        id=uuid.uuid4(),
        industry_profile_id=role.id,
        source_requirement_id=uuid.uuid4(),
        skill_id="SK-000100",
        standard_name="Python",
        primary_observed_term="Python",
        observed_terms=[],
        mapping_status="VERIFIED",
        skill_type="TECHNICAL",
        required_proficiency_level=None,
        required_proficiency_score=None,
        demand_weight=0.9,
    )
    role.requirements.append(req)
    # Null required proficiency is valid in v1.2 (treated downstream as UNASSESSED)
    validate_industry_profile(role)

    req.required_proficiency_level = ""
    with pytest.raises(
        ProfileValidationError,
        match="required_proficiency_level cannot be empty",
    ):
        validate_industry_profile(role)

    req.required_proficiency_level = "SUPER_HERO"
    with pytest.raises(
        ProfileValidationError,
        match="invalid required_proficiency_level 'SUPER_HERO'",
    ):
        validate_industry_profile(role)

    user_prof = UserSkillProfile(
        id=uuid.uuid4(),
        source_profile_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        profile_version="v1",
        raw_payload={},
    )
    skill = UserSkillProfileSkill(
        id=uuid.uuid4(),
        user_skill_profile_id=user_prof.id,
        skill_id="SK-000100",
        standard_name="Python",
        primary_observed_term="Python",
        observed_terms=[],
        mapping_status="VERIFIED",
        skill_type="TECHNICAL",
        proficiency_level=None,
        proficiency_score=None,
        evidence_confidence=0.9,
    )
    user_prof.skills.append(skill)
    validate_user_skill_profile(user_prof)

    skill.proficiency_level = ""
    with pytest.raises(
        ProfileValidationError,
        match="proficiency_level cannot be empty",
    ):
        validate_user_skill_profile(user_prof)

    skill.proficiency_level = "UNKNOWN_TIER"
    with pytest.raises(
        ProfileValidationError,
        match="invalid proficiency_level 'UNKNOWN_TIER'",
    ):
        validate_user_skill_profile(user_prof)

    with pytest.raises(
        ProfileValidationError,
        match="invalid required_proficiency_level 'INVALID_TIER'",
    ):
        validate_industry_requirement_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "INVALID_TIER",
                "required_proficiency_score": 0.8,
                "demand_weight": 0.9,
            }
        )

    with pytest.raises(
        ProfileValidationError,
        match="invalid proficiency_level 'INVALID_TIER'",
    ):
        validate_user_skill_data(
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_level": "INVALID_TIER",
                "proficiency_score": 0.8,
                "evidence_confidence": 0.9,
            }
        )
