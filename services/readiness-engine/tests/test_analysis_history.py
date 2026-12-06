"""Analysis history endpoint tests aligned with C03 v1.2 schema and DTOs."""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models.analysis import Analysis, AnalysisStatus
from tests.mock_db import (
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
)


def _generate_role_id() -> str:
    return f"RL-{random.randint(100000, 999999)}"


def test_01_empty_history(client):
    unregistered_user_id = uuid.uuid4()
    response = client.get(f"/analyses?user_id={unregistered_user_id}")
    assert response.status_code == 200

    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0
    assert data["limit"] == 20
    assert data["offset"] == 0


def test_02_listing_multiple_analyses_and_metadata(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind_prof = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Senior Python Architect",
        career_level="SENIOR",
        requirements=[
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
            }
        ],
    )
    user_prof = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "proficiency_level": "ADVANCED",
                "proficiency_score": 0.8,
                "evidence_confidence": 1.0,
            }
        ],
    )

    for _ in range(2):
        create_resp = client.post(
            "/analyses",
            json={
                "industry_profile_id": str(ind_prof.id),
                "user_skill_profile_id": str(user_prof.id),
                "role_id": role_id,
            },
        )
        assert create_resp.status_code == 201

    resp = client.get(f"/analyses?user_id={user_id}")
    assert resp.status_code == 200
    data = resp.json()

    assert data["total"] == 2
    assert len(data["items"]) == 2

    for item in data["items"]:
        assert uuid.UUID(item["analysisId"])
        assert item["user_id"] == str(user_id)
        assert item["roleId"] == role_id
        assert item["roleName"] == "Senior Python Architect"
        assert item["status"] == "COMPLETED"
        assert item["readiness_percentage"] == 100.0
        assert item["readinessScore"] == 100.0
        assert item["ssks_knowledge_version"].startswith("ssks-live:")
        assert item["createdAt"] is not None
        assert item["completedAt"] is not None

        assert "skill_results" not in item
        assert "priority_skills" not in item
        assert "prioritySkills" not in item
        assert "c04_payload" not in item
        assert "reports" not in item


def test_03_isolation_between_users(client, sync_session):
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    role_id_a = _generate_role_id()
    role_id_b = _generate_role_id()

    ind_a = create_v1_2_industry_profile(
        sync_session, role_id=role_id_a, role_title="Role A", requirements=[{"standard_name": "Python"}]
    )
    ind_b = create_v1_2_industry_profile(
        sync_session, role_id=role_id_b, role_title="Role B", requirements=[{"standard_name": "Java"}]
    )
    usr_a = create_v1_2_user_profile(
        sync_session, user_id=user_a, skills=[{"standard_name": "Python"}]
    )
    usr_b = create_v1_2_user_profile(
        sync_session, user_id=user_b, skills=[{"standard_name": "Java"}]
    )

    resp_a = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind_a.id),
            "user_skill_profile_id": str(usr_a.id),
            "role_id": role_id_a,
        },
    )
    assert resp_a.status_code == 201
    analysis_a_id = resp_a.json()["analysisId"]

    resp_b = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind_b.id),
            "user_skill_profile_id": str(usr_b.id),
            "role_id": role_id_b,
        },
    )
    assert resp_b.status_code == 201
    analysis_b_id = resp_b.json()["analysisId"]

    get_a = client.get(f"/analyses?user_id={user_a}")
    assert get_a.status_code == 200
    items_a = get_a.json()["items"]
    assert len(items_a) == 1
    assert items_a[0]["analysisId"] == analysis_a_id
    assert items_a[0]["user_id"] == str(user_a)

    get_b = client.get(f"/analyses?user_id={user_b}")
    assert get_b.status_code == 200
    items_b = get_b.json()["items"]
    assert len(items_b) == 1
    assert items_b[0]["analysisId"] == analysis_b_id
    assert items_b[0]["user_id"] == str(user_b)

    header_a = client.get("/analyses", headers={"X-User-Id": str(user_a)})
    assert header_a.status_code == 200
    assert len(header_a.json()["items"]) == 1
    assert header_a.json()["items"][0]["analysisId"] == analysis_a_id

    header_b = client.get("/analyses", headers={"X-User-Id": str(user_b)})
    assert header_b.status_code == 200
    assert len(header_b.json()["items"]) == 1
    assert header_b.json()["items"][0]["analysisId"] == analysis_b_id


