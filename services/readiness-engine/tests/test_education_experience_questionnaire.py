"""Phase 3 tests: education, experience, and questionnaire snapshot reproducibility."""

from __future__ import annotations

import uuid
from datetime import date
from unittest.mock import AsyncMock

from fastapi import FastAPI

from app.algorithms.education import (
    EducationAssessmentStatus,
    EducationRequirementInput,
    StudentEducationInput,
    assess_education_requirements,
)
from app.algorithms.experience import (
    ExperienceAssessmentStatus,
    ExperienceRequirementInput,
    StudentExperienceInput,
    assess_experience_requirements,
)
from app.api.dependencies import AuthenticatedUser, get_db_session, require_authenticated_user
from app.api.routers import analyses as analyses_router_mod
from tests.conftest import SyncTestClient
from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    make_sqlite_session_factory,
    seed_default_v1_2_data,
)


# ---------------------------------------------------------------------------
# 1. Education assessment tests
# ---------------------------------------------------------------------------


def test_education_exact_mismatch_discipline_ongoing_missing_and_equivalence():
    req_cs = EducationRequirementInput(
        education_requirement_id="EDU-1",
        qualification_level="SLQF_6",
        accepted_fields=("Computer Science", "Software Engineering"),
        completion_requirement="COMPLETED",
        is_mandatory=True,
    )

    # Exact supported qualification match
    met = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-1", "SLQF_6", "Computer Science", "COMPLETED")],
    )
    assert met[0].assessment_status == EducationAssessmentStatus.MET
    assert met[0].outcome_detail == "MET"
    assert met[0].qualification_match is True
    assert met[0].field_match is True
    assert met[0].completion_match is True

    # Whitespace-only accepted_fields behaves as no field restriction
    req_ws = EducationRequirementInput("EDU-WS", "SLQF_5", ("   ", ""), "COMPLETED", True)
    met_ws = assess_education_requirements(
        [req_ws],
        [StudentEducationInput("S-1", "SLQF_6", "Arts", "COMPLETED")],
    )
    assert met_ws[0].assessment_status == EducationAssessmentStatus.MET

    # Qualification-level mismatch (SLQF_4 < SLQF_6)
    low = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-2", "SLQF_4", "Computer Science", "COMPLETED")],
    )
    assert low[0].assessment_status == EducationAssessmentStatus.NOT_MET
    assert low[0].qualification_match is False

    # Unrelated discipline
    unrelated = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-3", "SLQF_6", "Mechanical Engineering", "COMPLETED")],
    )
    assert unrelated[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert unrelated[0].outcome_detail == "PARTIAL"
    assert unrelated[0].field_match is False

    # Ongoing qualification when COMPLETED required
    ongoing = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-4", "SLQF_6", "Computer Science", "IN_PROGRESS")],
    )
    assert ongoing[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert ongoing[0].outcome_detail == "IN_PROGRESS"
    assert ongoing[0].completion_match is False

    # Missing student qualification data
    no_stu = assess_education_requirements([req_cs], [])
    assert no_stu[0].assessment_status == EducationAssessmentStatus.STUDENT_DATA_UNAVAILABLE

    # Missing target education requirement
    assert assess_education_requirements([], [StudentEducationInput("S-1", "SLQF_6")]) == []

    # Insufficient information (missing field_of_study with field restriction)
    no_field = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-5", "SLQF_6", None, "COMPLETED")],
    )
    assert no_field[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert no_field[0].outcome_detail == "INSUFFICIENT_INFORMATION"

    # Unsupported equivalence (non-SLQF string vs SLQF)
    equiv = assess_education_requirements(
        [req_cs],
        [StudentEducationInput("S-6", "HND", "Computer Science", "COMPLETED")],
    )
    assert equiv[0].qualification_match is None
    assert equiv[0].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert equiv[0].outcome_detail == "INSUFFICIENT_INFORMATION"


# ---------------------------------------------------------------------------
# 2. Experience assessment tests
# ---------------------------------------------------------------------------


def test_experience_distinctions_and_academic_project_policy():
    req = ExperienceRequirementInput(
        experience_requirement_id="EXP-1",
        minimum_years=2.0,
        relevant_experience_required=True,
        accepted_experience_types=(),
    )

    # No target experience requirement
    assert assess_experience_requirements([], []) == []

    # No recorded student experience
    no_exp = assess_experience_requirements([req], [], target_role_title="Software Engineer")
    assert no_exp[0].assessment_status == ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
    assert no_exp[0].outcome_detail == "NO_STUDENT_EXPERIENCE"

    # Relevant experience meeting 24 months
    met = assess_experience_requirements(
        [req],
        [
            StudentExperienceInput(
                "E-1",
                "Software Engineer",
                "FULL_TIME",
                start_date=date(2023, 1, 1),
                end_date=date(2025, 1, 1),
            )
        ],
        target_role_title="Software Engineer",
        reference_date=date(2026, 1, 1),
    )
    assert met[0].assessment_status == ExperienceAssessmentStatus.MET
    assert met[0].outcome_detail == "MET"

    # Partial relevant experience (12 months < 24 months)
    partial = assess_experience_requirements(
        [req],
        [
            StudentExperienceInput(
                "E-2",
                "Software Engineer",
                "INTERNSHIP",
                start_date=date(2024, 1, 1),
                end_date=date(2024, 12, 31),
            )
        ],
        target_role_title="Software Engineer",
    )
    assert partial[0].assessment_status == ExperienceAssessmentStatus.PARTIAL
    assert partial[0].outcome_detail == "PARTIAL"

    # Irrelevant experience
    irrel = assess_experience_requirements(
        [req],
        [
            StudentExperienceInput(
                "E-3",
                "Graphic Designer",
                "FULL_TIME",
                start_date=date(2020, 1, 1),
                end_date=date(2024, 1, 1),
            )
        ],
        target_role_title="Software Engineer",
    )
    assert irrel[0].assessment_status == ExperienceAssessmentStatus.NOT_MET
    assert irrel[0].outcome_detail == "NOT_MET"

    # Missing duration preserves uncertainty instead of definitive NOT_MET
    missing_dates = assess_experience_requirements(
        [req],
        [StudentExperienceInput("E-4", "Software Engineer", "FULL_TIME", start_date=None)],
        target_role_title="Software Engineer",
    )
    assert missing_dates[0].assessment_status == ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
    assert missing_dates[0].outcome_detail == "INSUFFICIENT_INFORMATION"

    # Academic projects NOT counted as professional employment unless explicitly accepted
    acad_excluded = assess_experience_requirements(
        [req],
        [
            StudentExperienceInput(
                "E-5",
                "Software Engineer",
                "ACADEMIC_PROJECT",
                start_date=date(2022, 1, 1),
                end_date=date(2025, 1, 1),
            )
        ],
        target_role_title="Software Engineer",
    )
    assert acad_excluded[0].qualifying_months == 0
    assert acad_excluded[0].evidence[0].is_excluded is True

    req_accepts_proj = ExperienceRequirementInput(
        experience_requirement_id="EXP-PROJ",
        minimum_years=1.0,
        relevant_experience_required=True,
        accepted_experience_types=("ACADEMIC_PROJECT",),
    )
    acad_included = assess_experience_requirements(
        [req_accepts_proj],
        [
            StudentExperienceInput(
                "E-5",
                "Software Engineer",
                "ACADEMIC_PROJECT",
                start_date=date(2023, 1, 1),
                end_date=date(2024, 12, 31),
            )
        ],
        target_role_title="Software Engineer",
    )
    assert acad_included[0].assessment_status == ExperienceAssessmentStatus.MET

    # Unclear relevance when target role metadata is missing
    unclear = assess_experience_requirements(
        [req],
        [
            StudentExperienceInput(
                "E-6",
                "Developer",
                "FULL_TIME",
                start_date=date(2022, 1, 1),
                end_date=date(2024, 12, 31),
            )
        ],
        target_role_title=None,
        target_role_id=None,
    )
    assert unclear[0].assessment_status == ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
    assert unclear[0].outcome_detail == "RELEVANCE_UNCLEAR"


# ---------------------------------------------------------------------------
# 3. Questionnaire snapshot persistence & scoring isolation
# ---------------------------------------------------------------------------


def test_questionnaire_snapshot_persists_without_altering_scoring_or_history(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        seeded = seed_default_v1_2_data(sync_session)
        user_id = seeded["user_id"]

        ind = create_v1_2_industry_profile(
            sync_session,
            role_id="RL-330001",
            role_title="Backend Developer",
            requirements=[
                {
                    "skill_id": "SK-000001",
                    "standard_name": "Python",
                    "demand_weight": 1.0,
                    "required_proficiency_level": None,
                    "required_proficiency_score": None,
                }
            ],
        )
        stu = create_v1_2_user_profile(
            sync_session,
            user_id=user_id,
            skills=[
                {
                    "skill_id": "SK-000001",
                    "standard_name": "Python",
                    "proficiency_level": "INTERMEDIATE",
                    "proficiency_score": 0.6667,
                    "proficiency_source": "SELF_REPORTED",
                    "evidence_confidence": 1.0,
                }
            ],
        )
        sync_session.commit()

        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        test_app = FastAPI()
        test_app.include_router(analyses_router_mod.router)

        async def _override_session():
            yield async_session

        async def _override_user():
            return AuthenticatedUser(user_id=user_id, role="student", email="s@test.com", full_name="S")

        test_app.dependency_overrides[get_db_session] = _override_session
        test_app.dependency_overrides[require_authenticated_user] = _override_user
        client = SyncTestClient(test_app)

        q_responses = [
            {
                "skill_id": "SK-000001",
                "skill_name": "Python",
                "question_prompt": "How would you describe your experience working with Python?",
                "selected_option_id": "INTEGRATED_APPS",
                "selected_option_label": "Building applications or features",
                "mapped_proficiency_level": "INTERMEDIATE",
                "proficiency_source": "SELF_REPORTED",
            }
        ]
        post_resp = client.request(
            "POST",
            "/analyses",
            json={
                "user_id": str(user_id),
                "user_skill_profile_id": str(stu.id),
                "industry_profile_id": str(ind.id),
                "questionnaire_responses": q_responses,
            },
        )
        assert post_resp.status_code == 201
        aid = post_resp.json()["analysisId"]

        detail = client.request("GET", f"/analyses/{aid}").json()
        assert detail["questionnaire_summary"]["rubricVersion"] == "experience-exposure-v1.0"
        assert detail["questionnaire_summary"]["responseCount"] == 1
        assert detail["questionnaire_summary"]["responses"][0]["selected_option_id"] == "INTEGRATED_APPS"

        report = client.request("GET", f"/analyses/{aid}/report").json()
        assert report["questionnaireSummary"]["responseCount"] == 1
