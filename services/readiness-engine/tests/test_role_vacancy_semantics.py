"""Regression tests for ROLE vs VACANCY target semantics and Path B NULL-proficiency scoring."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import uuid

from sqlalchemy.orm import Session

from app.repositories.upstream_c01_repo import (
    role_profile_requirements_table,
    role_profiles_table,
)
from tests.conftest import DEFAULT_TEST_USER_ID, SyncTestClient


def _seed_c01_target(
    sync_session: Session,
    *,
    profile_type: str,
    title: str,
    role_id: str | None,
    vacancy_id: uuid.UUID | None,
    profile_status: str,
    skill_id: str,
    skill_name: str,
    required_proficiency_level: str | None,
) -> uuid.UUID:
    now = datetime.now(UTC)
    pid = uuid.uuid4()
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=pid,
            profile_type=profile_type,
            vacancy_id=vacancy_id,
            role_id=role_id,
            candidate_role_id=None,
            primary_observed_title=title,
            observed_titles=[title],
            mapping_status="VERIFIED",
            profile_status=profile_status,
            profile_version="2026-12-13",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=1,
            ads_with_text=1,
            published_at=now if profile_status == "PUBLISHED" else None,
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=uuid.uuid4(),
            profile_id=pid,
            skill_id=skill_id,
            candidate_skill_id=None,
            standard_name=skill_name,
            primary_observed_term=skill_name,
            observed_terms=[skill_name],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance="REQUIRED" if profile_type == "VACANCY" else None,
            required_proficiency_level=required_proficiency_level,
            required_proficiency_score=None,
            demand_weight=Decimal("1.0000"),
            demand_frequency=Decimal("1.0000"),
            job_ads_containing_skill=1 if profile_type == "ROLE" else None,
        )
    )
    sync_session.commit()
    return pid


def test_role_and_vacancy_targets_preserve_identity_and_own_requirements(
    client: SyncTestClient, sync_session: Session
):
    shared_role_id = "RL-000001"
    vacancy_uuid = uuid.uuid4()

    # Create a PUBLISHED VACANCY linked to the same role_id, but requiring a DIFFERENT skill (Docker, NULL prof).
    vacancy_pid = _seed_c01_target(
        sync_session,
        profile_type="VACANCY",
        title="DevOps Vacancy at Acme",
        role_id=shared_role_id,
        vacancy_id=vacancy_uuid,
        profile_status="PUBLISHED",
        skill_id="SK-000008",
        skill_name="Docker",
        required_proficiency_level=None,
    )

    # Create an archived/ineligible VACANCY that must be rejected.
    archived_vacancy_pid = _seed_c01_target(
        sync_session,
        profile_type="VACANCY",
        title="Expired Vacancy",
        role_id=shared_role_id,
        vacancy_id=uuid.uuid4(),
        profile_status="ARCHIVED",
        skill_id="SK-000008",
        skill_name="Docker",
        required_proficiency_level=None,
    )

    # 1. Analyze the VACANCY directly by industry_profile_id.
    vac_resp = client.post(
        "/readiness/analyses",
        json={
            "user_id": str(DEFAULT_TEST_USER_ID),
            "industry_profile_id": str(vacancy_pid),
            "matching_method": "RELATIONSHIP_AWARE",
            "scoring_config_version": "1.0",
        },
    )
    assert vac_resp.status_code == 201
    vac_analysis_id = vac_resp.json()["analysisId"]

    # Verify detail & history preserve VACANCY metadata and VACANCY's own Docker requirement (not ROLE's).
    vac_detail = client.get(f"/readiness/analyses/{vac_analysis_id}").json()
    assert vac_detail["role_name"] == "DevOps Vacancy at Acme"
    assert len(vac_detail["skill_results"]) == 1
    assert vac_detail["skill_results"][0]["required_skill_name"] == "Docker"
    assert vac_detail["skill_results"][0]["required_proficiency_level"] is None

    # Verify history item reports profile_type="VACANCY" without falling back to ROLE.
    history = client.get(f"/readiness/analyses?user_id={DEFAULT_TEST_USER_ID}").json()["items"]
    matched_hist = next(i for i in history if i["analysis_id"] == vac_analysis_id)
    assert matched_hist["profile_type"] == "VACANCY"
    assert matched_hist["role_name"] == "DevOps Vacancy at Acme"

    # 2. Analyze the seeded ROLE by role_id and confirm it stays ROLE.
    role_resp = client.post(
        "/readiness/analyses",
        json={
            "user_id": str(DEFAULT_TEST_USER_ID),
            "role_id": "RL-000003",
            "matching_method": "RELATIONSHIP_AWARE",
            "scoring_config_version": "1.0",
        },
    )
    assert role_resp.status_code == 201
    role_analysis_id = role_resp.json()["analysisId"]
    history_after = client.get(f"/readiness/analyses?user_id={DEFAULT_TEST_USER_ID}").json()["items"]
    role_hist = next(i for i in history_after if i["analysis_id"] == role_analysis_id)
    assert role_hist["profile_type"] == "ROLE"

    # 3. Archived / ineligible VACANCY target must be rejected with 400.
    bad_resp = client.post(
        "/readiness/analyses",
        json={
            "user_id": str(DEFAULT_TEST_USER_ID),
            "industry_profile_id": str(archived_vacancy_pid),
        },
    )
    assert bad_resp.status_code == 400