def test_04_pagination_and_deterministic_ordering(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()
    base_time = datetime.now(UTC) - timedelta(hours=5)

    ind_prof = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Ordering Test Role", requirements=[{"standard_name": "SQL"}]
    )
    usr_prof = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "SQL"}]
    )

    analysis_ids = []
    for i in range(4):
        an = Analysis(
            analysis_id=uuid.uuid4(),
            user_id=user_id,
            user_skill_profile_id=usr_prof.id,
            industry_profile_id=ind_prof.id,
            ssks_knowledge_version="ssks-live:test",
            matching_method="RELATIONSHIP_AWARE",
            scoring_config_version="1.0",
            status=AnalysisStatus.PENDING.value,
            readiness_percentage=None,
            started_at=base_time + timedelta(minutes=i * 10),
        )
        sync_session.add(an)
        analysis_ids.append(str(an.analysis_id))
    sync_session.commit()

    page1 = client.get(f"/analyses?user_id={user_id}&limit=2&offset=0")
    assert page1.status_code == 200
    d1 = page1.json()
    assert d1["total"] == 4
    assert d1["limit"] == 2
    assert d1["offset"] == 0
    assert [it["analysisId"] for it in d1["items"]] == [analysis_ids[3], analysis_ids[2]]

    page2 = client.get(f"/analyses?user_id={user_id}&limit=2&offset=2")
    assert page2.status_code == 200
    d2 = page2.json()
    assert d2["total"] == 4
    assert [it["analysisId"] for it in d2["items"]] == [analysis_ids[1], analysis_ids[0]]


def test_05_status_filtering(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()
    now = datetime.now(UTC)

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Status Role", requirements=[{"standard_name": "Python"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "Python"}]
    )

    for status_val, pct, fcode, fmsg in [
        (AnalysisStatus.PENDING.value, None, None, None),
        (AnalysisStatus.PROCESSING.value, None, None, None),
        (AnalysisStatus.FAILED.value, None, "ValidationError", "Failed during run"),
    ]:
        sync_session.add(
            Analysis(
                analysis_id=uuid.uuid4(),
                user_id=user_id,
                user_skill_profile_id=usr.id,
                industry_profile_id=ind.id,
                ssks_knowledge_version="ssks-live:test",
                matching_method="RELATIONSHIP_AWARE",
                scoring_config_version="1.0",
                status=status_val,
                readiness_percentage=pct,
                failure_code=fcode,
                failure_message=fmsg,
                started_at=now,
                completed_at=now if status_val == "FAILED" else None,
            )
        )
    sync_session.commit()

    resp_completed = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind.id),
            "user_skill_profile_id": str(usr.id),
            "role_id": role_id,
        },
    )
    assert resp_completed.status_code == 201

    for status_val in ("COMPLETED", "PENDING", "PROCESSING", "FAILED"):
        r = client.get(f"/analyses?user_id={user_id}&status={status_val}")
        assert r.status_code == 200
        assert r.json()["total"] == 1
        assert r.json()["items"][0]["status"] == status_val


