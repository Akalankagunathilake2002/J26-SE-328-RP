"""Explanation report generation and API retrieval tests aligned with C03 v1.2."""

import random
import uuid
from types import SimpleNamespace

from sqlalchemy import select

from app.models.analysis import (
    Analysis,
    AnalysisReport,
    AnalysisSkillResult,
    AnalysisStatus,
)
from app.schemas.analysis import C04AnalysisResponse, PrioritySkillOut
from app.services.explanation_service import (
    build_readiness_summary,
    build_skill_explanation,
    interpret_readiness_score,
)
from tests.mock_db import (
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
)


def _generate_role_id() -> str:
    return f"RL-{random.randint(100000, 999999)}"


def test_01_readiness_score_interpretation_tiers():
    tier, expl = interpret_readiness_score(92.0)
    assert tier == "High Readiness"
    assert "92.0%" in expl

    tier, expl = interpret_readiness_score(78.5)
    assert tier == "Moderate Readiness"
    assert "78.5%" in expl

    tier, expl = interpret_readiness_score(62.0)
    assert tier == "Developing Readiness"
    assert "62.0%" in expl

    tier, expl = interpret_readiness_score(35.0)
    assert tier == "Low Readiness"
    assert "35.0%" in expl

    tier, expl = interpret_readiness_score(None)
    assert tier == "Not Computed"


def test_02_skill_explanation_deterministic_templates():
    # Exact match satisfied
    req_exact = SimpleNamespace(
        standard_name="Python",
        required_proficiency_level="INTERMEDIATE",
        skill_id="SK-000001",
    )
    stu_exact = SimpleNamespace(
        standard_name="Python",
        proficiency_level="ADVANCED",
        skill_id="SK-000001",
        proficiency_source="ASSESSMENT",
    )
    sr_exact = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=uuid.uuid4(),
        match_type="EXACT",
        coverage_coefficient=1.0,
        industry_weight=1.0,
        readiness_satisfaction=1.0,
        gap=0.0,
        result_status="MATCHED",
    )
    out_exact = build_skill_explanation(
        sr_exact,
        total_assessable_weight=2.0,
        req_override=req_exact,
        stu_override=stu_exact,
    )
    assert "Direct exact match" in out_exact.explanation
    assert out_exact.readinessContribution == 50.0
    assert out_exact.maxPotentialContribution == 50.0
    assert "Contributed 50.0 points" in out_exact.contributionExplanation

    # Relationship match with partial satisfaction
    rel_uuid = uuid.uuid4()
    req_rel = SimpleNamespace(
        standard_name="FastAPI",
        required_proficiency_level="ADVANCED",
        skill_id="SK-000111",
    )
    stu_rel = SimpleNamespace(
        standard_name="Flask",
        proficiency_level="INTERMEDIATE",
        skill_id="SK-000112",
        proficiency_source="ASSESSMENT",
    )
    sr_rel = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=uuid.uuid4(),
        match_type="PARTIAL_RELATIONSHIP",
        relationship_id=rel_uuid,
        relationship_type="NARROWER_THAN",
        relationship_direction="STUDENT_IS_SOURCE",
        relationship_coefficient=0.7,
        coverage_coefficient=0.7,
        industry_weight=1.0,
        readiness_satisfaction=0.5,
        gap=0.35,
        result_status="PARTIALLY_COVERED",
    )
    out_rel = build_skill_explanation(
        sr_rel,
        total_assessable_weight=2.0,
        req_override=req_rel,
        stu_override=stu_rel,
    )
    assert str(rel_uuid) in out_rel.explanation
    assert "70% coverage credit" in out_rel.explanation
    assert out_rel.readinessContribution == 25.0

    # Missing skill
    req_missing = SimpleNamespace(
        standard_name="Kubernetes",
        required_proficiency_level="INTERMEDIATE",
        skill_id="SK-000900",
    )
    sr_missing = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=None,
        match_type="NONE",
        coverage_coefficient=0.0,
        industry_weight=1.0,
        readiness_satisfaction=0.0,
        gap=0.7,
        result_status="MISSING",
    )
    out_missing = build_skill_explanation(
        sr_missing, total_assessable_weight=2.0, req_override=req_missing
    )
    assert "No demonstrated skill found" in out_missing.explanation
    assert out_missing.readinessContribution == 0.0

    # Unassessed skill
    req_unassessed = SimpleNamespace(
        standard_name="Legacy Tool",
        required_proficiency_level=None,
        skill_id=None,
    )
    sr_unassessed = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=None,
        match_type="NONE",
        coverage_coefficient=None,
        industry_weight=1.0,
        readiness_satisfaction=None,
        gap=None,
        result_status="UNASSESSED",
    )
    out_unassessed = build_skill_explanation(
        sr_unassessed, total_assessable_weight=2.0, req_override=req_unassessed
    )
    assert "UNASSESSED" in out_unassessed.explanation
    assert out_unassessed.readinessContribution == 0.0
    assert (
        "excluded from the scoring denominator"
        in out_unassessed.contributionExplanation
    )


