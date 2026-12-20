"""Stage 1D tests for read-time enrichment of legacy C04_PAYLOAD reports."""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import AuthenticatedUser, require_authenticated_user
from app.api.routers.analyses import _enrich_legacy_c04_payload
from app.main import app
from app.models.analysis import Analysis, AnalysisReport, AnalysisSkillResult
from app.schemas.analysis import AnalysisCreateRequest
from app.services.analysis_service import AnalysisService
from tests.conftest import DEFAULT_TEST_USER_ID, SyncTestClient
from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)


def _seed_legacy_completed_analysis(
    sync_session: Session,
    *,
    ind_prof,
    stu_prof,
    readiness_score: float,
    legacy_payload: dict,
    skill_results: list[AnalysisSkillResult],
) -> Analysis:
    """Persist an analysis with a legacy C04_PAYLOAD before transitioning it to COMPLETED."""
    now = datetime.now(UTC)
    analysis_id = uuid.UUID(legacy_payload["analysisId"])
    analysis = Analysis(
        analysis_id=analysis_id,
        user_id=stu_prof.user_id,
        user_skill_profile_id=stu_prof.id,
        industry_profile_id=ind_prof.id,
        ssks_knowledge_version="test-ssks-v1",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status="PENDING",
        started_at=now,
    )
    sync_session.add(analysis)
    sync_session.flush()

    for sr in skill_results:
        sr.analysis_id = analysis_id
        sync_session.add(sr)

    sync_session.add(
        AnalysisReport(
            id=uuid.uuid4(),
            analysis_id=analysis_id,
            report_type="C04_PAYLOAD",
            generation_method="SERIALIZED_PAYLOAD",
            status="GENERATED",
            report_version="1.0",
            report_payload=deepcopy(legacy_payload),
        )
    )
    sync_session.flush()

    analysis.status = "PROCESSING"
    sync_session.flush()

    analysis.status = "COMPLETED"
    analysis.readiness_percentage = Decimal(str(round(readiness_score * 100, 2)))
    analysis.total_demand_weight = Decimal("1.0000")
    analysis.completed_at = now
    sync_session.commit()
    return analysis


def test_legacy_role_payload_enriched_via_endpoint_without_mutating_db(
    client: SyncTestClient,
    sync_session: Session,
):
    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-880001",
        role_title="Backend Developer",
        career_level="JUNIOR",
        profile_type="ROLE",
        requirements=[
            {
                "skill_id": "SK-880001",
                "standard_name": "Python",
                "demand_weight": 0.6,
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.85,
            },
            {
                "skill_id": "SK-880002",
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
                "skill_id": "SK-880001",
                "standard_name": "Python",
                "proficiency_level": "BEGINNER",
                "proficiency_score": 0.35,
                "proficiency_source": "ASSESSMENT",
                "evidence_confidence": 0.9,
            }
        ],
    )
    sync_session.commit()

    req_by_skill = {r.skill_id: r for r in ind_prof.requirements}
    stu_py = stu_prof.skills[0]
    analysis_id = uuid.uuid4()
    legacy_payload = {
        "analysisId": str(analysis_id),
        "user_id": str(DEFAULT_TEST_USER_ID),
        "roleId": "RL-880001",
        "roleName": "Backend Developer",
        "readinessScore": 0.35,
        "baselineReadinessScore": 0.35,
        "prioritySkills": [
            {
                "skillId": "SK-880001",
                "skillName": "Python",
                "priorityRank": 1,
                "learningPriority": 0.35,
                "gap": 0.5882,
                "requiredProficiencyLevel": "ADVANCED",
            },
            {
                "skillId": "SK-880002",
                "skillName": "Docker",
                "priorityRank": 2,
                "learningPriority": 0.4,
                "gap": 1.0,
                "requiredProficiencyLevel": "INTERMEDIATE",
            },
        ],
    }

    _seed_legacy_completed_analysis(
        sync_session,
        ind_prof=ind_prof,
        stu_prof=stu_prof,
        readiness_score=0.35,
        legacy_payload=legacy_payload,
        skill_results=[
            AnalysisSkillResult(
                id=uuid.uuid4(),
                user_skill_profile_id=stu_prof.id,
                industry_profile_id=ind_prof.id,
                industry_requirement_id=req_by_skill["SK-880001"].id,
                user_skill_profile_skill_id=stu_py.id,
                match_type="EXACT",
                industry_weight=Decimal("0.6000"),
                required_proficiency_score=Decimal("0.8500"),
                user_proficiency_score=Decimal("0.3500"),
                evidence_confidence=Decimal("0.9000"),
                gap=Decimal("0.5882"),
                result_status="PARTIALLY_COVERED",
            ),
            AnalysisSkillResult(
                id=uuid.uuid4(),
                user_skill_profile_id=stu_prof.id,
                industry_profile_id=ind_prof.id,
                industry_requirement_id=req_by_skill["SK-880002"].id,
                user_skill_profile_skill_id=None,
                match_type="NONE",
                industry_weight=Decimal("0.4000"),
                required_proficiency_score=Decimal("0.6000"),
                user_proficiency_score=None,
                evidence_confidence=None,
                gap=Decimal("1.0000"),
                result_status="MISSING",
            ),
        ],
    )

    resp = client.get(f"/readiness/analyses/{analysis_id}/c04")
    assert resp.status_code == 200
    body = resp.json()

    # Top-level metadata enriched for ROLE
    assert body["analysisType"] == "ROLE"
    assert body["vacancyId"] is None
    assert body["careerLevel"] == "JUNIOR"
    assert body["industryProfileId"] == str(ind_prof.id)
    assert body["userSkillProfileId"] == str(stu_prof.id)
    assert body["profileVersionId"] == stu_prof.profile_version
    assert body["industryProfileVersion"] == ind_prof.profile_version
    assert body["scoringConfigVersion"] == "1.0"
    assert body["generatedAt"] is not None

    by_skill = {s["skillId"]: s for s in body["prioritySkills"]}
    py = by_skill["SK-880001"]
    assert py["gapLevel"] == "PARTIALLY_COVERED"
    assert py["currentProficiencyLevel"] == "BEGINNER"
    assert py["evidenceSource"] == "ASSESSMENT"
    assert py["confidence"] == pytest.approx(0.9)
    assert py["demandWeight"] == pytest.approx(0.6)
    assert py["studentProficiency"] == pytest.approx(0.35)
    assert py["requiredProficiency"] == pytest.approx(0.85)

    # Unmatched missing skill keeps null student evidence
    docker = by_skill["SK-880002"]
    assert docker["gapLevel"] == "MISSING"
    assert docker["currentProficiencyLevel"] is None
    assert docker["evidenceSource"] is None
    assert docker["confidence"] is None
    assert docker["studentProficiency"] is None
    assert docker["demandWeight"] == pytest.approx(0.4)
    assert docker["requiredProficiency"] == pytest.approx(0.6)

    # Stored DB report_payload must remain untouched (read-only enrichment)
    sync_session.expire_all()
    stored_after = sync_session.execute(
        select(AnalysisReport).where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "C04_PAYLOAD",
        )
    ).scalar_one()
    assert stored_after.report_payload == legacy_payload


