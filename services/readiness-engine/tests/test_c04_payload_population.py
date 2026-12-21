"""Stage 1C tests for enriched C04 payload population and persistence."""

from __future__ import annotations

from datetime import datetime
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.algorithms.priorities import PrioritySkillResult, format_c04_payload
from app.models.analysis import AnalysisReport
from app.schemas.analysis import AnalysisCreateRequest, C04AnalysisResponse
from app.services.analysis_service import AnalysisService
from tests.conftest import DEFAULT_TEST_USER_ID
from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)


def test_format_c04_payload_original_calling_pattern_is_preserved():
    items = [
        PrioritySkillResult(
            priority_rank=1,
            industry_requirement_id="req-1",
            required_canonical_skill_id="SK-000100",
            required_skill_name="Python",
            learning_priority=0.45,
            capability_gap=0.5,
            demand_weight=0.9,
            required_proficiency=0.8,
            student_proficiency=0.4,
            gap_classification="PARTIALLY_COVERED",
            required_proficiency_level="INTERMEDIATE",
        )
    ]
    payload = format_c04_payload(
        priority_skills=items,
        role_name="Backend Developer",
        readiness_score=62.0,
        analysis_id="an-1",
        user_id="usr-1",
        role_id="RL-1",
    )
    assert set(payload.keys()) == {
        "analysisId",
        "user_id",
        "roleId",
        "roleName",
        "readinessScore",
        "prioritySkills",
    }
    assert payload["readinessScore"] == 0.62
    assert set(payload["prioritySkills"][0].keys()) == {
        "skillId",
        "skillName",
        "priorityRank",
        "learningPriority",
        "gap",
        "requiredProficiencyLevel",
    }


def test_new_role_analysis_populates_enriched_c04_payload_and_skill_evidence(
    sync_session: Session,
):
    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-770001",
        role_title="Backend Developer",
        career_level="JUNIOR",
        profile_type="ROLE",
        requirements=[
            {
                "skill_id": "SK-770001",
                "standard_name": "Python",
                "demand_weight": 0.6,
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.85,
            },
            {
                "skill_id": "SK-770002",
                "standard_name": "Docker",
                "demand_weight": 0.4,
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.6,
            },
        ],
    )
    stu_prof = create_v1_2_user_profile(
        sync_session,
        user_id=DEFAULT_TEST_USER_ID,
        skills=[
            {
                "skill_id": "SK-770001",
                "standard_name": "Python",
                "proficiency_level": "BEGINNER",
                "proficiency_score": 0.35,
                "proficiency_source": "ASSESSMENT",
                "evidence_confidence": 0.9,
            }
        ],
    )
    sync_session.commit()

    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        user_skill_profile_id=stu_prof.id,
        industry_profile_id=ind_prof.id,
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
    )
    analysis, c04 = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    assert analysis.status == "COMPLETED"
    assert analysis.completed_at is not None
    assert 0.0 <= c04["readinessScore"] <= 1.0
    assert "baselineReadinessScore" in c04

    # Top-level metadata
    assert c04["analysisType"] == "ROLE"
    assert c04["vacancyId"] is None
    assert c04["careerLevel"] == "JUNIOR"
    assert c04["industryProfileId"] == str(ind_prof.id)
    assert c04["userSkillProfileId"] == str(stu_prof.id)
    assert c04["profileVersionId"] == stu_prof.profile_version
    assert c04["industryProfileVersion"] == ind_prof.profile_version
    assert c04["scoringConfigVersion"] == "1.0"
    # SQLite returns naive UTC datetimes while Postgres returns tz-aware UTC; compare without tzinfo
    assert c04["generatedAt"] is not None
    assert (
        datetime.fromisoformat(c04["generatedAt"]).replace(tzinfo=None)
        == analysis.completed_at.replace(tzinfo=None)
    )

    # Matched partial skill vs unmatched missing skill
    by_skill = {item["skillId"]: item for item in c04["prioritySkills"]}
    python_item = by_skill["SK-770001"]
    assert python_item["gapLevel"] == "PARTIALLY_COVERED"
    assert python_item["currentProficiencyLevel"] == "BEGINNER"
    assert python_item["evidenceSource"] == "ASSESSMENT"
    assert python_item["confidence"] == pytest.approx(0.9)
    assert python_item["demandWeight"] == pytest.approx(0.6)
    assert python_item["studentProficiency"] == pytest.approx(0.35)
    assert python_item["requiredProficiency"] == pytest.approx(0.85)

    docker_item = by_skill["SK-770002"]
    assert docker_item["gapLevel"] == "MISSING"
    assert docker_item["currentProficiencyLevel"] is None
    assert docker_item["evidenceSource"] is None
    assert docker_item["confidence"] is None
    assert docker_item["studentProficiency"] is None
    assert docker_item["demandWeight"] == pytest.approx(0.4)
    assert docker_item["requiredProficiency"] == pytest.approx(0.6)

    # Persisted C04_PAYLOAD report matches and validates against C04AnalysisResponse
    report = sync_session.execute(
        select(AnalysisReport).where(
            AnalysisReport.analysis_id == analysis.analysis_id,
            AnalysisReport.report_type == "C04_PAYLOAD",
        )
    ).scalar_one()
    assert report.report_payload == c04
    validated = C04AnalysisResponse.model_validate(c04)
    assert validated.analysisType == "ROLE"


def test_new_vacancy_analysis_populates_vacancy_id_and_type(sync_session: Session):
    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-770002",
        role_title="Junior Backend Engineer",
        career_level="JUNIOR",
        profile_type="VACANCY",
        requirements=[
            {
                "skill_id": "SK-770003",
                "standard_name": "PostgreSQL",
                "demand_weight": 1.0,
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.65,
            }
        ],
    )
    stu_prof = create_v1_2_user_profile(
        sync_session,
        user_id=DEFAULT_TEST_USER_ID,
        skills=[],
    )
    sync_session.commit()

    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        user_skill_profile_id=stu_prof.id,
        industry_profile_id=ind_prof.id,
        target_type="VACANCY",
    )
    analysis, c04 = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    assert analysis.status == "COMPLETED"
    assert c04["analysisType"] == "VACANCY"
    assert c04["vacancyId"] == str(ind_prof.vacancy_id)
    assert c04["vacancyId"] is not None
    assert c04["industryProfileId"] == str(ind_prof.id)
    assert c04["userSkillProfileId"] == str(stu_prof.id)
    assert c04["prioritySkills"][0]["gapLevel"] == "MISSING"
    assert c04["prioritySkills"][0]["currentProficiencyLevel"] is None
    C04AnalysisResponse.model_validate(c04)
