"""Durable PostgreSQL-backed worker for canonical skill embedding generation."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import importlib
import logging
import math
import os
import signal
import socket
from typing import Any, Protocol, Sequence
import uuid

import sqlalchemy as sa
from sqlalchemy import and_, case, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config.settings import Settings, get_settings
from app.core.text import compute_text_hash, construct_embedding_text
from app.db.session import create_configured_async_engine
from app.models.core import Skill
from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus

logger = logging.getLogger("ssks.workers.embedding")

EXPECTED_EMBEDDING_DIMENSION = 384


class EmbeddingModelProtocol(Protocol):
    """Minimal protocol satisfied by SentenceTransformer and test fakes."""

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool = True,
        show_progress_bar: bool = False,
    ) -> Any: ...


class NonRetryableEmbeddingError(ValueError):
    """Raised when an embedding output or skill text fails permanent validation."""


@dataclass(frozen=True)
class ClaimedEmbeddingJob:
    skill_id: str
    embedding_model: str
    model_revision: str
    expected_text_hash: str
    retry_count: int
    sync_status: str
    preferred_name: str
    description: str | None


def compute_backoff_seconds(new_retry_count: int) -> int:
    """Bounded exponential backoff: 30s, 60s, 120s, 240s, 480s (capped at 3600s)."""
    if new_retry_count <= 0:
        return 30
    return min(3600, 30 * (2 ** (new_retry_count - 1)))


def validate_embedding_vector(vector: Any, expected_dim: int = EXPECTED_EMBEDDING_DIMENSION) -> list[float]:
    """Validate exact dimension and finiteness of an encoded embedding vector."""
    if vector is None:
        raise NonRetryableEmbeddingError("Embedding vector is None")
    if hasattr(vector, "tolist"):
        vec_list = [float(x) for x in vector.tolist()]
    elif isinstance(vector, (list, tuple)):
        vec_list = [float(x) for x in vector]
    else:
        raise NonRetryableEmbeddingError(f"Unsupported vector container type: {type(vector).__name__}")

    if len(vec_list) != expected_dim:
        raise NonRetryableEmbeddingError(
            f"Vector dimension mismatch: expected {expected_dim}, got {len(vec_list)}"
        )
    for idx, val in enumerate(vec_list):
        if not math.isfinite(val):
            raise NonRetryableEmbeddingError(f"Non-finite vector value at index {idx}: {val}")
    return vec_list


def make_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def load_sentence_transformer(
    model_id: str,
    model_revision: str,
    *,
    local_only: bool = False,
) -> EmbeddingModelProtocol:
    """Load pinned SentenceTransformer model once in the dedicated worker process."""
    st_module = importlib.import_module("sentence_transformers")
    try:
        model = st_module.SentenceTransformer(model_id, revision=model_revision, local_files_only=True)
    except Exception:
        if local_only:
            raise
        logger.info("Local cache miss for %s@%s; downloading from HuggingFace Hub", model_id, model_revision)
        model = st_module.SentenceTransformer(model_id, revision=model_revision, local_files_only=False)

    actual_dim = model.get_sentence_embedding_dimension()
    if actual_dim != EXPECTED_EMBEDDING_DIMENSION:
        raise RuntimeError(
            f"Model {model_id!r}@{model_revision} outputs {actual_dim} dimensions, expected {EXPECTED_EMBEDDING_DIMENSION}"
        )
    return model


class EmbeddingWorker:
    """Durable PostgreSQL-backed embedding worker with lease heartbeats and CAS persistence."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        settings: Settings | None = None,
        model: EmbeddingModelProtocol | None = None,
        worker_id: str | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self._model = model
        self.worker_id = worker_id or make_worker_id()

    def _get_model(self) -> EmbeddingModelProtocol:
        if self._model is None:
            self._model = load_sentence_transformer(
                self.settings.embedding_model,
                self.settings.embedding_revision,
            )
        return self._model

    async def reconcile_model_revision(self) -> int:
        """Reconcile all skill_embedding_status rows for the active model when revision changes."""
        now = datetime.now(timezone.utc)
        active_model = self.settings.embedding_model
        active_rev = self.settings.embedding_revision

        async with self.session_factory() as session:
            # 1. Seed missing status rows for ACTIVE skills that don't have one for active_model.
            active_skills = (
                await session.execute(select(Skill).where(Skill.status == "ACTIVE"))
            ).scalars().all()
            existing_status_ids = set(
                (
                    await session.execute(
                        select(SkillEmbeddingStatus.skill_id).where(
                            SkillEmbeddingStatus.embedding_model == active_model
                        )
                    )
                ).scalars().all()
            )
            seeded = 0
            for sk in active_skills:
                if sk.skill_id not in existing_status_ids:
                    text_hash = compute_text_hash(construct_embedding_text(sk.preferred_name, sk.description))
                    session.add(
                        SkillEmbeddingStatus(
                            skill_id=sk.skill_id,
                            embedding_model=active_model,
                            model_revision=active_rev,
                            sync_status="PENDING",
                            expected_text_hash=text_hash,
                            requested_at=now,
                        )
                    )
                    seeded += 1

            # 2. Reconcile mismatched revisions across READY, PENDING, STALE, FAILED (leave NOT_REQUIRED untouched).
            mismatched = (
                await session.execute(
                    select(SkillEmbeddingStatus).where(
                        SkillEmbeddingStatus.embedding_model == active_model,
                        SkillEmbeddingStatus.model_revision != active_rev,
                        SkillEmbeddingStatus.sync_status != "NOT_REQUIRED",
                    )
                )
            ).scalars().all()

            updated = 0
            for st in mismatched:
                if st.sync_status == "READY":
                    st.sync_status = "STALE"
                elif st.sync_status == "FAILED":
                    has_emb = await session.get(SkillEmbedding, (st.skill_id, active_model)) is not None
                    st.sync_status = "STALE" if has_emb else "PENDING"
                # PENDING and STALE keep their current sync_status.
                st.model_revision = active_rev
                st.retry_count = 0
                st.next_retry_at = None
                st.last_error = None
                st.locked_until = None
                st.locked_by = None
                st.requested_at = now
                updated += 1

            if seeded or updated:
                await session.commit()
            return seeded + updated

    async def recover_expired_leases(self) -> int:
        """Atomically recover expired worker leases, bounding crashes via max_retries."""
        now = datetime.now(timezone.utc)
        active_model = self.settings.embedding_model
        max_retries = self.settings.embedding_max_retries
        msg = "Worker lease expired before completion (crash or DB failure)"

        async with self.session_factory() as session:
            expired_rows = (
                await session.execute(
                    select(SkillEmbeddingStatus)
                    .where(
                        SkillEmbeddingStatus.embedding_model == active_model,
                        SkillEmbeddingStatus.sync_status.in_(("PENDING", "STALE")),
                        SkillEmbeddingStatus.locked_until.is_not(None),
                        SkillEmbeddingStatus.locked_until < now,
                    )
                    .with_for_update(skip_locked=True)
                )
            ).scalars().all()

            recovered = 0
            for st in expired_rows:
                if st.retry_count >= max_retries:
                    st.sync_status = "FAILED"
                    st.next_retry_at = None
                else:
                    new_retry = st.retry_count + 1
                    st.retry_count = new_retry
                    st.next_retry_at = now + timedelta(seconds=compute_backoff_seconds(new_retry))
                if not st.last_error:
                    st.last_error = msg
                st.locked_until = None
                st.locked_by = None
                recovered += 1

            if recovered:
                await session.commit()
            return recovered

    async def claim_due_jobs(self, batch_size: int | None = None) -> list[ClaimedEmbeddingJob]:
        """Claim up to batch_size due PENDING/STALE jobs using FOR UPDATE SKIP LOCKED on PostgreSQL."""
        limit = batch_size or self.settings.embedding_batch_size
        now = datetime.now(timezone.utc)
        lease_until = now + timedelta(seconds=self.settings.embedding_lease_seconds)
        active_model = self.settings.embedding_model

        async with self.session_factory() as session:
            bind = session.get_bind()
            is_pg = bind is not None and bind.dialect.name == "postgresql"

            if is_pg:
                claim_sql = text(
                    """
                    WITH due AS (
                        SELECT st.skill_id, st.embedding_model
                        FROM skill_embedding_status AS st
                        JOIN skills AS s ON s.skill_id = st.skill_id
                        WHERE st.embedding_model = :model
                          AND s.status = 'ACTIVE'
                          AND st.sync_status IN ('PENDING', 'STALE')
                          AND (st.next_retry_at IS NULL OR st.next_retry_at <= :now)
                          AND (st.locked_until IS NULL OR st.locked_until < :now)
                        ORDER BY st.requested_at ASC, st.skill_id ASC
                        LIMIT :limit
                        FOR UPDATE OF st SKIP LOCKED
                    )
                    UPDATE skill_embedding_status AS st
                    SET locked_until = :lease_until,
                        locked_by    = :worker_id
                    FROM due
                    WHERE st.skill_id = due.skill_id
                      AND st.embedding_model = due.embedding_model
                    RETURNING st.skill_id, st.embedding_model, st.model_revision,
                              st.expected_text_hash, st.retry_count, st.sync_status
                    """
                )
                claimed_rows = (
                    await session.execute(
                        claim_sql,
                        {
                            "model": active_model,
                            "now": now,
                            "lease_until": lease_until,
                            "worker_id": self.worker_id,
                            "limit": limit,
                        },
                    )
                ).all()
                await session.commit()
            else:
                stmt = (
                    select(SkillEmbeddingStatus)
                    .join(Skill, Skill.skill_id == SkillEmbeddingStatus.skill_id)
                    .where(
                        SkillEmbeddingStatus.embedding_model == active_model,
                        Skill.status == "ACTIVE",
                        SkillEmbeddingStatus.sync_status.in_(("PENDING", "STALE")),
                        or_(
                            SkillEmbeddingStatus.next_retry_at.is_(None),
                            SkillEmbeddingStatus.next_retry_at <= now,
                        ),
                        or_(
                            SkillEmbeddingStatus.locked_until.is_(None),
                            SkillEmbeddingStatus.locked_until < now,
                        ),
                    )
                    .order_by(SkillEmbeddingStatus.requested_at.asc(), SkillEmbeddingStatus.skill_id.asc())
                    .limit(limit)
                )
                candidates = (await session.execute(stmt)).scalars().all()
                claimed_rows = []
                for st in candidates:
                    st.locked_until = lease_until
                    st.locked_by = self.worker_id
                    claimed_rows.append(
                        (
                            st.skill_id,
                            st.embedding_model,
                            st.model_revision,
                            st.expected_text_hash,
                            st.retry_count,
                            st.sync_status,
                        )
                    )
                await session.commit()

            if not claimed_rows:
                return []

            skill_ids = [r[0] for r in claimed_rows]
            skills_by_id = {
                sk.skill_id: sk
                for sk in (
                    await session.execute(select(Skill).where(Skill.skill_id.in_(skill_ids)))
                ).scalars().all()
            }

            jobs: list[ClaimedEmbeddingJob] = []
            for r in claimed_rows:
                sid = r[0]
                sk = skills_by_id.get(sid)
                if sk is None:
                    continue
                expected_hash = r[3] or compute_text_hash(
                    construct_embedding_text(sk.preferred_name, sk.description)
                )
                jobs.append(
                    ClaimedEmbeddingJob(
                        skill_id=sid,
                        embedding_model=r[1],
                        model_revision=r[2],
                        expected_text_hash=expected_hash,
                        retry_count=int(r[4]),
                        sync_status=r[5],
                        preferred_name=sk.preferred_name,
                        description=sk.description,
                    )
                )
            return jobs

    async def renew_leases(self, skill_ids: Sequence[str]) -> int:
        """Renew locked_until only for rows still owned by this worker."""
        if not skill_ids:
            return 0
        now = datetime.now(timezone.utc)
        new_lease = now + timedelta(seconds=self.settings.embedding_lease_seconds)
        async with self.session_factory() as session:
            stmt = (
                update(SkillEmbeddingStatus)
                .where(
                    SkillEmbeddingStatus.skill_id.in_(list(skill_ids)),
                    SkillEmbeddingStatus.embedding_model == self.settings.embedding_model,
                    SkillEmbeddingStatus.locked_by == self.worker_id,
                    SkillEmbeddingStatus.sync_status.in_(("PENDING", "STALE")),
                )
                .values(locked_until=new_lease)
            )
            res = await session.execute(stmt)
            await session.commit()
            return int(getattr(res, "rowcount", 0) or 0)

    async def _persist_success_cas(
        self,
        job: ClaimedEmbeddingJob,
        vector: list[float],
    ) -> bool:
        """Atomically persist embedding and READY status iff lease, hash, revision, and ACTIVE status match."""
        now = datetime.now(timezone.utc)
        active_rev = self.settings.embedding_revision

        async with self.session_factory() as session:
            st_stmt = select(SkillEmbeddingStatus).where(
                SkillEmbeddingStatus.skill_id == job.skill_id,
                SkillEmbeddingStatus.embedding_model == job.embedding_model,
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                st_stmt = st_stmt.with_for_update()

            st = (await session.execute(st_stmt)).scalar_one_or_none()
            skill = await session.get(Skill, job.skill_id)
            if st is None:
                return False

            if st.locked_by != self.worker_id:
                # Ownership lost; never overwrite or release another worker's lease.
                return False

            cas_valid = (
                skill is not None
                and skill.status == "ACTIVE"
                and st.expected_text_hash == job.expected_text_hash
                and st.model_revision == active_rev
                and st.sync_status in ("PENDING", "STALE")
            )
            if not cas_valid:
                st.locked_until = None
                st.locked_by = None
                await session.commit()
                return False

            if bind is not None and bind.dialect.name == "postgresql":
                vec_lit = "[" + ",".join(repr(float(v)) for v in vector) + "]"
                await session.execute(
                    text(
                        """
                        INSERT INTO skill_embeddings
                            (skill_id, embedding_model, model_revision, embedding_dimension,
                             embedding_text_hash, embedding, generated_at)
                        VALUES
                            (:skill_id, :embedding_model, :model_revision, 384,
                             :text_hash, CAST(:vec AS vector(384)), :now)
                        ON CONFLICT (skill_id, embedding_model) DO UPDATE SET
                            model_revision      = EXCLUDED.model_revision,
                            embedding_dimension = EXCLUDED.embedding_dimension,
                            embedding_text_hash = EXCLUDED.embedding_text_hash,
                            embedding           = EXCLUDED.embedding,
                            generated_at        = EXCLUDED.generated_at
                        """
                    ),
                    {
                        "skill_id": job.skill_id,
                        "embedding_model": job.embedding_model,
                        "model_revision": active_rev,
                        "text_hash": job.expected_text_hash,
                        "vec": vec_lit,
                        "now": now,
                    },
                )
            else:
                emb = await session.get(SkillEmbedding, (job.skill_id, job.embedding_model))
                if emb is None:
                    emb = SkillEmbedding(
                        skill_id=job.skill_id,
                        embedding_model=job.embedding_model,
                        model_revision=active_rev,
                        embedding_dimension=EXPECTED_EMBEDDING_DIMENSION,
                        embedding_text_hash=job.expected_text_hash,
                        embedding=vector,
                        generated_at=now,
                    )
                    session.add(emb)
                else:
                    emb.model_revision = active_rev
                    emb.embedding_dimension = EXPECTED_EMBEDDING_DIMENSION
                    emb.embedding_text_hash = job.expected_text_hash
                    emb.embedding = vector
                    emb.generated_at = now

            st.sync_status = "READY"
            st.model_revision = active_rev
            st.retry_count = 0
            st.next_retry_at = None
            st.last_error = None
            st.locked_until = None
            st.locked_by = None
            st.synced_at = now
            await session.commit()
            return True

    async def _record_failure(
        self,
        job: ClaimedEmbeddingJob,
        error_message: str,
        *,
        non_retryable: bool = False,
        release_lease: bool = True,
    ) -> None:
        """Record transient or non-retryable failure iff this worker still owns the lease."""
        now = datetime.now(timezone.utc)
        max_retries = self.settings.embedding_max_retries
        clean_err = error_message[:1000]

        async with self.session_factory() as session:
            st_stmt = select(SkillEmbeddingStatus).where(
                SkillEmbeddingStatus.skill_id == job.skill_id,
                SkillEmbeddingStatus.embedding_model == job.embedding_model,
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                st_stmt = st_stmt.with_for_update()

            st = (await session.execute(st_stmt)).scalar_one_or_none()
            if st is None or st.locked_by != self.worker_id:
                return

            if st.expected_text_hash != job.expected_text_hash or st.sync_status not in ("PENDING", "STALE"):
                if release_lease:
                    st.locked_until = None
                    st.locked_by = None
                await session.commit()
                return

            st.last_error = clean_err
            if non_retryable or st.retry_count >= max_retries:
                st.sync_status = "FAILED"
                st.next_retry_at = None
            else:
                new_retry = st.retry_count + 1
                st.retry_count = new_retry
                st.next_retry_at = now + timedelta(seconds=compute_backoff_seconds(new_retry))

            if release_lease:
                st.locked_until = None
                st.locked_by = None
            await session.commit()

    async def run_once(self, batch_size: int | None = None) -> int:
        """Recover expired leases, claim one batch, encode off-loop with heartbeat, and persist via CAS."""
        await self.recover_expired_leases()
        jobs = await self.claim_due_jobs(batch_size=batch_size)
        if not jobs:
            return 0

        # Filter out any job whose text already diverged from expected_text_hash before encoding.
        valid_jobs: list[ClaimedEmbeddingJob] = []
        texts: list[str] = []
        for job in jobs:
            txt = construct_embedding_text(job.preferred_name, job.description)
            if not txt:
                await self._record_failure(
                    job,
                    "Canonical skill has empty embedding input text",
                    non_retryable=True,
                )
                continue
            if compute_text_hash(txt) != job.expected_text_hash:
                # Superseded before encode; release our lease without touching retry_count.
                await self._release_if_superseded(job)
                continue
            valid_jobs.append(job)
            texts.append(txt)

        if not valid_jobs:
            return 0

        stop_heartbeat = asyncio.Event()
        ownership_lost_all = False

        async def _heartbeat_loop() -> None:
            nonlocal ownership_lost_all
            interval = float(self.settings.embedding_heartbeat_seconds)
            skill_ids = [j.skill_id for j in valid_jobs]
            while not stop_heartbeat.is_set():
                try:
                    await asyncio.wait_for(stop_heartbeat.wait(), timeout=interval)
                    break
                except asyncio.TimeoutError:
                    pass
                try:
                    renewed = await self.renew_leases(skill_ids)
                    if renewed == 0:
                        ownership_lost_all = True
                except Exception as hb_exc:  # noqa: BLE001
                    logger.warning("Lease heartbeat renewal error: %s", hb_exc)

        hb_task = asyncio.create_task(_heartbeat_loop())
        raw_vectors: Any = None
        encode_error: Exception | None = None
        timed_out = False

        try:
            model = self._get_model()
            raw_vectors = await asyncio.wait_for(
                asyncio.to_thread(
                    model.encode,
                    texts,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                ),
                timeout=self.settings.embedding_inference_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            timed_out = True
            encode_error = exc
        except Exception as exc:  # noqa: BLE001
            encode_error = exc
        finally:
            stop_heartbeat.set()
            await hb_task

        if encode_error is not None:
            err_msg = (
                f"Inference timed out after {self.settings.embedding_inference_timeout_seconds}s"
                if timed_out
                else f"Embedding inference failed: {encode_error}"
            )
            for job in valid_jobs:
                try:
                    # Do NOT release lease on asyncio timeout while the background thread may still be running.
                    await self._record_failure(
                        job,
                        err_msg,
                        non_retryable=False,
                        release_lease=not timed_out,
                    )
                except Exception as rec_err:  # noqa: BLE001
                    logger.warning("Failed to record inference failure for %s: %s", job.skill_id, rec_err)
            return 0

        if ownership_lost_all:
            logger.warning("Worker %s lost lease ownership during inference; discarding batch", self.worker_id)
            return 0

        persisted_count = 0
        for job, raw_vec in zip(valid_jobs, raw_vectors):
            try:
                clean_vec = validate_embedding_vector(raw_vec, EXPECTED_EMBEDDING_DIMENSION)
            except NonRetryableEmbeddingError as val_err:
                await self._record_failure(job, str(val_err), non_retryable=True)
                continue

            try:
                if await self._persist_success_cas(job, clean_vec):
                    persisted_count += 1
            except Exception as db_err:  # noqa: BLE001
                logger.warning("CAS persistence failed for %s: %s", job.skill_id, db_err)
                try:
                    await self._record_failure(job, f"Persistence error: {db_err}", non_retryable=False)
                except Exception as rec_err:  # noqa: BLE001
                    logger.warning("Best-effort failure record failed for %s: %s", job.skill_id, rec_err)

        return persisted_count

    async def _release_if_superseded(self, job: ClaimedEmbeddingJob) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(SkillEmbeddingStatus)
                .where(
                    SkillEmbeddingStatus.skill_id == job.skill_id,
                    SkillEmbeddingStatus.embedding_model == job.embedding_model,
                    SkillEmbeddingStatus.locked_by == self.worker_id,
                )
                .values(locked_until=None, locked_by=None)
            )
            await session.commit()

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        """Reconcile model revision on startup and continuously poll for due embedding jobs."""
        stop = stop_event or asyncio.Event()
        await self.reconcile_model_revision()
        logger.info(
            "SSKS embedding worker %s started (model=%s, revision=%s)",
            self.worker_id,
            self.settings.embedding_model,
            self.settings.embedding_revision,
        )
        while not stop.is_set():
            try:
                processed = await self.run_once()
                if processed > 0:
                    continue
            except Exception as exc:  # noqa: BLE001
                logger.exception("Embedding worker cycle error: %s", exc)

            try:
                await asyncio.wait_for(stop.wait(), timeout=self.settings.embedding_poll_interval_seconds)
            except asyncio.TimeoutError:
                pass


async def _main_async() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    settings = get_settings()
    engine = create_configured_async_engine(
        settings.database_url,
        db_schema=settings.db_schema,
        pool_pre_ping=True,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    worker = EmbeddingWorker(session_factory=session_factory, settings=settings)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await worker.run_forever(stop_event=stop_event)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main_async())