def test_legacy_vacancy_payload_enriched_with_vacancy_id_and_career_level(
    client: SyncTestClient,
    sync_session: Session,
):
    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-880002",
        role_title="Junior Backend Engineer",
        career_level="JUNIOR",
        profile_type="VACANCY",
        requirements=[
            {
                "skill_id": "SK-880003",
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

    analysis_id = uuid.uuid4()
    legacy_payload = {
        "analysisId": str(analysis_id),
        "user_id": str(DEFAULT_TEST_USER_ID),
        "roleId": "RL-880002",
        "roleName": "Junior Backend Engineer",
        "readinessScore": 0.0,
        "baselineReadinessScore": 0.0,
        "prioritySkills": [
            {
                "skillId": "SK-880003",
                "skillName": "PostgreSQL",
                "priorityRank": 1,
                "learningPriority": 1.0,
                "gap": 1.0,
                "requiredProficiencyLevel": "INTERMEDIATE",
            }
        ],
    }
    _seed_legacy_completed_analysis(
        sync_session,
        ind_prof=ind_prof,
        stu_prof=stu_prof,
        readiness_score=0.0,
        legacy_payload=legacy_payload,
        skill_results=[
            AnalysisSkillResult(
                id=uuid.uuid4(),
                user_skill_profile_id=stu_prof.id,
                industry_profile_id=ind_prof.id,
                industry_requirement_id=ind_prof.requirements[0].id,
                user_skill_profile_skill_id=None,
                match_type="NONE",
                industry_weight=Decimal("1.0000"),
                required_proficiency_score=Decimal("0.6500"),
                user_proficiency_score=None,
                evidence_confidence=None,
                gap=Decimal("1.0000"),
                result_status="MISSING",
            )
        ],
    )

    resp = client.get(f"/readiness/analyses/{analysis_id}/c04")
    assert resp.status_code == 200
    body = resp.json()
    assert body["analysisType"] == "VACANCY"
    assert body["vacancyId"] == str(ind_prof.vacancy_id)
    assert body["careerLevel"] == "JUNIOR"
    assert body["prioritySkills"][0]["gapLevel"] == "MISSING"
    assert body["prioritySkills"][0]["currentProficiencyLevel"] is None


def test_already_enriched_payload_is_preserved_and_input_not_mutated():
    existing_time = "2026-12-01T10:00:00+00:00"
    stage1c_payload = {
        "analysisId": "an-1",
        "user_id": "usr-1",
        "roleId": "RL-1",
        "roleName": "Backend Developer",
        "readinessScore": 0.62,
        "baselineReadinessScore": 0.5,
        "analysisType": "ROLE",
        "vacancyId": None,
        "careerLevel": "JUNIOR",
        "industryProfileId": "ind-stored",
        "userSkillProfileId": "stu-stored",
        "profileVersionId": "v-stored",
        "industryProfileVersion": "ind-v-stored",
        "scoringConfigVersion": "1.0-stored",
        "generatedAt": existing_time,
        "prioritySkills": [
            {
                "skillId": "SK-1",
                "skillName": "Python",
                "priorityRank": 1,
                "learningPriority": 0.3,
                "gap": 0.5,
                "requiredProficiencyLevel": "INTERMEDIATE",
                "gapLevel": "PARTIALLY_COVERED",
                "currentProficiencyLevel": "BEGINNER",
                "evidenceSource": "SELF_REPORTED",
                "confidence": 0.77,
                "demandWeight": 0.6,
                "studentProficiency": 0.3,
                "requiredProficiency": 0.8,
            }
        ],
    }
    snapshot = deepcopy(stage1c_payload)

    fake_analysis = SimpleNamespace(
        industry_profile_id="ind-other",
        user_skill_profile_id="stu-other",
        scoring_config_version="9.9",
        completed_at=datetime.now(UTC),
        industry_profile=SimpleNamespace(
            profile_type="VACANCY",
            vacancy_id=None,
            career_level="SENIOR",
            profile_version="ind-v-other",
        ),
        user_skill_profile=SimpleNamespace(profile_version="v-other"),
        skill_results=[],
    )

    result = _enrich_legacy_c04_payload(stage1c_payload, fake_analysis)
    assert result == snapshot
    assert stage1c_payload == snapshot


def test_ambiguous_skill_matching_does_not_attach_incorrect_evidence():
    legacy = {
        "analysisId": "an-2",
        "user_id": "usr-2",
        "roleId": "RL-2",
        "roleName": "Developer",
        "readinessScore": 0.5,
        "prioritySkills": [
            {
                "skillId": "SK-DUP",
                "skillName": "AmbiguousSkill",
                "priorityRank": 1,
                "learningPriority": 0.5,
                "gap": 0.5,
                "requiredProficiencyLevel": "INTERMEDIATE",
            }
        ],
    }
    # Two indistinguishable AnalysisSkillResult rows with same skill_id and standard_name
    sr1 = SimpleNamespace(
        industry_requirement=SimpleNamespace(skill_id="SK-DUP", standard_name="AmbiguousSkill"),
        user_skill_profile_skill=SimpleNamespace(
            proficiency_level="BEGINNER", proficiency_source="ASSESSMENT", evidence_confidence=Decimal("0.8")
        ),
        result_status="PARTIALLY_COVERED",
        evidence_confidence=Decimal("0.8"),
        industry_weight=Decimal("0.5"),
        user_proficiency_score=Decimal("0.3"),
        required_proficiency_score=Decimal("0.6"),
    )
    sr2 = SimpleNamespace(
        industry_requirement=SimpleNamespace(skill_id="SK-DUP", standard_name="AmbiguousSkill"),
        user_skill_profile_skill=SimpleNamespace(
            proficiency_level="ADVANCED", proficiency_source="SELF_REPORTED", evidence_confidence=Decimal("0.4")
        ),
        result_status="MISSING",
        evidence_confidence=Decimal("0.4"),
        industry_weight=Decimal("0.9"),
        user_proficiency_score=None,
        required_proficiency_score=Decimal("0.9"),
    )
    fake_analysis = SimpleNamespace(
        industry_profile_id=None,
        user_skill_profile_id=None,
        scoring_config_version=None,
        completed_at=None,
        industry_profile=None,
        user_skill_profile=None,
        skill_results=[sr1, sr2],
    )

    result = _enrich_legacy_c04_payload(legacy, fake_analysis)
    skill = result["prioritySkills"][0]
    assert skill["gapLevel"] is None
    assert skill["currentProficiencyLevel"] is None
    assert skill["evidenceSource"] is None
    assert skill["confidence"] is None
    assert skill["demandWeight"] is None
    assert skill["studentProficiency"] is None
    assert skill["requiredProficiency"] is None


def test_c04_endpoint_auth_and_ownership_remain_enforced(
    client: SyncTestClient,
    sync_session: Session,
):
    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-880003",
        role_title="Backend Developer",
        career_level="JUNIOR",
        profile_type="ROLE",
        requirements=[
            {
                "skill_id": "SK-880004",
                "standard_name": "SQL",
                "demand_weight": 1.0,
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.6,
            }
        ],
    )
    stu_prof = create_v1_2_user_profile(sync_session, user_id=DEFAULT_TEST_USER_ID, skills=[])
    sync_session.commit()

    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        user_skill_profile_id=stu_prof.id,
        industry_profile_id=ind_prof.id,
    )
    analysis, _ = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    saved_override = app.dependency_overrides.pop(require_authenticated_user, None)
    try:
        assert client.get(f"/readiness/analyses/{analysis.analysis_id}/c04").status_code == 401

        other_user = uuid.uuid4()

        async def _other_user():
            return AuthenticatedUser(user_id=other_user, role="user")

        app.dependency_overrides[require_authenticated_user] = _other_user
        assert client.get(f"/readiness/analyses/{analysis.analysis_id}/c04").status_code == 403
    finally:
        if saved_override is not None:
            app.dependency_overrides[require_authenticated_user] = saved_override
        else:
            app.dependency_overrides.pop(require_authenticated_user, None)
