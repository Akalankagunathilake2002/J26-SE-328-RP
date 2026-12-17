"""Phase 2 tests: ROLE/VACANCY separation, core-skill selection, diagnostics, and snapshot integrity."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI

from app.algorithms.core_selection import (
    ROLE_CORE_POLICY_VERSION,
    VACANCY_ALL_POLICY_VERSION,
    select_analysis_requirements,
)
from app.api.dependencies import AuthenticatedUser, get_db_session, require_authenticated_user
from app.api.routers import analyses as analyses_router_mod
from app.repositories.ssks_repo import skills_table
from app.repositories.upstream_c01_repo import role_profile_requirements_table, role_profiles_table
from tests.conftest import DEFAULT_TEST_USER_ID, SyncTestClient
from tests.mock_db import (
    SyncSqliteAsyncSession,
    create_v1_2_user_profile,
    make_sqlite_session_factory,
    seed_default_v1_2_data,
)


def _req(
    idx: int,
    *,
    skill_id: str | None = None,
    name: str | None = None,
    weight: float | None = 0.25,
    mapping_status: str = "VERIFIED",
    skill_type: str = "TECHNICAL",
    importance: str | None = None,
):
    return SimpleNamespace(
        id=uuid.UUID(int=idx + 1),
        skill_id=skill_id if skill_id is not None else f"SK-{idx + 1:06d}",
        standard_name=name or f"Skill {idx + 1}",
        demand_weight=weight,
        demand_frequency=weight,
        mapping_status=mapping_status,
        skill_type=skill_type,
        importance=importance,
        required_proficiency_level=None,
    )


# ---------------------------------------------------------------------------
# 1. Core-skill selection algorithm unit tests
# ---------------------------------------------------------------------------


def test_core_selection_exact_25_and_over_25_high_demand():
    reqs_25 = [_req(i, weight=0.50 - i * 0.01) for i in range(25)]
    res_25 = select_analysis_requirements(reqs_25, profile_type="ROLE")
    assert res_25.policy_version == ROLE_CORE_POLICY_VERSION
    assert res_25.selected_core_count == 25
    assert res_25.extended_requirement_count == 0

    reqs_30 = [_req(i, weight=0.50 - i * 0.01) for i in range(30)]
    res_30 = select_analysis_requirements(reqs_30, profile_type="ROLE")
    assert res_30.selected_core_count == 25
    assert res_30.extended_requirement_count == 5
    assert all(d.reason == "CORE_ABOVE_THRESHOLD" for d in res_30.decisions if d.scope == "CORE")
    assert all(d.reason == "EXTENDED_RANK_CAP" for d in res_30.decisions if d.scope == "EXTENDED")


def test_core_selection_min_fallback_and_fewer_than_5_total():
    # 2 above 0.10 + 6 below 0.10 -> selects 2 above + 3 fallback = 5 core, 3 extended
    reqs_8 = [
        _req(0, weight=0.40),
        _req(1, weight=0.10),  # boundary 0.10 inclusive
        _req(2, weight=0.0999),  # boundary below 0.10
        _req(3, weight=0.08),
        _req(4, weight=0.06),
        _req(5, weight=0.05),
        _req(6, weight=0.04),
        _req(7, weight=0.02),
    ]
    res_8 = select_analysis_requirements(reqs_8, profile_type="ROLE")
    assert res_8.selected_core_count == 5
    assert res_8.extended_requirement_count == 3
    core_reasons = [d.reason for d in res_8.decisions if d.scope == "CORE"]
    assert core_reasons.count("CORE_ABOVE_THRESHOLD") == 2
    assert core_reasons.count("CORE_MIN_FALLBACK") == 3
    assert all(d.reason == "EXTENDED_BELOW_THRESHOLD" for d in res_8.decisions if d.scope == "EXTENDED")

    # Fewer than 5 total eligible (3) -> selects all 3
    res_3 = select_analysis_requirements(reqs_8[:3], profile_type="ROLE")
    assert res_3.selected_core_count == 3
    assert res_3.extended_requirement_count == 0

    # Zero eligible -> 0 selected
    unverified = [_req(0, skill_id=None, mapping_status="CANDIDATE", weight=0.9)]
    res_0 = select_analysis_requirements(unverified, profile_type="ROLE")
    assert res_0.selected_core_count == 0
    assert res_0.excluded_invalid_count == 1


def test_core_selection_tie_breaking_duplicates_inactive_and_invalid_weights():
    reqs = [
        _req(10, skill_id="SK-000010", name="Teamwork", weight=0.30, skill_type="BEHAVIOURAL"),
        _req(2, skill_id="SK-000002", name="Python", weight=0.30, skill_type="TECHNICAL"),
        _req(1, skill_id="SK-000001", name="Git", weight=0.30, skill_type="TECHNICAL"),
        # Duplicate canonical skill_id (lower weight should be excluded)
        _req(99, skill_id="SK-000001", name="Git Duplicate", weight=0.20, skill_type="TECHNICAL"),
        # Unverified candidate mapping
        _req(50, skill_id=None, name="Candidate Skill", weight=0.90, mapping_status="CANDIDATE"),
        # Inactive canonical skill
        _req(60, skill_id="SK-INACTIVE", name="Deprecated Tech", weight=0.80),
        # Missing / zero weights
        _req(70, skill_id="SK-000070", name="No Weight", weight=None),
        _req(80, skill_id="SK-000080", name="Zero Weight", weight=0.0),
    ]
    res = select_analysis_requirements(
        reqs,
        profile_type="ROLE",
        inactive_skill_ids={"SK-INACTIVE"},
    )
    # Eligible deduped: SK-000001 (0.30 TECH), SK-000002 (0.30 TECH), SK-000010 (0.30 BEHAV), SK-000080 (0.0 TECH)
    # Fallback kicks in because only 3 meet 0.10 -> SK-000080 pulled in as 4th
    core_ids = [r.skill_id for r in res.core_requirements]
    assert core_ids == ["SK-000001", "SK-000002", "SK-000010", "SK-000080"]
    reasons = {d.requirement_id: d.reason for d in res.decisions}
    assert reasons[str(uuid.UUID(int=100))] == "EXCLUDED_DUPLICATE_SKILL"
    assert reasons[str(uuid.UUID(int=51))] == "EXCLUDED_UNVERIFIED_MAPPING"
    assert reasons[str(uuid.UUID(int=61))] == "EXCLUDED_INACTIVE_SKILL"
    assert reasons[str(uuid.UUID(int=71))] == "EXCLUDED_INVALID_WEIGHT"


def test_vacancy_never_applies_role_filtering_and_preserves_all_requirements():
    reqs = [
        _req(i, weight=1.0 if i < 15 else 0.5, importance="REQUIRED" if i < 15 else "PREFERRED")
        for i in range(32)
    ]
    res = select_analysis_requirements(reqs, profile_type="VACANCY")
    assert res.policy_version == VACANCY_ALL_POLICY_VERSION
    assert res.selected_core_count == 32
    assert res.extended_requirement_count == 0
    assert res.demand_threshold is None
    assert all(d.reason == "VACANCY_ALL_INCLUDED" for d in res.decisions)


# ---------------------------------------------------------------------------
# 2. End-to-end ROLE vs VACANCY scoring, resolution, C04 & snapshot integrity
# ---------------------------------------------------------------------------


def test_end_to_end_role_core_scoring_career_level_resolution_and_snapshot_immutability(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        seeded = seed_default_v1_2_data(sync_session)
        now = datetime.now(UTC)
        # Seed additional active skills SK-100001..SK-100009 and one INACTIVE skill
        for i in range(1, 10):
            sync_session.execute(
                skills_table.insert().values(
                    skill_id=f"SK-1000{i:02d}",
                    preferred_name=f"CoreSkill-{i}",
                    skill_type="TECHNICAL",
                    skill_nature="SKILL",
                    status="ACTIVE",
                    created_at=now,
                    updated_at=now,
                )
            )
        sync_session.execute(
            skills_table.insert().values(
                skill_id="SK-999999",
                preferred_name="Retired Skill",
                skill_type="TECHNICAL",
                skill_nature="SKILL",
                status="INACTIVE",
                created_at=now,
                updated_at=now,
            )
        )

        # Create JUNIOR and SENIOR profiles for the same canonical role RL-550001
        junior_pid = uuid.uuid4()
        senior_pid = uuid.uuid4()
        for pid, level, pub_dt in [
            (junior_pid, "JUNIOR", now - timedelta(days=1)),
            (senior_pid, "SENIOR", now),
        ]:
            sync_session.execute(
                role_profiles_table.insert().values(
                    profile_id=pid,
                    profile_type="ROLE",
                    vacancy_id=None,
                    role_id="RL-550001",
                    candidate_role_id=None,
                    primary_observed_title="Cloud Engineer",
                    observed_titles=["Cloud Engineer"],
                    mapping_status="VERIFIED",
                    profile_status="PUBLISHED",
                    profile_version=f"v-{level.lower()}",
                    career_level=level,
                    domain_id="DOM-IT",
                    sector="IT",
                    published_at=pub_dt,
                    created_at=pub_dt,
                )
            )

        # JUNIOR profile:
        # - 5 core skills >= 0.10 (weights 0.50, 0.40, 0.30, 0.20, 0.10 -> sum = 1.50)
        # - 1 extended skill below 0.10 (SK-100006 weight 0.05) -> must NOT enter denominator or priorities!
        # - 1 inactive skill (SK-999999 weight 0.80) -> must be excluded!
        junior_reqs = [
            ("SK-100001", "CoreSkill-1", Decimal("0.5000"), "VERIFIED"),
            ("SK-100002", "CoreSkill-2", Decimal("0.4000"), "VERIFIED"),
            ("SK-100003", "CoreSkill-3", Decimal("0.3000"), "VERIFIED"),
            ("SK-100004", "CoreSkill-4", Decimal("0.2000"), "VERIFIED"),
            ("SK-100005", "CoreSkill-5", Decimal("0.1000"), "VERIFIED"),
            ("SK-100006", "CoreSkill-6", Decimal("0.0500"), "VERIFIED"),
            ("SK-999999", "Retired Skill", Decimal("0.8000"), "VERIFIED"),
        ]
        for sid, sname, w, mstat in junior_reqs:
            sync_session.execute(
                role_profile_requirements_table.insert().values(
                    requirement_id=uuid.uuid4(),
                    profile_id=junior_pid,
                    skill_id=sid,
                    candidate_skill_id=None,
                    standard_name=sname,
                    mapping_status=mstat,
                    skill_type="TECHNICAL",
                    importance=None,
                    demand_weight=w,
                    demand_frequency=w,
                )
            )
        # SENIOR profile has 1 skill
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=uuid.uuid4(),
                profile_id=senior_pid,
                skill_id="SK-100001",
                candidate_skill_id=None,
                standard_name="CoreSkill-1",
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                importance=None,
                demand_weight=Decimal("1.0000"),
                demand_frequency=Decimal("1.0000"),
            )
        )

        # Student has SK-100001 (0.50) and SK-100002 (0.40) at confidence 1.0 -> core score = (0.5 + 0.4) / 1.5 = 60.00%
        user_id = seeded["user_id"]
        stu_prof = create_v1_2_user_profile(
            sync_session,
            user_id=user_id,
            skills=[
                {"skill_id": "SK-100001", "standard_name": "CoreSkill-1", "evidence_confidence": 1.0},
                {"skill_id": "SK-100002", "standard_name": "CoreSkill-2", "evidence_confidence": 1.0},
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

        # 1. Resolve JUNIOR specifically via role_id + career_level + domain_id + target_type
        resp = client.request(
            "POST",
            "/analyses",
            json={
                "user_id": str(user_id),
                "user_skill_profile_id": str(stu_prof.id),
                "role_id": "RL-550001",
                "career_level": "JUNIOR",
                "domain_id": "DOM-IT",
                "target_type": "ROLE",
            },
        )
        assert resp.status_code == 201
        c04 = resp.json()
        assert c04["readinessScore"] == pytest.approx(0.6)
        # C04 prioritySkills must contain ONLY core gaps (SK-100003, SK-100004, SK-100005), NOT extended SK-100006
        assert [p["skillId"] for p in c04["prioritySkills"]] == ["SK-100003", "SK-100004", "SK-100005"]

        aid = c04["analysisId"]
        detail = client.request("GET", f"/analyses/{aid}").json()
        assert detail["career_level"] == "JUNIOR"
        assert detail["readiness_percentage"] == pytest.approx(60.0)
        assert detail["total_demand_weight"] == pytest.approx(1.5)
        assert detail["selection_diagnostics"]["policyVersion"] == ROLE_CORE_POLICY_VERSION
        assert detail["selection_diagnostics"]["selectedCoreCount"] == 5
        assert detail["selection_diagnostics"]["extendedRequirementCount"] == 1
        assert detail["selection_diagnostics"]["excludedInvalidCount"] == 1
        assert [e["skillId"] for e in detail["extended_requirements"]] == ["SK-100006"]

        # 2. Server-side validation rejects mismatched career_level / target_type
        bad_resp = client.request(
            "POST",
            "/analyses",
            json={
                "user_id": str(user_id),
                "user_skill_profile_id": str(stu_prof.id),
                "industry_profile_id": str(detail["industry_profile_id"]),
                "career_level": "SENIOR",
            },
        )
        assert bad_resp.status_code == 400

        # 3. Historical snapshot remains intact even if C01 profile is later archived
        sync_session.execute(
            role_profiles_table.update()
            .where(role_profiles_table.c.profile_id == junior_pid)
            .values(profile_status="ARCHIVED")
        )
        sync_session.commit()
        hist_detail = client.request("GET", f"/analyses/{aid}").json()
        assert hist_detail["readiness_percentage"] == pytest.approx(60.0)
        assert len(hist_detail["extended_requirements"]) == 1
