import uuid

import pytest
from httpx import AsyncClient

from app.config.settings import get_settings
from app.repositories.system_settings import SystemSettingsRepository
from tests.conftest import TestingSessionLocal, make_jwt


@pytest.mark.anyio
async def test_system_settings_requires_admin(client: AsyncClient):
    res_unauth = await client.get("/ssks/settings")
    assert res_unauth.status_code == 401

    user_token = make_jwt(role="user")
    res_user = await client.get(
        "/ssks/settings",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert res_user.status_code == 403

    hr_token = make_jwt(role="hr")
    res_hr = await client.get(
        "/ssks/settings",
        headers={"Authorization": f"Bearer {hr_token}"},
    )
    assert res_hr.status_code == 403

    settings = get_settings()
    res_svc = await client.get(
        "/ssks/settings",
        headers={"X-Internal-Service-Key": settings.internal_service_key},
    )
    assert res_svc.status_code == 403


@pytest.mark.anyio
async def test_get_settings_seeds_defaults_and_never_exposes_api_key(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    secret_key = "super-secret-gemini-api-key-value-do-not-leak"
    monkeypatch.setenv("GEMINI_API_KEY", secret_key)
    get_settings.cache_clear()

    try:
        admin_token = make_jwt(role="admin")
        res = await client.get(
            "/ssks/settings",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res.status_code == 200
        assert secret_key not in res.text

        body = res.json()
        assert body["ai_provider_status"] == {
            "provider": "Gemini",
            "api_key_configured": True,
        }

        by_key = {item["setting_key"]: item for item in body["settings"]}
        assert set(by_key.keys()) == {
            "AI_PROVIDER_MODEL",
            "AI_PROVIDER_TIMEOUT_SECONDS",
            "AI_PROVIDER_MAX_RETRIES",
            "ENTITY_ANALYSIS_MAX_BATCH_SIZE",
            "ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS",
            "ENTITY_ANALYSIS_TOP_K_CONTEXT",
            "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE",
            "RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS",
            "RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT",
        }
        assert by_key["AI_PROVIDER_MODEL"]["value"] == "gemini-3.5-flash-lite"
        assert by_key["AI_PROVIDER_TIMEOUT_SECONDS"]["value"] == 20
        assert by_key["AI_PROVIDER_MAX_RETRIES"]["value"] == 2
        assert by_key["ENTITY_ANALYSIS_MAX_BATCH_SIZE"]["value"] == 5
        assert by_key["ENTITY_ANALYSIS_MAX_BATCH_SIZE"]["max_value"] == 20.0
        assert by_key["ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS"]["value"] == 2000
        assert by_key["ENTITY_ANALYSIS_TOP_K_CONTEXT"]["value"] == 5
        assert by_key["RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE"]["value"] == 5
        assert by_key["RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS"]["value"] == 2000
        assert by_key["RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT"]["value"] == 5

        async with TestingSessionLocal() as session:
            repo = SystemSettingsRepository(session)
            rows = await repo.list_all()
            assert len(rows) == 9
    finally:
        get_settings.cache_clear()


@pytest.mark.anyio
async def test_put_setting_persists_and_records_admin_user(client: AsyncClient):
    admin_id = uuid.uuid4()
    admin_token = make_jwt(role="admin", user_id=admin_id)
    headers = {"Authorization": f"Bearer {admin_token}"}

    res = await client.put(
        "/ssks/settings/ENTITY_ANALYSIS_MAX_BATCH_SIZE",
        json={"value": 12},
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["setting"]["setting_key"] == "ENTITY_ANALYSIS_MAX_BATCH_SIZE"
    assert body["setting"]["value"] == 12
    assert body["setting"]["updated_by"] == str(admin_id)

    async with TestingSessionLocal() as session:
        repo = SystemSettingsRepository(session)
        row = await repo.get_by_key("ENTITY_ANALYSIS_MAX_BATCH_SIZE")
        assert row is not None
        assert row.value_text == "12"
        assert row.updated_by == str(admin_id)


@pytest.mark.anyio
async def test_put_setting_rejects_unknown_keys_and_api_key_mutation(client: AsyncClient):
    admin_token = make_jwt(role="admin")
    headers = {"Authorization": f"Bearer {admin_token}"}

    for key in ("UNKNOWN_SETTING", "GEMINI_API_KEY", "API_KEY", "not_valid_key"):
        res = await client.put(
            f"/ssks/settings/{key}",
            json={"value": "something"},
            headers=headers,
        )
        assert res.status_code == 404


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("setting_key", "bad_value"),
    [
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", 0),
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", 21),
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", True),
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", "NaN"),
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", "Infinity"),
        ("ENTITY_ANALYSIS_MAX_BATCH_SIZE", 5.5),
        ("RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE", 0),
        ("RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE", 25),
        ("ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS", 199),
        ("ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS", 10001),
        ("RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS", 100),
        ("RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS", 15000),
        ("ENTITY_ANALYSIS_TOP_K_CONTEXT", 0),
        ("ENTITY_ANALYSIS_TOP_K_CONTEXT", 16),
        ("RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT", 0),
        ("RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT", 16),
        ("AI_PROVIDER_TIMEOUT_SECONDS", 4),
        ("AI_PROVIDER_TIMEOUT_SECONDS", 121),
        ("AI_PROVIDER_MAX_RETRIES", -1),
        ("AI_PROVIDER_MAX_RETRIES", 6),
        ("AI_PROVIDER_MODEL", "   "),
        ("AI_PROVIDER_MODEL", "bad model with spaces"),
        ("AI_PROVIDER_MODEL", 123),
    ],
)
async def test_put_setting_enforces_types_nan_inf_and_hard_limits(
    client: AsyncClient, setting_key: str, bad_value
):
    admin_token = make_jwt(role="admin")
    res = await client.put(
        f"/ssks/settings/{setting_key}",
        json={"value": bad_value},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res.status_code == 422
