"""Schema validation tests for the additive C03 -> C04 handoff schemas."""

from __future__ import annotations

from datetime import UTC, datetime
import uuid

import pytest
from pydantic import ValidationError

from app.schemas.analysis import C04AnalysisResponse, PrioritySkillOut


def test_c04_minimal_legacy_payload_validates_without_new_fields():
    # Existing minimal C04 payloads without additive metadata must continue to validate.
    payload = {
        "analysisId": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "roleId": "RL-000003",
        "roleName": "Backend Developer",
        "readinessScore": 0.62,
        "baselineReadinessScore": 0.55,
        "prioritySkills": [
            {
                "skillId": "SK-000458",
                "skillName": "Python",
                "priorityRank": 1,
                "learningPriority": 0.45,
                "gap": 0.5,
                "requiredProficiencyLevel": "INTERMEDIATE",
            }
        ],
    }
    model = C04AnalysisResponse.model_validate(payload)

    assert model.readinessScore == 0.62
    assert model.baselineReadinessScore == 0.55
    assert model.analysisType is None
    assert model.vacancyId is None
    assert model.careerLevel is None
    assert model.industryProfileId is None
    assert model.userSkillProfileId is None
    assert model.profileVersionId is None
    assert model.industryProfileVersion is None
    assert model.scoringConfigVersion is None
    assert model.generatedAt is None

    skill = model.prioritySkills[0]
    assert skill.gapLevel is None
    assert skill.currentProficiencyLevel is None
    assert skill.evidenceSource is None
    assert skill.confidence is None
    assert skill.demandWeight is None
    assert skill.studentProficiency is None
    assert skill.requiredProficiency is None


def test_c04_enriched_metadata_and_skill_evidence_validate():
    now = datetime.now(UTC)
    analysis_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    vacancy_id = str(uuid.uuid4())
    ind_profile_id = str(uuid.uuid4())
    stu_profile_id = str(uuid.uuid4())

    model = C04AnalysisResponse.model_validate(
        {
            "analysisId": analysis_id,
            "user_id": user_id,
            "roleId": "RL-000003",
            "roleName": "Backend Developer",
            "readinessScore": 0.62,
            "baselineReadinessScore": 0.5,
            "analysisType": "VACANCY",
            "vacancyId": vacancy_id,
            "careerLevel": "JUNIOR",
            "industryProfileId": ind_profile_id,
            "userSkillProfileId": stu_profile_id,
            "profileVersionId": "v2",
            "industryProfileVersion": "2026-12-01",
            "scoringConfigVersion": "1.0",
            "generatedAt": now.isoformat(),
            "prioritySkills": [
                {
                    "skillId": "SK-000458",
                    "skillName": "Python",
                    "priorityRank": 1,
                    "learningPriority": 0.36,
                    "gap": 0.4,
                    "requiredProficiencyLevel": "INTERMEDIATE",
                    "gapLevel": "PARTIALLY_COVERED",
                    "currentProficiencyLevel": "BEGINNER",
                    "evidenceSource": "SELF_REPORTED",
                    "confidence": 0.85,
                    "demandWeight": 0.9,
                    "studentProficiency": 0.35,
                    "requiredProficiency": 0.75,
                }
            ],
        }
    )

    assert model.analysisType == "VACANCY"
    assert model.vacancyId == vacancy_id
    assert model.careerLevel == "JUNIOR"
    assert model.industryProfileId == ind_profile_id
    assert model.userSkillProfileId == stu_profile_id
    assert model.profileVersionId == "v2"
    assert model.industryProfileVersion == "2026-12-01"
    assert model.scoringConfigVersion == "1.0"
    assert model.generatedAt == now

    skill = model.prioritySkills[0]
    assert skill.gapLevel == "PARTIALLY_COVERED"
    assert skill.currentProficiencyLevel == "BEGINNER"
    assert skill.evidenceSource == "SELF_REPORTED"
    assert skill.confidence == 0.85
    assert skill.demandWeight == 0.9
    assert skill.studentProficiency == 0.35
    assert skill.requiredProficiency == 0.75


def test_c04_nullable_fields_accept_none():
    model = C04AnalysisResponse(
        analysisId=str(uuid.uuid4()),
        user_id=str(uuid.uuid4()),
        roleId="RL-000003",
        roleName="Backend Developer",
        readinessScore=None,
        baselineReadinessScore=None,
        analysisType="ROLE",
        vacancyId=None,
        careerLevel="ENTRY",
        industryProfileId=None,
        userSkillProfileId=None,
        profileVersionId=None,
        industryProfileVersion=None,
        scoringConfigVersion=None,
        generatedAt=None,
        prioritySkills=[
            PrioritySkillOut(
                skillId="SK-000100",
                skillName="Docker",
                priorityRank=1,
                learningPriority=0.8,
                gap=1.0,
                requiredProficiencyLevel=None,
                gapLevel="MISSING",
                currentProficiencyLevel=None,
                evidenceSource=None,
                confidence=None,
                demandWeight=0.8,
                studentProficiency=None,
                requiredProficiency=None,
            )
        ],
    )
    dumped = model.model_dump()
    assert dumped["readinessScore"] is None
    assert dumped["vacancyId"] is None
    assert dumped["prioritySkills"][0]["currentProficiencyLevel"] is None
    assert dumped["prioritySkills"][0]["confidence"] is None


@pytest.mark.parametrize(
    "field_name,bad_value",
    [
        ("confidence", -0.01),
        ("confidence", 1.01),
        ("demandWeight", -0.1),
        ("demandWeight", 1.5),
        ("studentProficiency", -0.5),
        ("studentProficiency", 1.2),
        ("requiredProficiency", -0.01),
        ("requiredProficiency", 2.0),
    ],
)
def test_priority_skill_unit_range_rejects_out_of_bounds_values(field_name: str, bad_value: float):
    base = {
        "skillId": "SK-000458",
        "skillName": "Python",
        "priorityRank": 1,
        "learningPriority": 0.45,
        "gap": 0.5,
        field_name: bad_value,
    }
    with pytest.raises(ValidationError):
        PrioritySkillOut.model_validate(base)
