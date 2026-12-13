"""Tests for manual admin industry-profile synchronization, catalogue separation, sync status, and persistent settings."""

from __future__ import annotations

import json as json_mod
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import APIRouter, FastAPI
from sqlalchemy import func, select, text, update

from app import main as app_main
from app.api.dependencies import (
    AuthenticatedUser,
    clear_admin_cache,
    get_db_session,
    require_admin_user,
    require_authenticated_user,
)
from app.api.routers import analyses as analyses_router_mod
from app.api.routers import health_router, industry_profiles_router, settings_router
from app.db.base import Base
from app.models.profiles import IndustryProfile
from app.repositories.upstream_c01_repo import (
    role_profile_requirements_table,
    role_profiles_table,
)
from app.services.industry_sync_service import IndustryProfileSyncService
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SyncSqliteAsyncSession,
    run_coro,
)


def _create_phase4c_app(async_session: SyncSqliteAsyncSession) -> FastAPI:
    app = FastAPI()
    readiness_prefix = APIRouter(prefix="/readiness")
    readiness_prefix.include_router(health_router)
    readiness_prefix.include_router(analyses_router_mod.router)
    readiness_prefix.include_router(industry_profiles_router)
    readiness_prefix.include_router(settings_router)
    app.include_router(readiness_prefix)
    app.include_router(health_router)
    app.include_router(analyses_router_mod.router)
    app.include_router(industry_profiles_router)
    app.include_router(settings_router)

    async def _override_db():
        yield async_session

    async def _override_auth():
        return AuthenticatedUser(
            user_id=DEFAULT_TEST_USER_ID,
            email="test@skillaro.local",
            role="USER",
        )

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[require_authenticated_user] = _override_auth
    return app


class _SimpleResponse:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self._body = body

    def json(self):
        return json_mod.loads(self._body.decode("utf-8"))


def _api_request(
    app: FastAPI, method: str, url: str, *, json=None, headers=None
) -> _SimpleResponse:
    parsed = urlsplit(url)
    raw_body = json_mod.dumps(json).encode("utf-8") if json is not None else b""
    req_headers: list[tuple[bytes, bytes]] = []
    if json is not None:
        req_headers.append((b"content-type", b"application/json"))
    for k, v in (headers or {}).items():
        req_headers.append((k.lower().encode("latin-1"), str(v).encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": parsed.path,
        "raw_path": parsed.path.encode("ascii"),
        "query_string": parsed.query.encode("ascii"),
        "headers": req_headers,
        "client": ("127.0.0.1", 0),
        "server": ("testserver", 80),
    }
    sent = False
    status_code = 500
    chunks: list[bytes] = []

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = msg["status"]
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    run_coro(app(scope, receive, send))
    return _SimpleResponse(status_code=status_code, body=b"".join(chunks))


def _insert_c01_profile(
    sync_session,
    *,
    profile_id: uuid.UUID | None = None,
    profile_type: str = "ROLE",
    vacancy_id: uuid.UUID | None = None,
    role_id: str | None = None,
    candidate_role_id: uuid.UUID | None = None,
    title: str = "Backend Developer",
    mapping_status: str = "VERIFIED",
    profile_status: str = "PUBLISHED",
    profile_version: str = "2026-12-05",
    career_level: str | None = "JUNIOR",
    published_at: datetime | None = None,
    skill_id: str = "SK-000100",
    standard_name: str = "Python",
    demand_weight: Decimal = Decimal("0.8000"),
    demand_frequency: Decimal | None = Decimal("0.8000"),
    importance: str | None = None,
) -> uuid.UUID:
    now = datetime.now(UTC)
    pid = profile_id or uuid.uuid4()
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=pid,
            profile_type=profile_type,
            vacancy_id=vacancy_id,
            role_id=role_id,
            candidate_role_id=candidate_role_id,
            primary_observed_title=title,
            observed_titles=[title],
            mapping_status=mapping_status,
            profile_status=profile_status,
            profile_version=profile_version,
            career_level=career_level,
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=10,
            ads_with_text=10,
            published_at=published_at or (now if profile_status == "PUBLISHED" else None),
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=uuid.uuid4(),
            profile_id=pid,
            skill_id=skill_id,
            candidate_skill_id=None,
            standard_name=standard_name,
            primary_observed_term=standard_name,
            observed_terms=[standard_name],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance=importance,
            demand_weight=demand_weight,
            demand_frequency=demand_frequency,
            job_ads_containing_skill=8 if profile_type == "ROLE" else None,
            required_proficiency_level="INTERMEDIATE",
            required_proficiency_score=Decimal("0.7000"),
        )
    )
    sync_session.commit()
    return pid


def _patch_auth_me(monkeypatch, *, role_by_token: dict[str, tuple[int, dict]]):
    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, headers=None):
            auth_header = (headers or {}).get("Authorization", "")
            token = auth_header.removeprefix("Bearer ").strip()
            code, payload = role_by_token.get(token, (401, {"detail": "Invalid"}))
            return httpx.Response(status_code=code, json=payload)

    monkeypatch.setattr("app.api.dependencies.httpx.AsyncClient", _FakeAsyncClient)


def test_01_authorized_admin_triggers_manual_sync_via_auth_me(monkeypatch, sync_session):
    _patch_auth_me(
        monkeypatch,
        role_by_token={
            "admin-token": (
                200,
                {
                    "id": str(uuid.uuid4()),
                    "email": "admin@skillaro.test",
                    "full_name": "Platform Admin",
                    "role": "admin",
                },
            )
        },
    )
    new_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880001",
        title="DevOps Platform Engineer",
        profile_version="2026-12-05",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    resp = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["triggered_by"] == "admin@skillaro.test"
    assert body["newly_discovered_count"] >= 1
    assert body["created_snapshots_count"] >= 1
    assert body["conflict_count"] == 0
    assert body["failed_count"] == 0

    snap = sync_session.execute(
        select(IndustryProfile).where(IndustryProfile.source_profile_id == new_pid)
    ).scalar_one()
    assert snap.primary_observed_title == "DevOps Platform Engineer"


def test_02_unauthorized_and_non_admin_callers_cannot_trigger_sync(monkeypatch, sync_session):
    _patch_auth_me(
        monkeypatch,
        role_by_token={
            "student-token": (
                200,
                {"id": str(uuid.uuid4()), "email": "stu@skillaro.test", "role": "user"},
            ),
            "hr-token": (
                200,
                {"id": str(uuid.uuid4()), "email": "hr@skillaro.test", "role": "hr"},
            ),
        },
    )
    unsynced_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880002",
        title="Security Engineer",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    # Missing Bearer header -> 401
    unauth = _api_request(app, "POST", "/industry-profiles/sync")
    assert unauth.status_code == 401

    # Invalid token -> 401
    bad_tok = _api_request(
        app,
        "POST",
        "/industry-profiles/sync",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert bad_tok.status_code == 401

    # Ordinary student -> 403
    stu_resp = _api_request(
        app,
        "POST",
        "/industry-profiles/sync",
        headers={"Authorization": "Bearer student-token"},
    )
    assert stu_resp.status_code == 403

    # Company HR -> 403
    hr_resp = _api_request(
        app,
        "POST",
        "/industry-profiles/sync",
        headers={"Authorization": "Bearer hr-token"},
    )
    assert hr_resp.status_code == 403

    # Ensure zero snapshots were created by rejected sync requests
    assert (
        sync_session.execute(
            select(IndustryProfile).where(IndustryProfile.source_profile_id == unsynced_pid)
        ).scalar_one_or_none()
        is None
    )


def test_03_get_list_never_auto_syncs_new_c01_publications(sync_session):
    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    before_resp = _api_request(app, "GET", "/industry-profiles")
    assert before_resp.status_code == 200
    before_ids = {item["source_profile_id"] for item in before_resp.json()}

    unsynced_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880003",
        title="Unsynced Published Role",
    )

    after_resp = _api_request(app, "GET", "/industry-profiles")
    assert after_resp.status_code == 200
    after_ids = {item["source_profile_id"] for item in after_resp.json()}
    assert str(unsynced_pid) not in after_ids
    assert after_ids == before_ids
    assert (
        sync_session.execute(
            select(IndustryProfile).where(IndustryProfile.source_profile_id == unsynced_pid)
        ).scalar_one_or_none()
        is None
    )


def test_04_startup_lifespan_registers_no_sync_or_scheduler(monkeypatch):
    sync_spy = AsyncMock()
    monkeypatch.setattr(
        IndustryProfileSyncService,
        "sync_published_profiles",
        sync_spy,
    )
    dispose_spy = AsyncMock()
    monkeypatch.setattr("app.db.session.dispose_engine", dispose_spy)

    test_app = app_main.create_app()

    async def _run_lifespan():
        async with app_main.lifespan(test_app):
            return None

    run_coro(_run_lifespan())
    sync_spy.assert_not_called()
    dispose_spy.assert_awaited_once()
    assert not hasattr(app_main, "scheduler")


def test_05_repeated_manual_sync_is_idempotent(sync_session):
    _insert_c01_profile(
        sync_session,
        role_id="RL-880004",
        title="Site Reliability Engineer",
        profile_version="2026-12-05",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()

    first = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert first.created_snapshots_count >= 1
    assert first.newly_discovered_count == first.created_snapshots_count
    count_after_first = sync_session.scalar(select(func.count(IndustryProfile.id)))

    second = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert second.newly_discovered_count == 0
    assert second.created_snapshots_count == 0
    assert second.already_synchronized_count >= 1
    assert second.conflict_count == 0
    assert sync_session.scalar(select(func.count(IndustryProfile.id))) == count_after_first


def test_06_version_upgrade_archives_v1_preserves_historical_analysis_and_switches_catalogue(
    monkeypatch, sync_session
):
    monkeypatch.setattr(
        analyses_router_mod.analysis_service.candidate_discovery_service,
        "run_candidate_discovery",
        AsyncMock(return_value=None),
    )

    v1_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880005",
        title="ML Platform Engineer",
        profile_version="2026-12-01",
        career_level="JUNIOR",
        skill_id="SK-000100",
        standard_name="Python",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)
    sync_service = IndustryProfileSyncService()

    # Step 1: Admin syncs v1 -> snapshot S1
    sync_v1 = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert sync_v1.created_snapshots_count >= 1
    snap_v1 = sync_session.execute(
        select(IndustryProfile).where(IndustryProfile.source_profile_id == v1_pid)
    ).scalar_one()

    # Step 2: Run historical analysis pinned to S1
    analysis_resp = _api_request(
        app,
        "POST",
        "/analyses",
        json={
            "user_id": str(DEFAULT_TEST_USER_ID),
            "industry_profile_id": str(snap_v1.id),
        },
    )
    assert analysis_resp.status_code == 201
    historical_analysis_id = analysis_resp.json()["analysisId"]
    historical_score = analysis_resp.json()["readinessScore"]

    # Step 3: C01 archives v1 and publishes v2 (updated version and skills)
    sync_session.execute(
        update(role_profiles_table)
        .where(role_profiles_table.c.profile_id == v1_pid)
        .values(profile_status="ARCHIVED")
    )
    v2_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880005",
        title="ML Platform Engineer",
        profile_version="2026-12-05",
        career_level="JUNIOR",
        skill_id="SK-000200",
        standard_name="SQL",
    )

    # Before manual sync: archived v1 disappears from selectable catalogue, unsynced v2 not present yet
    pre_sync_catalogue = _api_request(app, "GET", "/industry-profiles").json()
    pre_sync_ids = {item["industry_profile_id"] for item in pre_sync_catalogue}
    assert str(snap_v1.id) not in pre_sync_ids
    assert all(item["source_profile_id"] != str(v2_pid) for item in pre_sync_catalogue)

    # Step 4: Admin triggers manual sync
    sync_v2 = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert sync_v2.no_longer_published_count >= 1
    assert sync_v2.newly_discovered_count == 1
    assert sync_v2.created_snapshots_count == 1

    snap_v2 = sync_session.execute(
        select(IndustryProfile).where(IndustryProfile.source_profile_id == v2_pid)
    ).scalar_one()
    assert snap_v2.id != snap_v1.id
    assert snap_v2.profile_version == "2026-12-05"

    # Selectable catalogue now exposes v2, not archived v1
    post_sync_catalogue = _api_request(app, "GET", "/industry-profiles").json()
    post_sync_ids = {item["industry_profile_id"] for item in post_sync_catalogue}
    assert str(snap_v2.id) in post_sync_ids
    assert str(snap_v1.id) not in post_sync_ids

    # S1 remains immutable in DB & historical analysis remains pinned to S1
    sync_session.refresh(snap_v1)
    assert snap_v1.profile_version == "2026-12-01"
    hist_detail = _api_request(app, "GET", f"/analyses/{historical_analysis_id}").json()
    assert hist_detail["industry_profile_id"] == str(snap_v1.id)
    assert hist_detail["c04_payload"]["readinessScore"] == historical_score
    assert _api_request(app, "GET", f"/industry-profiles/{snap_v1.id}").status_code == 200

    # Selecting archived S1 for a NEW analysis is rejected with 400
    stale_post = _api_request(
        app,
        "POST",
        "/analyses",
        json={
            "user_id": str(DEFAULT_TEST_USER_ID),
            "industry_profile_id": str(snap_v1.id),
        },
    )
    assert stale_post.status_code == 400
    assert "archived or no longer eligible" in stale_post.json()["detail"]


def test_07_distinct_role_and_vacancy_eligibility_rules(sync_session):
    verified_role_pid = _insert_c01_profile(
        sync_session,
        profile_type="ROLE",
        role_id="RL-880006",
        title="Verified Canonical Role",
        mapping_status="VERIFIED",
        profile_status="PUBLISHED",
    )
    candidate_role_pid = _insert_c01_profile(
        sync_session,
        profile_type="ROLE",
        role_id=None,
        candidate_role_id=uuid.uuid4(),
        title="Candidate Emerging Role",
        mapping_status="CANDIDATE",
        profile_status="PUBLISHED",
    )
    draft_role_pid = _insert_c01_profile(
        sync_session,
        profile_type="ROLE",
        role_id="RL-880007",
        title="Draft Insufficient Ads Role",
        mapping_status="VERIFIED",
        profile_status="DRAFT",
    )
    candidate_vacancy_pid = _insert_c01_profile(
        sync_session,
        profile_type="VACANCY",
        vacancy_id=uuid.uuid4(),
        role_id=None,
        candidate_role_id=uuid.uuid4(),
        title="Candidate Vacancy Role",
        mapping_status="CANDIDATE",
        profile_status="PUBLISHED",
        demand_weight=Decimal("1.0000"),
        demand_frequency=None,
        importance="REQUIRED",
    )
    unmapped_vacancy_pid = _insert_c01_profile(
        sync_session,
        profile_type="VACANCY",
        vacancy_id=uuid.uuid4(),
        role_id=None,
        candidate_role_id=None,
        title="Unmapped Vacancy Role",
        mapping_status="UNMAPPED",
        profile_status="PUBLISHED",
        career_level=None,
        demand_weight=Decimal("0.5000"),
        demand_frequency=None,
        importance="PREFERRED",
    )
    draft_vacancy_pid = _insert_c01_profile(
        sync_session,
        profile_type="VACANCY",
        vacancy_id=uuid.uuid4(),
        role_id=None,
        candidate_role_id=None,
        title="Draft Vacancy Role",
        mapping_status="UNMAPPED",
        profile_status="DRAFT",
        demand_weight=Decimal("1.0000"),
        demand_frequency=None,
        importance="REQUIRED",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)
    sync_service = IndustryProfileSyncService()
    summary = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))

    outcomes = {item.source_profile_id: item for item in summary.items}
    assert outcomes[verified_role_pid].outcome == "CREATED"
    assert outcomes[candidate_vacancy_pid].outcome == "CREATED"
    assert outcomes[unmapped_vacancy_pid].outcome == "CREATED"

    assert outcomes[candidate_role_pid].outcome == "EXCLUDED"
    assert outcomes[candidate_role_pid].reason == "ROLE_REQUIRES_VERIFIED_MAPPING"
    assert outcomes[draft_role_pid].outcome == "EXCLUDED"
    assert outcomes[draft_vacancy_pid].outcome == "EXCLUDED"

    catalogue = _api_request(app, "GET", "/industry-profiles").json()
    source_ids_in_catalogue = {item["source_profile_id"] for item in catalogue}
    assert str(verified_role_pid) in source_ids_in_catalogue
    assert str(candidate_vacancy_pid) in source_ids_in_catalogue
    assert str(unmapped_vacancy_pid) in source_ids_in_catalogue
    assert str(candidate_role_pid) not in source_ids_in_catalogue
    assert str(draft_role_pid) not in source_ids_in_catalogue
    assert str(draft_vacancy_pid) not in source_ids_in_catalogue


def test_08_same_source_id_with_changed_version_detected_as_conflict(sync_session):
    pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880008",
        title="Version Mutation Role",
        profile_version="2026-12-01",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()
    first = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert first.created_snapshots_count >= 1
    snap_before = sync_session.execute(
        select(IndustryProfile).where(IndustryProfile.source_profile_id == pid)
    ).scalar_one()

    # Mutate version in C01 on the same source profile_id in place
    sync_session.execute(
        update(role_profiles_table)
        .where(role_profiles_table.c.profile_id == pid)
        .values(profile_version="2026-12-02")
    )
    sync_session.commit()

    second = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert second.conflict_count == 1
    conflict_item = next(i for i in second.items if i.source_profile_id == pid)
    assert conflict_item.outcome == "CONFLICT"
    assert "version" in (conflict_item.reason or "").lower()

    sync_session.refresh(snap_before)
    assert snap_before.profile_version == "2026-12-01"


def test_09_same_source_id_and_version_with_changed_payload_detected_as_conflict(sync_session):
    pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880009",
        title="Payload Tamper Role",
        profile_version="2026-12-05",
        demand_weight=Decimal("0.8000"),
        demand_frequency=Decimal("0.8000"),
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()
    first = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert first.created_snapshots_count >= 1
    snap_before = sync_session.execute(
        select(IndustryProfile).where(IndustryProfile.source_profile_id == pid)
    ).scalar_one()

    # Mutate requirement weight in C01 under the same profile_id and profile_version
    sync_session.execute(
        update(role_profile_requirements_table)
        .where(role_profile_requirements_table.c.profile_id == pid)
        .values(demand_weight=Decimal("0.4000"), demand_frequency=Decimal("0.4000"))
    )
    sync_session.commit()

    second = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert second.conflict_count == 1
    conflict_item = next(i for i in second.items if i.source_profile_id == pid)
    assert conflict_item.outcome == "CONFLICT"
    assert "payload differs" in (conflict_item.reason or "").lower()

    # Stored immutable snapshot still has original 0.8000 weight
    sync_session.refresh(snap_before)
    assert snap_before.requirements[0].demand_weight == Decimal("0.8000")


def test_10_same_target_version_with_different_source_id_detected_as_conflict(sync_session):
    pid_1 = _insert_c01_profile(
        sync_session,
        role_id="RL-880010",
        title="Conflict Target Role",
        career_level="SENIOR",
        profile_version="2026-12-05",
    )
    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()
    run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))

    # Second distinct source profile_id claiming same (role_id, career_level, profile_version)
    pid_2 = _insert_c01_profile(
        sync_session,
        role_id="RL-880010",
        title="Conflict Target Role Duplicate",
        career_level="SENIOR",
        profile_version="2026-12-05",
    )

    second = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert second.conflict_count == 1
    outcomes = {i.source_profile_id: i for i in second.items}
    assert outcomes[pid_1].outcome == "ALREADY_SYNCHRONIZED"
    assert outcomes[pid_2].outcome == "CONFLICT"


def test_11_partial_ingestion_failure_does_not_corrupt_valid_snapshots(sync_session):
    good_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880011",
        title="Valid Sync Role",
        profile_version="2026-12-05",
    )
    # Invalid C01 ROLE requirement: demand_weight != demand_frequency triggers SnapshotIntegrityError
    bad_pid = _insert_c01_profile(
        sync_session,
        role_id="RL-880012",
        title="Corrupt Weight Role",
        profile_version="2026-12-05",
        demand_weight=Decimal("0.9000"),
        demand_frequency=Decimal("0.5000"),
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()
    summary = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))

    assert summary.failed_count == 1
    assert summary.created_snapshots_count >= 1
    outcomes = {i.source_profile_id: i for i in summary.items}
    assert outcomes[good_pid].outcome == "CREATED"
    assert outcomes[bad_pid].outcome == "FAILED"

    assert (
        sync_session.execute(
            select(IndustryProfile).where(IndustryProfile.source_profile_id == good_pid)
        ).scalar_one_or_none()
        is not None
    )
    assert (
        sync_session.execute(
            select(IndustryProfile).where(IndustryProfile.source_profile_id == bad_pid)
        ).scalar_one_or_none()
        is None
    )


def test_12_active_metadata_remains_authorized_tables_without_cache():
    import app.models  # noqa: F401

    assert len(Base.metadata.tables) == 21
    for cache_tbl in (
        "knowledge_snapshots",
        "cached_skills",
        "cached_aliases",
        "cached_relationships",
        "cached_skill_embeddings",
        "readiness.knowledge_snapshots",
        "readiness.cached_skills",
    ):
        assert cache_tbl not in Base.metadata.tables


def test_13_role_vacancy_separation_latest_version_and_detail_payload(sync_session):
    from datetime import timedelta

    from app.repositories.upstream_c01_repo import (
        requirement_evidence_table,
        role_profile_education_table,
        role_profile_experience_table,
    )

    # Insert two versions of the same logical ROLE (RL-880020, JUNIOR) where title changed between v1 and v2
    t_old = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    t_new = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    v1_role_pid = _insert_c01_profile(
        sync_session,
        profile_type="ROLE",
        role_id="RL-880020",
        title="Alpha Backend Engineer",
        profile_version="2026-11-01",
        career_level="JUNIOR",
        published_at=t_old,
        skill_id="SK-000100",
        standard_name="Python",
    )
    # Archive v1 in C01 after initial sync
    async_session = SyncSqliteAsyncSession(sync_session)
    sync_service = IndustryProfileSyncService()
    run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))

    sync_session.execute(
        update(role_profiles_table)
        .where(role_profiles_table.c.profile_id == v1_role_pid)
        .values(profile_status="ARCHIVED")
    )
    v2_role_pid = _insert_c01_profile(
        sync_session,
        profile_type="ROLE",
        role_id="RL-880020",
        title="Zebra Backend Engineer",
        profile_version="2026-12-08",
        career_level="JUNIOR",
        published_at=t_new,
        skill_id="SK-000100",
        standard_name="Python",
    )
    # Add NULL proficiency requirement + evidence + education + experience on v2
    null_req_id = uuid.uuid4()
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=null_req_id,
            profile_id=v2_role_pid,
            skill_id="SK-000200",
            candidate_skill_id=None,
            standard_name="SQL",
            primary_observed_term="PostgreSQL",
            observed_terms=["PostgreSQL", "SQL"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance=None,
            demand_weight=Decimal("0.6000"),
            demand_frequency=Decimal("0.6000"),
            job_ads_containing_skill=6,
            required_proficiency_level=None,
            required_proficiency_score=None,
        )
    )
    sync_session.execute(
        requirement_evidence_table.insert().values(
            requirement_id=null_req_id,
            site="topjobs",
            job_id="TJ-9001",
            text_excerpt="Strong SQL query skills required.",
        )
    )
    sync_session.execute(
        role_profile_education_table.insert().values(
            education_req_id=uuid.uuid4(),
            profile_id=v2_role_pid,
            qualification_level="SLQF_5",
            accepted_fields=["Computer Science"],
            completion_requirement="COMPLETED",
            is_mandatory=True,
            job_ads_count=7,
        )
    )
    sync_session.execute(
        role_profile_experience_table.insert().values(
            experience_req_id=uuid.uuid4(),
            profile_id=v2_role_pid,
            minimum_years=Decimal("1.0"),
            relevant_experience_required=None,
            accepted_experience_types=["FULL_TIME_EMPLOYMENT"],
            job_ads_count=5,
        )
    )

    vac_id = uuid.uuid4()
    vac_pid = _insert_c01_profile(
        sync_session,
        profile_type="VACANCY",
        vacancy_id=vac_id,
        role_id=None,
        candidate_role_id=uuid.uuid4(),
        title="Graduate Data Analyst",
        mapping_status="CANDIDATE",
        profile_status="PUBLISHED",
        profile_version="v1",
        career_level="JUNIOR",
        published_at=t_new + timedelta(hours=1),
        demand_weight=Decimal("1.0000"),
        demand_frequency=None,
        importance="REQUIRED",
    )
    sync_session.commit()

    sync_res = run_coro(sync_service.sync_published_profiles(async_session, triggered_by="admin"))
    assert sync_res.sync_succeeded is True

    app = _create_phase4c_app(async_session)

    roles_only = _api_request(app, "GET", "/readiness/industry-profiles?profile_type=ROLE").json()
    assert all(item["profile_type"] == "ROLE" for item in roles_only)
    rl_matches = [item for item in roles_only if item["role_id"] == "RL-880020"]
    assert len(rl_matches) == 1
    assert rl_matches[0]["profile_version"] == "2026-12-08"
    assert rl_matches[0]["primary_observed_title"] == "Zebra Backend Engineer"

    vacancies_only = _api_request(app, "GET", "/readiness/industry-profiles?profile_type=VACANCY").json()
    assert all(item["profile_type"] == "VACANCY" for item in vacancies_only)
    assert any(item["source_profile_id"] == str(vac_pid) for item in vacancies_only)

    # Inspect detail view: preserves NULL proficiency, evidence, edu/exp, version history, and governance boundaries
    detail = _api_request(
        app, "GET", f"/readiness/industry-profiles/{rl_matches[0]['industry_profile_id']}"
    ).json()
    sql_req = next(r for r in detail["requirements"] if r["standard_name"] == "SQL")
    assert sql_req["required_proficiency_level"] is None
    assert sql_req["required_proficiency_score"] is None
    assert len(sql_req["sample_evidence"]) == 1
    assert sql_req["sample_evidence"][0]["text_excerpt"] == "Strong SQL query skills required."
    assert len(detail["education_requirements"]) == 1
    assert len(detail["experience_requirements"]) == 1
    assert detail["experience_requirements"][0]["relevant_experience_required"] is None
    assert [v["profile_version"] for v in detail["version_history"]] == ["2026-12-08", "2026-11-01"]
    assert detail["governance_capabilities"]["owner_component"] == "Job Market Intelligence (C01)"
    assert detail["governance_capabilities"]["can_publish"] is True
    assert detail["governance_capabilities"]["can_unpublish_or_archive"] is True
    assert detail["governance_capabilities"]["can_inspect_history"] is True


