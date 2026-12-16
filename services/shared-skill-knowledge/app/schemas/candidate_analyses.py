from datetime import datetime
import math
from typing import Annotated, Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.candidates import CandidateEntityType
from app.schemas.core import Id50

AnalysisStatus = Literal["PENDING", "COMPLETED", "FAILED"]
RecommendedOutcome = Literal["MAP_EXISTING", "NEW_ENTITY", "REJECT", "NEEDS_REVIEW"]


class RetrievedCanonicalCandidate(BaseModel):
    canonical_id: Id50
    preferred_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    match_source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None

    @field_validator("score")
    @classmethod
    def _validate_finite_score(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("score must be finite")
        return value


class CandidateAnalysisCreate(BaseModel):
    candidate_entity_id: uuid.UUID
    entity_type: CandidateEntityType
    content_hash: Annotated[str, StringConstraints(strip_whitespace=True, min_length=64, max_length=64)]
    prompt_version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    model_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class CandidateAnalysisRecommendation(BaseModel):
    recommended_outcome: RecommendedOutcome
    suggested_canonical_id: Id50 | None = None
    confidence_score: float | None = Field(default=None, ge=0.0, le=1.0)
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] | None = None
    supporting_evidence: list[str] | dict[str, Any] | None = None
    retrieved_candidates: list[RetrievedCanonicalCandidate] | None = None

    @field_validator("confidence_score")
    @classmethod
    def _validate_finite_confidence(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("confidence_score must be finite")
        return value

    @model_validator(mode="after")
    def _validate_outcome_target(self):
        if self.recommended_outcome == "MAP_EXISTING" and not self.suggested_canonical_id:
            raise ValueError("suggested_canonical_id is required when recommended_outcome is MAP_EXISTING")
        if self.recommended_outcome in ("REJECT", "NEW_ENTITY") and self.suggested_canonical_id is not None:
            raise ValueError(
                f"suggested_canonical_id must be None when recommended_outcome is {self.recommended_outcome}"
            )
        return self


class CandidateAnalysisOut(BaseModel):
    """Public-facing analysis output; omits raw internal error messages."""

    model_config = ConfigDict(from_attributes=True)

    analysis_id: uuid.UUID
    candidate_entity_id: uuid.UUID
    entity_type: CandidateEntityType
    content_hash: str
    prompt_version: str
    model_id: str
    analysis_status: AnalysisStatus
    recommended_outcome: RecommendedOutcome | None = None
    suggested_canonical_id: str | None = None
    confidence_score: float | None = None
    explanation: str | None = None
    supporting_evidence: list[str] | dict[str, Any] | None = None
    retrieved_candidates: list[dict[str, Any]] | None = None
    analyzed_at: datetime
    completed_at: datetime | None = None


class CandidateAnalysisHistoryOut(BaseModel):
    candidate_entity_id: uuid.UUID
    total: int
    items: list[CandidateAnalysisOut]


BatchItemStatus = Literal[
    "COMPLETED",
    "REUSED_COMPLETED",
    "FAILED",
    "NOT_FOUND",
    "SKIPPED_NON_PENDING",
    "SKIPPED_QUARANTINED",
    "SKIPPED_IN_PROGRESS",
    "SKIPPED_QUOTA_EXHAUSTED",
]


class CandidateBatchAnalyzeRequest(BaseModel):
    candidate_entity_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)


class CandidateBatchAnalyzeItem(BaseModel):
    candidate_entity_id: uuid.UUID
    status: BatchItemStatus
    message: str | None = None
    analysis: CandidateAnalysisOut | None = None


class CandidateBatchAnalyzeResponse(BaseModel):
    total_requested: int
    completed_count: int
    reused_count: int
    failed_count: int
    skipped_count: int
    quota_exhausted: bool
    results: list[CandidateBatchAnalyzeItem]
