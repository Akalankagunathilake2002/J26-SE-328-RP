"""Phase 1 regression tests for catalogue filtering, HTTP 422 error codes, and Path B skip-scoring."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.algorithms.readiness import (
    RequirementAssessmentStatus,
    RequirementReadinessInput,
    calculate_readiness,
    calculate_single_requirement_readiness,
)
from app.api.dependencies import (
    AuthenticatedUser,
    get_db_session,
    require_authenticated_user,
)
from app.api.routers import analyses as analyses_router_mod
from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.repositories.upstream_c01_repo import (
    UpstreamC01Repository,
    role_profile_requirements_table,
    role_profiles_table,
)
from tests.conftest import (
    DEFAULT_TEST_USER_ID,
    SyncTestClient,
)
from tests.mock_db import (
    SyncSqliteAsyncSession,
    make_sqlite_session_factory,
    run_coro,
    seed_default_v1_2_data,
)


def _insert_c01_profile(
    sync_session,
    *,
    profile_type: str = "ROLE",
    role_id: str | None = "RL-880001",
    vacancy_id: uuid.UUID | None = None,
    title: str = "Backend Engineer",
    career_level: str | None = "JUNIOR",
    mapping_status: str = "VERIFIED",
    profile_status: str = "PUBLISHED",
    profile_version: str = "2026-12-01",
    published_at: datetime | None = None,
    created_at: datetime | None = None,
    demand_weight: Decimal = Decimal("0.5000"),
) -> uuid.UUID:
    pid = uuid.uuid4()
    now = created_at or datetime.now(UTC)
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=pid,
            profile_type=profile_type,
            vacancy_id=vacancy_id,
            role_id=role_id,
            candidate_role_id=None,
            primary_observed_title=title,
            observed_titles=[title],
            mapping_status=mapping_status,
            profile_status=profile_status,
            profile_version=profile_version,
            career_level=career_level,
            domain_id="DOM-IT",
            sector="IT",
            published_at=published_at,
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=uuid.uuid4(),
            profile_id=pid,
            skill_id="SK-000001",
            candidate_skill_id=None,
            standard_name="Python",
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance="REQUIRED" if profile_type == "VACANCY" else None,
            demand_weight=Decimal("1.0000") if profile_type == "VACANCY" else demand_weight,
            demand_frequency=None if profile_type == "VACANCY" else demand_weight,
            required_proficiency_level=None,
            required_proficiency_score=None,
        )
    )
    return pid


# ---------------------------------------------------------------------------
# 1. Synchronized catalogue filtering order (list_synchronized_catalogue_entries)
# ---------------------------------------------------------------------------


def test_catalogue_newer_archived_does_not_hide_older_published_role():
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        t0 = datetime.now(UTC) - timedelta(days=3)
        t1 = datetime.now(UTC) - timedelta(days=2)
        t2 = datetime.now(UTC) - timedelta(days=1)

        # Same role + career_level: v1 PUBLISHED, v2 ARCHIVED (newer)
        v1_pub = _insert_c01_profile(
            sync_session,
            role_id="RL-880001",
            career_level="JUNIOR",
            profile_version="v1",
            profile_status="PUBLISHED",
            published_at=t0,
            created_at=t0,
        )
        _insert_c01_profile(
            sync_session,
            role_id="RL-880001",
            career_level="JUNIOR",
            profile_version="v2",
            profile_status="ARCHIVED",
            published_at=t1,
            created_at=t1,
        )
        # Same role, DIFFERENT career_level (MID_LEVEL): v1 PUBLISHED, v2 PUBLISHED (newer)
        _insert_c01_profile(
            sync_session,
            role_id="RL-880001",
            career_level="MID_LEVEL",
            profile_version="v1",
            profile_status="PUBLISHED",
            published_at=t0,
            created_at=t0,
        )
        mid_v2_pub = _insert_c01_profile(
            sync_session,
            role_id="RL-880001",
            career_level="MID_LEVEL",
            profile_version="v2",
            profile_status="PUBLISHED",
            published_at=t2,
            created_at=t2,
        )
        # Another role with NO eligible published version (only DRAFT + ARCHIVED)
        _insert_c01_profile(
            sync_session,
            role_id="RL-880002",
            career_level="SENIOR",
            profile_version="v1",
            profile_status="DRAFT",
            published_at=None,
            created_at=t0,
        )
        _insert_c01_profile(
            sync_session,
            role_id="RL-880002",
            career_level="SENIOR",
            profile_version="v2",
            profile_status="ARCHIVED",
            published_at=t1,
            created_at=t1,
        )
        # VACANCY profile with same domain to ensure ROLE/VACANCY never mix
        vac_id = uuid.uuid4()
        vac_pid = _insert_c01_profile(
            sync_session,
            profile_type="VACANCY",
            role_id=None,
            vacancy_id=vac_id,
            title="Python Backend Vacancy",
            career_level=None,
            mapping_status="UNMAPPED",
            profile_status="PUBLISHED",
            profile_version="vac-v1",
            published_at=t2,
            created_at=t2,
        )
        sync_session.commit()

        async_session = SyncSqliteAsyncSession(sync_session)
        c01_repo = UpstreamC01Repository()
        r_repo = ReadinessSnapshotRepository()

        all_pids = sync_session.execute(select(role_profiles_table.c.profile_id)).scalars().all()
        for pid in all_pids:
            bundle = run_coro(c01_repo.get_profile_bundle_by_id(async_session, pid, published_only=False))
            run_coro(r_repo.ingest_industry_profile_snapshot(async_session, bundle))
        sync_session.commit()

        # latest_only=True, status="PUBLISHED", profile_type="ROLE"
        role_pub_latest = run_coro(
            r_repo.list_synchronized_catalogue_entries(
                async_session, profile_type="ROLE", status_filter="PUBLISHED", latest_only=True
            )
        )
        assert {e.snapshot.source_profile_id for e in role_pub_latest} == {v1_pub, mid_v2_pub}
        assert all(e.snapshot.profile_type == "ROLE" for e in role_pub_latest)

        # latest_only=False, status="PUBLISHED", profile_type="ROLE" returns all 3 published ROLE versions
        role_pub_all = run_coro(
            r_repo.list_synchronized_catalogue_entries(
                async_session, profile_type="ROLE", status_filter="PUBLISHED", latest_only=False
            )
        )
        assert len(role_pub_all) == 3

        # VACANCY filter returns only VACANCY
        vac_pub = run_coro(
            r_repo.list_synchronized_catalogue_entries(
                async_session, profile_type="VACANCY", status_filter="PUBLISHED", latest_only=True
            )
        )
        assert [e.snapshot.source_profile_id for e in vac_pub] == [vac_pid]

        # Role with no eligible published version returns empty when filtered by career_level
        no_pub = run_coro(
            r_repo.list_synchronized_catalogue_entries(
                async_session,
                profile_type="ROLE",
                career_level="SENIOR",
                status_filter="PUBLISHED",
                latest_only=True,
            )
        )
        assert no_pub == []


# ---------------------------------------------------------------------------
# 2. HTTP 422 error-code mapping (NO_ASSESSABLE_REQUIREMENTS vs ZERO_DEMAND_WEIGHT)
# ---------------------------------------------------------------------------


def test_422_preserves_zero_demand_weight_and_no_assessable_error_codes(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        seeded = seed_default_v1_2_data(sync_session)
        async_session = SyncSqliteAsyncSession(sync_session)

        # Create a PUBLISHED ROLE profile whose only VERIFIED requirement has demand_weight = 0.0
        zero_pid = _insert_c01_profile(
            sync_session,
            role_id="RL-990001",
            career_level="JUNIOR",
            profile_version="zero-1",
            profile_status="PUBLISHED",
            published_at=datetime.now(UTC),
            demand_weight=Decimal("0.0000"),
        )
        # Create a PUBLISHED ROLE profile whose only requirement is UNMAPPED
        unmapped_pid = uuid.uuid4()
        sync_session.execute(
            role_profiles_table.insert().values(
                profile_id=unmapped_pid,
                profile_type="ROLE",
                vacancy_id=None,
                role_id="RL-990002",
                candidate_role_id=None,
                primary_observed_title="Unmapped Role",
                observed_titles=["Unmapped Role"],
                mapping_status="VERIFIED",
                profile_status="PUBLISHED",
                profile_version="unmap-1",
                career_level="JUNIOR",
                domain_id="DOM-IT",
                sector="IT",
                published_at=datetime.now(UTC),
                created_at=datetime.now(UTC),
            )
        )
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=uuid.uuid4(),
                profile_id=unmapped_pid,
                skill_id=None,
                candidate_skill_id=None,
                standard_name="Unknown Skill",
                mapping_status="UNMAPPED",
                skill_type="TECHNICAL",
                importance=None,
                demand_weight=Decimal("0.5000"),
                demand_frequency=Decimal("0.5000"),
            )
        )
        sync_session.commit()

        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        test_app = FastAPI()
        test_app.include_router(analyses_router_mod.router)

        async def _override_session():
            yield async_session

        async def _override_user():
            return AuthenticatedUser(
                user_id=seeded["user_id"],
                role="student",
                email="student@example.com",
                full_name="Test Student",
            )

        test_app.dependency_overrides[get_db_session] = _override_session
        test_app.dependency_overrides[require_authenticated_user] = _override_user
        client = SyncTestClient(test_app)

        resp_zero = client.request(
            "POST",
            "/analyses",
            json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-990001"},
        )
        assert resp_zero.status_code == 422
        assert resp_zero.json()["detail"]["error_code"] == "ZERO_DEMAND_WEIGHT"

        resp_unmap = client.request(
            "POST",
            "/analyses",
            json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-990002"},
        )
        assert resp_unmap.status_code == 422
        assert resp_unmap.json()["detail"]["error_code"] == "NO_ASSESSABLE_REQUIREMENTS"


# ---------------------------------------------------------------------------
# 3. Path B skip-scoring anomaly & 8 required unit cases
# ---------------------------------------------------------------------------


def test_path_b_skip_scoring_cases_and_monotonicity():
    # 1. Exact skill match, proficiency not required -> full coverage (1.0)
    r_no_prof = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R1",
            demand_weight=1.0,
            required_proficiency=None,
            student_proficiency=None,
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        )
    )
    assert r_no_prof.capability_coverage == pytest.approx(1.0)
    assert r_no_prof.proficiency_alignment is None
    assert r_no_prof.readiness_satisfaction == pytest.approx(1.0)

    # 2-4. Exact skill match, proficiency required (1.0 = ADVANCED), BEGINNER / INTERMEDIATE / ADVANCED
    scores_by_level = {}
    for label, stu_prof in [("BEGINNER", 0.3333), ("INTERMEDIATE", 0.6667), ("ADVANCED", 1.0)]:
        res = calculate_single_requirement_readiness(
            RequirementReadinessInput(
                requirement_id=f"R-{label}",
                demand_weight=1.0,
                required_proficiency=1.0,
                student_proficiency=stu_prof,
                coverage_credit=1.0,
                evidence_confidence=1.0,
                match_type="EXACT",
            )
        )
        scores_by_level[label] = res.readiness_satisfaction
        assert res.proficiency_alignment == pytest.approx(stu_prof)

    assert scores_by_level["BEGINNER"] < scores_by_level["INTERMEDIATE"] < scores_by_level["ADVANCED"]

    # 5. Exact skill match, proficiency required (1.0), questionnaire skipped (None / NOT_ASSESSED)
    r_skipped = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-SKIP",
            demand_weight=1.0,
            required_proficiency=1.0,
            student_proficiency=None,
            student_proficiency_source="NOT_ASSESSED",
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        )
    )
    assert r_skipped.student_proficiency is None
    assert r_skipped.proficiency_alignment is None
    assert r_skipped.capability_coverage == pytest.approx(0.0)
    assert r_skipped.readiness_satisfaction == pytest.approx(0.0)
    assert r_skipped.readiness_satisfaction <= scores_by_level["BEGINNER"]

    # 6. Missing skill -> 0.0, included in denominator
    r_missing = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-MISS",
            demand_weight=0.5,
            required_proficiency=0.6667,
            student_proficiency=None,
            coverage_credit=0.0,
            evidence_confidence=None,
            match_type="MISSING",
        )
    )
    assert r_missing.assessment_status == RequirementAssessmentStatus.MISSING.value
    assert r_missing.weighted_contribution == pytest.approx(0.0)

    # 7. Unassessed requirement -> excluded from denominator
    r_unassessed = calculate_single_requirement_readiness(
        RequirementReadinessInput(
            requirement_id="R-UNASS",
            demand_weight=0.5,
            required_proficiency=None,
            student_proficiency=None,
            coverage_credit=0.0,
            evidence_confidence=None,
            match_type="UNASSESSED",
            is_assessable=False,
        )
    )
    assert r_unassessed.assessment_status == RequirementAssessmentStatus.UNASSESSED.value

    # 8. Vacancy REQUIRED (1.0) and PREFERRED (0.5): skipping REQUIRED cannot beat reporting BEGINNER
    vac_skipped = calculate_readiness([
        RequirementReadinessInput(
            requirement_id="V-REQ",
            demand_weight=1.0,
            required_proficiency=1.0,
            student_proficiency=None,
            student_proficiency_source="NOT_ASSESSED",
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        ),
        RequirementReadinessInput(
            requirement_id="V-PREF",
            demand_weight=0.5,
            required_proficiency=None,
            student_proficiency=None,
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        ),
    ])
    vac_beginner = calculate_readiness([
        RequirementReadinessInput(
            requirement_id="V-REQ",
            demand_weight=1.0,
            required_proficiency=1.0,
            student_proficiency=0.3333,
            student_proficiency_source="SELF_REPORTED",
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        ),
        RequirementReadinessInput(
            requirement_id="V-PREF",
            demand_weight=0.5,
            required_proficiency=None,
            student_proficiency=None,
            coverage_credit=1.0,
            evidence_confidence=1.0,
            match_type="EXACT",
        ),
    ])
    assert vac_skipped.overall_readiness is not None and vac_beginner.overall_readiness is not None
    assert vac_skipped.overall_readiness < vac_beginner.overall_readiness
