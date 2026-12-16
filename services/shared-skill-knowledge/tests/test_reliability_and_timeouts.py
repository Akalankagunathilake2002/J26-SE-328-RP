from pathlib import Path
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError

from app.config.settings import get_settings
from app.db.session import get_engine
from app.main import app
from app.db.session import get_session
from tests.conftest import make_jwt, override_get_session


def test_nginx_gateway_configures_extended_ssks_timeouts():
    repo_root = Path(__file__).resolve().parents[3]
    conf_text = (repo_root / "infrastructure" / "gateway" / "default.conf.template").read_text(
        encoding="utf-8"
    )
    ssks_block = conf_text.split("location /ssks/ {")[1].split("location /jobs/")[0]
    assert "proxy_read_timeout 300s;" in ssks_block
    assert "proxy_send_timeout 300s;" in ssks_block


def test_postgres_engine_pool_and_connect_timeout_settings(monkeypatch: pytest.MonkeyPatch):
    get_engine.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://ssks_svc:dummy@example.neon.tech/skillaro?ssl=require",
    )
    try:
        engine = get_engine()
        assert engine.pool._pre_ping is True
        assert engine.pool._recycle == 300
        assert engine.pool.size() == 5
        assert engine.pool._max_overflow == 10
    finally:
        get_engine.cache_clear()
        get_settings.cache_clear()


@pytest.mark.anyio
async def test_db_network_unreachable_returns_503_without_leaking_credentials(client: AsyncClient):
    class _FailingSession:
        async def execute(self, *_args, **_kwargs):
            raise OSError(101, "Network is unreachable")

    async def _failing_session():
        yield _FailingSession()

    app.dependency_overrides[get_session] = _failing_session
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res = await client.get(
            f"/ssks/candidates/entities/{uuid.uuid4()}/analyses",
            headers=admin_headers,
        )
        assert res.status_code == 503
        assert res.json() == {
            "detail": "Database temporarily unavailable. Please retry shortly."
        }
    finally:
        app.dependency_overrides[get_session] = override_get_session


@pytest.mark.anyio
async def test_db_operational_error_returns_503(client: AsyncClient):
    class _FailingSession:
        async def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, OSError(101, "Network is unreachable"))

    async def _failing_session():
        yield _FailingSession()

    app.dependency_overrides[get_session] = _failing_session
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res = await client.get(
            f"/ssks/candidates/entities/{uuid.uuid4()}/analyses",
            headers=admin_headers,
        )
        assert res.status_code == 503
        assert "Database temporarily unavailable" in res.json()["detail"]
    finally:
        app.dependency_overrides[get_session] = override_get_session
