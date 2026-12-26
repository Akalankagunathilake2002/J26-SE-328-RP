"""Analysis persistence and rollback integrity tests aligned with C03 v1.2."""

import random
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models.analysis import (
    Analysis,
    AnalysisPrioritySkill,
    AnalysisReport,
    AnalysisSkillResult,
)
from app.schemas.analysis import AnalysisCreateRequest, C04AnalysisResponse, PrioritySkillOut
from app.schemas.profile_validation import ProfileValidationError
from app.services.analysis_service import AnalysisService
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)


def _generate_role_id() -> str:
    return f"RL-{random.randint(100000, 999999)}"


def test_01_persistence_of_analysis_header_record(client, sync_session):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "RL-000003",
        "matching_method": "RELATIONSHIP_AWARE",
        "scoring_config_version": "1.0",
    }
    response = client.post("/analyses", json=payload)
    assert response.status_code == 201
    analysis_id = uuid.UUID(response.json()["analysisId"])

    record = sync_session.execute(
        select(Analysis).where(Analysis.analysis_id == analysis_id)
    ).scalars().first()

    assert record is not None
    assert record.analysis_id == analysis_id
    assert record.user_id == DEFAULT_TEST_USER_ID
    assert record.user_skill_profile_id is not None
    assert record.industry_profile_id is not None
    assert record.ssks_knowledge_version.startswith("ssks-live:")
    assert record.matching_method == "RELATIONSHIP_AWARE"
    assert record.scoring_config_version == "1.0"
    assert record.readiness_percentage is not None
    assert Decimal("0") <= record.readiness_percentage <= Decimal("100")
    assert record.status == "COMPLETED"
    assert record.started_at is not None
    assert record.completed_at is not None
    assert record.completed_at >= record.started_at
    assert record.failure_code is None
    assert record.failure_message is None


def test_02_persistence_of_per_requirement_skill_results(client, sync_session):
    response = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert response.status_code == 201
    analysis_id = uuid.UUID(response.json()["analysisId"])

    skill_results = sync_session.execute(
        select(AnalysisSkillResult).where(AnalysisSkillResult.analysis_id == analysis_id)
    ).scalars().all()

    assert len(skill_results) == 5

    valid_match_types = {"EXACT", "EQUIVALENT", "PARTIAL_RELATIONSHIP", "NONE"}
    valid_result_statuses = {"MATCHED", "PARTIALLY_COVERED", "MISSING", "UNASSESSED"}

    for sr in skill_results:
        assert sr.analysis_id == analysis_id
        assert sr.industry_requirement_id is not None
        assert sr.match_type in valid_match_types
        assert sr.result_status in valid_result_statuses
        assert sr.industry_weight is not None and sr.industry_weight > 0
        if sr.capability_coverage is not None:
            assert Decimal("0") <= sr.capability_coverage <= Decimal("1")
        if sr.user_skill_profile_skill_id is not None:
            assert sr.evidence_confidence is not None


def test_03_persistence_of_priority_skills_ordering_and_scores(client, sync_session):
    response = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert response.status_code == 201
    analysis_id = uuid.UUID(response.json()["analysisId"])

    priorities = sync_session.execute(
        select(AnalysisPrioritySkill)
        .where(AnalysisPrioritySkill.analysis_id == analysis_id)
        .order_by(AnalysisPrioritySkill.priority_rank)
    ).scalars().all()

    assert len(priorities) > 0
    scores = [p.learning_priority for p in priorities]
    ranks = [p.priority_rank for p in priorities]

    assert ranks == list(range(1, len(priorities) + 1))
    assert scores == sorted(scores, reverse=True)

    for p in priorities:
        assert p.analysis_id == analysis_id
        assert p.skill_id.startswith("SK-")
        assert len(p.skill_name) > 0
        assert p.gap > 0


def test_04_persistence_of_c04_report_payload_and_casing(client, sync_session):
    response = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert response.status_code == 201
    analysis_id = uuid.UUID(response.json()["analysisId"])

    report = sync_session.execute(
        select(AnalysisReport).where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "C04_PAYLOAD",
        )
    ).scalars().first()

    assert report is not None
    assert report.report_version == "1.0"
    assert report.status == "GENERATED"
    assert report.generation_method == "SERIALIZED_PAYLOAD"

    data = report.report_payload
    original_top_keys = {
        "analysisId",
        "user_id",
        "roleId",
        "roleName",
        "readinessScore",
        "prioritySkills",
        "baselineReadinessScore",
    }
    assert original_top_keys.issubset(data.keys())
    assert set(data.keys()) == set(C04AnalysisResponse.model_fields.keys())
    validated = C04AnalysisResponse.model_validate(data)
    assert validated.analysisId == str(analysis_id)
    assert data["analysisId"] == str(analysis_id)
    assert data["roleId"] == "RL-000003"
    assert data["roleName"] == "Software Testing Intern"
    assert data["analysisType"] == "ROLE"
    assert data["vacancyId"] is None
    assert isinstance(data["generatedAt"], str)
    assert 0.0 <= data["readinessScore"] <= 1.0
    assert 0.0 <= data["baselineReadinessScore"] <= 1.0

    original_item_keys = {
        "skillId",
        "skillName",
        "priorityRank",
        "learningPriority",
        "gap",
        "requiredProficiencyLevel",
    }
    for item in data["prioritySkills"]:
        assert original_item_keys.issubset(item.keys())
        assert set(item.keys()) == set(PrioritySkillOut.model_fields.keys())
        assert item["skillId"].startswith("SK-")
        assert isinstance(item["skillName"], str)
        assert isinstance(item["priorityRank"], int)
        assert 0.0 <= item["learningPriority"] <= 1.0
        assert 0.0 <= item["gap"] <= 1.0
        assert item["gapLevel"] in {"MISSING", "PARTIALLY_COVERED", "DEFICIENT"}
        assert isinstance(item["demandWeight"], float) and 0.0 <= item["demandWeight"] <= 1.0


