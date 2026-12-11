from datetime import datetime
import uuid
from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import (
    get_candidate_service,
    require_admin,
    require_hr_admin_or_service,
)
from app.core.security import Principal
from app.schemas.candidates import (
    CandidateBatchStatusRequest,
    CandidateBatchStatusResponse,
    CandidateEntityCreate,
    CandidateEntityOut,
    CandidateEntityReview,
    CandidateEntityType,
    CandidateMergeAsAliasRequest,
    CandidateMergeAsAliasResponse,
    CandidateQuarantineRequest,
    CandidateResolutionOutcome,
    CandidateReviewStatus,
    CandidateServiceReadOut,
)
from app.services.candidates import CandidateService

router = APIRouter(prefix="/candidates", tags=["candidates"])


@router.post(
    "/entities",
    response_model=CandidateEntityOut,
    status_code=status.HTTP_201_CREATED,
    summary="Submit candidate entity",
)
async def submit_candidate_entity(
    data: CandidateEntityCreate,
    service: CandidateService = Depends(get_candidate_service),
    caller: Principal | None = Depends(require_hr_admin_or_service),
):
    return await service.create_candidate(data, caller=caller)


@router.get(
    "/entities",
    response_model=None,
    responses={200: {"model": list[CandidateEntityOut] | list[CandidateServiceReadOut]}},
    summary="List candidate entities",
)
async def list_candidate_entities(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    entity_type: CandidateEntityType | None = None,
    review_status: CandidateReviewStatus | None = None,
    resolution_outcome: CandidateResolutionOutcome | None = None,
    source_component: str | None = None,
    search: str | None = None,
    reviewed_after: datetime | None = None,
    service: CandidateService = Depends(get_candidate_service),
    caller: Principal | None = Depends(require_hr_admin_or_service),
):
    return await service.list_candidates(
        is_service=(caller is None),
        limit=limit,
        offset=offset,
        entity_type=entity_type,
        review_status=review_status,
        resolution_outcome=resolution_outcome,
        source_component=source_component,
        search=search,
        reviewed_after=reviewed_after,
    )


@router.post(
    "/entities/status",
    response_model=CandidateBatchStatusResponse,
    summary="Batch lookup candidate entity resolution status",
)
async def batch_candidate_entity_status(
    request: CandidateBatchStatusRequest,
    service: CandidateService = Depends(get_candidate_service),
    _=Depends(require_hr_admin_or_service),
):
    return await service.get_batch_status(request)


@router.get(
    "/entities/{candidate_entity_id}",
    response_model=None,
    responses={200: {"model": CandidateEntityOut | CandidateServiceReadOut}},
    summary="Get candidate entity by ID",
)
async def get_candidate_entity(
    candidate_entity_id: uuid.UUID,
    service: CandidateService = Depends(get_candidate_service),
    caller: Principal | None = Depends(require_hr_admin_or_service),
):
    return await service.get_candidate(candidate_entity_id, is_service=(caller is None))


@router.patch(
    "/entities/{candidate_entity_id}/review",
    response_model=CandidateEntityOut,
    summary="Review candidate entity (APPROVE_NEW, MAP_EXISTING, REJECT)",
)
async def review_candidate_entity(
    candidate_entity_id: uuid.UUID,
    review_data: CandidateEntityReview,
    service: CandidateService = Depends(get_candidate_service),
    reviewer: Principal = Depends(require_admin),
):
    return await service.review_candidate(
        candidate_entity_id,
        review_data,
        reviewer_id=reviewer.user_id,
    )


@router.post(
    "/entities/{candidate_entity_id}/merge-as-alias",
    response_model=CandidateMergeAsAliasResponse,
    summary="Merge a candidate into an existing canonical concept as an alias",
)
async def merge_candidate_as_alias(
    candidate_entity_id: uuid.UUID,
    data: CandidateMergeAsAliasRequest,
    service: CandidateService = Depends(get_candidate_service),
    admin: Principal = Depends(require_admin),
):
    return await service.merge_candidate_as_alias(
        candidate_entity_id,
        data,
        reviewer_id=admin.user_id,
    )


@router.post(
    "/entities/{candidate_entity_id}/quarantine",
    response_model=CandidateEntityOut,
    summary="Quarantine a test or noisy candidate so it cannot be promoted",
)
async def quarantine_candidate_entity(
    candidate_entity_id: uuid.UUID,
    data: CandidateQuarantineRequest,
    service: CandidateService = Depends(get_candidate_service),
    _=Depends(require_admin),
):
    return await service.quarantine_candidate(candidate_entity_id, data)
