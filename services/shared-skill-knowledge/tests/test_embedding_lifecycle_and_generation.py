import asyncio
from datetime import datetime, timedelta, timezone
import uuid

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_embedding_model
from app.config.settings import get_settings
from app.core.text import compute_skill_embedding_hash
from app.main import app
from app.models.core import Domain
from app.models.embeddings import SkillEmbedding, SkillEmbeddingJob, SkillEmbeddingStatus
from app.services.embedding_generation import EmbeddingBatchRunner, sanitize_error_message
from tests.conftest import TestingSessionLocal


class _FakeModel:
    def __init__(self, vec_factory=None, fail_exc: Exception | None = None):
        self.vec_factory = vec_factory or (lambda texts: [[0.01] * 384 for _ in texts])
        self.fail_exc = fail_exc
        self.calls: list[list[str]] = []

    def encode(self, sentences: list[str], *, normalize_embeddings: bool = True, show_progress_bar: bool = False):
        self.calls.append(list(sentences))
        if self.fail_exc is not None:
            raise self.fail_exc
        return self.vec_factory(sentences)


async def _seed_domain(domain_id: str = "DOM-IT") -> None:
    async with TestingSessionLocal() as session:
        if await session.get(Domain, domain_id) is None:
            session.add(Domain(domain_id=domain_id, name="Information Technology", code="IT", status="ACTIVE"))
            await session.commit()


async def _wait_for_job_terminal(client: AsyncClient, headers: dict[str, str], job_id: str) -> dict:
    for _ in range(100):
        res = await client.get(f"/ssks/embeddings/jobs/{job_id}", headers=headers)
        assert res.status_code == 200
        data = res.json()
        if data["status"] in ("COMPLETED", "PARTIAL", "FAILED"):
            return data
        await asyncio.sleep(0.02)
    raise AssertionError(f"Job {job_id} did not reach terminal state in time")