def test_05_retrieval_through_both_get_endpoints_after_completion(client):
    post_res = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert post_res.status_code == 201
    analysis_id = post_res.json()["analysisId"]

    detail_res = client.get(f"/analyses/{analysis_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["analysis_id"] == analysis_id
    assert detail["status"] == "COMPLETED"
    assert len(detail["skill_results"]) == 5
    assert len(detail["priority_skills"]) > 0
    assert detail["c04_payload"] is not None

    c04_res = client.get(f"/analyses/{analysis_id}/c04")
    assert c04_res.status_code == 200
    c04_data = c04_res.json()
    assert c04_data["analysisId"] == analysis_id
    assert c04_data["roleId"] == "RL-000003"

    pref_detail = client.get(f"/readiness/analyses/{analysis_id}")
    assert pref_detail.status_code == 200
    pref_c04 = client.get(f"/readiness/analyses/{analysis_id}/c04")
    assert pref_c04.status_code == 200
    assert pref_c04.json() == c04_data


def test_06_consistency_between_persisted_values_and_algorithm_outputs(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id="RL-000003",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
    )
    analysis, c04_payload = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )
    analysis_id = analysis.analysis_id
    score_pct = float(analysis.readiness_percentage)

    saved = run_coro(service.get_analysis_by_id(async_session, analysis_id))
    assert saved is not None
    assert float(saved.readiness_percentage) == score_pct
    assert abs((score_pct / 100.0) - c04_payload["readinessScore"]) < 1e-4

    c04_rep = next(r for r in saved.reports if r.report_type == "C04_PAYLOAD")
    assert c04_rep.report_payload == c04_payload
    assert len(saved.priority_skills) == len(c04_payload["prioritySkills"])

    for db_p, payload_p in zip(
        sorted(saved.priority_skills, key=lambda x: x.priority_rank),
        c04_payload["prioritySkills"],
        strict=True,
    ):
        assert db_p.skill_id == payload_p["skillId"]
        assert db_p.priority_rank == payload_p["priorityRank"]
        assert abs(float(db_p.learning_priority) - payload_p["learningPriority"]) < 1e-4
        assert abs(float(db_p.gap) - payload_p["gap"]) < 1e-4


def test_07_failed_persistence_leaves_zero_partial_child_rows(monkeypatch, sync_session):
    service = AnalysisService()

    def broken_format_c04(*args, **kwargs):
        raise RuntimeError("Simulated failure during result assembly")

    monkeypatch.setattr(
        "app.services.analysis_service.format_c04_payload", broken_format_c04
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID, role_id="RL-000003"
    )
    with pytest.raises(RuntimeError, match="Simulated failure during result assembly"):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    failed_analysis = sync_session.execute(
        select(Analysis)
        .where(Analysis.status == "FAILED")
        .order_by(Analysis.started_at.desc())
    ).scalars().first()

    assert failed_analysis is not None
    assert failed_analysis.status == "FAILED"
    assert "Simulated failure during result assembly" in (
        failed_analysis.failure_message or ""
    )

    for model in (AnalysisSkillResult, AnalysisPrioritySkill, AnalysisReport):
        rows = sync_session.execute(
            select(model).where(model.analysis_id == failed_analysis.analysis_id)
        ).scalars().all()
        assert len(rows) == 0


def test_08_repeated_analysis_requests_create_distinct_records(client, sync_session):
    payload = {"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"}
    res1 = client.post("/analyses", json=payload)
    res2 = client.post("/analyses", json=payload)

    assert res1.status_code == 201
    assert res2.status_code == 201

    id1 = uuid.UUID(res1.json()["analysisId"])
    id2 = uuid.UUID(res2.json()["analysisId"])
    assert id1 != id2

    a1 = sync_session.execute(select(Analysis).where(Analysis.analysis_id == id1)).scalars().first()
    a2 = sync_session.execute(select(Analysis).where(Analysis.analysis_id == id2)).scalars().first()
    assert a1 is not None and a2 is not None
    assert a1.status == "COMPLETED" and a2.status == "COMPLETED"


