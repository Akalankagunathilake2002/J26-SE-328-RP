"""Regression tests for proficiency normalization, nullable requirement flags, reports, and snapshot integrity."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from app.algorithms import (
    EducationAssessmentStatus,
    EducationRequirementInput,
    ExperienceAssessmentStatus,
    ExperienceRequirementInput,
    RequirementReadinessInput,
    StudentEducationInput,
    StudentExperienceInput,
    assess_education_requirements,
    assess_experience_requirements,
    calculate_single_requirement_readiness,
)
from app.api.routers import analyses as analyses_router_mod
from app.models.analysis import AnalysisSkillResult
from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.repositories.upstream_c01_repo import (
    UpstreamC01Repository,
    role_profile_education_table,
    role_profile_experience_table,
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (
    UpstreamC02Repository,
    experience_records_table,
    profile_evidence_table,
    profile_skills_table,
    student_profiles_table,
)
from app.schemas.profile_validation import (
    ProfileValidationError,
    validate_user_skill_data,
    validate_user_skill_profile,
)
from app.services.explanation_service import (
    build_readiness_summary,
    build_skill_explanation,
)
from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
MIGRATION_004_PATH = (
    REPO_ROOT
    / "services"
    / "readiness-engine"
    / "migrations"
    / "004_v1_2_preserve_nullable_requirement_flags.sql"
)
NEON_SETUP_SQL_PATH = REPO_ROOT / "infrastructure" / "neon" / "setup.sql"
NEON_README_PATH = REPO_ROOT / "infrastructure" / "neon" / "README.md"


def _make_skill_result(
    *,
    name: str,
    result_status: str,
    match_type: str,
    coverage: float,
    confidence: float | None,
    satisfaction: float | None,
    gap: float | None,
    weight: float = 0.25,
) -> AnalysisSkillResult:
    sr = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        user_skill_profile_id=uuid.uuid4(),
        industry_profile_id=uuid.uuid4(),
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=uuid.uuid4() if match_type != "NONE" else None,
        match_type=match_type,
        coverage_coefficient=coverage if match_type != "UNASSESSED" else None,
        evidence_confidence=confidence,
        industry_weight=weight,
        readiness_satisfaction=satisfaction,
        gap=gap,
        result_status=result_status,
    )
    sr._req_stub = SimpleNamespace(
        standard_name=name,
        required_proficiency_level="INTERMEDIATE",
        skill_id="SK-000001" if result_status != "UNASSESSED" else None,
    )
    sr._stu_stub = (
        SimpleNamespace(
            standard_name=name,
            proficiency_level="INTERMEDIATE",
            skill_id="SK-000001",
            proficiency_source="ASSESSMENT",
        )
        if match_type != "NONE"
        else None
    )
    return sr


# ---------------------------------------------------------------------------
# Fix 1: Summary Classification Consistency (Zero-Confidence MATCHED Skills)
# ---------------------------------------------------------------------------


def test_fix1_summary_classification_across_all_confidence_and_match_states():
    results = [
        _make_skill_result(
            name="Python",
            result_status="MATCHED",
            match_type="EXACT",
            coverage=1.0,
            confidence=1.0,
            satisfaction=1.0,
            gap=0.0,
        ),
        _make_skill_result(
            name="SQL",
            result_status="MATCHED",
            match_type="EXACT",
            coverage=1.0,
            confidence=0.5,
            satisfaction=0.5,
            gap=0.0,
        ),
        _make_skill_result(
            name="Docker",
            result_status="MATCHED",
            match_type="EXACT",
            coverage=1.0,
            confidence=0.0,
            satisfaction=0.0,
            gap=0.0,
        ),
        _make_skill_result(
            name="FastAPI",
            result_status="PARTIALLY_COVERED",
            match_type="PARTIAL_RELATIONSHIP",
            coverage=0.75,
            confidence=0.0,
            satisfaction=0.0,
            gap=0.25,
        ),
        _make_skill_result(
            name="Kubernetes",
            result_status="MISSING",
            match_type="NONE",
            coverage=0.0,
            confidence=None,
            satisfaction=0.0,
            gap=1.0,
        ),
        _make_skill_result(
            name="Legacy Tool",
            result_status="UNASSESSED",
            match_type="NONE",
            coverage=0.0,
            confidence=None,
            satisfaction=None,
            gap=None,
        ),
    ]

    summary = build_readiness_summary(
        readiness_score=30.0,
        skill_results=results,
        role_name="Platform Engineer",
    )

    assert summary.totalRequirements == 6
    assert summary.assessableRequirements == 5
    assert summary.satisfiedCount == 1  # Python (1.0)
    assert summary.partialCount == 3    # SQL (0.5), Docker (0.0 MATCHED), FastAPI (0.0 PARTIAL)
    assert summary.deficientCount == 0
    assert summary.missingCount == 1    # Kubernetes (MISSING only)
    assert summary.unassessedCount == 1
    assert (
        summary.satisfiedCount
        + summary.partialCount
        + summary.deficientCount
        + summary.missingCount
        + summary.unassessedCount
    ) == summary.totalRequirements

    # Verify explanation text for zero-confidence MATCHED does not claim zero coverage
    docker_expl = build_skill_explanation(
        results[2],
        total_assessable_weight=1.25,
        req_override=results[2]._req_stub,
        stu_override=results[2]._stu_stub,
    )
    assert docker_expl.resultStatus == "MATCHED"
    assert "zero demonstrated coverage" not in docker_expl.contributionExplanation.lower()
    assert "0% evidence confidence" in docker_expl.contributionExplanation.lower()


def test_fix1_end_to_end_zero_confidence_matched_stays_matched_in_report(
    client, sync_session, monkeypatch
):
    monkeypatch.setattr(
        analyses_router_mod.analysis_service.candidate_discovery_service,
        "run_candidate_discovery",
        AsyncMock(return_value=None),
    )
    user_id = uuid.uuid4()
    role_id = "RL-700501"
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=role_id,
        role_title="Confidence Regression Role",
        requirements=[
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 0.5,
            },
            {
                "skill_id": "SK-000002",
                "standard_name": "Docker",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 0.5,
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
                "proficiency_level": "INTERMEDIATE",
                "proficiency_score": 0.7,
                "evidence_confidence": 0.0,
            }
        ],
    )

    resp = client.post(
        "/analyses",
        json={"industry_profile_id": str(ind.id), "user_skill_profile_id": str(usr.id)},
    )
    assert resp.status_code == 201
    aid = resp.json()["analysisId"]

    detail = client.get(f"/analyses/{aid}").json()
    by_name = {sr["required_skill_name"]: sr for sr in detail["skill_results"]}
    assert by_name["Python"]["result_status"] == "MATCHED"
    assert by_name["Python"]["evidence_confidence"] == 0.0
    assert by_name["Docker"]["result_status"] == "MISSING"

    report = client.get(f"/analyses/{aid}/report").json()
    summary = report["readinessSummary"]
    assert summary["satisfiedCount"] == 0
    assert summary["partialCount"] == 1
    assert summary["deficientCount"] == 0
    assert summary["missingCount"] == 1


# ---------------------------------------------------------------------------
# Fix 2: Preserve NULL vs TRUE vs FALSE for Education & Experience Flags
# ---------------------------------------------------------------------------


def test_fix2_education_and_experience_preserve_null_true_false_semantics():
    edu_reqs = [
        EducationRequirementInput("E-T", "SLQF_5", ("Computer Science",), "COMPLETED", True),
        EducationRequirementInput("E-F", "SLQF_5", ("Computer Science",), "COMPLETED", False),
        EducationRequirementInput("E-N", "SLQF_5", ("Computer Science",), "COMPLETED", None),
    ]
    edu_out = assess_education_requirements(
        edu_reqs,
        [StudentEducationInput("SE-1", "SLQF_6", "Computer Science", "COMPLETED")],
    )
    assert [r.is_mandatory for r in edu_out] == [True, False, None]
    assert "preferred/non-mandatory" in edu_out[1].assessment_notes.lower()
    assert "unspecified" in edu_out[2].assessment_notes.lower()

    exp_reqs = [
        {"id": "X-T", "minimum_years": 1.0, "relevant_experience_required": True, "accepted_experience_types": ["FULL_TIME"]},
        {"id": "X-F", "minimum_years": 1.0, "relevant_experience_required": False, "accepted_experience_types": ["FULL_TIME"]},
        {"id": "X-N", "minimum_years": 1.0, "relevant_experience_required": None, "accepted_experience_types": ["FULL_TIME"]},
    ]
    stu_exps = [
        StudentExperienceInput(
            user_experience_id="SX-1",
            position="Marketing Associate",
            experience_type="FULL_TIME",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
        )
    ]
    exp_out = assess_experience_requirements(
        exp_reqs,
        stu_exps,
        target_role_id="RL-000999",
        target_role_title="Backend Engineer",
        reference_date=date(2026, 12, 6),
    )
    assert [r.relevant_experience_required for r in exp_out] == [True, False, None]
    # TRUE excludes unrelated position
    assert exp_out[0].assessment_status == ExperienceAssessmentStatus.NOT_MET
    assert exp_out[0].relevance_match is False
    # FALSE accepts general experience explicitly
    assert exp_out[1].assessment_status == ExperienceAssessmentStatus.MET
    assert exp_out[1].relevance_match is True
    assert "general experience" in exp_out[1].evidence[0].relevance_notes.lower()
    # NULL preserves unspecified semantics without fabricating FALSE
    assert exp_out[2].assessment_status == ExperienceAssessmentStatus.MET
    assert exp_out[2].relevance_match is None
    assert "unspecified" in (exp_out[2].evidence[0].relevance_notes or "").lower()


def test_fix2_and_fix3_snapshot_ingestion_and_api_roundtrip_preserve_nulls(
    client, sync_session, monkeypatch
):
    monkeypatch.setattr(
        analyses_router_mod.analysis_service.candidate_discovery_service,
        "run_candidate_discovery",
        AsyncMock(return_value=None),
    )
    now = datetime.now(UTC)
    c01_pid = uuid.uuid4()
    c02_pid = uuid.uuid4()
    user_id = uuid.uuid4()
    role_id = "RL-700502"
    edu_null_id = uuid.uuid4()
    edu_true_id = uuid.uuid4()
    exp_null_id = uuid.uuid4()

    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_pid,
            profile_type="ROLE",
            vacancy_id=None,
            role_id=role_id,
            candidate_role_id=None,
            primary_observed_title="Nullable Flag Engineer",
            observed_titles=["Nullable Flag Engineer"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="1.0",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            published_at=now,
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=uuid.uuid4(),
            profile_id=c01_pid,
            skill_id="SK-000001",
            candidate_skill_id=None,
            standard_name="Python",
            primary_observed_term="Python",
            observed_terms=["Python"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance=None,
            demand_weight=Decimal("1.0000"),
            demand_frequency=Decimal("1.0000"),
            required_proficiency_level="INTERMEDIATE",
            required_proficiency_score=Decimal("0.7000"),
        )
    )
    sync_session.execute(
        role_profile_education_table.insert(),
        [
            {
                "education_req_id": edu_null_id,
                "profile_id": c01_pid,
                "qualification_level": "SLQF_5",
                "accepted_fields": ["Computer Science"],
                "completion_requirement": "COMPLETED",
                "is_mandatory": None,
                "job_ads_count": 3,
            },
            {
                "education_req_id": edu_true_id,
                "profile_id": c01_pid,
                "qualification_level": "SLQF_6",
                "accepted_fields": ["Computer Science"],
                "completion_requirement": "COMPLETED",
                "is_mandatory": True,
                "job_ads_count": 2,
            },
        ],
    )
    sync_session.execute(
        role_profile_experience_table.insert().values(
            experience_req_id=exp_null_id,
            profile_id=c01_pid,
            minimum_years=Decimal("1.0"),
            relevant_experience_required=None,
            accepted_experience_types=["INTERNSHIP", "FULL_TIME"],
            job_ads_count=4,
        )
    )

    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=c02_pid,
            user_id=user_id,
            profile_version="v-null-conf",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.8000"),
            created_at=now,
        )
    )
    ps_id = uuid.uuid4()
    sync_session.execute(
        profile_skills_table.insert().values(
            profile_skill_id=ps_id,
            student_profile_id=c02_pid,
            skill_id="SK-000001",
            candidate_skill_id=None,
            standard_name="Python",
            primary_observed_term="Python",
            observed_terms=["Python"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            evidence_confidence=None,
            proficiency_score=Decimal("0.8000"),
            proficiency_level="INTERMEDIATE",
            proficiency_source="ASSESSMENT",
            created_at=now,
        )
    )
    sync_session.execute(
        profile_evidence_table.insert().values(
            evidence_id=uuid.uuid4(),
            profile_skill_id=ps_id,
            source_type="PROJECT",
            source_name="Capstone",
            evidence_type="REPO",
            excerpt="Python service",
            verified=True,
        )
    )
    sync_session.execute(
        experience_records_table.insert().values(
            experience_id=uuid.uuid4(),
            profile_id=c02_pid,
            position="Operations Intern",
            role_id=None,
            candidate_role_id=None,
            mapping_status="UNMAPPED",
            experience_type="INTERNSHIP",
            organisation="Acme",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 12, 31),
            is_current=False,
        )
    )
    sync_session.commit()

    async_sess = SyncSqliteAsyncSession(sync_session)
    c01_bundle = run_coro(UpstreamC01Repository().get_profile_bundle_by_id(async_sess, c01_pid))
    assert c01_bundle is not None
    ind_ingest = run_coro(
        ReadinessSnapshotRepository().ingest_industry_profile_snapshot(async_sess, c01_bundle)
    )
    assert ind_ingest.snapshot is not None
    edu_flags = {e.qualification_level: e.is_mandatory for e in ind_ingest.snapshot.education_requirements}
    assert edu_flags["SLQF_5"] is None
    assert edu_flags["SLQF_6"] is True
    assert ind_ingest.snapshot.experience_requirements[0].relevant_experience_required is None

    c02_lookup = run_coro(UpstreamC02Repository().get_profile_by_id(async_sess, c02_pid))
    assert c02_lookup.profile is not None
    stu_ingest = run_coro(
        ReadinessSnapshotRepository().ingest_student_profile_snapshot(async_sess, c02_lookup)
    )
    assert stu_ingest.snapshot is not None
    assert stu_ingest.snapshot.skills[0].evidence_confidence is None
    assert stu_ingest.snapshot.skills[0].evidence[0].verified is True
    sync_session.commit()

    # Historical snapshot immutability still blocks DELETE/UPDATE on nullable rows
    with pytest.raises(Exception, match="Immutable readiness snapshot"):
        sync_session.execute(
            text("UPDATE readiness.industry_profile_education SET is_mandatory = 1")
        )
    sync_session.rollback()

    resp = client.post(
        "/analyses",
        json={
            "user_id": str(user_id),
            "role_id": role_id,
            "user_skill_profile_id": str(stu_ingest.snapshot.id),
            "industry_profile_id": str(ind_ingest.snapshot.id),
        },
    )
    assert resp.status_code == 201
    aid = resp.json()["analysisId"]

    detail = client.get(f"/analyses/{aid}").json()
    assert detail["readiness_percentage"] == 0.0
    assert detail["skill_results"][0]["result_status"] == "MATCHED"
    assert detail["skill_results"][0]["evidence_confidence"] is None
    edu_detail_flags = {e["required_qualification_level"]: e["is_mandatory"] for e in detail["education_results"]}
    assert edu_detail_flags["SLQF_5"] is None
    assert edu_detail_flags["SLQF_6"] is True
    assert detail["experience_results"][0]["relevant_experience_required"] is None
    assert detail["experience_results"][0]["relevance_match"] is None

    report = client.get(f"/analyses/{aid}/report").json()
    assert report["readinessSummary"]["partialCount"] == 1
    assert report["readinessSummary"]["missingCount"] == 0
    assert report["skillExplanations"][0]["evidenceConfidence"] is None
    assert "unavailable evidence confidence" in report["skillExplanations"][0]["contributionExplanation"].lower()
    assert report["experienceAssessments"][0]["relevantExperienceRequired"] is None


# ---------------------------------------------------------------------------
# Fix 3: Evidence Confidence Validation & NULL vs 0.0 Distinction
# ---------------------------------------------------------------------------


def test_fix3_evidence_confidence_validation_and_null_vs_zero_algorithm():
    # NULL, 0.0, and positive are all valid
    for val in (None, 0.0, 0.65, 1.0):
        item = validate_user_skill_data(
            {
                "skill_id": "SK-000001",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "proficiency_score": 0.8,
                "evidence_confidence": val,
            }
        )
        assert item.evidence_confidence == val

    # Out-of-range and NaN rejected
    for bad in (-0.01, 1.01, math.nan):
        with pytest.raises(ProfileValidationError, match="evidence_confidence"):
            validate_user_skill_data(
                {
                    "skill_id": "SK-000001",
                    "standard_name": "Python",
                    "mapping_status": "VERIFIED",
                    "proficiency_score": 0.8,
                    "evidence_confidence": bad,
                }
            )

    # ORM validation accepts None and rejects invalid bounds
    orm_ok = SimpleNamespace(
        user_id=uuid.uuid4(),
        skills=[
            SimpleNamespace(
                skill_id="SK-000001",
                candidate_skill_id=None,
                standard_name="Python",
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                proficiency_score=0.8,
                evidence_confidence=None,
                proficiency_level="INTERMEDIATE",
                proficiency_source="ASSESSMENT",
            )
        ],
    )
    validate_user_skill_profile(orm_ok)

    # Readiness algorithm preserves NULL vs 0.0 in result while using 0.0 conservative factor
    null_res = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-NULL",
            demand_weight=1.0,
            required_proficiency=None,
            coverage_credit=1.0,
            student_proficiency=None,
            evidence_confidence=None,
            match_type="EXACT",
        )
    )
    zero_res = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-ZERO",
            demand_weight=1.0,
            required_proficiency=None,
            coverage_credit=1.0,
            student_proficiency=None,
            evidence_confidence=0.0,
            match_type="EXACT",
        )
    )
    assert null_res.evidence_confidence is None
    assert zero_res.evidence_confidence == 0.0
    assert null_res.readiness_satisfaction == 0.0
    assert zero_res.readiness_satisfaction == 0.0
    assert "unavailable" in null_res.explanation.lower()
    assert "unavailable" not in zero_res.explanation.lower()


# ---------------------------------------------------------------------------
# Fix 5: Migration 004 & Reconciled Neon Bootstrap Script Verification
# ---------------------------------------------------------------------------


def test_fix5_migration_004_and_neon_setup_sql_reconciliation():
    mig004 = MIGRATION_004_PATH.read_text(encoding="utf-8")
    assert mig004.strip().startswith("--")
    assert "BEGIN;" in mig004 and "COMMIT;" in mig004
    assert "DROP TABLE" not in mig004.upper()
    assert "DROP TRIGGER" not in mig004.upper()
    assert "ALTER TABLE readiness.industry_profile_education" in mig004
    assert "ALTER COLUMN is_mandatory DROP NOT NULL" in mig004
    assert "ALTER TABLE readiness.industry_profile_experience" in mig004
    assert "ALTER COLUMN relevant_experience_required DROP NOT NULL" in mig004
    assert "ALTER TABLE readiness.user_skill_profile_skills" in mig004
    assert "ALTER COLUMN evidence_confidence DROP NOT NULL" in mig004
    assert "CHECK (evidence_confidence IS NULL OR evidence_confidence BETWEEN 0 AND 1)" in mig004
    assert "004_v1_2_preserve_nullable_requirement_flags" in mig004

    setup_sql = NEON_SETUP_SQL_PATH.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS readiness." not in setup_sql
    assert "\\ir ../../services/readiness-engine/migrations/001_v1_2_readiness_schema.sql" in setup_sql
    assert "\\ir ../../services/readiness-engine/migrations/002_v1_2_triggers_and_integrity.sql" in setup_sql
    assert "\\ir ../../services/readiness-engine/migrations/003_v1_2_allow_coverage_scoring_on_null_proficiency.sql" in setup_sql
    assert "\\ir ../../services/readiness-engine/migrations/004_v1_2_preserve_nullable_requirement_flags.sql" in setup_sql
    # Preserve grants & unrelated schemas
    assert "GRANT SELECT ON readiness.analyses, readiness.analysis_priority_skills TO learning_svc;" in setup_sql
    assert "CREATE SCHEMA IF NOT EXISTS auth" in setup_sql
    assert "CREATE SCHEMA IF NOT EXISTS learning" in setup_sql
    assert "CREATE SCHEMA IF NOT EXISTS interview" in setup_sql

    neon_readme = NEON_README_PATH.read_text(encoding="utf-8")
    assert "004_v1_2_preserve_nullable_requirement_flags.sql" in neon_readme
