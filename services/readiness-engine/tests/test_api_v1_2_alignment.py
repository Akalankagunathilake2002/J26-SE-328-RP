"""Database-independent API and DTO tests for Phase 3C v1.2 alignment."""

from __future__ import annotations

import json as json_mod
import sys
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

from fastapi import FastAPI
from sqlalchemy import select, text

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.api.dependencies import (  # noqa: E402
    AuthenticatedUser,
    get_db_session,
    require_authenticated_user,
)
from app.api.routers import analyses as analyses_router_mod  # noqa: E402
from app.api.routers import industry_profiles_router  # noqa: E402
from app.models.analysis import Analysis, AnalysisStatus  # noqa: E402
from app.repositories.upstream_c01_repo import (  # noqa: E402
    role_profile_requirements_table,
    role_profiles_table,
)
from tests.test_analysis_orchestration_v1_2 import (  # noqa: E402
    SyncSqliteAsyncSession,
    _make_sqlite_session_factory,
    _run_coro,
    _seed_ssks_and_upstreams,
)


def _create_test_app(async_session: SyncSqliteAsyncSession) -> FastAPI:
    from fastapi import APIRouter

    app = FastAPI()
    readiness_prefix = APIRouter(prefix="/readiness")
    readiness_prefix.include_router(analyses_router_mod.router)
    readiness_prefix.include_router(industry_profiles_router)
    app.include_router(readiness_prefix)
    app.include_router(analyses_router_mod.router)
    app.include_router(industry_profiles_router)

    async def _override_db():
        yield async_session

    async def _override_auth():
        return AuthenticatedUser(user_id=uuid.uuid4(), role="admin")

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

    request_sent = False
    status_code = 500
    body_chunks: list[bytes] = []

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))

    _run_coro(app(scope, receive, send))
    return _SimpleResponse(status_code=status_code, body=b"".join(body_chunks))


