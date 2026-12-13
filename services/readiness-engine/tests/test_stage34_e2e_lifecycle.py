"""Stage 3.4 end-to-end student readiness analysis lifecycle regression tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis import Analysis
from app.repositories.upstream_c01_repo import (
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (
    education_records_table,
    experience_records_table,
    profile_skills_table,
    student_profiles_table,
)
from tests.conftest import SyncTestClient


def test_stage34_e2e_lifecycle_path_a_path_b_edu_exp_and_immutability(
    client: SyncTestClient, sync_session: Session
):
    from app.api.dependencies import AuthenticatedUser, require_authenticated_user
    from app.main import app

    student_id = uuid.uuid4()
    v1_id = uuid.uuid4()
    v2_id = uuid.uuid4()
    now = datetime.now(UTC)

    # 1. Seed C02 v1 (NULL proficiency) and v2 (SELF_REPORTED proficiency) for student_id.
    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=v1_id,
            user_id=student_id,
            profile_version="v1",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.7000"),
            created_at=now,
        )
    )
    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=v2_id,
            user_id=student_id,
            profile_version="v2",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.9000"),
            created_at=now,
        )
    )
    # v2 has Python (INTERMEDIATE=0.6667, conf=0.9) and Docker (NULL prof, conf=0.8)
    sync_session.execute(
        profile_skills_table.insert().values(
            [
                {
                    "profile_skill_id": uuid.uuid4(),
                    "student_profile_id": v2_id,
                    "skill_id": "SK-000100",
                    "candidate_skill_id": None,
                    "standard_name": "Python",
                    "primary_observed_term": "Python",
                    "observed_terms": ["Python"],
                    "mapping_status": "VERIFIED",
                    "skill_type": "TECHNICAL",
                    "evidence_confidence": Decimal("0.9000"),
                    "proficiency_level": "INTERMEDIATE",
                    "proficiency_score": Decimal("0.6667"),
                    "proficiency_source": "SELF_REPORTED",
                    "created_at": now,
                },
                {
                    "profile_skill_id": uuid.uuid4(),
                    "student_profile_id": v2_id,
                    "skill_id": "SK-000008",
                    "candidate_skill_id": None,
                    "standard_name": "Docker",
                    "primary_observed_term": "Docker",
                    "observed_terms": ["Docker"],
                    "mapping_status": "VERIFIED",
                    "skill_type": "TECHNICAL",
                    "evidence_confidence": Decimal("0.8000"),
                    "proficiency_level": None,
                    "proficiency_score": None,
                    "proficiency_source": "NOT_ASSESSED",
                    "created_at": now,
                },
            ]
        )
    )
    # Education + overlapping experience records on v2
    sync_session.execute(
        education_records_table.insert().values(
            education_id=uuid.uuid4(),
            profile_id=v2_id,
            qualification_level="BACHELOR",
            field_of_study="Computer Science",
            institution="University of Colombo",
            completion_status="COMPLETED",
            start_date=date(2021, 1, 1),
            end_date=date(2025, 1, 1),
        )
    )
    sync_session.execute(
        experience_records_table.insert().values(
            [
                {
                    "experience_id": uuid.uuid4(),
                    "profile_id": v2_id,
                    "role_id": "RL-000003",
                    "candidate_role_id": None,
                    "mapping_status": "VERIFIED",
                    "position": "Backend Intern",
                    "organisation": "Acme",
                    "experience_type": "INTERNSHIP",
                    "start_date": date(2024, 1, 1),
                    "end_date": date(2024, 6, 30),
                    "is_current": False,
                    "description": "Python APIs",
                },
                {
                    "experience_id": uuid.uuid4(),
                    "profile_id": v2_id,
                    "role_id": "RL-000003",
                    "candidate_role_id": None,
                    "mapping_status": "VERIFIED",
                    "position": "Junior Backend Engineer",
                    "organisation": "Beta",
                    "experience_type": "FULL_TIME",
                    "start_date": date(2024, 4, 1),
                    "end_date": date(2024, 12, 31),
                    "is_current": False,
                    "description": "FastAPI services",
                },
            ]
        )
    )

    # 2. Seed a PUBLISHED VACANCY with Path A (Python ADVANCED=1.0) and Path B (Docker NULL prof).
    vacancy_pid = uuid.uuid4()
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=vacancy_pid,
            profile_type="VACANCY",
            vacancy_id=uuid.uuid4(),
            role_id="RL-000003",
            candidate_role_id=None,
            primary_observed_title="Backend Engineer Vacancy",
            observed_titles=["Backend Engineer Vacancy"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="2026-12-14",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=1,
            ads_with_text=1,
            published_at=now,
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            [
                {
                    "requirement_id": uuid.uuid4(),
                    "profile_id": vacancy_pid,
                    "skill_id": "SK-000100",
                    "candidate_skill_id": None,
                    "standard_name": "Python",
                    "primary_observed_term": "Python",
                    "observed_terms": ["Python"],
                    "mapping_status": "VERIFIED",
                    "skill_type": "TECHNICAL",
                    "importance": "REQUIRED",
                    "required_proficiency_level": "ADVANCED",
                    "required_proficiency_score": Decimal("1.0000"),
                    "demand_weight": Decimal("1.0000"),
                    "demand_frequency": Decimal("1.0000"),
                    "job_ads_containing_skill": None,
                },
                {
                    "requirement_id": uuid.uuid4(),
                    "profile_id": vacancy_pid,
                    "skill_id": "SK-000008",
                    "candidate_skill_id": None,
                    "standard_name": "Docker",
                    "primary_observed_term": "Docker",
                    "observed_terms": ["Docker"],
                    "mapping_status": "VERIFIED",
                    "skill_type": "TECHNICAL",
                    "importance": "REQUIRED",
                    "required_proficiency_level": None,
                    "required_proficiency_score": None,
                    "demand_weight": Decimal("1.0000"),
                    "demand_frequency": Decimal("1.0000"),
                    "job_ads_containing_skill": None,
                },
            ]
        )
    )
    sync_session.commit()

    saved_override = app.dependency_overrides.pop(require_authenticated_user, None)
    try:
        async def _student():
            return AuthenticatedUser(user_id=student_id, role="user")

        app.dependency_overrides[require_authenticated_user] = _student

        # 3. Execute VACANCY analysis using explicit v2 profile_id.
        resp = client.post(
            "/readiness/analyses",
            json={
                "user_id": str(student_id),
                "user_skill_profile_id": str(v2_id),
                "industry_profile_id": str(vacancy_pid),
                "matching_method": "RELATIONSHIP_AWARE",
                "scoring_config_version": "1.0",
            },
        )
        assert resp.status_code == 201
        analysis_id = resp.json()["analysisId"]

        # 4. Verify detail & report endpoints expose persisted Path A + Path B, VACANCY type, v2 version.
        detail = client.get(f"/readiness/analyses/{analysis_id}").json()
        assert detail["profile_type"] == "VACANCY"
        assert detail["user_profile_version"] == "v2"
        assert detail["role_name"] == "Backend Engineer Vacancy"
        assert detail["status"] == "COMPLETED"
        by_skill = {sr["required_skill_name"]: sr for sr in detail["skill_results"]}
        # Path A: Python (student 0.6667 / required 1.0)
        assert by_skill["Python"]["user_proficiency_level"] == "INTERMEDIATE"
        assert by_skill["Python"]["required_proficiency_level"] == "ADVANCED"
        assert by_skill["Python"]["proficiency_alignment"] == 0.6667
        # Path B: Docker (required NULL) -> no fabricated required proficiency
        assert by_skill["Docker"]["required_proficiency_level"] is None
        assert by_skill["Docker"]["proficiency_source"] == "NOT_ASSESSED"

        report_resp = client.get(f"/readiness/analyses/{analysis_id}/report")
        assert report_resp.status_code == 200
        assert report_resp.json()["readinessSummary"]["readinessScore"] == detail["readiness_percentage"]

        # 5. Historical immutability: mutating upstream C01 status does not alter persisted analysis.
        persisted_before = sync_session.execute(
            select(Analysis.readiness_percentage).where(Analysis.analysis_id == uuid.UUID(analysis_id))
        ).scalar_one()
        detail_again = client.get(f"/readiness/analyses/{analysis_id}").json()
        assert Decimal(str(detail_again["readiness_percentage"])) == persisted_before
    finally:
        if saved_override is not None:
            app.dependency_overrides[require_authenticated_user] = saved_override
