import asyncio
from datetime import datetime, timezone
from typing import Sequence
import uuid

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config.settings import get_settings
from app.core.exceptions import StructuredHTTPException
from app.core.text import compute_skill_embedding_hash
from app.models.embeddings import SkillEmbedding, SkillEmbeddingJob, SkillEmbeddingStatus
from app.repositories.base import ConflictError
from app.repositories.core import SkillRepository
from app.repositories.embeddings import SkillEmbeddingRepository
from app.schemas.embeddings import (
    SkillEmbeddingFailureOut,
    SkillEmbeddingJobOut,
    SkillEmbeddingLifecycleSummaryOut,
    SkillEmbeddingRegenerateOut,
    SkillEmbeddingUpsert,
)
from app.services.embedding_generation import (
    EmbeddingBatchRunner,
    EmbeddingModelProtocol,
    MISSING_EMBEDDING_DEPENDENCY_DETAIL,
    has_active_inprocess_task,
    is_embedding_generation_available,
    register_background_task,
)


class EmbeddingService:
    def __init__(
        self,
        embedding_repo: SkillEmbeddingRepository,
        skill_repo: SkillRepository,
        *,
        model: EmbeddingModelProtocol | None = None,
    ):
        self.embedding_repo = embedding_repo
        self.skill_repo = skill_repo
        self._model = model

    def _session_factory(self) -> async_sessionmaker[AsyncSession]:
        bind = self.embedding_repo.session.get_bind()
        async_engine = bind if isinstance(bind, AsyncEngine) else AsyncEngine(bind)
        return async_sessionmaker(async_engine, expire_on_commit=False)

    def _make_runner(self) -> EmbeddingBatchRunner:
        return EmbeddingBatchRunner(
            self._session_factory(),
            settings=get_settings(),
            model=self._model,
        )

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

    async def list_failed_details(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        skill_id: str | None = None,
    ) -> tuple[list[SkillEmbeddingFailureOut], int]:
        settings = get_settings()
        rows, total = await self.embedding_repo.list_failed_details(
            embedding_model=settings.embedding_model,
            limit=limit,
            offset=offset,
            skill_id=skill_id,
        )
        return [SkillEmbeddingFailureOut(**row) for row in rows], total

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
        runner = self._make_runner()
        if not has_active_inprocess_task():
            recovered = await runner.recover_abandoned_jobs(self.embedding_repo.session, stale_only=True)
            if recovered:
                await self.embedding_repo.session.commit()

        summary = await self.embedding_repo.get_lifecycle_summary(
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )
        latest_job = await self.embedding_repo.get_latest_job(embedding_model=settings.embedding_model)
        summary["latest_job"] = SkillEmbeddingJobOut.model_validate(latest_job) if latest_job else None
        return SkillEmbeddingLifecycleSummaryOut(**summary)

    async def get_latest_job(self) -> SkillEmbeddingJobOut | None:
        settings = get_settings()
        runner = self._make_runner()
        if not has_active_inprocess_task():
            recovered = await runner.recover_abandoned_jobs(self.embedding_repo.session, stale_only=True)
            if recovered:
                await self.embedding_repo.session.commit()
        job = await self.embedding_repo.get_latest_job(embedding_model=settings.embedding_model)
        return SkillEmbeddingJobOut.model_validate(job) if job else None

    async def get_job(self, job_id: uuid.UUID) -> SkillEmbeddingJobOut:
        job = await self.embedding_repo.get_job_by_id(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Embedding generation job '{job_id}' not found")
        return SkillEmbeddingJobOut.model_validate(job)

    async def _ensure_no_active_job(self, runner: EmbeddingBatchRunner) -> None:
        settings = get_settings()
        if not has_active_inprocess_task():
            recovered = await runner.recover_abandoned_jobs(self.embedding_repo.session, stale_only=True)
            if recovered:
                await self.embedding_repo.session.commit()

        active_job = await self.embedding_repo.get_active_job(embedding_model=settings.embedding_model)
        if active_job is not None:
            raise StructuredHTTPException(
                status_code=409,
                detail="An embedding generation job is already in progress.",
                extra={
                    "active_job_id": str(active_job.job_id),
                    "active_status": active_job.status,
                },
            )

    async def _create_and_launch_job(
        self,
        runner: EmbeddingBatchRunner,
        *,
        trigger_type: str,
        total_eligible: int,
        triggered_by: uuid.UUID | None,
        target_skill_id: str | None = None,
    ) -> SkillEmbeddingJobOut:
        if runner._model is None and not is_embedding_generation_available():
            raise HTTPException(
                status_code=503,
                detail=MISSING_EMBEDDING_DEPENDENCY_DETAIL,
            )
        settings = get_settings()
        now = datetime.now(timezone.utc)
        job = SkillEmbeddingJob(
            job_id=uuid.uuid4(),
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
            trigger_type=trigger_type,
            status="QUEUED",
            batch_size=settings.embedding_batch_size,
            total_eligible=total_eligible,
            processed_count=0,
            success_count=0,
            failed_count=0,
            triggered_by=triggered_by,
            created_at=now,
            updated_at=now,
        )
        self.embedding_repo.session.add(job)
        try:
            await self.embedding_repo.session.commit()
            await self.embedding_repo.session.refresh(job)
        except IntegrityError as exc:
            await self.embedding_repo.session.rollback()
            active_job = await self.embedding_repo.get_active_job(embedding_model=settings.embedding_model)
            raise StructuredHTTPException(
                status_code=409,
                detail="An embedding generation job is already in progress.",
                extra={
                    "active_job_id": str(active_job.job_id) if active_job else None,
                    "active_status": active_job.status if active_job else "RUNNING",
                },
            ) from exc

        task = asyncio.create_task(runner.run_job(job.job_id, target_skill_id=target_skill_id))
        register_background_task(task)
        return SkillEmbeddingJobOut.model_validate(job)

    async def start_generate_job(
        self, *, triggered_by: uuid.UUID | None = None
    ) -> SkillEmbeddingJobOut:
        settings = get_settings()
        runner = self._make_runner()
        await self._ensure_no_active_job(runner)

        reconciled = await runner.reconcile_model_revision(self.embedding_repo.session)
        if reconciled:
            await self.embedding_repo.session.commit()

        eligible_count = await self.embedding_repo.count_eligible_pending_stale(
            embedding_model=settings.embedding_model
        )
        if eligible_count == 0:
            raise HTTPException(
                status_code=409,
                detail="No eligible PENDING or STALE active skills require embedding generation.",
            )

        return await self._create_and_launch_job(
            runner,
            trigger_type="PENDING_STALE",
            total_eligible=eligible_count,
            triggered_by=triggered_by,
        )

    async def start_retry_failed_job(
        self, *, triggered_by: uuid.UUID | None = None
    ) -> SkillEmbeddingJobOut:
        settings = get_settings()
        runner = self._make_runner()
        await self._ensure_no_active_job(runner)

        requeued_ids = await self.embedding_repo.requeue_failed(
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )
        if not requeued_ids:
            raise HTTPException(
                status_code=409,
                detail="No eligible FAILED active skills are available to retry.",
            )

        return await self._create_and_launch_job(
            runner,
            trigger_type="RETRY_FAILED",
            total_eligible=len(requeued_ids),
            triggered_by=triggered_by,
        )

    async def retry_single_skill_job(
        self, skill_id: str, *, triggered_by: uuid.UUID | None = None
    ) -> SkillEmbeddingJobOut:
        settings = get_settings()
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        if skill.status != "ACTIVE":
            raise HTTPException(
                status_code=409,
                detail=f"Cannot retry embedding for non-ACTIVE skill '{skill_id}' (status: {skill.status})",
            )

        runner = self._make_runner()
        await self._ensure_no_active_job(runner)

        status_row = await self.embedding_repo.session.get(
            SkillEmbeddingStatus, (skill_id, settings.embedding_model)
        )
        if status_row is None or status_row.sync_status != "FAILED":
            current = status_row.sync_status if status_row else "MISSING"
            raise HTTPException(
                status_code=409,
                detail=f"Skill '{skill_id}' is not in FAILED status (current: {current}).",
            )

        await self.embedding_repo.requeue_skill(
            skill,
            embedding_model=settings.embedding_model,
            model_revision=settings.embedding_revision,
        )
        return await self._create_and_launch_job(
            runner,
            trigger_type="SINGLE_RETRY",
            total_eligible=1,
            triggered_by=triggered_by,
            target_skill_id=skill_id,
        )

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
