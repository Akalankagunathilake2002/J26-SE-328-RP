import uuid
from fastapi import APIRouter, Depends, Query, Response, status

from app.api.dependencies import (
    get_embedding_service,
    require_admin,
)
from app.core.security import Principal
from app.schemas.embeddings import (
    SkillEmbeddingFailureOut,
    SkillEmbeddingJobOut,
    SkillEmbeddingLifecycleSummaryOut,
    SkillEmbeddingOut,
    SkillEmbeddingRegenerateOut,
    SkillEmbeddingStatusOut,
    SkillEmbeddingSummaryOut,
    SkillEmbeddingUpsert,
)
from app.services.embeddings import EmbeddingService

router = APIRouter(prefix="/embeddings", tags=["embeddings"])


@router.get(
    "/skills/summary",
    response_model=SkillEmbeddingLifecycleSummaryOut,
    summary="Get embedding lifecycle summary counts and active model metadata (admin only)",
)
async def get_skill_embedding_summary(
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.get_lifecycle_summary()


@router.post(
    "/jobs/generate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SkillEmbeddingJobOut,
    summary="Start a manual batch job for PENDING and STALE active skill embeddings (admin only)",
)
async def start_embedding_generation_job(
    service: EmbeddingService = Depends(get_embedding_service),
    principal: Principal = Depends(require_admin),
):
    return await service.start_generate_job(triggered_by=principal.user_id)


@router.post(
    "/jobs/retry-failed",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SkillEmbeddingJobOut,
    summary="Retry all eligible FAILED active skill embeddings in a manual batch job (admin only)",
)
async def start_retry_failed_embeddings_job(
    service: EmbeddingService = Depends(get_embedding_service),
    principal: Principal = Depends(require_admin),
):
    return await service.start_retry_failed_job(triggered_by=principal.user_id)


@router.get(
    "/jobs/latest",
    response_model=SkillEmbeddingJobOut | None,
    summary="Get the latest embedding generation job status and progress (admin only)",
)
async def get_latest_embedding_job(
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.get_latest_job()


@router.get(
    "/jobs/{job_id}",
    response_model=SkillEmbeddingJobOut,
    summary="Get a specific embedding generation job status and progress (admin only)",
)
async def get_embedding_job(
    job_id: uuid.UUID,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.get_job(job_id)


@router.post(
    "/skills/{skill_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SkillEmbeddingJobOut,
    summary="Retry embedding generation for a single FAILED active skill (admin only)",
)
async def retry_single_skill_embedding(
    skill_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    principal: Principal = Depends(require_admin),
):
    return await service.retry_single_skill_job(skill_id, triggered_by=principal.user_id)


@router.get(
    "/skills/failures",
    response_model=list[SkillEmbeddingFailureOut],
    summary="List paginated FAILED skill embedding records with sanitized errors (admin only)",
)
async def list_failed_skill_embeddings(
    response: Response,
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    skill_id: str | None = None,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    items, total = await service.list_failed_details(limit=limit, offset=offset, skill_id=skill_id)
    response.headers["X-Total-Count"] = str(total)
    return items


@router.post(
    "/skills/regenerate-failed",
    response_model=SkillEmbeddingRegenerateOut,
    summary="Requeue all FAILED active skill embeddings for worker regeneration (admin only)",
)
async def regenerate_failed_skill_embeddings(
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.regenerate_failed_embeddings()


@router.post(
    "/skills/{skill_id}/regenerate",
    response_model=SkillEmbeddingStatusOut,
    summary="Requeue a canonical skill for embedding regeneration (admin only)",
)
async def regenerate_skill_embedding(
    skill_id: str,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.regenerate_skill_embedding(skill_id)


@router.get(
    "/skills/status",
    response_model=list[SkillEmbeddingStatusOut],
    summary="List explicit skill embedding synchronization statuses (admin only)",
)
async def list_skill_embedding_statuses(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    sync_status: str | None = None,
    skill_id: str | None = None,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.list_sync_statuses(
        limit=limit,
        offset=offset,
        sync_status=sync_status,
        skill_id=skill_id,
    )


@router.get(
    "/skills",
    response_model=list[SkillEmbeddingOut] | list[SkillEmbeddingSummaryOut],
    summary="List stored skill embeddings (admin only)",
)
async def list_skill_embeddings(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    skill_id: str | None = None,
    embedding_model: str | None = None,
    include_vector: bool = False,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    rows = await service.list_embeddings(
        limit=limit,
        offset=offset,
        skill_id=skill_id,
        embedding_model=embedding_model,
    )
    if include_vector:
        return [SkillEmbeddingOut.model_validate(row) for row in rows]
    return [SkillEmbeddingSummaryOut.model_validate(row) for row in rows]


@router.get(
    "/skills/{skill_id}",
    response_model=list[SkillEmbeddingOut],
    summary="Get stored embeddings for a skill (admin only)",
)
async def get_skill_embeddings(
    skill_id: str,
    embedding_model: str | None = None,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.get_skill_embeddings(skill_id, embedding_model=embedding_model)


@router.put(
    "/skills/{skill_id}",
    response_model=SkillEmbeddingOut,
    summary="Upsert a precomputed 384-dim embedding for a skill (admin only)",
)
async def upsert_skill_embedding(
    skill_id: str,
    data: SkillEmbeddingUpsert,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    return await service.upsert_skill_embedding(skill_id, data)


@router.delete(
    "/skills/{skill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete stored embeddings for a skill (admin only)",
)
async def delete_skill_embeddings(
    skill_id: str,
    embedding_model: str | None = None,
    service: EmbeddingService = Depends(get_embedding_service),
    _=Depends(require_admin),
):
    await service.delete_skill_embeddings(skill_id, embedding_model=embedding_model)