def test_06_role_filtering(client, sync_session):
    user_id = uuid.uuid4()
    role_1 = _generate_role_id()
    role_2 = _generate_role_id()

    ind1 = create_v1_2_industry_profile(
        sync_session, role_id=role_1, role_title="Role One", requirements=[{"standard_name": "Python"}]
    )
    ind2 = create_v1_2_industry_profile(
        sync_session, role_id=role_2, role_title="Role Two", requirements=[{"standard_name": "SQL"}]
    )
    usr = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {"skill_id": "SK-100001", "standard_name": "Python"},
            {"skill_id": "SK-100002", "standard_name": "SQL"},
        ],
    )

    assert (
        client.post(
            "/analyses",
            json={
                "industry_profile_id": str(ind1.id),
                "user_skill_profile_id": str(usr.id),
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/analyses",
            json={
                "industry_profile_id": str(ind2.id),
                "user_skill_profile_id": str(usr.id),
            },
        ).status_code
        == 201
    )

    resp = client.get(f"/analyses?user_id={user_id}&role_id={role_1}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["items"][0]["roleId"] == role_1


def test_07_invalid_pagination_values(client):
    assert client.get("/analyses?limit=0").status_code == 422
    assert client.get("/analyses?limit=-5").status_code == 422
    assert client.get("/analyses?limit=101").status_code == 422
    assert client.get("/analyses?offset=-1").status_code == 422
    assert client.get("/analyses?limit=notanumber").status_code == 422
    assert client.get("/analyses?user_id=invalid-uuid-string").status_code == 422


def test_08_correct_metadata_for_different_statuses(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()
    now = datetime.now(UTC)

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Platform Engineer", requirements=[{"standard_name": "Kubernetes"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "Kubernetes"}]
    )

    # Create a completed analysis via API so lifecycle triggers are satisfied naturally
    comp_resp = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind.id),
            "user_skill_profile_id": str(usr.id),
        },
    )
    assert comp_resp.status_code == 201

    pend = Analysis(
        analysis_id=uuid.uuid4(),
        user_id=user_id,
        user_skill_profile_id=usr.id,
        industry_profile_id=ind.id,
        ssks_knowledge_version="ssks-live:test",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status="PENDING",
        readiness_percentage=None,
        started_at=now - timedelta(minutes=3),
        completed_at=None,
    )
    proc = Analysis(
        analysis_id=uuid.uuid4(),
        user_id=user_id,
        user_skill_profile_id=usr.id,
        industry_profile_id=ind.id,
        ssks_knowledge_version="ssks-live:test",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status="PROCESSING",
        readiness_percentage=None,
        started_at=now - timedelta(minutes=2),
        completed_at=None,
    )
    fail = Analysis(
        analysis_id=uuid.uuid4(),
        user_id=user_id,
        user_skill_profile_id=usr.id,
        industry_profile_id=ind.id,
        ssks_knowledge_version="ssks-live:test",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status="FAILED",
        failure_code="NO_ASSESSABLE_REQUIREMENTS",
        failure_message="No assessable requirements",
        readiness_percentage=None,
        started_at=now - timedelta(minutes=1),
        completed_at=now,
    )
    sync_session.add_all([pend, proc, fail])
    sync_session.commit()

    res = client.get(f"/analyses?user_id={user_id}")
    assert res.status_code == 200
    items = {item["status"]: item for item in res.json()["items"]}

    assert items["COMPLETED"]["readiness_percentage"] == 100.0
    assert items["COMPLETED"]["readinessScore"] == 100.0
    assert items["COMPLETED"]["completedAt"] is not None
    assert items["COMPLETED"]["roleId"] == role_id
    assert items["COMPLETED"]["roleName"] == "Platform Engineer"

    assert items["PENDING"]["readiness_percentage"] is None
    assert items["PENDING"]["readinessScore"] is None
    assert items["PENDING"]["completedAt"] is None

    assert items["PROCESSING"]["readiness_percentage"] is None
    assert items["PROCESSING"]["readinessScore"] is None
    assert items["PROCESSING"]["completedAt"] is None

    assert items["FAILED"]["readiness_percentage"] is None
    assert items["FAILED"]["readinessScore"] is None
    assert items["FAILED"]["failure_code"] == "NO_ASSESSABLE_REQUIREMENTS"
    assert items["FAILED"]["failure_message"] == "No assessable requirements"
    assert items["FAILED"]["completedAt"] is not None


def test_09_no_changes_to_detail_and_c04_endpoints(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Cloud Architect", requirements=[{"standard_name": "Terraform"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "Terraform"}]
    )

    create_resp = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind.id),
            "user_skill_profile_id": str(usr.id),
            "role_id": role_id,
        },
    )
    assert create_resp.status_code == 201
    analysis_id = create_resp.json()["analysisId"]

    detail_resp = client.get(f"/analyses/{analysis_id}")
    assert detail_resp.status_code == 200
    detail_data = detail_resp.json()
    assert detail_data["analysis_id"] == analysis_id
    assert "skill_results" in detail_data
    assert "priority_skills" in detail_data
    assert "c04_payload" in detail_data

    c04_resp = client.get(f"/analyses/{analysis_id}/c04")
    assert c04_resp.status_code == 200
    c04_data = c04_resp.json()
    assert c04_data["analysisId"] == analysis_id
    assert "prioritySkills" in c04_data
    assert "readinessScore" in c04_data


def test_10_readiness_prefix_routing(client):
    user_id = uuid.uuid4()
    resp_standard = client.get(f"/analyses?user_id={user_id}")
    resp_prefixed = client.get(f"/readiness/analyses?user_id={user_id}")

    assert resp_standard.status_code == 200
    assert resp_prefixed.status_code == 200
    assert resp_standard.json() == resp_prefixed.json()