@pytest.mark.anyio
async def test_manual_batch_generation_lifecycle_and_exclusion(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_domain()
    settings = get_settings()
    fake_model = _FakeModel()
    app.dependency_overrides[get_embedding_model] = lambda: fake_model
    try:
        # Empty batch returns 409.
        empty_res = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
        assert empty_res.status_code == 409

        # Active skill -> PENDING.
        sk_active = (
            await client.post(
                "/ssks/skills/",
                headers=admin_headers,
                json={
                    "preferred_name": "Apache Flink",
                    "description": "Stream processing framework",
                    "skill_type": "SOFTWARE_OR_TOOL",
                    "domain_ids": ["DOM-IT"],
                },
            )
        ).json()["skill_id"]

        # Inactive skill -> excluded.
        sk_inactive = (
            await client.post(
                "/ssks/skills/",
                headers=admin_headers,
                json={
                    "preferred_name": "Pulumi",
                    "skill_type": "SOFTWARE_OR_TOOL",
                    "status": "INACTIVE",
                    "domain_ids": ["DOM-IT"],
                },
            )
        ).json()["skill_id"]

        # Retired skill -> NOT_REQUIRED and excluded.
        sk_retired = (
            await client.post(
                "/ssks/skills/",
                headers=admin_headers,
                json={
                    "preferred_name": "Legacy Tool",
                    "skill_type": "SOFTWARE_OR_TOOL",
                    "domain_ids": ["DOM-IT"],
                },
            )
        ).json()["skill_id"]
        await client.post(f"/ssks/skills/{sk_retired}/retire", headers=admin_headers)

        start_res = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
        assert start_res.status_code == 202
        job = start_res.json()
        assert job["total_eligible"] == 1
        assert job["trigger_type"] == "PENDING_STALE"

        final_job = await _wait_for_job_terminal(client, admin_headers, job["job_id"])
        assert final_job["status"] == "COMPLETED"
        assert final_job["processed_count"] == 1
        assert final_job["success_count"] == 1
        assert final_job["failed_count"] == 0

        async with TestingSessionLocal() as session:
            st_active = await session.get(SkillEmbeddingStatus, (sk_active, settings.embedding_model))
            st_inactive = await session.get(SkillEmbeddingStatus, (sk_inactive, settings.embedding_model))
            st_retired = await session.get(SkillEmbeddingStatus, (sk_retired, settings.embedding_model))
            emb_active = await session.get(SkillEmbedding, (sk_active, settings.embedding_model))
            assert st_active is not None and st_active.sync_status == "READY"
            assert emb_active is not None and len(emb_active.embedding) == 384
            assert st_inactive is not None and st_inactive.sync_status == "PENDING"
            assert st_retired is not None and st_retired.sync_status == "NOT_REQUIRED"

        # Non-text metadata & outer-whitespace update preserves READY.
        patch_meta = await client.patch(
            f"/ssks/skills/{sk_active}",
            headers=admin_headers,
            json={"skill_nature": "TECHNICAL", "preferred_name": "  Apache Flink  "},
        )
        assert patch_meta.status_code == 200
        async with TestingSessionLocal() as session:
            st = await session.get(SkillEmbeddingStatus, (sk_active, settings.embedding_model))
            assert st is not None and st.sync_status == "READY"

        # Text change transitions READY -> STALE and updates expected_text_hash.
        patch_text = await client.patch(
            f"/ssks/skills/{sk_active}",
            headers=admin_headers,
            json={"description": "Distributed stateful stream processor"},
        )
        assert patch_text.status_code == 200
        new_hash = compute_skill_embedding_hash("Apache Flink", "Distributed stateful stream processor")
        async with TestingSessionLocal() as session:
            st = await session.get(SkillEmbeddingStatus, (sk_active, settings.embedding_model))
            assert st is not None
            assert st.sync_status == "STALE"
            assert st.expected_text_hash == new_hash

        # Second manual generation processes the STALE skill.
        start_stale = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
        assert start_stale.status_code == 202
        final_stale = await _wait_for_job_terminal(client, admin_headers, start_stale.json()["job_id"])
        assert final_stale["status"] == "COMPLETED"
        assert final_stale["success_count"] == 1
    finally:
        app.dependency_overrides.pop(get_embedding_model, None)


@pytest.mark.anyio
async def test_per_skill_failure_partial_job_failure_details_and_retries(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()

    sk_good = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "DuckDB", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]
    sk_bad = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "BadDimSkill", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]

    # Return valid 384-dim for DuckDB and invalid 10-dim for BadDimSkill.
    partial_model = _FakeModel(
        vec_factory=lambda texts: [
            [0.1] * 10 if "BadDimSkill" in t else [0.02] * 384 for t in texts
        ]
    )
    app.dependency_overrides[get_embedding_model] = lambda: partial_model
    try:
        res = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
        assert res.status_code == 202
        final_job = await _wait_for_job_terminal(client, admin_headers, res.json()["job_id"])
        assert final_job["status"] == "PARTIAL"
        assert final_job["total_eligible"] == 2
        assert final_job["processed_count"] == 2
        assert final_job["success_count"] == 1
        assert final_job["failed_count"] == 1

        # Verify failure details endpoint returns sanitized error and X-Total-Count.
        fail_res = await client.get("/ssks/embeddings/skills/failures?limit=10&offset=0", headers=admin_headers)
        assert fail_res.status_code == 200
        assert fail_res.headers.get("X-Total-Count") == "1"
        failures = fail_res.json()
        assert len(failures) == 1
        assert failures[0]["skill_id"] == sk_bad
        assert failures[0]["skill_name"] == "BadDimSkill"
        assert failures[0]["sync_status"] == "FAILED"
        assert failures[0]["retry_count"] == 1
        assert "Vector dimension mismatch" in (failures[0]["last_error"] or "")

        # Single retry of READY skill must be rejected with 409.
        bad_retry = await client.post(f"/ssks/embeddings/skills/{sk_good}/retry", headers=admin_headers)
        assert bad_retry.status_code == 409

        # Switch to working model and retry single FAILED skill.
        app.dependency_overrides[get_embedding_model] = lambda: _FakeModel()
        retry_res = await client.post(f"/ssks/embeddings/skills/{sk_bad}/retry", headers=admin_headers)
        assert retry_res.status_code == 202
        assert retry_res.json()["trigger_type"] == "SINGLE_RETRY"
        retry_final = await _wait_for_job_terminal(client, admin_headers, retry_res.json()["job_id"])
        assert retry_final["status"] == "COMPLETED"
        assert retry_final["success_count"] == 1

        async with TestingSessionLocal() as session:
            st_bad = await session.get(SkillEmbeddingStatus, (sk_bad, settings.embedding_model))
            assert st_bad is not None
            assert st_bad.sync_status == "READY"
            assert st_bad.last_error is None

        # Force two skills to FAILED and test bulk retry.
        async with TestingSessionLocal() as session:
            for sid in (sk_good, sk_bad):
                st = await session.get(SkillEmbeddingStatus, (sid, settings.embedding_model))
                assert st is not None
                st.sync_status = "FAILED"
                st.last_error = "Simulated error"
                st.retry_count = 2
            await session.commit()

        bulk_res = await client.post("/ssks/embeddings/jobs/retry-failed", headers=admin_headers)
        assert bulk_res.status_code == 202
        assert bulk_res.json()["trigger_type"] == "RETRY_FAILED"
        assert bulk_res.json()["total_eligible"] == 2
        bulk_final = await _wait_for_job_terminal(client, admin_headers, bulk_res.json()["job_id"])
        assert bulk_final["status"] == "COMPLETED"
        assert bulk_final["success_count"] == 2
    finally:
        app.dependency_overrides.pop(get_embedding_model, None)


