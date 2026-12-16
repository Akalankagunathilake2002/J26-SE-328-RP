import uuid
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_candidate_analysis_service, require_admin
from app.schemas.candidate_analyses import (
    CandidateAnalysisHistoryOut,
    CandidateAnalysisOut,
    CandidateBatchAnalyzeRequest,
    CandidateBatchAnalyzeResponse,
)
from app.services.candidate_analyses import CandidateEntityAnalysisService

router = APIRouter(prefix="/candidates/entities", tags=["candidate-analyses"])


@router.post(
    "/analyze-batch",
    response_model=CandidateBatchAnalyzeResponse,
    summary="Run sequential advisory AI analysis on up to 5 pending candidate entities (admin only)",
)
async def analyze_candidate_entities_batch(
    request: CandidateBatchAnalyzeRequest,
    service: CandidateEntityAnalysisService = Depends(get_candidate_analysis_service),
    _=Depends(require_admin),
):
    return await service.analyze_batch(request.candidate_entity_ids)


@router.get(
    "/{candidate_entity_id}/analyses",
    response_model=CandidateAnalysisHistoryOut,
    summary="List advisory AI analysis history for a candidate entity (admin only)",
)
async def list_candidate_entity_analyses(
    candidate_entity_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: CandidateEntityAnalysisService = Depends(get_candidate_analysis_service),
    _=Depends(require_admin),
):
    return await service.get_analysis_history(candidate_entity_id, limit=limit, offset=offset)


@router.get(
    "/{candidate_entity_id}/analyses/latest",
    response_model=CandidateAnalysisOut,
    summary="Get the latest advisory AI analysis for a candidate entity (admin only)",
)
async def get_latest_candidate_entity_analysis(
    candidate_entity_id: uuid.UUID,
    service: CandidateEntityAnalysisService = Depends(get_candidate_analysis_service),
    _=Depends(require_admin),
):
    return await service.get_latest_analysis(candidate_entity_id)
