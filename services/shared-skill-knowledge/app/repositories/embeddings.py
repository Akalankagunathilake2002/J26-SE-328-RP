from datetime import datetime, timezone
from typing import Sequence
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus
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

    async def upsert(
        self,
        skill_id: str,
        embedding_model: str,
        embedding_text_hash: str,
        embedding: list[float],
    ) -> SkillEmbedding:
        now = datetime.now(timezone.utc)
        existing = await self.get_one(skill_id, embedding_model)
        status_row = await self.session.get(SkillEmbeddingStatus, skill_id)
        if status_row is None:
            status_row = SkillEmbeddingStatus(
                skill_id=skill_id,
                embedding_model=embedding_model,
                sync_status="READY",
                expected_text_hash=embedding_text_hash,
                last_error=None,
                requested_at=now,
                synced_at=now,
            )
        else:
            status_row.embedding_model = embedding_model
            status_row.sync_status = "READY"
            status_row.expected_text_hash = embedding_text_hash
            status_row.last_error = None
            status_row.synced_at = now

        if existing:
            existing.embedding_dimension = 384
            existing.embedding_text_hash = embedding_text_hash
            existing.embedding = embedding
            existing.generated_at = now
            await commit_or_conflict(self.session, existing, status_row, refresh_targets=(existing,))
            return existing

        record = SkillEmbedding(
            skill_id=skill_id,
            embedding_model=embedding_model,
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
        count = 0
        for row in rows:
            await delete_and_commit(self.session, row)
            count += 1
        if count > 0:
            remaining = await self.get_by_skill_id(skill_id)
            if not remaining:
                status_row = await self.session.get(SkillEmbeddingStatus, skill_id)
                if status_row is not None:
                    status_row.sync_status = reset_status
                    status_row.synced_at = None
                    status_row.requested_at = datetime.now(timezone.utc)
                    await commit_or_conflict(self.session, status_row)
        return count
