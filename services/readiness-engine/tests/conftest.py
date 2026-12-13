"""Pytest configuration providing isolated per-test SQLite v1.2 fixtures and Neon protection."""

from __future__ import annotations

import json as json_mod
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import pytest
from sqlalchemy.orm import Session

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import app.db.session  # noqa: E402
from app.api.dependencies import (  # noqa: E402
    AuthenticatedUser,
    get_db_session,
    require_authenticated_user,
)
from app.api.routers import analyses as analyses_router_mod  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from tests.mock_db import (  # noqa: E402
    DEFAULT_TEST_USER_ID,
    SqliteAsyncSessionMaker,
    SyncSqliteAsyncSession,
    make_sqlite_session_factory,
    run_coro,
    seed_default_v1_2_data,
)


def _blocked_get_engine() -> Any:
    raise RuntimeError(
        "Strict Database Isolation: Attempted to create a real SQLAlchemy engine or "
        "connect to live Neon during test execution. Tests must use isolated SQLite fixtures."
    )


async def _noop_dispose_engine() -> None:
    return None


# Guard at import time so module-level imports cannot open Neon connections
app.db.session.get_engine = _blocked_get_engine
app.db.session.dispose_engine = _noop_dispose_engine


@dataclass
class SimpleResponse:
    """Minimal synchronous response wrapper mimicking httpx.Response for ASGI test calls."""

    status_code: int
    content: bytes
    headers: dict[str, str]

    def json(self) -> Any:
        return json_mod.loads(self.content.decode("utf-8"))

    @property
    def text(self) -> str:
        return self.content.decode("utf-8")


class SyncTestClient:
    """Synchronous ASGI test client avoiding Windows Proactor/Selector socketpair hangs."""

    def __init__(self, app: Any) -> None:
        self._app = app

    def request(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        headers: dict[str, Any] | None = None,
    ) -> SimpleResponse:
        parsed = urlsplit(url)
        raw_body = json_mod.dumps(json).encode("utf-8") if json is not None else b""
        req_headers: list[tuple[bytes, bytes]] = []
        if json is not None:
            req_headers.append((b"content-type", b"application/json"))
        for key, val in (headers or {}).items():
            req_headers.append((key.lower().encode("latin-1"), str(val).encode("latin-1")))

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
        resp_headers: dict[str, str] = {}
        body_chunks: list[bytes] = []

        async def receive() -> dict[str, Any]:
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                for h_name, h_val in message.get("headers", []):
                    resp_headers[h_name.decode("latin-1").lower()] = h_val.decode("latin-1")
            elif message["type"] == "http.response.body":
                body_chunks.append(message.get("body", b""))

        run_coro(self._app(scope, receive, send))
        return SimpleResponse(
            status_code=status_code,
            content=b"".join(body_chunks),
            headers=resp_headers,
        )

    def get(self, url: str, *, headers: dict[str, Any] | None = None) -> SimpleResponse:
        return self.request("GET", url, headers=headers)

    def post(
        self, url: str, *, json: Any = None, headers: dict[str, Any] | None = None
    ) -> SimpleResponse:
        return self.request("POST", url, json=json, headers=headers)

    def put(
        self, url: str, *, json: Any = None, headers: dict[str, Any] | None = None
    ) -> SimpleResponse:
        return self.request("PUT", url, json=json, headers=headers)

    def delete(
        self, url: str, *, headers: dict[str, Any] | None = None
    ) -> SimpleResponse:
        return self.request("DELETE", url, headers=headers)


@pytest.fixture(autouse=True)
def isolated_sqlite_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """Give every test a fresh isolated in-memory SQLite v1.2 database with Neon blocked."""
    sync_factory = make_sqlite_session_factory()
    async_factory = SqliteAsyncSessionMaker(sync_factory)

    # Seed baseline upstream C01/C02/SSKS fixtures into this test's isolated DB
    with sync_factory() as seed_session:
        seed_default_v1_2_data(seed_session)

    async def _override_get_db_session():
        session = SyncSqliteAsyncSession(sync_factory())
        try:
            yield session
        finally:
            await session.close()

    fastapi_app.dependency_overrides[get_db_session] = _override_get_db_session

    async def _override_auth_user():
        return AuthenticatedUser(user_id=DEFAULT_TEST_USER_ID, role="admin")

    fastapi_app.dependency_overrides[require_authenticated_user] = _override_auth_user

    monkeypatch.setattr("app.db.session.get_sessionmaker", lambda: async_factory)
    monkeypatch.setattr("app.db.session.get_engine", _blocked_get_engine)
    monkeypatch.setattr("app.db.session.dispose_engine", _noop_dispose_engine)
    monkeypatch.setattr(
        analyses_router_mod.analysis_service.candidate_discovery_service,
        "run_candidate_discovery",
        AsyncMock(return_value=None),
    )

    test_session = sync_factory()
    try:
        yield test_session
    finally:
        test_session.close()
        fastapi_app.dependency_overrides.pop(get_db_session, None)
        fastapi_app.dependency_overrides.pop(require_authenticated_user, None)


@pytest.fixture
def sync_session(isolated_sqlite_database: Session) -> Session:
    """Return the active test's isolated synchronous SQLite Session."""
    return isolated_sqlite_database


@pytest.fixture
def client() -> SyncTestClient:
    """Return a synchronous ASGI test client bound to FastAPI app with isolated SQLite."""
    return SyncTestClient(fastapi_app)


__all__ = ["DEFAULT_TEST_USER_ID", "SyncTestClient", "client", "sync_session"]
