from datetime import datetime, timezone
from typing import Sequence
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.core.text import compute_skill_embedding_hash
from app.models.core import Skill
from app.models.embeddings import SkillEmbedding, SkillEmbeddingJob, SkillEmbeddingStatus
from app.repositories.base import commit_or_conflict, delete_and_commit


class SkillEmbeddingRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
        skill_id: str | None = None,
        embedding_model: str | None = None,
    ) -> Sequence[SkillEmbedding]:
        stmt = select(SkillEmbedding)
        if skill_id:
            stmt = stmt.where(SkillEmbedding.skill_id == skill_id)
        if embedding_model:
            stmt = stmt.where(SkillEmbedding.embedding_model == embedding_model)
        stmt = stmt.order_by(SkillEmbedding.skill_id, SkillEmbedding.embedding_model).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_skill_id(
        self, skill_id: str, embedding_model: str | None = None
    ) -> Sequence[SkillEmbedding]:
        stmt = select(SkillEmbedding).where(SkillEmbedding.skill_id == skill_id)
        if embedding_model:
            stmt = stmt.where(SkillEmbedding.embedding_model == embedding_model)
        stmt = stmt.order_by(SkillEmbedding.embedding_model)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_one(self, skill_id: str, embedding_model: str) -> SkillEmbedding | None:
        return await self.session.get(SkillEmbedding, (skill_id, embedding_model))

    async def list_sync_statuses(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        sync_status: str | None = None,
        skill_id: str | None = None,
    ) -> Sequence[SkillEmbeddingStatus]:
        stmt = select(SkillEmbeddingStatus)
        if sync_status:
            stmt = stmt.where(SkillEmbeddingStatus.sync_status == sync_status)
        if skill_id:
            stmt = stmt.where(SkillEmbeddingStatus.skill_id == skill_id)
        stmt = stmt.order_by(SkillEmbeddingStatus.skill_id).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_lifecycle_summary(self, *, embedding_model: str, model_revision: str) -> dict:
        total_active_skills = int(
            (
                await self.session.execute(
                    select(func.count(Skill.skill_id)).where(Skill.status == "ACTIVE")
                )
            ).scalar_one()
        )
        counts_rows = (
            await self.session.execute(
                select(SkillEmbeddingStatus.sync_status, func.count(SkillEmbeddingStatus.skill_id))
                .where(SkillEmbeddingStatus.embedding_model == embedding_model)
                .group_by(SkillEmbeddingStatus.sync_status)
            )
        ).all()
        counts = {status: int(cnt) for status, cnt in counts_rows}

        active_with_status = int(
            (
                await self.session.execute(
                    select(func.count(Skill.skill_id))
                    .join(
                        SkillEmbeddingStatus,
                        (SkillEmbeddingStatus.skill_id == Skill.skill_id)
                        & (SkillEmbeddingStatus.embedding_model == embedding_model),
                    )
                    .where(Skill.status == "ACTIVE")
                )
            ).scalar_one()
        )
        missing_status_count = max(0, total_active_skills - active_with_status)

        last_synced_at = (
            await self.session.execute(
                select(func.max(SkillEmbeddingStatus.synced_at)).where(
                    SkillEmbeddingStatus.embedding_model == embedding_model
                )
            )
        ).scalar_one()
        last_failure_at = (
            await self.session.execute(
                select(func.max(SkillEmbeddingStatus.requested_at)).where(
                    SkillEmbeddingStatus.embedding_model == embedding_model,
                    (SkillEmbeddingStatus.sync_status == "FAILED")
                    | (SkillEmbeddingStatus.last_error.is_not(None)),
                )
            )
        ).scalar_one()

        return {
            "embedding_model": embedding_model,
            "model_revision": model_revision,
            "embedding_dimension": 384,
            "total_active_skills": total_active_skills,
            "ready_count": counts.get("READY", 0),
            "pending_count": counts.get("PENDING", 0),
            "stale_count": counts.get("STALE", 0),
            "failed_count": counts.get("FAILED", 0),
            "not_required_count": counts.get("NOT_REQUIRED", 0),
            "missing_status_count": missing_status_count,
            "last_synced_at": last_synced_at,
            "last_failure_at": last_failure_at,
        }

    async def get_active_job(self, *, embedding_model: str) -> SkillEmbeddingJob | None:
        stmt = (
            select(SkillEmbeddingJob)
            .where(
                SkillEmbeddingJob.embedding_model == embedding_model,
                SkillEmbeddingJob.status.in_(("QUEUED", "RUNNING")),
            )
            .order_by(SkillEmbeddingJob.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_job(self, *, embedding_model: str) -> SkillEmbeddingJob | None:
        stmt = (
            select(SkillEmbeddingJob)
            .where(SkillEmbeddingJob.embedding_model == embedding_model)
            .order_by(SkillEmbeddingJob.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_job_by_id(self, job_id: uuid.UUID) -> SkillEmbeddingJob | None:
        return await self.session.get(SkillEmbeddingJob, job_id)

    async def count_eligible_pending_stale(self, *, embedding_model: str) -> int:
        stmt = (
            select(func.count(SkillEmbeddingStatus.skill_id))
            .join(Skill, Skill.skill_id == SkillEmbeddingStatus.skill_id)
            .where(
                SkillEmbeddingStatus.embedding_model == embedding_model,
                Skill.status == "ACTIVE",
                SkillEmbeddingStatus.sync_status.in_(("PENDING", "STALE")),
            )
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def list_failed_details(
        self,
        *,
        embedding_model: str,
        limit: int = 20,
        offset: int = 0,
        skill_id: str | None = None,
    ) -> tuple[list[dict], int]:
        base_where = [
            SkillEmbeddingStatus.embedding_model == embedding_model,
            SkillEmbeddingStatus.sync_status == "FAILED",
        ]
        if skill_id:
            base_where.append(SkillEmbeddingStatus.skill_id == skill_id)

        total_count = int(
            (
                await self.session.execute(
                    select(func.count(SkillEmbeddingStatus.skill_id))
                    .join(Skill, Skill.skill_id == SkillEmbeddingStatus.skill_id)
                    .where(*base_where)
                )
            ).scalar_one()
        )

        rows = (
            await self.session.execute(
                select(SkillEmbeddingStatus, Skill.preferred_name)
                .join(Skill, Skill.skill_id == SkillEmbeddingStatus.skill_id)
                .where(*base_where)
                .order_by(SkillEmbeddingStatus.requested_at.desc(), SkillEmbeddingStatus.skill_id.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()

        items = [
            {
                "skill_id": st.skill_id,
                "skill_name": preferred_name,
                "sync_status": st.sync_status,
                "embedding_model": st.embedding_model,
                "model_revision": st.model_revision,
                "retry_count": int(st.retry_count or 0),
                "last_error": st.last_error,
                "requested_at": st.requested_at,
                "synced_at": st.synced_at,
            }
            for st, preferred_name in rows
        ]
        return items, total_count

    async def requeue_skill(
        self,
        skill: Skill,
        *,
        embedding_model: str,
        model_revision: str,
    ) -> SkillEmbeddingStatus:
        now = datetime.now(timezone.utc)
        expected_hash = compute_skill_embedding_hash(skill.preferred_name, skill.description)
        has_emb = (await self.get_one(skill.skill_id, embedding_model)) is not None
        next_status = "STALE" if has_emb else "PENDING"

        status_row = await self.session.get(SkillEmbeddingStatus, (skill.skill_id, embedding_model))
        if status_row is None:
            status_row = SkillEmbeddingStatus(
                skill_id=skill.skill_id,
                embedding_model=embedding_model,
                model_revision=model_revision,
                sync_status=next_status,
                expected_text_hash=expected_hash,
                retry_count=0,
                next_retry_at=None,
                locked_until=None,
                locked_by=None,
                last_error=None,
                requested_at=now,
            )
        else:
            status_row.model_revision = model_revision
            status_row.sync_status = next_status
            status_row.expected_text_hash = expected_hash
            status_row.retry_count = 0
            status_row.next_retry_at = None
            status_row.locked_until = None
            status_row.locked_by = None
            status_row.last_error = None
            status_row.requested_at = now
        await commit_or_conflict(self.session, status_row, refresh_targets=(status_row,))
        return status_row

    async def requeue_failed(
        self,
        *,
        embedding_model: str,
        model_revision: str,
    ) -> list[str]:
        now = datetime.now(timezone.utc)
        rows = (
            await self.session.execute(
                select(SkillEmbeddingStatus, Skill)
                .join(Skill, Skill.skill_id == SkillEmbeddingStatus.skill_id)
                .where(
                    SkillEmbeddingStatus.embedding_model == embedding_model,
                    SkillEmbeddingStatus.sync_status == "FAILED",
                    Skill.status == "ACTIVE",
                )
            )
        ).all()
        if not rows:
            return []

        requeued_ids: list[str] = []
        objs: list[object] = []
        for st, sk in rows:
            has_emb = (await self.get_one(sk.skill_id, embedding_model)) is not None
            st.model_revision = model_revision
            st.sync_status = "STALE" if has_emb else "PENDING"
            st.expected_text_hash = compute_skill_embedding_hash(sk.preferred_name, sk.description)
            st.retry_count = 0
            st.next_retry_at = None
            st.locked_until = None
            st.locked_by = None
            st.last_error = None
            st.requested_at = now
            objs.append(st)
            requeued_ids.append(sk.skill_id)

        await commit_or_conflict(self.session, *objs)
        return requeued_ids

    async def upsert(
        self,
        skill_id: str,
        embedding_model: str,
        embedding_text_hash: str,
        embedding: list[float],
        model_revision: str | None = None,
    ) -> SkillEmbedding:
        now = datetime.now(timezone.utc)
        effective_revision = model_revision or get_settings().embedding_revision
        existing = await self.get_one(skill_id, embedding_model)
        status_row = await self.session.get(SkillEmbeddingStatus, (skill_id, embedding_model))
        if status_row is None:
            status_row = SkillEmbeddingStatus(
                skill_id=skill_id,
                embedding_model=embedding_model,
                model_revision=effective_revision,
                sync_status="READY",
                expected_text_hash=embedding_text_hash,
                retry_count=0,
                next_retry_at=None,
                locked_until=None,
                locked_by=None,
                last_error=None,
                requested_at=now,
                synced_at=now,
            )
        else:
            status_row.model_revision = effective_revision
            status_row.sync_status = "READY"
            status_row.expected_text_hash = embedding_text_hash
            status_row.retry_count = 0
            status_row.next_retry_at = None
            status_row.locked_until = None
            status_row.locked_by = None
            status_row.last_error = None
            status_row.synced_at = now

        if existing:
            existing.model_revision = effective_revision
            existing.embedding_dimension = 384
            existing.embedding_text_hash = embedding_text_hash
            existing.embedding = embedding
            existing.generated_at = now
            await commit_or_conflict(self.session, existing, status_row, refresh_targets=(existing,))
            return existing

        record = SkillEmbedding(
            skill_id=skill_id,
            embedding_model=embedding_model,
            model_revision=effective_revision,
            embedding_dimension=384,
            embedding_text_hash=embedding_text_hash,
            embedding=embedding,
            generated_at=now,
        )
        await commit_or_conflict(self.session, record, status_row, refresh_targets=(record,))
        return record

    async def delete_by_skill_id(
        self,
        skill_id: str,
        embedding_model: str | None = None,
        *,
        reset_status: str = "PENDING",
    ) -> int:
        rows = await self.get_by_skill_id(skill_id, embedding_model=embedding_model)
        deleted_models = [row.embedding_model for row in rows]
        count = 0
        for row in rows:
            await delete_and_commit(self.session, row)
            count += 1
        if count > 0:
            now = datetime.now(timezone.utc)
            for mod in deleted_models:
                status_row = await self.session.get(SkillEmbeddingStatus, (skill_id, mod))
                if status_row is not None:
                    status_row.sync_status = reset_status
                    status_row.synced_at = None
                    status_row.retry_count = 0
                    status_row.next_retry_at = None
                    status_row.locked_until = None
                    status_row.locked_by = None
                    status_row.last_error = None
                    status_row.requested_at = now
                    await commit_or_conflict(self.session, status_row)
        return count
