from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.relationships import SkillRelationshipType

RelationshipAnalysisStatus = Literal["PENDING", "COMPLETED", "FAILED"]
RelationshipAssessmentOutcome = Literal[
    "PROPOSE_RELATIONSHIP",
    "NO_RELATION",
    "INSUFFICIENT_EVIDENCE",
    "NEEDS_REVIEW",
]


class CandidateRelationshipAnalysisOut(BaseModel):
    """Public-facing relationship analysis output; omits raw internal error messages."""

    model_config = ConfigDict(from_attributes=True)

    analysis_id: uuid.UUID
    candidate_relationship_id: uuid.UUID
    content_hash: str
    prompt_version: str
    model_id: str
    analysis_status: RelationshipAnalysisStatus
    assessment_outcome: RelationshipAssessmentOutcome | None = None
    suggested_relationship_type: SkillRelationshipType | None = None
    confidence_score: float | None = None
    explanation: str | None = None
    supporting_evidence: list[str] | dict[str, Any] | None = None
    retrieved_context: dict[str, Any] | list[Any] | None = None
    analyzed_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class CandidateRelationshipAnalysisHistoryOut(BaseModel):
    candidate_relationship_id: uuid.UUID
    total: int
    items: list[CandidateRelationshipAnalysisOut]


RelationshipBatchItemStatus = Literal[
    "COMPLETED",
    "REUSED_COMPLETED",
    "FAILED",
    "NOT_FOUND",
    "SKIPPED_NON_PENDING",
    "SKIPPED_IN_PROGRESS",
    "SKIPPED_QUOTA_EXHAUSTED",
]


class CandidateRelationshipBatchAnalyzeRequest(BaseModel):
    candidate_relationship_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)


class CandidateRelationshipBatchAnalyzeItem(BaseModel):
    candidate_relationship_id: uuid.UUID
    status: RelationshipBatchItemStatus
    message: str | None = None
    analysis: CandidateRelationshipAnalysisOut | None = None


class CandidateRelationshipBatchAnalyzeResponse(BaseModel):
    total_requested: int
    completed_count: int
    reused_count: int
    failed_count: int
    skipped_count: int
    quota_exhausted: bool
    results: list[CandidateRelationshipBatchAnalyzeItem]
