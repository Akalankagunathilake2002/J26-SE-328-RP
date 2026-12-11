from datetime import datetime, timedelta, timezone
import time

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.config.settings import get_settings
from app.core.text import compute_skill_embedding_hash
from app.models.core import Domain, Skill
from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus
from app.workers.embedding_worker import EmbeddingWorker, compute_backoff_seconds
from tests.conftest import TestingSessionLocal


class _FakeModel:
    def __init__(self, vec_factory=None, fail_exc: Exception | None = None, delay: float = 0.0):
        self.vec_factory = vec_factory or (lambda texts: [[0.01] * 384 for _ in texts])
        self.fail_exc = fail_exc
        self.delay = delay
        self.calls: list[list[str]] = []

    def encode(self, sentences: list[str], *, normalize_embeddings: bool = True, show_progress_bar: bool = False):
        self.calls.append(list(sentences))
        if self.delay > 0:
            time.sleep(self.delay)
        if self.fail_exc is not None:
            raise self.fail_exc
        return self.vec_factory(sentences)


async def _seed_domain(domain_id: str = "DOM-IT") -> None:
    async with TestingSessionLocal() as session:
        if await session.get(Domain, domain_id) is None:
            session.add(Domain(domain_id=domain_id, name="Information Technology", code="IT", status="ACTIVE"))
            await session.commit()


@pytest.mark.anyio
async def test_skill_creation_and_approve_new_populate_expected_hash_and_pending(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_domain()
    settings = get_settings()

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "Apache Flink",
            "description": "Stateful stream processing framework",
            "skill_type": "SOFTWARE_OR_TOOL",
            "domain_ids": ["DOM-IT"],
        },
    )
    assert created.status_code == 201
    sk_id = created.json()["skill_id"]
    exp_hash = compute_skill_embedding_hash("Apache Flink", "Stateful stream processing framework")

    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "PENDING"
        assert st.expected_text_hash == exp_hash
        assert st.model_revision == settings.embedding_revision

    cand = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "Polars",
            "description": "Fast DataFrame library",
            "proposed_skill_type": "SOFTWARE_OR_TOOL",
            "source_component": "C01",
        },
    )
    assert cand.status_code == 201
    cid = cand.json()["candidate_entity_id"]

    approved = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "domain_ids": ["DOM-IT"]},
    )
    assert approved.status_code == 200
    cand_sk_id = approved.json()["matched_entity_id"]
    cand_hash = compute_skill_embedding_hash("Polars", "Fast DataFrame library")

    async with TestingSessionLocal() as session:
        st2 = await session.get(SkillEmbeddingStatus, (cand_sk_id, settings.embedding_model))
        assert st2 is not None
        assert st2.sync_status == "PENDING"
        assert st2.expected_text_hash == cand_hash


@pytest.mark.anyio
async def test_text_updates_mark_stale_and_non_text_metadata_does_not_invalidate(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "DuckDB",
            "description": "In-process analytical database",
            "skill_type": "SOFTWARE_OR_TOOL",
            "domain_ids": ["DOM-IT"],
        },
    )
    sk_id = created.json()["skill_id"]

    worker = EmbeddingWorker(TestingSessionLocal, settings=settings, model=_FakeModel())
    assert await worker.run_once() == 1

    # Non-text metadata & outer-whitespace-only updates must keep READY.
    assert (
        await client.patch(
            f"/ssks/skills/{sk_id}",
            headers=admin_headers,
            json={"skill_nature": "TECHNICAL", "preferred_name": "  DuckDB  "},
        )
    ).status_code == 200
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "READY"

    # Description change transitions READY -> STALE and updates expected_text_hash.
    assert (
        await client.patch(
            f"/ssks/skills/{sk_id}",
            headers=admin_headers,
            json={"description": "Embedded columnar OLAP database"},
        )
    ).status_code == 200
    new_hash = compute_skill_embedding_hash("DuckDB", "Embedded columnar OLAP database")
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "STALE"
        assert st.expected_text_hash == new_hash


@pytest.mark.anyio
async def test_inactive_skill_skipped_until_reactivated_and_retired_not_required(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "Pulumi",
            "skill_type": "SOFTWARE_OR_TOOL",
            "status": "INACTIVE",
            "domain_ids": ["DOM-IT"],
        },
    )
    assert created.status_code == 201
    sk_id = created.json()["skill_id"]

    worker = EmbeddingWorker(TestingSessionLocal, settings=settings, model=_FakeModel())
    assert await worker.run_once() == 0

    # Reactivating INACTIVE -> ACTIVE allows worker to process it.
    assert (
        await client.patch(f"/ssks/skills/{sk_id}", headers=admin_headers, json={"status": "ACTIVE"})
    ).status_code == 200
    assert await worker.run_once() == 1

    assert (await client.post(f"/ssks/skills/{sk_id}/retire", headers=admin_headers)).status_code == 200
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "NOT_REQUIRED"


@pytest.mark.anyio
async def test_worker_concurrent_claim_and_cas_rejects_stale_job(client: AsyncClient, admin_headers):
    await _seed_domain()
    settings = get_settings()

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "ClickHouse", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
    )
    sk_id = created.json()["skill_id"]

    w1 = EmbeddingWorker(TestingSessionLocal, settings=settings, model=_FakeModel(), worker_id="w1")
    w2 = EmbeddingWorker(TestingSessionLocal, settings=settings, model=_FakeModel(), worker_id="w2")

    jobs_w1 = await w1.claim_due_jobs()
    jobs_w2 = await w2.claim_due_jobs()
    assert len(jobs_w1) == 1
    assert len(jobs_w2) == 0

    # Skill is updated mid-inference; old job's CAS must discard vector and keep STALE/PENDING.
    assert (
        await client.patch(
            f"/ssks/skills/{sk_id}",
            headers=admin_headers,
            json={"description": "Real-time column-oriented DBMS"},
        )
    ).status_code == 200

    assert await w1._persist_success_cas(jobs_w1[0], [0.02] * 384) is False
    async with TestingSessionLocal() as session:
        emb = await session.get(SkillEmbedding, (sk_id, settings.embedding_model))
        assert emb is None