def test_post_get_detail_reports_and_industry_profiles_v1_2(monkeypatch):
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": (None, None),  # UNMAPPED -> UNASSESSED
            },
            unmapped_skills={"SK-000900"},
        )
        # Prevent real candidate discovery DB calls during background tasks
        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        app = _create_test_app(async_session)

        # 1. POST /analyses returns 201 C04 payload on 0-1 scale
        post_resp = _api_request(
            app,
            "POST",
            "/analyses",
            json={
                "user_id": str(ids["user_id"]),
                "role_id": "RL-000101",
                "scoring_config_version": "1.2.0",
            },
        )
        assert post_resp.status_code == 201
        c04 = post_resp.json()
        analysis_id = c04["analysisId"]
        assert c04["readinessScore"] == 0.95
        assert c04["baselineReadinessScore"] == 0.8
        assert len(c04["prioritySkills"]) == 1
        assert c04["prioritySkills"][0]["requiredProficiencyLevel"] == "ADVANCED"

        # 2. GET /analyses/{id} returns v1.2 detail DTO with 0-100 percentages
        detail_resp = _api_request(app, "GET", f"/analyses/{analysis_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["status"] == "COMPLETED"
        assert detail["readiness_percentage"] == 95.0
        assert detail["baseline_readiness_percentage"] == 80.0
        assert detail["total_demand_weight"] == 1.0
        assert detail["failure_code"] is None
        assert detail["failure_message"] is None
        assert "readiness_score" not in detail
        assert "error_message" not in detail
        assert "snapshot_id" not in detail
        assert detail["ssks_knowledge_version"].startswith("ssks-live:")
        assert detail["profile_type"] == "ROLE"

        by_name = {sr["required_skill_name"]: sr for sr in detail["skill_results"]}
        assert set(by_name.keys()) == {"Python", "JavaScript", "Node.js", "Docker"}
        assert by_name["Node.js"]["match_type"] == "PARTIAL_RELATIONSHIP"
        assert by_name["Node.js"]["relationship_type"] == "NARROWER_THAN"
        assert by_name["Node.js"]["relationship_direction"] == "STUDENT_IS_SOURCE"
        assert by_name["Node.js"]["relationship_coefficient"] == 0.75
        assert by_name["Node.js"]["coverage_coefficient"] == 0.75
        assert by_name["Docker"]["result_status"] == "UNASSESSED"
        assert by_name["Docker"]["required_proficiency_level"] is None
        assert by_name["Docker"]["required_proficiency_score"] is None

        # 3. Retrieve all three report types
        c04_resp = _api_request(app, "GET", f"/readiness/analyses/{analysis_id}/c04")
        assert c04_resp.status_code == 200
        assert c04_resp.json()["readinessScore"] == 0.95

        base_resp = _api_request(app, "GET", f"/analyses/{analysis_id}/baseline")
        assert base_resp.status_code == 200
        assert base_resp.json()["readinessScore"] == 0.8

        expl_resp = _api_request(app, "GET", f"/analyses/{analysis_id}/report")
        assert expl_resp.status_code == 200
        expl = expl_resp.json()
        assert expl["readinessSummary"]["readinessScore"] == 95.0
        assert expl["readinessSummary"]["unassessedCount"] == 1
        assert expl["relationshipExplanations"][0]["relationshipType"] == "NARROWER_THAN"

        # 4. Missing cached EXPLANATION report on COMPLETED analysis uses immutability-safe fallback
        sync_session.execute(
            text(
                "DELETE FROM readiness.analysis_reports "
                "WHERE analysis_id = :aid AND report_type = 'EXPLANATION'"
            ),
            {"aid": uuid.UUID(analysis_id).hex},
        )
        sync_session.commit()
        fallback_resp = _api_request(app, "GET", f"/analyses/{analysis_id}/report")
        assert fallback_resp.status_code == 200
        assert fallback_resp.json()["readinessSummary"]["readinessScore"] == 95.0

        # Deleting C04_PAYLOAD returns 404 when missing on COMPLETED analysis
        sync_session.execute(
            text(
                "DELETE FROM readiness.analysis_reports "
                "WHERE analysis_id = :aid AND report_type = 'C04_PAYLOAD'"
            ),
            {"aid": uuid.UUID(analysis_id).hex},
        )
        sync_session.commit()
        missing_c04 = _api_request(app, "GET", f"/analyses/{analysis_id}/c04")
        assert missing_c04.status_code == 404

        # 5. Industry profiles router compatibility (v1.2 PUBLISHED default & columns)
        ind_list_resp = _api_request(app, "GET", "/industry-profiles")
        assert ind_list_resp.status_code == 200
        ind_items = ind_list_resp.json()
        assert len(ind_items) == 1
        assert ind_items[0]["role_id"] == "RL-000101"
        assert ind_items[0]["role_name"] == "Full Stack Developer"
        assert ind_items[0]["profile_status"] == "PUBLISHED"

        ind_detail_resp = _api_request(
            app, "GET", f"/industry-profiles/{ind_items[0]['industry_profile_id']}"
        )
        assert ind_detail_resp.status_code == 200
        assert ind_detail_resp.json()["role_id"] == "RL-000101"


def test_history_filtering_user_isolation_and_uuid_safe_role_filter(monkeypatch):
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": ("BEGINNER", Decimal("0.5000")),
            },
        )
        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        app = _create_test_app(async_session)

        create_resp = _api_request(
            app,
            "POST",
            "/analyses",
            json={"user_id": str(ids["user_id"]), "role_id": "RL-000101"},
        )
        assert create_resp.status_code == 201
        created_id = uuid.UUID(create_resp.json()["analysisId"])

        created_analysis = sync_session.execute(
            select(Analysis).where(Analysis.analysis_id == created_id)
        ).scalar_one()

        # Insert additional FAILED & PENDING analyses for the same user (different started_at)
        now = datetime.now(UTC)
        failed_analysis = Analysis(
            analysis_id=uuid.uuid4(),
            user_id=ids["user_id"],
            user_skill_profile_id=created_analysis.user_skill_profile_id,
            industry_profile_id=created_analysis.industry_profile_id,
            ssks_knowledge_version="ssks-live:test",
            matching_method="RELATIONSHIP_AWARE",
            scoring_config_version="1.0",
            status=AnalysisStatus.FAILED.value,
            readiness_percentage=None,
            failure_code="UPSTREAM_ERROR",
            failure_message="Simulated failure",
            started_at=now + timedelta(seconds=1),
            completed_at=now + timedelta(seconds=2),
        )
        pending_analysis = Analysis(
            analysis_id=uuid.uuid4(),
            user_id=ids["user_id"],
            user_skill_profile_id=created_analysis.user_skill_profile_id,
            industry_profile_id=created_analysis.industry_profile_id,
            ssks_knowledge_version="ssks-live:test",
            matching_method="RELATIONSHIP_AWARE",
            scoring_config_version="1.0",
            status=AnalysisStatus.PENDING.value,
            readiness_percentage=None,
            started_at=now + timedelta(seconds=3),
        )
        sync_session.add_all([failed_analysis, pending_analysis])
        sync_session.commit()

        # Authorization isolation: query param vs X-User-Id header vs other user
        other_user = uuid.uuid4()
        empty_resp = _api_request(app, "GET", f"/analyses?user_id={other_user}")
        assert empty_resp.status_code == 200
        assert empty_resp.json()["total"] == 0

        header_resp = _api_request(
            app, "GET", "/analyses", headers={"X-User-Id": str(ids["user_id"])}
        )
        assert header_resp.status_code == 200
        assert header_resp.json()["total"] == 3
        items = header_resp.json()["items"]
        assert items[0]["status"] == "PENDING"
        assert items[0]["readiness_percentage"] is None
        assert items[0]["readinessScore"] is None
        assert items[1]["status"] == "FAILED"
        assert items[1]["failure_code"] == "UPSTREAM_ERROR"
        assert items[1]["readiness_percentage"] is None

        # Canonical string role_id filter and UUID role filter both succeed cleanly
        role_resp = _api_request(
            app, "GET", f"/analyses?user_id={ids['user_id']}&role_id=RL-000101"
        )
        assert role_resp.status_code == 200
        assert role_resp.json()["total"] == 3

        uuid_role_resp = _api_request(
            app, "GET", f"/analyses?user_id={ids['user_id']}&role_id={uuid.uuid4()}"
        )
        assert uuid_role_resp.status_code == 200
        assert uuid_role_resp.json()["total"] == 0

        # Status filter with PROCESSING yields empty cleanly
        proc_resp = _api_request(
            app, "GET", f"/analyses?user_id={ids['user_id']}&status=PROCESSING"
        )
        assert proc_resp.status_code == 200
        assert proc_resp.json()["total"] == 0