def test_03_completed_analysis_explanation_report(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Backend Microservices Engineer",
        requirements=[
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
            },
            {
                "skill_id": "SK-000002",
                "standard_name": "Docker",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 0.8,
            },
        ],
    )
    usr = create_v1_2_user_profile(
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

    report_resp = client.get(f"/analyses/{analysis_id}/report")
    assert report_resp.status_code == 200
    report_data = report_resp.json()

    assert report_data["analysisId"] == analysis_id
    assert report_data["user_id"] == str(user_id)
    assert report_data["roleId"] == role_id
    assert report_data["roleName"] == "Backend Microservices Engineer"
    assert report_data["status"] == "COMPLETED"
    assert report_data["reportVersion"] == "1.0"
    assert report_data["generatedAt"] is not None

    summary = report_data["readinessSummary"]
    assert summary["readinessScore"] > 0.0
    assert summary["tier"] in [
        "High Readiness",
        "Moderate Readiness",
        "Developing Readiness",
        "Low Readiness",
    ]
    assert summary["totalRequirements"] == 2
    assert summary["assessableRequirements"] == 2
    assert summary["satisfiedCount"] == 1
    assert summary["missingCount"] == 1

    skill_expls = {s["skillName"]: s for s in report_data["skillExplanations"]}
    assert "Python" in skill_expls
    assert "Docker" in skill_expls
    assert skill_expls["Python"]["resultStatus"] == "MATCHED"
    assert "Direct exact match" in skill_expls["Python"]["explanation"]
    assert skill_expls["Docker"]["resultStatus"] == "MISSING"
    assert "No demonstrated skill found" in skill_expls["Docker"]["explanation"]

    priority_expls = report_data["priorityExplanations"]
    assert len(priority_expls) == 1
    docker_priority = priority_expls[0]
    assert docker_priority["skillName"] == "Docker"
    assert docker_priority["priorityRank"] == 1
    assert "Ranked #1 learning priority" in docker_priority["explanation"]
    assert "industry demand weight of 0.80" in docker_priority["explanation"]


def test_04_verified_relationship_explanations(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    # Seeded SSKS relationship: PostgreSQL (SK-000020) NARROWER_THAN Relational Databases (SK-000010)
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Relational DB Specialist",
        requirements=[
            {
                "skill_id": "SK-000010",
                "standard_name": "Relational Databases",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 1.0,
            }
        ],
    )
    usr = create_v1_2_user_profile(
        sync_session,
        user_id=user_id,
        skills=[
            {
                "skill_id": "SK-000020",
                "standard_name": "PostgreSQL",
                "proficiency_level": "INTERMEDIATE",
                "proficiency_score": 0.7,
                "evidence_confidence": 1.0,
            }
        ],
    )

    create_resp = client.post(
        "/analyses",
        json={
            "industry_profile_id": str(ind.id),
            "user_skill_profile_id": str(usr.id),
        },
    )
    assert create_resp.status_code == 201
    target_analysis_id = create_resp.json()["analysisId"]

    resp = client.get(f"/analyses/{target_analysis_id}/report")
    assert resp.status_code == 200
    data = resp.json()

    assert len(data["relationshipExplanations"]) == 1
    rel = data["relationshipExplanations"][0]
    assert rel["requiredSkillName"] == "Relational Databases"
    assert rel["matchedSkillName"] == "PostgreSQL"
    assert rel["relationshipType"] == "NARROWER_THAN"
    assert rel["coverageCredit"] > 0.0
    assert rel["relationshipId"] in rel["explanation"]


def test_05_unassessed_skills_explanation_and_zero_contribution(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="AI Research Engineer",
        requirements=[
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
                "mapping_status": "VERIFIED",
            },
            {
                "skill_id": None,
                "standard_name": "Proprietary Quantum Tool",
                "required_proficiency_level": None,
                "required_proficiency_score": None,
                "demand_weight": 0.5,
                "mapping_status": "UNMAPPED",
            },
        ],
    )
    usr = create_v1_2_user_profile(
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

    report_resp = client.get(f"/analyses/{analysis_id}/report")
    assert report_resp.status_code == 200
    report_data = report_resp.json()

    assert report_data["readinessSummary"]["unassessedCount"] == 1
    assert report_data["readinessSummary"]["assessableRequirements"] == 1

    unassessed_expl = next(
        s
        for s in report_data["skillExplanations"]
        if s["skillName"] == "Proprietary Quantum Tool"
    )
    assert unassessed_expl["matchType"] == "NONE"
    assert unassessed_expl["resultStatus"] == "UNASSESSED"
    assert unassessed_expl["readinessContribution"] == 0.0
    assert "excluded from readiness scoring" in unassessed_expl["explanation"]

    assert not any(
        p["skillName"] == "Proprietary Quantum Tool"
        for p in report_data["priorityExplanations"]
    )


def test_06_unknown_analysis_returns_404(client):
    random_id = uuid.uuid4()
    resp = client.get(f"/analyses/{random_id}/report")
    assert resp.status_code == 404
    assert f"Analysis with ID '{random_id}' not found" in resp.json()["detail"]


def test_07_pending_and_failed_analyses_return_400(client, sync_session):
    from datetime import UTC, datetime, timedelta

    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Role Pending", requirements=[{"standard_name": "SQL"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "SQL"}]
    )

    pending_an = Analysis(
        analysis_id=uuid.uuid4(),
        user_id=user_id,
        user_skill_profile_id=usr.id,
        industry_profile_id=ind.id,
        ssks_knowledge_version="ssks-live:test",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status=AnalysisStatus.PENDING.value,
        started_at=datetime.now(UTC),
    )
    failed_an = Analysis(
        analysis_id=uuid.uuid4(),
        user_id=user_id,
        user_skill_profile_id=usr.id,
        industry_profile_id=ind.id,
        ssks_knowledge_version="ssks-live:test",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="1.0",
        status=AnalysisStatus.FAILED.value,
        failure_code="ProfileValidationError",
        failure_message="Profile validation failed: invalid proficiency range",
        started_at=datetime.now(UTC) - timedelta(minutes=5),
        completed_at=datetime.now(UTC) - timedelta(minutes=4),
    )
    sync_session.add_all([pending_an, failed_an])
    sync_session.commit()

    res_pending = client.get(f"/analyses/{pending_an.analysis_id}/report")
    assert res_pending.status_code == 400
    assert "current status: PENDING" in res_pending.json()["detail"]

    res_failed = client.get(f"/analyses/{failed_an.analysis_id}/report")
    assert res_failed.status_code == 400
    assert "current status: FAILED" in res_failed.json()["detail"]
    assert "Profile validation failed" in res_failed.json()["detail"]


