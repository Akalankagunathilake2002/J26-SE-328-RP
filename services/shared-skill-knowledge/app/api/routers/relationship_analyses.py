import uuid
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_relationship_analysis_service, require_admin
from app.schemas.relationship_analyses import (
    CandidateRelationshipAnalysisHistoryOut,
    CandidateRelationshipAnalysisOut,
    CandidateRelationshipBatchAnalyzeRequest,
    CandidateRelationshipBatchAnalyzeResponse,
)
from app.services.relationship_analyses import CandidateRelationshipAnalysisService

router = APIRouter(prefix="/candidates/relationships", tags=["candidate-relationship-analyses"])


@router.post(
    "/analyze-batch",
    response_model=CandidateRelationshipBatchAnalyzeResponse,
    summary="Run sequential advisory AI analysis on pending candidate relationships (admin only)",
)
async def analyze_candidate_relationships_batch(
    request: CandidateRelationshipBatchAnalyzeRequest,
    service: CandidateRelationshipAnalysisService = Depends(get_relationship_analysis_service),
    _=Depends(require_admin),
):
    return await service.analyze_batch(request.candidate_relationship_ids)


@router.get(
    "/{candidate_id}/analyses",
    response_model=CandidateRelationshipAnalysisHistoryOut,
    summary="List advisory AI analysis history for a candidate relationship (admin only)",
)
async def list_candidate_relationship_analyses(
    candidate_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: CandidateRelationshipAnalysisService = Depends(get_relationship_analysis_service),
    _=Depends(require_admin),
):
    return await service.get_analysis_history(candidate_id, limit=limit, offset=offset)


@router.get(
    "/{candidate_id}/analyses/latest",
    response_model=CandidateRelationshipAnalysisOut,
    summary="Get the latest advisory AI analysis for a candidate relationship (admin only)",
)
async def get_latest_candidate_relationship_analysis(
    candidate_id: uuid.UUID,
    service: CandidateRelationshipAnalysisService = Depends(get_relationship_analysis_service),
    _=Depends(require_admin),
):
    return await service.get_latest_analysis(candidate_id)