def test_unassessable_unavailable_and_null_proficiency_api_responses(monkeypatch):
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        # 1. All-UNMAPPED C01 profile -> POST /analyses returns 422 NO_ASSESSABLE_REQUIREMENTS
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": (None, None),
                "SK-000458": (None, None),
                "SK-000700": (None, None),
                "SK-000900": (None, None),
            },
            unmapped_skills={"SK-000001", "SK-000458", "SK-000700", "SK-000900"},
        )
        monkeypatch.setattr(
            analyses_router_mod.analysis_service.candidate_discovery_service,
            "run_candidate_discovery",
            AsyncMock(return_value=None),
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        app = _create_test_app(async_session)

        unassessable_resp = _api_request(
            app,
            "POST",
            "/analyses",
            json={"user_id": str(ids["user_id"]), "role_id": "RL-000101"},
        )
        assert unassessable_resp.status_code == 422
        err_detail = unassessable_resp.json()["detail"]
        assert err_detail["error_code"] == "NO_ASSESSABLE_REQUIREMENTS"
        assert err_detail["status"] == "FAILED"
        assert err_detail["readiness_percentage"] is None
        failed_id = err_detail["analysis_id"]

        # GET /analyses/{failed_id} exposes FAILED metadata cleanly (readiness=None)
        detail_resp = _api_request(app, "GET", f"/analyses/{failed_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["status"] == "FAILED"
        assert detail["readiness_percentage"] is None
        assert detail["failure_code"] == "NO_ASSESSABLE_REQUIREMENTS"

        # Report/C04/baseline endpoints distinguish NO_ASSESSABLE_REQUIREMENTS and refuse 200
        for suffix in ("c04", "baseline", "report"):
            rep_err = _api_request(app, "GET", f"/analyses/{failed_id}/{suffix}")
            assert rep_err.status_code == 400
            assert "NO_ASSESSABLE_REQUIREMENTS" in rep_err.json()["detail"]

        # 2. Missing C02 structured profile -> POST /analyses returns 400
        missing_c02 = _api_request(
            app,
            "POST",
            "/analyses",
            json={"user_id": str(uuid.uuid4()), "role_id": "RL-000101"},
        )
        assert missing_c02.status_code == 400
        assert "skill_profile.student_profiles" in missing_c02.json()["detail"]

        # 3. Unknown analysis ID -> 404
        unknown_resp = _api_request(app, "GET", f"/analyses/{uuid.uuid4()}")
        assert unknown_resp.status_code == 404


def test_null_student_proficiency_preserves_none_in_detail_api(monkeypatch):
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": ("BEGINNER", Decimal("0.5000")),
            },
            student_prof_map={
                "stu_python_id": (None, None, "NOT_ASSESSED"),
                "stu_js_alias_id": ("INTERMEDIATE", Decimal("0.8000"), "SELF_REPORTED"),
                "stu_react_id": ("INTERMEDIATE", Decimal("0.8000"), "ASSESSMENT"),
            },
        )
        # Also test VACANCY profile lookup in industry_profiles endpoint
        vac_id = uuid.uuid4()
        vac_profile_id = uuid.uuid4()
        sync_session.execute(
            role_profiles_table.insert().values(
                profile_id=vac_profile_id,
                profile_type="VACANCY",
                vacancy_id=vac_id,
                role_id=None,
                candidate_role_id=None,
                primary_observed_title="Graduate ML Engineer",
                observed_titles=[],
                mapping_status="UNMAPPED",
                profile_status="PUBLISHED",
                profile_version="vac-1",
                career_level=None,
                domain_id="DOM-AI",
                sector="Tech",
                created_at=datetime.now(UTC),
            )
        )
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=uuid.uuid4(),
                profile_id=vac_profile_id,
                skill_id="SK-000001",
                candidate_skill_id=None,
                standard_name="Python",
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                importance="REQUIRED",
                demand_weight=Decimal("1.0000"),
                required_proficiency_level=None,
                required_proficiency_score=None,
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
        analysis_id = post_resp.json()["analysisId"]

        detail = _api_request(app, "GET", f"/analyses/{analysis_id}").json()
        by_name = {sr["required_skill_name"]: sr for sr in detail["skill_results"]}
        assert by_name["Python"]["match_type"] == "EXACT"
        assert by_name["Python"]["user_proficiency_score"] is None
        assert by_name["Python"]["proficiency_source"] == "NOT_ASSESSED"
        assert by_name["Python"]["proficiency_alignment"] is None
        assert by_name["Python"]["result_status"] == "MATCHED"
        assert by_name["Docker"]["result_status"] == "MISSING"