def test_08_repeated_requests_prevent_duplicate_persisted_reports(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="Idempotency Test Role", requirements=[{"standard_name": "Java"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "Java"}]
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
    analysis_id = uuid.UUID(create_resp.json()["analysisId"])

    resp1 = client.get(f"/analyses/{analysis_id}/report")
    assert resp1.status_code == 200
    resp2 = client.get(f"/analyses/{analysis_id}/report")
    assert resp2.status_code == 200
    assert resp1.json()["analysisId"] == resp2.json()["analysisId"]

    resp3 = client.get(f"/readiness/analyses/{analysis_id}/report")
    assert resp3.status_code == 200

    explanation_reports = sync_session.execute(
        select(AnalysisReport).where(
            AnalysisReport.analysis_id == analysis_id,
            AnalysisReport.report_type == "EXPLANATION",
        )
    ).scalars().all()
    assert len(explanation_reports) == 1
    assert explanation_reports[0].generation_method == "TEMPLATE"
    assert explanation_reports[0].status == "GENERATED"


def test_09_c04_retrieval_remains_unaffected(client, sync_session):
    user_id = uuid.uuid4()
    role_id = _generate_role_id()

    ind = create_v1_2_industry_profile(
        sync_session, role_id=role_id, role_title="C04 Invariant Role", requirements=[{"standard_name": "C++"}]
    )
    usr = create_v1_2_user_profile(
        sync_session, user_id=user_id, skills=[{"standard_name": "C++"}]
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

    assert client.get(f"/analyses/{analysis_id}/report").status_code == 200

    c04_resp = client.get(f"/analyses/{analysis_id}/c04")
    assert c04_resp.status_code == 200
    c04_data = c04_resp.json()

    original_top_keys = {
        "analysisId",
        "user_id",
        "roleId",
        "roleName",
        "readinessScore",
        "prioritySkills",
        "baselineReadinessScore",
    }
    assert original_top_keys.issubset(c04_data.keys())
    assert set(c04_data.keys()) == set(C04AnalysisResponse.model_fields.keys())
    C04AnalysisResponse.model_validate(c04_data)
    assert c04_data["analysisId"] == analysis_id
    assert c04_data["roleId"] == role_id
    assert c04_data["roleName"] == "C04 Invariant Role"
    assert c04_data["analysisType"] == "ROLE"
    assert c04_data["vacancyId"] is None
    assert 0.0 <= c04_data["readinessScore"] <= 1.0
    for item in c04_data["prioritySkills"]:
        assert set(item.keys()) == set(PrioritySkillOut.model_fields.keys())


def test_10_missing_supporting_values_do_not_fabricate():
    req_stub = SimpleNamespace(
        standard_name="General Problem Solving",
        required_proficiency_level="INTERMEDIATE",
        skill_id="SK-000555",
    )
    sr = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=None,
        match_type="UNKNOWN_TYPE",
        coverage_coefficient=0.0,
        industry_weight=None,
        readiness_satisfaction=None,
        gap=None,
        result_status="UNKNOWN_STATUS",
    )
    out = build_skill_explanation(
        sr, total_assessable_weight=0.0, req_override=req_stub
    )
    assert (
        "Evaluated skill requirement 'General Problem Solving' with status 'UNKNOWN_STATUS'"
        in out.explanation
    )
    assert out.readinessContribution == 0.0
    assert out.maxPotentialContribution == 0.0


def test_11_exact_matches_with_discounted_evidence_confidence_classification():
    skills_data = [
        ("Python", 1.0, 0.75, 0.75, 0.0, "MATCHED"),
        ("SQL", 1.0, 0.86, 0.86, 0.0, "MATCHED"),
        ("Docker", 1.0, 0.62, 0.62, 0.0, "MATCHED"),
        ("Git", 1.0, 0.80, 0.80, 0.0, "MATCHED"),
        ("REST APIs", 1.0, 0.82, 0.82, 0.0, "MATCHED"),
        ("FastAPI", 1.0, 0.69, 0.69, 0.0, "MATCHED"),
    ]
    skill_results = []
    for name, weight, conf, sat, gap, status in skills_data:
        sr = AnalysisSkillResult(
            id=uuid.uuid4(),
            analysis_id=uuid.uuid4(),
            user_skill_profile_id=uuid.uuid4(),
            industry_profile_id=uuid.uuid4(),
            industry_requirement_id=uuid.uuid4(),
            user_skill_profile_skill_id=uuid.uuid4(),
            match_type="EXACT",
            coverage_coefficient=1.0,
            evidence_confidence=conf,
            industry_weight=weight,
            readiness_satisfaction=sat,
            gap=gap,
            result_status=status,
        )
        sr._req_stub = SimpleNamespace(
            standard_name=name,
            required_proficiency_level="INTERMEDIATE",
            skill_id=f"SK-{len(skill_results):06d}",
        )
        sr._stu_stub = SimpleNamespace(
            standard_name=name,
            proficiency_level="INTERMEDIATE",
            skill_id=f"SK-{len(skill_results):06d}",
            proficiency_source="ASSESSMENT",
        )
        skill_results.append(sr)

    summary = build_readiness_summary(
        readiness_score=75.705,
        skill_results=skill_results,
        role_name="Software Engineer",
    )

    assert summary.satisfiedCount == 0
    assert summary.partialCount == 6
    assert summary.missingCount == 0
    assert summary.totalRequirements == 6
    assert "All 6 assessable skill requirement(s) are matched with zero capability gaps" in summary.summaryText
    assert "developing evidence confidence" in summary.summaryText
    assert "developing evidence confidence rather than skill deficiencies" in summary.interpretation

    total_weight = sum(float(s.industry_weight or 1.0) for s in skill_results)
    for sr in skill_results:
        out = build_skill_explanation(
            sr,
            total_assessable_weight=total_weight,
            req_override=sr._req_stub,
            stu_override=sr._stu_stub,
        )
        assert "Direct exact match" in out.explanation
        assert "100% proficiency satisfaction" not in out.contributionExplanation
        assert "adjusted by" in out.contributionExplanation