@pytest.mark.anyio
async def test_concurrency_duplicate_job_prevention_and_cas_safeguards(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()

    sk_id = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "ClickHouse", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]

    # Active RUNNING job in DB blocks a second concurrent admin request with 409.
    active_job_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    async with TestingSessionLocal() as session:
        session.add(
            SkillEmbeddingJob(
                job_id=active_job_id,
                embedding_model=settings.embedding_model,
                model_revision=settings.embedding_revision,
                trigger_type="PENDING_STALE",
                status="RUNNING",
                batch_size=32,
                total_eligible=1,
                created_at=now,
                started_at=now,
                updated_at=now,
            )
        )
        await session.commit()

    dup_res = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
    assert dup_res.status_code == 409
    assert dup_res.json()["active_job_id"] == str(active_job_id)

    # Simulate stale abandoned RUNNING job recovery -> marks FAILED without marking skill READY.
    async with TestingSessionLocal() as session:
        job = await session.get(SkillEmbeddingJob, active_job_id)
        assert job is not None
        job.updated_at = now - timedelta(seconds=settings.embedding_job_stale_seconds + 60)
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        st.locked_by = "crashed-runner"
        st.locked_until = now - timedelta(seconds=30)
        await session.commit()

    runner1 = EmbeddingBatchRunner(TestingSessionLocal, settings=settings, model=_FakeModel(), run_id="r1")
    runner2 = EmbeddingBatchRunner(TestingSessionLocal, settings=settings, model=_FakeModel(), run_id="r2")

    recovered = await runner1.recover_abandoned_jobs(stale_only=True)
    assert recovered == 1

    async with TestingSessionLocal() as session:
        recovered_job = await session.get(SkillEmbeddingJob, active_job_id)
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert recovered_job is not None and recovered_job.status == "FAILED"
        assert st is not None and st.sync_status == "PENDING"

    # Concurrent claim: runner1 claims skill, runner2 gets nothing.
    claimed1 = await runner1.claim_due_skills()
    claimed2 = await runner2.claim_due_skills()
    assert len(claimed1) == 1
    assert len(claimed2) == 0

    # Skill text changes mid-generation -> CAS must reject outdated result.
    patch_res = await client.patch(
        f"/ssks/skills/{sk_id}",
        headers=admin_headers,
        json={"description": "Real-time columnar DBMS"},
    )
    assert patch_res.status_code == 200
    assert await runner1._persist_success_cas(claimed1[0], [0.03] * 384) is False

    async with TestingSessionLocal() as session:
        emb = await session.get(SkillEmbedding, (sk_id, settings.embedding_model))
        assert emb is None


@pytest.mark.anyio
async def test_authorization_error_sanitization_and_invalid_requests(
    client: AsyncClient, admin_headers, hr_headers, user_headers, service_headers
):
    await _seed_domain()

    # Non-admin callers must be rejected.
    for headers in (user_headers, hr_headers, service_headers):
        assert (await client.post("/ssks/embeddings/jobs/generate", headers=headers)).status_code == 403
        assert (await client.post("/ssks/embeddings/jobs/retry-failed", headers=headers)).status_code == 403
        assert (await client.get("/ssks/embeddings/jobs/latest", headers=headers)).status_code == 403
        assert (await client.get("/ssks/embeddings/skills/failures", headers=headers)).status_code == 403
        assert (await client.post("/ssks/embeddings/skills/SK-000001/retry", headers=headers)).status_code == 403

    # Unauthenticated -> 401.
    assert (await client.post("/ssks/embeddings/jobs/generate")).status_code == 401

    # Invalid job / skill IDs -> 404.
    assert (await client.get(f"/ssks/embeddings/jobs/{uuid.uuid4()}", headers=admin_headers)).status_code == 404
    assert (await client.post("/ssks/embeddings/skills/SK-UNKNOWN/retry", headers=admin_headers)).status_code == 404

    # Error sanitization strips DB URLs, credentials, and tracebacks.
    sanitized = sanitize_error_message(
        "Error connecting to postgresql+asyncpg://ssks_svc:secretpass@db.neon.tech/skillaro\n"
        "Traceback (most recent call last):\n  File \"/app/worker.py\", line 10"
    )
    assert "secretpass" not in sanitized
    assert "db.neon.tech" not in sanitized
    assert "Traceback" not in sanitized