def test_09_nonexistent_analysis_retrieval(client):
    random_id = uuid.uuid4()
    detail_res = client.get(f"/analyses/{random_id}")
    assert detail_res.status_code == 404
    assert f"Analysis with ID '{random_id}' not found" in detail_res.json()["detail"]

    c04_res = client.get(f"/analyses/{random_id}/c04")
    assert c04_res.status_code == 404
    assert f"Analysis with ID '{random_id}' not found" in c04_res.json()["detail"]

    assert client.get(f"/readiness/analyses/{random_id}").status_code == 404


def test_10_unassessed_requirements_handling_and_exclusion(client, sync_session):
    role_id = _generate_role_id()
    user_id = uuid.uuid4()

    industry_profile = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Data Engineer",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 0.6,
            },
            {
                "skill_id": None,
                "standard_name": "Legacy Tool X",
                "mapping_status": "UNMAPPED",
                "required_proficiency_level": None,
                "required_proficiency_score": None,
                "demand_weight": 0.4,
            },
        ],
    )
    user_profile = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "mapping_status": "VERIFIED",
                "proficiency_level": "ADVANCED",
                "proficiency_score": 0.8,
                "evidence_confidence": 1.0,
            }
        ],
    )

    response = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(industry_profile.id),
            "user_skill_profile_id": str(user_profile.id),
            "role_id": role_id,
        },
    )
    assert response.status_code == 201
    c04_data = response.json()
    analysis_id = uuid.UUID(c04_data["analysisId"])

    # Assessable requirement achieves 100%; unassessed weight 0.4 is excluded
    assert c04_data["readinessScore"] == 1.0

    skill_results = sync_session.execute(
        select(AnalysisSkillResult).where(AnalysisSkillResult.analysis_id == analysis_id)
    ).scalars().all()
    assert len(skill_results) == 2

    req_by_id = {r.id: r.standard_name for r in industry_profile.requirements}
    unassessed_sr = next(
        s for s in skill_results if req_by_id[s.industry_requirement_id] == "Legacy Tool X"
    )
    assert unassessed_sr.match_type == "NONE"
    assert unassessed_sr.result_status == "UNASSESSED"
    assert unassessed_sr.readiness_satisfaction == Decimal("0.0000")
    assert unassessed_sr.gap == Decimal("0.0000")

    priority_skills = sync_session.execute(
        select(AnalysisPrioritySkill).where(AnalysisPrioritySkill.analysis_id == analysis_id)
    ).scalars().all()
    assert not any(p.skill_name == "Legacy Tool X" for p in priority_skills)


def test_11_empty_required_proficiency_level_rejected_by_db_check_and_validator(sync_session):
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=_generate_role_id(),
        role_title="QA Automation Engineer",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Automation",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
            }
        ],
    )

    # DB CHECK constraint blocks invalid empty proficiency level at persistence layer
    with pytest.raises(IntegrityError):
        sync_session.execute(
            text(
                """
                INSERT INTO readiness.industry_profile_requirements
                (id, industry_profile_id, source_requirement_id, skill_id, standard_name, mapping_status, skill_type, demand_weight, demand_frequency, required_proficiency_level)
                VALUES (:id, :pid, :src, 'SK-000101', 'Bad Empty Level', 'VERIFIED', 'TECHNICAL', 0.5, 0.5, '')
                """
            ),
            {"id": str(uuid.uuid4()), "pid": ind.id.hex, "src": str(uuid.uuid4())},
        )
    sync_session.rollback()


def test_12_invalid_required_proficiency_level_fails_cleanly_without_partial_rows(
    monkeypatch, sync_session
):
    # Invalid proficiency tier from upstream C01 fails validation before scoring and leaves 0 child rows
    role_id = _generate_role_id()
    user_id = uuid.uuid4()
    valid_role = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Security Analyst",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Network Security",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
            }
        ],
    )
    user_profile = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Network Security",
                "proficiency_level": "INTERMEDIATE",
                "proficiency_score": 0.8,
                "evidence_confidence": 1.0,
            }
        ],
    )

    service = AnalysisService()

    # Corrupt the in-memory ORM requirement before validation runs inside service
    def _corrupt_and_validate(profile):
        profile.requirements[0].required_proficiency_level = "SUPER_NINJA"
        from app.schemas.profile_validation import validate_industry_profile as real_val

        return real_val(profile)

    monkeypatch.setattr(
        "app.services.analysis_service.validate_industry_profile",
        _corrupt_and_validate,
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        industry_profile_id=valid_role.id,
        user_skill_profile_id=user_profile.id,
        role_id=role_id,
    )

    with pytest.raises(
        ProfileValidationError,
        match="invalid required_proficiency_level 'SUPER_NINJA'",
    ):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    failed_analysis = sync_session.execute(
        select(Analysis)
        .where(Analysis.status == "FAILED")
        .order_by(Analysis.started_at.desc())
    ).scalars().first()

    assert failed_analysis is not None
    assert failed_analysis.status == "FAILED"
    assert "SUPER_NINJA" in (failed_analysis.failure_message or "")

    assert (
        sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )
