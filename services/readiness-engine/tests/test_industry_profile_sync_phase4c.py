"""Phase 4C tests for manual admin industry-profile synchronization and versioned catalogue."""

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
from sqlalchemy import func, select, update

from app import main as app_main
from app.api.dependencies import get_db_session, require_admin_user
from app.api.routers import analyses as analyses_router_mod
from app.api.routers import health_router, industry_profiles_router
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
    app.include_router(readiness_prefix)
    app.include_router(health_router)
    app.include_router(analyses_router_mod.router)
    app.include_router(industry_profiles_router)

    async def _override_db():
        yield async_session

    app.dependency_overrides[get_db_session] = _override_db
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


def test_12_active_metadata_remains_18_tables_without_cache():
    import app.models  # noqa: F401

    assert len(Base.metadata.tables) == 18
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
