from typing import Sequence
from fastapi import HTTPException

from app.config.settings import get_settings
from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus
from app.repositories.base import ConflictError
from app.repositories.core import SkillRepository
from app.repositories.embeddings import SkillEmbeddingRepository
from app.schemas.embeddings import (
    SkillEmbeddingLifecycleSummaryOut,
    SkillEmbeddingRegenerateOut,
    SkillEmbeddingUpsert,
)


class EmbeddingService:
    def __init__(self, embedding_repo: SkillEmbeddingRepository, skill_repo: SkillRepository):
        self.embedding_repo = embedding_repo
        self.skill_repo = skill_repo

    async def list_embeddings(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        skill_id: str | None = None,
        embedding_model: str | None = None,
    ) -> Sequence[SkillEmbedding]:
        if skill_id is not None and not await self.skill_repo.get_by_id(skill_id):
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        return await self.embedding_repo.get_all(
            limit=limit, offset=offset, skill_id=skill_id, embedding_model=embedding_model
        )

    async def list_sync_statuses(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        sync_status: str | None = None,
        skill_id: str | None = None,
    ) -> Sequence[SkillEmbeddingStatus]:
        if skill_id is not None and not await self.skill_repo.get_by_id(skill_id):
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        return await self.embedding_repo.list_sync_statuses(
            limit=limit, offset=offset, sync_status=sync_status, skill_id=skill_id
        )

    async def get_skill_embeddings(
        self, skill_id: str, embedding_model: str | None = None
    ) -> Sequence[SkillEmbedding]:
        if not await self.skill_repo.get_by_id(skill_id):
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        rows = await self.embedding_repo.get_by_skill_id(skill_id, embedding_model=embedding_model)
        if not rows:
            raise HTTPException(status_code=404, detail=f"No embeddings found for skill '{skill_id}'")
        return rows

    async def upsert_skill_embedding(
        self, skill_id: str, data: SkillEmbeddingUpsert
    ) -> SkillEmbedding:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        if skill.status != "ACTIVE":
            raise HTTPException(
                status_code=409,
                detail=f"Embeddings can only be upserted for ACTIVE skills; '{skill_id}' is {skill.status}",
            )
        try:
            return await self.embedding_repo.upsert(
                skill_id=skill_id,
                embedding_model=data.embedding_model,
                embedding_text_hash=data.embedding_text_hash,
                embedding=data.embedding,
                model_revision=data.model_revision,
            )
        except ConflictError:
            raise HTTPException(status_code=409, detail="Embedding upsert conflicts with an existing record")

    async def delete_skill_embeddings(
        self, skill_id: str, embedding_model: str | None = None
    ) -> None:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        reset_status = "NOT_REQUIRED" if skill.status == "RETIRED" else "PENDING"
        deleted = await self.embedding_repo.delete_by_skill_id(
            skill_id, embedding_model=embedding_model, reset_status=reset_status
        )
        if deleted == 0:
            raise HTTPException(status_code=404, detail=f"No embeddings found for skill '{skill_id}'")

    async def get_lifecycle_summary(self) -> SkillEmbeddingLifecycleSummaryOut:
        settings = get_settings()
        summary = await self.embedding_repo.get_lifecycle_summary(
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )
        return SkillEmbeddingLifecycleSummaryOut(**summary)

    async def regenerate_skill_embedding(self, skill_id: str) -> SkillEmbeddingStatus:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        if skill.status != "ACTIVE":
            raise HTTPException(
                status_code=409,
                detail=f"Cannot regenerate embedding for non-ACTIVE skill '{skill_id}' (status: {skill.status})",
            )
        settings = get_settings()
        return await self.embedding_repo.requeue_skill(
            skill,
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )

    async def regenerate_failed_embeddings(self) -> SkillEmbeddingRegenerateOut:
        settings = get_settings()
        ids = await self.embedding_repo.requeue_failed(
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )
        return SkillEmbeddingRegenerateOut(requeued_count=len(ids), skill_ids=ids)