@pytest.mark.anyio
async def test_worker_retry_backoff_exhaustion_6_attempts_and_non_retryable(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()
    assert compute_backoff_seconds(1) == 30
    assert compute_backoff_seconds(2) == 60
    assert compute_backoff_seconds(3) == 120
    assert compute_backoff_seconds(4) == 240
    assert compute_backoff_seconds(5) == 480

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "Ray", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
    )
    sk_id = created.json()["skill_id"]

    failing_worker = EmbeddingWorker(
        TestingSessionLocal,
        settings=settings,
        model=_FakeModel(fail_exc=RuntimeError("provider down")),
    )

    # Initial attempt + 5 retries = 6 attempts total before FAILED.
    for expected_retry in range(1, 6):
        assert await failing_worker.run_once() == 0
        async with TestingSessionLocal() as session:
            st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
            assert st is not None
            assert st.sync_status == "PENDING"
            assert st.retry_count == expected_retry
            st.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await session.commit()

    # 6th attempt fails -> FAILED.
    assert await failing_worker.run_once() == 0
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "FAILED"
        assert st.retry_count == 5
        assert "provider down" in (st.last_error or "")

    # Non-retryable bad vector dimension fails immediately.
    bad_sk = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "BadVecSkill", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]
    bad_dim_worker = EmbeddingWorker(
        TestingSessionLocal,
        settings=settings,
        model=_FakeModel(vec_factory=lambda texts: [[0.1] * 10 for _ in texts]),
    )
    assert await bad_dim_worker.run_once() == 0
    async with TestingSessionLocal() as session:
        st2 = await session.get(SkillEmbeddingStatus, (bad_sk, settings.embedding_model))
        assert st2 is not None
        assert st2.sync_status == "FAILED"
        assert st2.retry_count == 0


@pytest.mark.anyio
async def test_worker_expired_lease_recovery_and_revision_reconciliation(
    client: AsyncClient, admin_headers
):
    await _seed_domain()
    settings = get_settings()

    sk_id = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "Trino", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]

    # Simulate crashed worker holding an expired lease.
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        st.locked_by = "dead-worker"
        st.locked_until = datetime.now(timezone.utc) - timedelta(seconds=30)
        await session.commit()

    worker = EmbeddingWorker(TestingSessionLocal, settings=settings, model=_FakeModel())
    assert await worker.recover_expired_leases() == 1
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.retry_count == 1
        assert st.locked_by is None
        st.next_retry_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await session.commit()

    assert await worker.run_once() == 1

    # Simulate revision upgrade: READY -> STALE under new revision.
    upgraded_settings = settings.model_copy(update={"embedding_revision": "rev-v2"})
    w_v2 = EmbeddingWorker(TestingSessionLocal, settings=upgraded_settings, model=_FakeModel())
    assert await w_v2.reconcile_model_revision() >= 1
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk_id, settings.embedding_model))
        assert st is not None
        assert st.sync_status == "STALE"
        assert st.model_revision == "rev-v2"


@pytest.mark.anyio
async def test_admin_summary_regenerate_and_candidate_relationship_dedup(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_domain()
    settings = get_settings()

    sk1 = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "Kafka", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]
    sk2 = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "RabbitMQ", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]

    # Force sk1 to FAILED to test summary + regenerate-failed.
    async with TestingSessionLocal() as session:
        st = await session.get(SkillEmbeddingStatus, (sk1, settings.embedding_model))
        assert st is not None
        st.sync_status = "FAILED"
        st.retry_count = 5
        st.last_error = "Simulated failure"
        await session.commit()

    summary = await client.get("/ssks/embeddings/skills/summary", headers=admin_headers)
    assert summary.status_code == 200
    assert summary.json()["failed_count"] == 1
    assert summary.json()["pending_count"] == 1

    regen_failed = await client.post("/ssks/embeddings/skills/regenerate-failed", headers=admin_headers)
    assert regen_failed.status_code == 200
    assert regen_failed.json()["requeued_count"] == 1

    regen_one = await client.post(f"/ssks/embeddings/skills/{sk2}/regenerate", headers=admin_headers)
    assert regen_one.status_code == 200
    assert regen_one.json()["sync_status"] == "PENDING"

    # Candidate relationship NO_RELATION / REJECTED deduplication.
    cand_res = await client.post(
        "/ssks/candidates/relationships",
        headers=service_headers,
        json={
            "source_skill_id": sk1,
            "target_skill_id": sk2,
            "proposed_relationship_type": "RELATED_TO",
            "confidence_score": 0.72,
            "source_component": "C03",
            "source_reference": "11111111-1111-1111-1111-111111111111",
        },
    )
    assert cand_res.status_code == 201
    cr_id = cand_res.json()["candidate_relationship_id"]

    assess = await client.patch(
        f"/ssks/candidates/relationships/{cr_id}/review",
        headers=admin_headers,
        json={"action": "ASSESS", "assessment_outcome": "NO_RELATION", "review_note": "Distinct tools"},
    )
    assert assess.status_code == 200

    resubmit = await client.post(
        "/ssks/candidates/relationships",
        headers=service_headers,
        json={
            "source_skill_id": sk2,
            "target_skill_id": sk1,
            "proposed_relationship_type": "RELATED_TO",
            "confidence_score": 0.75,
        },
    )
    assert resubmit.status_code == 409
