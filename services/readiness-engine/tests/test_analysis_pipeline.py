"""End-to-end API pipeline and failure persistence tests aligned with C03 v1.2."""

import uuid

import pytest
from sqlalchemy import select

from app.models.analysis import Analysis
from app.schemas.analysis import AnalysisCreateRequest, C04AnalysisResponse, PrioritySkillOut
from app.services.analysis_service import AnalysisService
from tests.mock_db import DEFAULT_TEST_USER_ID, SyncSqliteAsyncSession, run_coro


def test_01_successful_post_analysis(client):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "RL-000003",
        "matching_method": "RELATIONSHIP_AWARE",
        "scoring_config_version": "1.0",
    }
    response = client.post("/analyses", json=payload)
    assert response.status_code == 201
    data = response.json()

    assert "analysisId" in data
    assert data["user_id"] == str(DEFAULT_TEST_USER_ID)
    assert data["roleId"] == "RL-000003"
    assert data["roleName"] == "Software Testing Intern"
    assert 0.0 <= data["readinessScore"] <= 1.0
    assert isinstance(data["prioritySkills"], list)
    assert len(data["prioritySkills"]) > 0


def test_02_prefixed_post_analysis_route(client):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "RL-000003",
        "matching_method": "EXACT_BASELINE",
    }
    response = client.post("/readiness/analyses", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["roleId"] == "RL-000003"
    assert 0.0 <= data["readinessScore"] <= 1.0


def test_03_c04_response_exact_field_names_and_casing(client):
    response = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert response.status_code == 201
    c04 = response.json()

    original_top_keys = {
        "analysisId",
        "user_id",
        "roleId",
        "roleName",
        "readinessScore",
        "prioritySkills",
        "baselineReadinessScore",
    }
    assert original_top_keys.issubset(c04.keys())
    assert set(c04.keys()) == set(C04AnalysisResponse.model_fields.keys())
    C04AnalysisResponse.model_validate(c04)
    assert c04["analysisType"] == "ROLE"
    assert c04["vacancyId"] is None
    assert isinstance(c04["generatedAt"], str)
    assert 0.0 <= c04["readinessScore"] <= 1.0
    assert 0.0 <= c04["baselineReadinessScore"] <= 1.0

    original_item_keys = {
        "skillId",
        "skillName",
        "priorityRank",
        "learningPriority",
        "gap",
        "requiredProficiencyLevel",
    }
    for item in c04["prioritySkills"]:
        assert original_item_keys.issubset(item.keys())
        assert set(item.keys()) == set(PrioritySkillOut.model_fields.keys())
        assert isinstance(item["skillId"], str)
        assert isinstance(item["skillName"], str)
        assert isinstance(item["priorityRank"], int)
        assert isinstance(item["learningPriority"], (int, float))
        assert isinstance(item["gap"], (int, float))
        assert item["gapLevel"] in {"MISSING", "PARTIALLY_COVERED", "DEFICIENT"}
        assert isinstance(item["demandWeight"], (int, float)) and 0.0 <= item["demandWeight"] <= 1.0


def test_04_execution_order_and_intermediate_handoff(client):
    res = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert res.status_code == 201
    analysis_id = res.json()["analysisId"]

    detail_res = client.get(f"/analyses/{analysis_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()

    assert detail["status"] == "COMPLETED"
    assert detail["completed_at"] is not None
    assert detail["failure_code"] is None
    assert detail["failure_message"] is None
    assert 0.0 <= detail["readiness_percentage"] <= 100.0
    assert len(detail["skill_results"]) == 5
    assert len(detail["priority_skills"]) > 0

    first_skill = detail["skill_results"][0]
    assert first_skill["capability_coverage"] is not None
    assert first_skill["readiness_satisfaction"] is not None
    assert first_skill["gap"] is not None
    assert first_skill["match_type"] in (
        "EXACT",
        "EQUIVALENT",
        "PARTIAL_RELATIONSHIP",
        "NONE",
    )
    assert first_skill["result_status"] in (
        "MATCHED",
        "PARTIALLY_COVERED",
        "MISSING",
        "UNASSESSED",
    )


def test_05_priority_ordering_and_sequential_ranks(client):
    res = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert res.status_code == 201
    priority_skills = res.json()["prioritySkills"]

    priorities = [p["learningPriority"] for p in priority_skills]
    ranks = [p["priorityRank"] for p in priority_skills]

    assert priorities == sorted(priorities, reverse=True)
    assert ranks == list(range(1, len(priority_skills) + 1))


def test_06_database_persistence_and_retrieval(client):
    post_res = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
    )
    assert post_res.status_code == 201
    analysis_id = post_res.json()["analysisId"]

    detail_res = client.get(f"/analyses/{analysis_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["analysis_id"] == analysis_id
    assert detail_res.json()["c04_payload"] is not None

    c04_res = client.get(f"/analyses/{analysis_id}/c04")
    assert c04_res.status_code == 200
    assert c04_res.json()["analysisId"] == analysis_id


def test_07_invalid_role_reference_returns_400(client):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "NON-EXISTENT-ROLE-9999",
    }
    response = client.post("/analyses", json=payload)
    assert response.status_code == 400
    assert "No published C01 industry profile" in response.json()["detail"]


def test_08_invalid_matching_method_returns_400(client):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "RL-000003",
        "matching_method": "INVALID_METHOD",
    }
    response = client.post("/analyses", json=payload)
    assert response.status_code == 400
    assert "Unsupported matching_method" in response.json()["detail"]


def test_09_nonexistent_analysis_returns_404(client):
    random_id = uuid.uuid4()
    response = client.get(f"/analyses/{random_id}")
    assert response.status_code == 404
    assert f"Analysis with ID '{random_id}' not found" in response.json()["detail"]


def test_10_reproducibility_across_multiple_runs(client):
    payload = {
        "user_id": str(DEFAULT_TEST_USER_ID),
        "role_id": "RL-000003",
        "matching_method": "RELATIONSHIP_AWARE",
        "scoring_config_version": "1.0",
    }
    run1 = client.post("/analyses", json=payload)
    run2 = client.post("/analyses", json=payload)

    assert run1.status_code == 201
    assert run2.status_code == 201

    data1 = run1.json()
    data2 = run2.json()

    assert data1["readinessScore"] == data2["readinessScore"]
    assert len(data1["prioritySkills"]) == len(data2["prioritySkills"])
    for s1, s2 in zip(data1["prioritySkills"], data2["prioritySkills"], strict=True):
        assert s1["skillId"] == s2["skillId"]
        assert s1["priorityRank"] == s2["priorityRank"]
        assert s1["learningPriority"] == s2["learningPriority"]
        assert s1["gap"] == s2["gap"]


def test_11_failure_marks_analysis_failed_in_database(monkeypatch, sync_session):
    service = AnalysisService()

    def broken_match(*args, **kwargs):
        raise RuntimeError("Simulated algorithm computation error")

    monkeypatch.setattr("app.services.analysis_service.match_skills", broken_match)

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id="RL-000003",
        matching_method="RELATIONSHIP_AWARE",
    )
    with pytest.raises(RuntimeError, match="Simulated algorithm computation error"):
        run_coro(service.run_analysis(async_session, req))

    latest_analysis = sync_session.execute(
        select(Analysis).order_by(Analysis.started_at.desc())
    ).scalars().first()

    assert latest_analysis is not None
    assert latest_analysis.status == "FAILED"
    assert latest_analysis.failure_code == "RuntimeError"
    assert "Simulated algorithm computation error" in (
        latest_analysis.failure_message or ""
    )
