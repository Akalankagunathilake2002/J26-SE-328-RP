"""One-shot manual batch embedding generation service for SSKS."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import importlib
import importlib.util
import logging
import math
import os
import re
import socket
import threading
from typing import Any, Protocol
import uuid

from sqlalchemy import or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config.settings import Settings, get_settings
from app.core.text import compute_text_hash, construct_embedding_text
from app.models.core import Skill
from app.models.embeddings import SkillEmbedding, SkillEmbeddingJob, SkillEmbeddingStatus

logger = logging.getLogger("ssks.services.embedding_generation")

EXPECTED_EMBEDDING_DIMENSION = 384

_URL_CREDENTIALS_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s]+")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[^\s]+")
_MODEL_CACHE: dict[tuple[str, str], "EmbeddingModelProtocol"] = {}
_MODEL_LOCK = threading.Lock()
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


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


class MissingEmbeddingDependencyError(RuntimeError):
    """Raised when optional sentence-transformers dependency is not installed."""


MISSING_EMBEDDING_DEPENDENCY_DETAIL = (
    "Optional embedding generation dependency 'sentence-transformers' is not installed. "
    "Install requirements-embeddings.txt (pip install -r requirements-embeddings.txt) "
    "to enable skill embedding generation."
)


def is_embedding_generation_available() -> bool:
    """Return True if sentence_transformers can be imported in the current environment."""
    return importlib.util.find_spec("sentence_transformers") is not None


@dataclass(frozen=True)
class ClaimedSkillItem:
    skill_id: str
    embedding_model: str
    model_revision: str
    expected_text_hash: str
    preferred_name: str
    description: str | None


def sanitize_error_message(raw: str | Exception, max_len: int = 400) -> str:
    """Strip URLs, credentials, file paths, and tracebacks from persisted error messages."""
    text_val = str(raw or "").strip()
    if "Traceback" in text_val:
        text_val = text_val.split("Traceback", 1)[0].strip() or "Unexpected embedding generation error"
    text_val = _URL_CREDENTIALS_RE.sub("[redacted-url]", text_val)
    text_val = _PATH_RE.sub("[redacted-path]", text_val)
    text_val = re.sub(r"\s+", " ", text_val).strip()
    if not text_val:
        return "Embedding generation failed"
    return text_val[:max_len]


def make_run_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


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
            raise NonRetryableEmbeddingError(f"Non-finite vector value at index {idx}")
    return vec_list


def load_sentence_transformer(
    model_id: str,
    model_revision: str,
    *,
    local_only: bool = False,
) -> EmbeddingModelProtocol:
    """Load and cache the pinned SentenceTransformer model once per (model_id, revision)."""
    cache_key = (model_id, model_revision)
    with _MODEL_LOCK:
        cached = _MODEL_CACHE.get(cache_key)
        if cached is not None:
            return cached

        try:
            st_module = importlib.import_module("sentence_transformers")
        except ModuleNotFoundError as exc:
            raise MissingEmbeddingDependencyError(MISSING_EMBEDDING_DEPENDENCY_DETAIL) from exc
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
        _MODEL_CACHE[cache_key] = model
        return model


def register_background_task(task: asyncio.Task[Any]) -> None:
    """Keep a strong reference to a running background task until completion."""
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)


def has_active_inprocess_task() -> bool:
    """Return True if this process currently has an active embedding generation task."""
    return any(not t.done() for t in _BACKGROUND_TASKS)


class EmbeddingBatchRunner:
    """Executes one-shot admin-triggered embedding batches with CAS persistence."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        settings: Settings | None = None,
        model: EmbeddingModelProtocol | None = None,
        run_id: str | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self._model = model
        self.run_id = run_id or make_run_id()

    def _get_model(self) -> EmbeddingModelProtocol:
        if self._model is None:
            self._model = load_sentence_transformer(
                self.settings.embedding_model,
                self.settings.embedding_revision,
            )
        return self._model

    async def reconcile_model_revision(self, session: AsyncSession | None = None) -> int:
        """Seed missing ACTIVE skill status rows and mark mismatched revisions STALE."""
        if session is not None:
            return await self._reconcile_in_session(session)
        async with self.session_factory() as own_session:
            changed = await self._reconcile_in_session(own_session)
            if changed:
                await own_session.commit()
            return changed

    async def _reconcile_in_session(self, session: AsyncSession) -> int:
        now = datetime.now(timezone.utc)
        active_model = self.settings.embedding_model
        active_rev = self.settings.embedding_revision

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
            st.model_revision = active_rev
            st.retry_count = 0
            st.next_retry_at = None
            st.last_error = None
            st.locked_until = None
            st.locked_by = None
            st.requested_at = now
            updated += 1

        return seeded + updated

    async def recover_abandoned_jobs(
        self,
        session: AsyncSession | None = None,
        *,
        stale_only: bool = True,
    ) -> int:
        """Mark interrupted QUEUED/RUNNING jobs as FAILED without marking unfinished skills READY."""
        if session is not None:
            return await self._recover_abandoned_in_session(session, stale_only=stale_only)
        async with self.session_factory() as own_session:
            recovered = await self._recover_abandoned_in_session(own_session, stale_only=stale_only)
            if recovered:
                await own_session.commit()
            return recovered

    async def _recover_abandoned_in_session(
        self, session: AsyncSession, *, stale_only: bool = True
    ) -> int:
        now = datetime.now(timezone.utc)
        active_model = self.settings.embedding_model

        stmt = select(SkillEmbeddingJob).where(
            SkillEmbeddingJob.embedding_model == active_model,
            SkillEmbeddingJob.status.in_(("QUEUED", "RUNNING")),
        )
        if stale_only:
            cutoff = now - timedelta(seconds=self.settings.embedding_job_stale_seconds)
            stmt = stmt.where(SkillEmbeddingJob.updated_at < cutoff)

        abandoned = (await session.execute(stmt)).scalars().all()
        if not abandoned:
            return 0

        reason = (
            "Generation job timed out or was abandoned before completion"
            if stale_only
            else "Interrupted by service restart before completion"
        )
        for job in abandoned:
            job.status = "FAILED"
            job.error_summary = reason
            job.completed_at = now
            job.updated_at = now

        # Release any orphaned skill locks so skills remain PENDING/STALE for safe retry.
        lock_stmt = (
            update(SkillEmbeddingStatus)
            .where(
                SkillEmbeddingStatus.embedding_model == active_model,
                SkillEmbeddingStatus.sync_status.in_(("PENDING", "STALE")),
                SkillEmbeddingStatus.locked_by.is_not(None),
            )
            .values(locked_until=None, locked_by=None)
        )
        if stale_only:
            lock_stmt = lock_stmt.where(
                or_(
                    SkillEmbeddingStatus.locked_until.is_(None),
                    SkillEmbeddingStatus.locked_until < now,
                )
            )
        await session.execute(lock_stmt)
        return len(abandoned)

    async def claim_due_skills(
        self,
        *,
        batch_size: int | None = None,
        target_skill_id: str | None = None,
    ) -> list[ClaimedSkillItem]:
        """Claim up to batch_size PENDING/STALE active skills using SKIP LOCKED on PostgreSQL."""
        limit = batch_size or self.settings.embedding_batch_size
        now = datetime.now(timezone.utc)
        lease_until = now + timedelta(seconds=self.settings.embedding_lease_seconds)
        active_model = self.settings.embedding_model

        async with self.session_factory() as session:
            bind = session.get_bind()
            is_pg = bind is not None and bind.dialect.name == "postgresql"

            if is_pg:
                target_clause = "AND st.skill_id = :target_skill_id" if target_skill_id else ""
                claim_sql = text(
                    f"""
                    WITH due AS (
                        SELECT st.skill_id, st.embedding_model
                        FROM skill_embedding_status AS st
                        JOIN skills AS s ON s.skill_id = st.skill_id
                        WHERE st.embedding_model = :model
                          AND s.status = 'ACTIVE'
                          AND st.sync_status IN ('PENDING', 'STALE')
                          AND (st.locked_until IS NULL OR st.locked_until < :now)
                          {target_clause}
                        ORDER BY st.requested_at ASC, st.skill_id ASC
                        LIMIT :limit
                        FOR UPDATE OF st SKIP LOCKED
                    )
                    UPDATE skill_embedding_status AS st
                    SET locked_until = :lease_until,
                        locked_by    = :run_id
                    FROM due
                    WHERE st.skill_id = due.skill_id
                      AND st.embedding_model = due.embedding_model
                    RETURNING st.skill_id, st.embedding_model, st.model_revision, st.expected_text_hash
                    """
                )
                params: dict[str, Any] = {
                    "model": active_model,
                    "now": now,
                    "lease_until": lease_until,
                    "run_id": self.run_id,
                    "limit": limit,
                }
                if target_skill_id:
                    params["target_skill_id"] = target_skill_id
                claimed_rows = (await session.execute(claim_sql, params)).all()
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
                            SkillEmbeddingStatus.locked_until.is_(None),
                            SkillEmbeddingStatus.locked_until < now,
                        ),
                    )
                    .order_by(SkillEmbeddingStatus.requested_at.asc(), SkillEmbeddingStatus.skill_id.asc())
                    .limit(limit)
                )
                if target_skill_id:
                    stmt = stmt.where(SkillEmbeddingStatus.skill_id == target_skill_id)
                candidates = (await session.execute(stmt)).scalars().all()
                claimed_rows = []
                for st in candidates:
                    st.locked_until = lease_until
                    st.locked_by = self.run_id
                    claimed_rows.append(
                        (st.skill_id, st.embedding_model, st.model_revision, st.expected_text_hash)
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

            items: list[ClaimedSkillItem] = []
            for r in claimed_rows:
                sid = r[0]
                sk = skills_by_id.get(sid)
                if sk is None:
                    continue
                expected_hash = r[3] or compute_text_hash(
                    construct_embedding_text(sk.preferred_name, sk.description)
                )
                items.append(
                    ClaimedSkillItem(
                        skill_id=sid,
                        embedding_model=r[1],
                        model_revision=r[2],
                        expected_text_hash=expected_hash,
                        preferred_name=sk.preferred_name,
                        description=sk.description,
                    )
                )
            return items

    async def _persist_success_cas(
        self,
        item: ClaimedSkillItem,
        vector: list[float],
    ) -> bool:
        """Atomically persist embedding and READY status iff lock, hash, revision, and ACTIVE status match."""
        now = datetime.now(timezone.utc)
        active_rev = self.settings.embedding_revision

        async with self.session_factory() as session:
            st_stmt = select(SkillEmbeddingStatus).where(
                SkillEmbeddingStatus.skill_id == item.skill_id,
                SkillEmbeddingStatus.embedding_model == item.embedding_model,
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                st_stmt = st_stmt.with_for_update()

            st = (await session.execute(st_stmt)).scalar_one_or_none()
            skill = await session.get(Skill, item.skill_id)
            if st is None or st.locked_by != self.run_id:
                return False

            cas_valid = (
                skill is not None
                and skill.status == "ACTIVE"
                and st.expected_text_hash == item.expected_text_hash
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
                        "skill_id": item.skill_id,
                        "embedding_model": item.embedding_model,
                        "model_revision": active_rev,
                        "text_hash": item.expected_text_hash,
                        "vec": vec_lit,
                        "now": now,
                    },
                )
            else:
                emb = await session.get(SkillEmbedding, (item.skill_id, item.embedding_model))
                if emb is None:
                    emb = SkillEmbedding(
                        skill_id=item.skill_id,
                        embedding_model=item.embedding_model,
                        model_revision=active_rev,
                        embedding_dimension=EXPECTED_EMBEDDING_DIMENSION,
                        embedding_text_hash=item.expected_text_hash,
                        embedding=vector,
                        generated_at=now,
                    )
                    session.add(emb)
                else:
                    emb.model_revision = active_rev
                    emb.embedding_dimension = EXPECTED_EMBEDDING_DIMENSION
                    emb.embedding_text_hash = item.expected_text_hash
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

    async def _record_skill_failure(
        self,
        item: ClaimedSkillItem,
        error_message: str | Exception,
    ) -> None:
        """Record an individual skill failure and mark it FAILED without stopping the batch."""
        now = datetime.now(timezone.utc)
        clean_err = sanitize_error_message(error_message)

        async with self.session_factory() as session:
            st_stmt = select(SkillEmbeddingStatus).where(
                SkillEmbeddingStatus.skill_id == item.skill_id,
                SkillEmbeddingStatus.embedding_model == item.embedding_model,
            )
            bind = session.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                st_stmt = st_stmt.with_for_update()

            st = (await session.execute(st_stmt)).scalar_one_or_none()
            if st is None or st.locked_by != self.run_id:
                return

            if st.expected_text_hash != item.expected_text_hash or st.sync_status not in ("PENDING", "STALE"):
                st.locked_until = None
                st.locked_by = None
                await session.commit()
                return

            st.sync_status = "FAILED"
            st.retry_count = int(st.retry_count or 0) + 1
            st.next_retry_at = None
            st.last_error = clean_err
            st.locked_until = None
            st.locked_by = None
            st.requested_at = now
            await session.commit()

    async def _release_if_superseded(self, item: ClaimedSkillItem) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(SkillEmbeddingStatus)
                .where(
                    SkillEmbeddingStatus.skill_id == item.skill_id,
                    SkillEmbeddingStatus.embedding_model == item.embedding_model,
                    SkillEmbeddingStatus.locked_by == self.run_id,
                )
                .values(locked_until=None, locked_by=None)
            )
            await session.commit()

    async def run_job(
        self,
        job_id: uuid.UUID,
        *,
        target_skill_id: str | None = None,
    ) -> None:
        """Execute a persisted manual embedding generation job to completion."""
        now = datetime.now(timezone.utc)
        async with self.session_factory() as session:
            job = await session.get(SkillEmbeddingJob, job_id)
            if job is None or job.status not in ("QUEUED", "RUNNING"):
                return
            job.status = "RUNNING"
            job.started_at = job.started_at or now
            job.updated_at = now
            batch_size = job.batch_size
            await session.commit()

        processed_total = 0
        success_total = 0
        failed_total = 0

        try:
            try:
                model = self._get_model()
            except Exception as exc:  # noqa: BLE001
                err_msg = f"Failed to load embedding model: {sanitize_error_message(exc)}"
                logger.exception("Embedding model load failed for job %s", job_id)
                await self._mark_job_failed(job_id, err_msg, processed_total, success_total, failed_total)
                return

            while True:
                items = await self.claim_due_skills(
                    batch_size=batch_size,
                    target_skill_id=target_skill_id,
                )
                if not items:
                    break

                valid_items: list[ClaimedSkillItem] = []
                texts: list[str] = []
                batch_processed = 0
                batch_success = 0
                batch_failed = 0

                for item in items:
                    txt = construct_embedding_text(item.preferred_name, item.description)
                    if not txt:
                        await self._record_skill_failure(item, "Canonical skill has empty embedding input text")
                        batch_processed += 1
                        batch_failed += 1
                        continue
                    if compute_text_hash(txt) != item.expected_text_hash:
                        await self._release_if_superseded(item)
                        batch_processed += 1
                        continue
                    valid_items.append(item)
                    texts.append(txt)

                if valid_items:
                    raw_vectors: Any = None
                    encode_error: Exception | None = None
                    timed_out = False
                    try:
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

                    if encode_error is not None:
                        err_msg = (
                            f"Inference timed out after {self.settings.embedding_inference_timeout_seconds}s"
                            if timed_out
                            else f"Embedding inference failed: {sanitize_error_message(encode_error)}"
                        )
                        for item in valid_items:
                            await self._record_skill_failure(item, err_msg)
                            batch_processed += 1
                            batch_failed += 1
                    else:
                        for item, raw_vec in zip(valid_items, raw_vectors):
                            try:
                                clean_vec = validate_embedding_vector(raw_vec, EXPECTED_EMBEDDING_DIMENSION)
                            except NonRetryableEmbeddingError as val_err:
                                await self._record_skill_failure(item, val_err)
                                batch_processed += 1
                                batch_failed += 1
                                continue

                            try:
                                persisted = await self._persist_success_cas(item, clean_vec)
                                batch_processed += 1
                                if persisted:
                                    batch_success += 1
                            except Exception as db_err:  # noqa: BLE001
                                logger.warning("CAS persistence failed for %s: %s", item.skill_id, db_err)
                                await self._record_skill_failure(item, f"Persistence error: {db_err}")
                                batch_processed += 1
                                batch_failed += 1

                processed_total += batch_processed
                success_total += batch_success
                failed_total += batch_failed

                await self._update_job_progress(
                    job_id,
                    processed_count=processed_total,
                    success_count=success_total,
                    failed_count=failed_total,
                )

                if target_skill_id is not None:
                    break

            done_at = datetime.now(timezone.utc)
            final_status = "PARTIAL" if failed_total > 0 else "COMPLETED"
            async with self.session_factory() as session:
                job = await session.get(SkillEmbeddingJob, job_id)
                if job is not None:
                    job.status = final_status
                    job.processed_count = processed_total
                    job.success_count = success_total
                    job.failed_count = failed_total
                    job.completed_at = done_at
                    job.updated_at = done_at
                    if failed_total > 0:
                        job.error_summary = f"{failed_total} skill(s) failed during embedding generation."
                    await session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Embedding batch job %s failed unexpectedly", job_id)
            await self._mark_job_failed(
                job_id,
                sanitize_error_message(exc),
                processed_total,
                success_total,
                failed_total,
            )

    async def _update_job_progress(
        self,
        job_id: uuid.UUID,
        *,
        processed_count: int,
        success_count: int,
        failed_count: int,
    ) -> None:
        now = datetime.now(timezone.utc)
        async with self.session_factory() as session:
            await session.execute(
                update(SkillEmbeddingJob)
                .where(SkillEmbeddingJob.job_id == job_id)
                .values(
                    processed_count=processed_count,
                    success_count=success_count,
                    failed_count=failed_count,
                    updated_at=now,
                )
            )
            await session.commit()

    async def _mark_job_failed(
        self,
        job_id: uuid.UUID,
        error_summary: str,
        processed_count: int,
        success_count: int,
        failed_count: int,
    ) -> None:
        now = datetime.now(timezone.utc)
        async with self.session_factory() as session:
            job = await session.get(SkillEmbeddingJob, job_id)
            if job is not None:
                job.status = "FAILED"
                job.error_summary = sanitize_error_message(error_summary)
                job.processed_count = processed_count
                job.success_count = success_count
                job.failed_count = failed_count
                job.completed_at = now
                job.updated_at = now
                await session.commit()
