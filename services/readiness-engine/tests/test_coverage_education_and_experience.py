"""Tests for practical coverage scoring, education/experience assessment, persistence, and nullable-proficiency guards."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, text

from app.algorithms import (
    EducationAssessmentStatus,
    EducationRequirementInput,
    ExperienceAssessmentStatus,
    ExperienceRequirementInput,
    GapClassification,
    MatchingMethod,
    MatchingPolicy,
    RequirementAssessmentStatus,
    RequirementInput,
    RelationshipInput,
    RequirementReadinessInput,
    ScoringStatus,
    StudentEducationInput,
    StudentExperienceInput,
    StudentSkillInput,
    assess_education_requirements,
    assess_experience_requirements,
    calculate_learning_priorities,
    calculate_readiness,
    calculate_single_requirement_readiness,
    calculate_single_skill_gap,
    match_skills,
    score_readiness,
)
from app.api.routers import analyses as analyses_router_mod
from app.models.analysis import (
    Analysis,
    AnalysisEducationResult,
    AnalysisExperienceEvidence,
    AnalysisExperienceResult,
    AnalysisPrioritySkill,
    AnalysisSkillResult,
)
from app.repositories.upstream_c01_repo import (
    role_profile_education_table,
    role_profile_experience_table,
)
from app.repositories.upstream_c02_repo import (
    education_records_table,
    experience_records_table,
)
from app.services.analysis_service import AnalysisService
from tests.test_analysis_orchestration_v1_2 import (
    SyncSqliteAsyncSession,
    _make_sqlite_session_factory,
    _run_coro,
    _seed_ssks_and_upstreams,
)
from tests.test_api_v1_2_alignment import _api_request, _create_test_app

MIGRATION_003_PATH = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "003_v1_2_allow_coverage_scoring_on_null_proficiency.sql"
)


# ---------------------------------------------------------------------------
# 1. Migration 003 and SQLite Trigger Invariant Tests
# ---------------------------------------------------------------------------


def test_migration_003_preserves_all_guard_invariants_and_relaxes_only_null_proficiency_block():
    sql = MIGRATION_003_PATH.read_text(encoding="utf-8")

    # Preserves full function replacement cleanly
    assert "CREATE OR REPLACE FUNCTION readiness.guard_analysis_lifecycle()" in sql
    assert "003_v1_2_allow_coverage_scoring_on_null_proficiency" in sql

    # Preserves existing invariants from migration 002
    assert "IF TG_OP = 'DELETE' THEN" in sql
    assert "IF OLD.status IN ('COMPLETED', 'FAILED') THEN" in sql
    assert "Immutable provenance fields on readiness.analyses" in sql
    assert "Invalid analysis status transition from PENDING" in sql
    assert "Invalid analysis status transition from PROCESSING" in sql
    assert "industry requirements lack skill result rows" in sql
    assert "experience results fail counted_months reconciliation" in sql

    # Updates UNASSESSED guard to non-canonical/unmapped/non-positive instead of NULL score
    assert "ipr.mapping_status <> 'VERIFIED'" in sql
    assert "ipr.skill_id IS NULL" in sql
    assert "ipr.required_proficiency_score IS NOT NULL AND ipr.required_proficiency_score <= 0" in sql
    assert "ipr.required_proficiency_score IS NULL\n          AND asr.result_status <> 'UNASSESSED'" not in sql


def test_trigger_allows_verified_null_proficiency_coverage_while_blocking_unmapped_non_unassessed():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": (None, None),
                "SK-000458": (None, None),
                "SK-000700": (None, None),
                "SK-000900": (None, None),
            },
            unmapped_skills={"SK-000900"},
        )
        service = AnalysisService()
        async_session = SyncSqliteAsyncSession(sync_session)

        # Real-world C01 profile with all NULL required proficiencies completes cleanly
        analysis, c04 = _run_coro(
            service.run_analysis(
                async_session,
                analyses_router_mod.AnalysisCreateRequest(
                    user_id=ids["user_id"], role_id="RL-000101"
                ),
                enable_candidate_discovery=False,
            )
        )
        assert analysis.status == "COMPLETED"
        assert c04["readinessScore"] is not None

        # Attempting to complete an analysis where UNMAPPED skill has MATCHED fails trigger guard
        bad_analysis_id = uuid.uuid4()
        now = datetime.now(UTC)
        sync_session.execute(
            text(
                "INSERT INTO readiness.analyses "
                "(analysis_id, user_id, user_skill_profile_id, industry_profile_id, "
                "ssks_knowledge_version, matching_method, scoring_config_version, status, started_at) "
                "VALUES (:aid, :uid, :usp, :ip, 'ssks-live:test', 'RELATIONSHIP_AWARE', '1.0', 'PROCESSING', :ts)"
            ),
            {
                "aid": bad_analysis_id.hex,
                "uid": analysis.user_id.hex,
                "usp": analysis.user_skill_profile_id.hex,
                "ip": analysis.industry_profile_id.hex,
                "ts": now,
            },
        )
        ind_snap = _run_coro(
            service.readiness_repo.get_industry_snapshot_by_id(
                async_session, analysis.industry_profile_id
            )
        )
        assert ind_snap is not None
        for r in ind_snap.requirements:
            sync_session.execute(
                text(
                    "INSERT INTO readiness.analysis_skill_results "
                    "(id, analysis_id, user_skill_profile_id, industry_profile_id, "
                    "industry_requirement_id, match_type, industry_weight, result_status) "
                    "VALUES (:id, :aid, :usp, :ip, :rid, 'NONE', 0.25, 'MATCHED')"
                ),
                {
                    "id": uuid.uuid4().hex,
                    "aid": bad_analysis_id.hex,
                    "usp": analysis.user_skill_profile_id.hex,
                    "ip": analysis.industry_profile_id.hex,
                    "rid": r.id.hex,
                },
            )
        with pytest.raises(Exception, match="non-canonical"):
            sync_session.execute(
                text(
                    "UPDATE readiness.analyses SET status = 'COMPLETED', readiness_percentage = 50.0, completed_at = :ts "
                    "WHERE analysis_id = :aid"
                ),
                {"aid": bad_analysis_id.hex, "ts": now},
            )
        sync_session.rollback()


# ---------------------------------------------------------------------------
# 2. Skill Coverage Scoring (Path A vs Path B) & Strict Evidence Confidence
# ---------------------------------------------------------------------------


def test_path_b_nullable_required_and_student_proficiencies_preserve_nulls():
    reqs = [
        {
            "id": "REQ-EXACT-NULL-BOTH",
            "skill_id": "SK-000001",
            "standard_name": "Python",
            "mapping_status": "VERIFIED",
            "demand_weight": 0.50,
            "required_proficiency_score": None,
            "required_proficiency_level": None,
        },
        {
            "id": "REQ-PARTIAL-NULL-IND",
            "skill_id": "SK-000002",
            "standard_name": "FastAPI",
            "mapping_status": "VERIFIED",
            "demand_weight": 0.30,
            "required_proficiency_score": None,
            "required_proficiency_level": None,
        },
        {
            "id": "REQ-MISSING-NULL-IND",
            "skill_id": "SK-000003",
            "standard_name": "Kubernetes",
            "mapping_status": "VERIFIED",
            "demand_weight": 0.20,
            "required_proficiency_score": None,
            "required_proficiency_level": None,
        },
    ]

    matches = match_skills(
        [
            RequirementInput("REQ-EXACT-NULL-BOTH", "SK-000001", "Python", "VERIFIED"),
            RequirementInput("REQ-PARTIAL-NULL-IND", "SK-000002", "FastAPI", "VERIFIED"),
            RequirementInput("REQ-MISSING-NULL-IND", "SK-000003", "Kubernetes", "VERIFIED"),
        ],
        [
            StudentSkillInput("STU-1", "SK-000001", "Python", mapping_status="VERIFIED"),
            StudentSkillInput("STU-2", "SK-000004", "Flask", mapping_status="VERIFIED"),
        ],
        relationships=[
            RelationshipInput(
                relationship_id="REL-1",
                source_skill_id="SK-000004",
                target_skill_id="SK-000002",
                relationship_type="NARROWER_THAN",
                verification_status="VERIFIED",
            )
        ],
        policy=MatchingPolicy(method=MatchingMethod.RELATIONSHIP_AWARE),
    )

    overall = score_readiness(
        requirements=reqs,
        matching_results=matches,
        student_skills=[
            {
                "id": "STU-1",
                "proficiency_score": None,
                "proficiency_source": "NOT_ASSESSED",
                "evidence_confidence": 0.80,
            },
            {
                "id": "STU-2",
                "proficiency_score": 0.90,
                "proficiency_source": "SELF_REPORTED",
                "evidence_confidence": 1.0,
            },
        ],
    )

    # Numerator: 0.50*(1.0*0.80) + 0.30*(0.75*1.0) + 0.20*0.0 = 0.40 + 0.225 = 0.625 / 1.0 = 62.5%
    assert overall.is_calculated is True
    assert overall.overall_readiness == pytest.approx(62.5, rel=1e-4)
    assert overall.assessable_requirements_count == 3
    assert overall.unassessed_requirements_count == 0
    assert overall.requirement_results[0].proficiency_alignment is None
    assert overall.requirement_results[0].student_proficiency is None
    assert overall.requirement_results[1].proficiency_alignment is None
    assert overall.requirement_results[2].assessment_status == RequirementAssessmentStatus.MISSING.value

    gaps = calculate_single_skill_gap
    all_gaps = [gaps(r) for r in overall.requirement_results]
    assert all_gaps[0].gap_classification == GapClassification.MATCHED.value
    assert all_gaps[0].capability_gap == 0.0
    assert all_gaps[1].gap_classification == GapClassification.PARTIALLY_COVERED.value
    assert all_gaps[1].capability_gap == pytest.approx(0.25)
    assert all_gaps[2].gap_classification == GapClassification.MISSING.value
    assert all_gaps[2].capability_gap == pytest.approx(1.0)

    priorities = calculate_learning_priorities(all_gaps)
    assert [p.required_canonical_skill_id for p in priorities] == ["SK-000003", "SK-000002"]
    assert priorities[0].required_proficiency_level is None


def test_evidence_confidence_never_invented_and_empty_requirements_never_fake_score():
    # None evidence_confidence yields 0.0 satisfaction rather than 1.0 credit
    no_conf = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-NO-CONF",
            demand_weight=1.0,
            required_proficiency=None,
            coverage_credit=1.0,
            student_proficiency=None,
            evidence_confidence=None,
            match_type="EXACT",
        )
    )
    assert no_conf.readiness_satisfaction == 0.0

    # Invalid confidence > 1.0 raises ValueError
    with pytest.raises(ValueError, match="must be between 0.0 and 1.0"):
        calculate_single_requirement_readiness(
            RequirementReadinessInput(
                requirement_id="R-BAD-CONF",
                demand_weight=1.0,
                required_proficiency=None,
                coverage_credit=1.0,
                evidence_confidence=1.5,
            )
        )

    # Empty industry requirements returns NO_ASSESSABLE_REQUIREMENTS without fabricating 0% or 100%
    empty_res = calculate_readiness([])
    assert empty_res.is_calculated is False
    assert empty_res.overall_readiness is None
    assert empty_res.status == ScoringStatus.NO_ASSESSABLE_REQUIREMENTS.value


# ---------------------------------------------------------------------------
# 3. Education & Experience Comparison Unit Tests
# ---------------------------------------------------------------------------


def test_education_comparison_covers_slqf_completion_fields_and_missing_data():
    req_bachelor = EducationRequirementInput(
        education_requirement_id="EDU-REQ-1",
        qualification_level="SLQF_5",
        accepted_fields=("Computer Science", "Software Engineering"),
        completion_requirement="COMPLETED",
        is_mandatory=True,
    )
    req_typo_pref = EducationRequirementInput(
        education_requirement_id="EDU-REQ-2",
        qualification_level="SLFQ_9",  # Typo resilience check
        accepted_fields=(),
        completion_requirement="COMPLETED",
        is_mandatory=False,
    )

    # Student missing education records -> STUDENT_DATA_UNAVAILABLE
    no_edu = assess_education_requirements([req_bachelor], [])
    assert no_edu[0].assessment_status == EducationAssessmentStatus.STUDENT_DATA_UNAVAILABLE
    assert no_edu[0].matched_user_education_id is None

    # Student IN_PROGRESS at SLQF_5 in CS + has completed HND SLQF_3 -> picks SLQF_5 PARTIAL_OR_IN_PROGRESS
    partial = assess_education_requirements(
        [req_bachelor, req_typo_pref],
        [
            StudentEducationInput("SE-1", "SLQF_3", "Computer Science", "COMPLETED"),
            StudentEducationInput("SE-2", "SLQF_5", "B.Sc. Computer Science", "IN_PROGRESS"),
        ],
    )
    assert partial[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert partial[0].matched_user_education_id == "SE-2"
    assert partial[0].qualification_match is True
    assert partial[0].field_match is True
    assert partial[0].completion_match is False
    assert partial[1].assessment_status == EducationAssessmentStatus.NOT_MET

    # Missing student field of study does not falsely count as confirmed field match
    missing_field = assess_education_requirements(
        [req_bachelor],
        [StudentEducationInput("SE-3", "SLQF_6", None, "COMPLETED")],
    )
    assert missing_field[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert missing_field[0].field_match is None
    assert "missing" in missing_field[0].assessment_notes.lower()

    # Exact SLQF_6 >= SLQF_5 COMPLETED + matching field -> MET
    met = assess_education_requirements(
        [req_bachelor],
        [StudentEducationInput("SE-4", "SLQF_6", "Software Engineering", "COMPLETED")],
    )
    assert met[0].assessment_status == EducationAssessmentStatus.MET
    assert met[0].qualification_match is True
    assert met[0].field_match is True
    assert met[0].completion_match is True


def test_experience_comparison_deduplicates_overlaps_and_reconciles_months():
    req = ExperienceRequirementInput(
        experience_requirement_id="EXP-REQ-1",
        minimum_years=1.0,  # 12 months
        relevant_experience_required=True,
        accepted_experience_types=("INTERNSHIP", "FULL_TIME"),
    )

    # No experience records -> STUDENT_DATA_UNAVAILABLE
    unavail = assess_experience_requirements(
        [req], [], target_role_id="RL-000101", target_role_title="Software Engineer"
    )
    assert unavail[0].assessment_status == ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
    assert unavail[0].qualifying_months is None
    assert unavail[0].evidence == ()

    # Two overlapping qualifying periods + one unrelated + one excluded type
    # Jan-Jun 2024 (6m) + Apr-Sep 2024 (6m) -> deduplicated union is Jan-Sep 2024 = 9 months (< 12 -> PARTIAL)
    exps = [
        StudentExperienceInput(
            user_experience_id="EX-1",
            position="Junior Software Engineer",
            experience_type="FULL_TIME",
            role_id="RL-000101",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 6, 30),
        ),
        StudentExperienceInput(
            user_experience_id="EX-2",
            position="Software Engineer Intern",
            experience_type="INTERNSHIP",
            start_date=date(2024, 4, 1),
            end_date=date(2024, 9, 30),
        ),
        StudentExperienceInput(
            user_experience_id="EX-3",
            position="Retail Cashier",
            experience_type="PART_TIME",
            start_date=date(2023, 1, 1),
            end_date=date(2023, 12, 31),
        ),
        StudentExperienceInput(
            user_experience_id="EX-4",
            position="Graphic Designer",
            experience_type="FULL_TIME",
            start_date=date(2022, 1, 1),
            end_date=date(2022, 12, 31),
        ),
    ]
    res = assess_experience_requirements(
        [req],
        exps,
        target_role_id="RL-000101",
        target_role_title="Software Engineer",
        reference_date=date(2026, 12, 6),
    )
    r = res[0]
    assert r.assessment_status == ExperienceAssessmentStatus.PARTIAL
    assert r.required_months == 12
    assert r.qualifying_months == 9
    assert sum(ev.counted_months for ev in r.evidence) == r.qualifying_months
    ev_by_id = {ev.user_experience_id: ev for ev in r.evidence}
    assert ev_by_id["EX-3"].is_excluded is True
    assert ev_by_id["EX-3"].counted_months == 0
    assert "type" in (ev_by_id["EX-3"].exclusion_reason or "").lower()
    assert ev_by_id["EX-4"].is_excluded is True
    assert ev_by_id["EX-4"].counted_months == 0


# ---------------------------------------------------------------------------
# 4. End-to-End Orchestration, Persistence, Reconciliation, & API Isolation
# ---------------------------------------------------------------------------


def test_end_to_end_null_proficiency_and_education_experience_isolation(monkeypatch):
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        # All C01 skill proficiencies NULL, student has NOT_ASSESSED proficiency on Python + varying confidence
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": (None, None),
                "SK-000458": (None, None),
                "SK-000700": (None, None),
                "SK-000900": (None, None),
            },
            student_prof_map={
                "stu_python_id": (None, None, "NOT_ASSESSED"),
                "stu_js_alias_id": (None, None, "NOT_ASSESSED"),
                "stu_react_id": ("INTERMEDIATE", Decimal("0.8000"), "ASSESSMENT"),
            },
        )
        # Replace default seeded education & experience with deterministic overlapping SLQF rows
        sync_session.execute(role_profile_education_table.delete())
        sync_session.execute(role_profile_experience_table.delete())
        sync_session.execute(education_records_table.delete())
        sync_session.execute(experience_records_table.delete())

        edu_req_id = uuid.uuid4()
        exp_req_id = uuid.uuid4()
        sync_session.execute(
            role_profile_education_table.insert().values(
                education_req_id=edu_req_id,
                profile_id=ids["c01_profile_id"],
                qualification_level="SLQF_5",
                accepted_fields=["Computer Science"],
                completion_requirement="COMPLETED",
                is_mandatory=True,
                job_ads_count=10,
            )
        )
        sync_session.execute(
            role_profile_experience_table.insert().values(
                experience_req_id=exp_req_id,
                profile_id=ids["c01_profile_id"],
                minimum_years=Decimal("1.0"),
                relevant_experience_required=True,
                accepted_experience_types=["INTERNSHIP", "FULL_TIME"],
                job_ads_count=8,
            )
        )
        sync_session.execute(
            education_records_table.insert().values(
                education_id=uuid.uuid4(),
                profile_id=ids["c02_profile_id"],
                qualification_level="SLQF_5",
                field_of_study="Computer Science",
                completion_status="COMPLETED",
                institution="University of Colombo",
            )
        )
        sync_session.execute(
            experience_records_table.insert().values(
                experience_id=uuid.uuid4(),
                profile_id=ids["c02_profile_id"],
                position="Full Stack Developer",
                role_id="RL-000101",
                candidate_role_id=None,
                mapping_status="VERIFIED",
                experience_type="FULL_TIME",
                organisation="Tech Co",
                start_date=date(2024, 1, 1),
                end_date=date(2024, 12, 31),
                is_current=False,
            )
        )
        sync_session.execute(
            experience_records_table.insert().values(
                experience_id=uuid.uuid4(),
                profile_id=ids["c02_profile_id"],
                position="Full Stack Intern",
                role_id="RL-000101",
                candidate_role_id=None,
                mapping_status="VERIFIED",
                experience_type="INTERNSHIP",
                organisation="Startup Labs",
                start_date=date(2024, 7, 1),
                end_date=date(2024, 12, 31),
                is_current=False,
            )
        )
        sync_session.commit()

        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        app = _create_test_app(async_session)

        post_resp = _api_request(
            app,
            "POST",
            "/analyses",
            json={"user_id": str(ids["user_id"]), "role_id": "RL-000101"},
        )
        assert post_resp.status_code == 201
        c04 = post_resp.json()
        # Skill weights: Py(0.5*1) + JS(0.3*1) + Node(0.2*0.75) + Docker(0.4*0) = 0.95 / 1.40 = 67.86%
        assert c04["readinessScore"] == pytest.approx(0.6786, rel=1e-3)
        # C04 prioritySkills only contain skill gaps (Docker, Node.js), NEVER education/experience
        assert [p["skillId"] for p in c04["prioritySkills"]] == ["SK-000900", "SK-000700"]

        aid = uuid.UUID(c04["analysisId"])
        detail = _api_request(app, "GET", f"/analyses/{aid}").json()
        assert detail["readiness_percentage"] == pytest.approx(67.86, abs=0.05)
        assert len(detail["education_results"]) == 1
        assert detail["education_results"][0]["assessment_status"] == "MET"
        assert detail["education_results"][0]["required_qualification_level"] == "SLQF_5"

        assert len(detail["experience_results"]) == 1
        exp_out = detail["experience_results"][0]
        assert exp_out["assessment_status"] == "MET"
        assert exp_out["required_months"] == 12
        assert exp_out["qualifying_months"] == 12
        assert sum(ev["counted_months"] for ev in exp_out["evidence"]) == 12

        # Explanation report exposes separate educationAssessments & experienceAssessments
        report = _api_request(app, "GET", f"/analyses/{aid}/report").json()
        assert report["readinessSummary"]["unassessedCount"] == 0
        assert len(report["educationAssessments"]) == 1
        assert report["educationAssessments"][0]["assessmentStatus"] == "MET"
        assert len(report["experienceAssessments"]) == 1
        assert report["experienceAssessments"][0]["qualifyingMonths"] == 12
        assert any("coverage-based" in se["explanation"].lower() for se in report["skillExplanations"])

        # Persisted DB rows reconcile cleanly
        db_edu = sync_session.execute(
            select(AnalysisEducationResult).where(AnalysisEducationResult.analysis_id == aid)
        ).scalars().all()
        db_exp = sync_session.execute(
            select(AnalysisExperienceResult).where(AnalysisExperienceResult.analysis_id == aid)
        ).scalars().all()
        db_ev = sync_session.execute(
            select(AnalysisExperienceEvidence).where(
                AnalysisExperienceEvidence.analysis_experience_result_id == db_exp[0].id
            )
        ).scalars().all()
        assert len(db_edu) == 1
        assert len(db_exp) == 1
        assert len(db_ev) == 2
        assert sum(e.counted_months for e in db_ev) == db_exp[0].qualifying_months

        # Confirm zero education/experience contamination in AnalysisSkillResult or AnalysisPrioritySkill
        db_prios = sync_session.execute(
            select(AnalysisPrioritySkill).where(AnalysisPrioritySkill.analysis_id == aid)
        ).scalars().all()
        assert len(db_prios) == 2
        assert all(p.skill_id.startswith("SK-") for p in db_prios)