def test_14_sync_status_updates_only_on_full_success_and_auth_503_handled(monkeypatch, sync_session):
    clear_admin_cache()
    _patch_auth_me(
        monkeypatch,
        role_by_token={
            "admin-token": (
                200,
                {
                    "id": str(uuid.uuid4()),
                    "email": "admin@skillaro.test",
                    "full_name": "Platform Admin",
                    "role": "admin",
                },
            )
        },
    )
    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    # Initially null before any successful sync
    init_status = _api_request(
        app,
        "GET",
        "/readiness/industry-profiles/sync/status",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert init_status.status_code == 200
    assert init_status.json()["last_successful_sync_at"] is None

    # Full success updates timestamp
    _insert_c01_profile(sync_session, role_id="RL-880030", title="Cloud Architect")
    ok_sync = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert ok_sync.status_code == 200
    assert ok_sync.json()["sync_succeeded"] is True
    assert ok_sync.json()["sync_status_updated"] is True

    after_ok = _api_request(
        app,
        "GET",
        "/readiness/industry-profiles/sync/status",
        headers={"Authorization": "Bearer admin-token"},
    ).json()
    first_ts = after_ok["last_successful_sync_at"]
    assert first_ts is not None
    assert after_ok["last_successful_sync_by"] == "admin@skillaro.test"

    # Partial failure must NOT advance last_successful_sync_at
    _insert_c01_profile(
        sync_session,
        role_id="RL-880031",
        title="Corrupt Weight Profile",
        demand_weight=Decimal("0.9000"),
        demand_frequency=Decimal("0.4000"),
    )
    partial_sync = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert partial_sync.status_code == 200
    assert partial_sync.json()["failed_count"] == 1
    assert partial_sync.json()["sync_succeeded"] is False
    assert partial_sync.json()["sync_status_updated"] is False

    after_partial = _api_request(
        app,
        "GET",
        "/readiness/industry-profiles/sync/status",
        headers={"Authorization": "Bearer admin-token"},
    ).json()
    assert after_partial["last_successful_sync_at"] == first_ts

    # Unreachable auth service returns structured 503 while /health remains 200
    clear_admin_cache()

    class _DownAuthClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, headers=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr("app.api.dependencies.httpx.AsyncClient", _DownAuthClient)
    sync_503 = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert sync_503.status_code == 503
    assert sync_503.json()["detail"]["error_code"] == "AUTH_SERVICE_UNAVAILABLE"
    assert _api_request(app, "GET", "/readiness/health").status_code == 200


def test_15_persistent_settings_crud_validation_and_historical_analysis_isolation(
    monkeypatch, sync_session
):
    from app.models.analysis import Analysis
    from app.models.governance import EngineSetting
    from tests.mock_db import seed_default_v1_2_data

    clear_admin_cache()
    _patch_auth_me(
        monkeypatch,
        role_by_token={
            "admin-token": (
                200,
                {
                    "id": str(uuid.uuid4()),
                    "email": "admin@skillaro.test",
                    "full_name": "Platform Admin",
                    "role": "admin",
                },
            ),
            "student-token": (
                200,
                {
                    "id": str(uuid.uuid4()),
                    "email": "stu@skillaro.test",
                    "role": "user",
                },
            ),
        },
    )
    monkeypatch.setattr(
        analyses_router_mod.analysis_service.candidate_discovery_service,
        "run_candidate_discovery",
        AsyncMock(return_value=None),
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    # Admin-only enforcement
    assert _api_request(app, "GET", "/readiness/settings").status_code == 401
    assert (
        _api_request(
            app,
            "GET",
            "/readiness/settings",
            headers={"Authorization": "Bearer student-token"},
        ).status_code
        == 403
    )

    # Initial settings match default formula values
    list_resp = _api_request(
        app,
        "GET",
        "/readiness/settings",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["active_config_version"] == "1.0"
    by_key = {item["setting_key"]: item for item in body["settings"]}
    assert by_key["NARROWER_THAN_CREDIT"]["value"] == 0.75
    assert by_key["NARROWER_THAN_CREDIT"]["value_type"] == "DECIMAL"
    assert by_key["CANDIDATE_SIMILARITY_THRESHOLD"]["value"] == 0.6
    assert by_key["CANDIDATE_MAX_SUBMISSIONS_PER_RUN"]["value"] == 10

    # Sync default seeded C01 profile and run baseline historical analysis
    run_coro(
        IndustryProfileSyncService().sync_published_profiles(
            async_session, triggered_by="admin"
        )
    )
    hist_resp = _api_request(
        app,
        "POST",
        "/readiness/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000001"},
    )
    assert hist_resp.status_code == 201
    hist_id = hist_resp.json()["analysisId"]
    hist_score_before = hist_resp.json()["readinessScore"]

    # Validation rejects out-of-range and wrong-type values
    bad_range = _api_request(
        app,
        "PUT",
        "/readiness/settings/NARROWER_THAN_CREDIT",
        json={"value": 1.5},
        headers={"Authorization": "Bearer admin-token"},
    )
    assert bad_range.status_code == 422

    bad_type = _api_request(
        app,
        "PUT",
        "/readiness/settings/CANDIDATE_MAX_SUBMISSIONS_PER_RUN",
        json={"value": 3.5},
        headers={"Authorization": "Bearer admin-token"},
    )
    assert bad_type.status_code == 422

    # Valid update persists, creates a new config_version snapshot, and leaves historical analysis untouched
    upd_resp = _api_request(
        app,
        "PUT",
        "/readiness/settings/NARROWER_THAN_CREDIT",
        json={"value": 0.85},
        headers={"Authorization": "Bearer admin-token"},
    )
    assert upd_resp.status_code == 200
    new_version = upd_resp.json()["active_config_version"]
    assert new_version != "1.0"
    assert upd_resp.json()["setting"]["value"] == 0.85

    # Historical analysis remains pinned to v1.0 with unchanged score
    hist_detail = _api_request(app, "GET", f"/readiness/analyses/{hist_id}").json()
    assert hist_detail["scoring_config_version"] == "1.0"
    assert hist_detail["c04_payload"]["readinessScore"] == hist_score_before

    # New analysis picks up the new persisted config_version
    new_resp = _api_request(
        app,
        "POST",
        "/readiness/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000001"},
    )
    assert new_resp.status_code == 201
    new_id = new_resp.json()["analysisId"]
    new_detail = _api_request(app, "GET", f"/readiness/analyses/{new_id}").json()
    assert new_detail["scoring_config_version"] == new_version

    # Verify analysis detail returns snapshot profile versions and snapshot endpoint returns exact version or 404
    assert hist_detail["user_profile_version"] is not None
    assert hist_detail["industry_profile_version"] is not None

    snap_v1 = _api_request(
        app,
        "GET",
        "/readiness/settings/snapshots/1.0",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert snap_v1.status_code == 200
    assert snap_v1.json()["config_payload"]["NARROWER_THAN_CREDIT"] == 0.75

    snap_new = _api_request(
        app,
        "GET",
        f"/readiness/settings/snapshots/{new_version}",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert snap_new.status_code == 200
    assert snap_new.json()["config_payload"]["NARROWER_THAN_CREDIT"] == 0.85

    snap_missing = _api_request(
        app,
        "GET",
        "/readiness/settings/snapshots/v-does-not-exist",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert snap_missing.status_code == 404

    snap_unauth = _api_request(app, "GET", "/readiness/settings/snapshots/1.0")
    assert snap_unauth.status_code == 401

    hist_report = _api_request(app, "GET", f"/readiness/analyses/{hist_id}/report")
    assert hist_report.status_code == 200
    assert hist_report.json()["analysisId"] == hist_id
    assert hist_report.json()["readinessSummary"]["readinessScore"] == pytest.approx(
        hist_score_before * 100.0, abs=0.05
    )

    # Corrupt persisted value does not silently fall back
    corrupt_row = sync_session.execute(
        select(EngineSetting).where(EngineSetting.setting_key == "NARROWER_THAN_CREDIT")
    ).scalar_one()
    corrupt_row.value_text = "not-a-number"
    sync_session.commit()

    corrupt_list = _api_request(
        app,
        "GET",
        "/readiness/settings",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert corrupt_list.status_code == 500


def test_16_admin_token_cache_ttl_and_affected_admin_routes(monkeypatch, sync_session):
    from fastapi import HTTPException

    from app.api import dependencies as deps
    from app.api.dependencies import AdminPrincipal, verify_admin_token

    clear_admin_cache()
    admin_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    calls: list[str] = []
    clock = {"now": 100.0}

    class _CountingAuthClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url, headers=None):
            calls.append(url)
            token = (headers or {}).get("Authorization", "").removeprefix("Bearer ").strip()
            if token == "admin-token":
                return httpx.Response(
                    200,
                    json={
                        "id": admin_id,
                        "email": "admin@skillaro.test",
                        "full_name": "Platform Admin",
                        "role": "admin",
                    },
                )
            if token == "student-token":
                return httpx.Response(
                    200,
                    json={"id": user_id, "email": "stu@skillaro.test", "role": "user"},
                )
            return httpx.Response(401, json={"detail": "Invalid"})

    monkeypatch.setattr("app.api.dependencies.httpx.AsyncClient", _CountingAuthClient)
    monkeypatch.setattr("app.api.dependencies.time.monotonic", lambda: clock["now"])

    # Cache miss -> populates AdminPrincipal; second call within 30s TTL hits cache
    p1 = run_coro(verify_admin_token("admin-token", "http://auth.test/auth"))
    p2 = run_coro(verify_admin_token("admin-token", "http://auth.test/auth"))
    assert isinstance(p1, AdminPrincipal)
    assert p1 == p2
    assert len(calls) == 1

    # Expired TTL re-validates via /auth/me
    clock["now"] += deps._ADMIN_CACHE_TTL_SECONDS + 1.0
    p3 = run_coro(verify_admin_token("admin-token", "http://auth.test/auth"))
    assert p3.user_id == uuid.UUID(admin_id)
    assert len(calls) == 2

    # Non-admin and invalid tokens are rejected and not cached
    with pytest.raises(HTTPException) as exc_403:
        run_coro(verify_admin_token("student-token", "http://auth.test/auth"))
    assert exc_403.value.status_code == 403
    with pytest.raises(HTTPException) as exc_401:
        run_coro(verify_admin_token("bad-token", "http://auth.test/auth"))
    assert exc_401.value.status_code == 401
    assert len(calls) == 4

    # Real app.main.app registers affected routes and enforces admin auth guards
    async_session = SyncSqliteAsyncSession(sync_session)

    async def _override_db():
        yield async_session

    app_main.app.dependency_overrides[get_db_session] = _override_db
    try:
        openapi_paths = set(app_main.app.openapi()["paths"].keys())
        for expected in (
            "/health",
            "/readiness/health",
            "/readiness/settings",
            "/readiness/industry-profiles",
            "/readiness/industry-profiles/sync",
            "/readiness/industry-profiles/sync/status",
            "/readiness/analyses",
            "/readiness/analyses/{analysis_id}/candidate-discovery",
        ):
            assert expected in openapi_paths

        assert _api_request(app_main.app, "GET", "/readiness/health").status_code == 200
        assert _api_request(app_main.app, "GET", "/readiness/settings").status_code == 401
        assert (
            _api_request(
                app_main.app,
                "GET",
                "/readiness/settings",
                headers={"Authorization": "Bearer student-token"},
            ).status_code
            == 403
        )
        assert (
            _api_request(
                app_main.app,
                "GET",
                "/readiness/settings",
                headers={"Authorization": "Bearer admin-token"},
            ).status_code
            == 200
        )
        assert (
            _api_request(
                app_main.app,
                "GET",
                "/readiness/industry-profiles?profile_type=ROLE",
                headers={"Authorization": "Bearer admin-token"},
            ).status_code
            == 200
        )
        assert (
            _api_request(
                app_main.app,
                "GET",
                "/readiness/industry-profiles?profile_type=VACANCY",
                headers={"Authorization": "Bearer admin-token"},
            ).status_code
            == 200
        )
        assert (
            _api_request(
                app_main.app,
                "GET",
                "/readiness/industry-profiles/sync/status",
                headers={"Authorization": "Bearer admin-token"},
            ).status_code
            == 200
        )
        assert _api_request(app_main.app, "GET", "/readiness/analyses").status_code == 200
        discovery_resp = _api_request(
            app_main.app,
            "GET",
            f"/readiness/analyses/{uuid.uuid4()}/candidate-discovery",
        )
        assert discovery_resp.status_code == 200
        assert discovery_resp.json() == []
    finally:
        app_main.app.dependency_overrides.pop(get_db_session, None)


def test_17_sync_status_unmigrated_returns_503_and_completion_timestamp(monkeypatch, sync_session):
    """Verify completion timestamp semantics and explicit 503 when migration 005 is absent."""
    clear_admin_cache()
    _patch_auth_me(
        monkeypatch,
        role_by_token={
            "admin-token": (
                200,
                {
                    "id": str(uuid.uuid4()),
                    "email": "admin@skillaro.test",
                    "full_name": "Platform Admin",
                    "role": "admin",
                },
            )
        },
    )
    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)

    # First verify completion timestamp is >= start time and matches persisted sync status
    _insert_c01_profile(sync_session, role_id="RL-880040", title="Security Engineer")
    started_at = datetime.now(UTC)
    sync_resp = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert sync_resp.status_code == 200
    body = sync_resp.json()
    assert body["sync_succeeded"] is True
    assert body["sync_status_updated"] is True
    completed_dt = datetime.fromisoformat(body["synchronized_at"])
    if completed_dt.tzinfo is None:
        completed_dt = completed_dt.replace(tzinfo=UTC)
    assert completed_dt >= started_at

    status_ok = _api_request(
        app,
        "GET",
        "/readiness/industry-profiles/sync/status",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert status_ok.status_code == 200
    persisted_dt = datetime.fromisoformat(status_ok.json()["last_successful_sync_at"])
    if persisted_dt.tzinfo is None:
        persisted_dt = persisted_dt.replace(tzinfo=UTC)
    assert persisted_dt == completed_dt

    # Simulate pre-migration-005 database where readiness.sync_status table is missing
    sync_session.execute(text("DROP TABLE readiness.sync_status"))
    sync_session.commit()

    unmigrated_status = _api_request(
        app,
        "GET",
        "/readiness/industry-profiles/sync/status",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert unmigrated_status.status_code == 503
    assert "migration 005 pending" in unmigrated_status.json()["detail"].lower()

    # Manual sync itself still succeeds at snapshot level while accurately reporting sync_status_updated=False
    unmigrated_sync = _api_request(
        app,
        "POST",
        "/readiness/industry-profiles/sync",
        headers={"Authorization": "Bearer admin-token"},
    )
    assert unmigrated_sync.status_code == 200
    assert unmigrated_sync.json()["sync_succeeded"] is True
    assert unmigrated_sync.json()["sync_status_updated"] is False


def test_17_catalogue_all_published_unpublished_are_mutually_exclusive_on_latest_only(
    sync_session,
):
    from datetime import timedelta

    t0 = datetime.now(UTC) - timedelta(days=2)
    t1 = datetime.now(UTC) - timedelta(days=1)

    # Role A: v1 ARCHIVED, v2 PUBLISHED (latest is PUBLISHED)
    _insert_c01_profile(
        sync_session,
        role_id="RL-770001",
        title="Platform Architect",
        profile_version="2026-12-01",
        profile_status="ARCHIVED",
        published_at=t0,
        career_level="SENIOR",
    )
    _insert_c01_profile(
        sync_session,
        role_id="RL-770001",
        title="Platform Architect",
        profile_version="2026-12-02",
        profile_status="PUBLISHED",
        published_at=t1,
        career_level="SENIOR",
    )
    # Role B: v1 DRAFT (latest is UNPUBLISHED)
    _insert_c01_profile(
        sync_session,
        role_id="RL-770002",
        title="Draft Role",
        profile_version="2026-12-02",
        profile_status="DRAFT",
        published_at=None,
        career_level="JUNIOR",
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    app = _create_phase4c_app(async_session)
    # Sync all C01 profiles into readiness.industry_profiles (simulate existing snapshots)
    from app.repositories.readiness_repo import ReadinessSnapshotRepository
    from app.repositories.upstream_c01_repo import UpstreamC01Repository

    c01_repo = UpstreamC01Repository()
    r_repo = ReadinessSnapshotRepository()
    hdrs = run_coro(c01_repo.list_published_profiles(async_session, eligible_only=False, limit=100))
    # Also fetch DRAFT/ARCHIVED directly from role_profiles_table for test seeding
    all_pids = sync_session.execute(
        select(role_profiles_table.c.profile_id).where(
            role_profiles_table.c.role_id.in_(["RL-770001", "RL-770002"])
        )
    ).scalars().all()
    for pid in all_pids:
        b = run_coro(c01_repo.get_profile_bundle_by_id(async_session, pid, published_only=False))
        run_coro(r_repo.ingest_industry_profile_snapshot(async_session, b))
    sync_session.commit()

    all_resp = _api_request(app, "GET", "/readiness/industry-profiles?profile_type=ROLE&status=ALL").json()
    pub_resp = _api_request(app, "GET", "/readiness/industry-profiles?profile_type=ROLE&status=PUBLISHED").json()
    unpub_resp = _api_request(app, "GET", "/readiness/industry-profiles?profile_type=ROLE&status=UNPUBLISHED").json()

    all_ids = {r["role_id"] for r in all_resp if r["role_id"] in ("RL-770001", "RL-770002")}
    pub_ids = {r["role_id"] for r in pub_resp if r["role_id"] in ("RL-770001", "RL-770002")}
    unpub_ids = {r["role_id"] for r in unpub_resp if r["role_id"] in ("RL-770001", "RL-770002")}

    assert all_ids == {"RL-770001", "RL-770002"}
    assert pub_ids == {"RL-770001"}
    assert unpub_ids == {"RL-770002"}
    assert pub_ids.isdisjoint(unpub_ids)
    assert len(pub_resp) + len(unpub_resp) == len(all_resp)
