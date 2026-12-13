from datetime import datetime
import math
from typing import Annotated
import uuid
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field, field_validator


Hash64 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=64, max_length=64)]
ModelName150 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class SkillEmbeddingSummaryOut(BaseModel):
    skill_id: str
    embedding_model: str
    model_revision: str
    embedding_dimension: int
    embedding_text_hash: str
    generated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SkillEmbeddingOut(SkillEmbeddingSummaryOut):
    embedding: list[float]


class SkillEmbeddingUpsert(BaseModel):
    embedding_model: ModelName150
    model_revision: str | None = Field(default=None, max_length=64)
    embedding_text_hash: Hash64
    embedding: list[float] = Field(..., min_length=384, max_length=384)

    @field_validator("embedding")
    @classmethod
    def validate_finite_vector(cls, values: list[float]) -> list[float]:
        for val in values:
            if not math.isfinite(val):
                raise ValueError("Embedding vector must contain only finite floats")
        return values


class SkillEmbeddingStatusOut(BaseModel):
    skill_id: str
    embedding_model: str
    model_revision: str
    sync_status: str
    expected_text_hash: str | None = None
    retry_count: int = 0
    next_retry_at: datetime | None = None
    last_error: str | None = None
    requested_at: datetime
    synced_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class SkillEmbeddingJobOut(BaseModel):
    job_id: uuid.UUID
    embedding_model: str
    model_revision: str
    trigger_type: str
    status: str
    batch_size: int
    total_eligible: int
    processed_count: int
    success_count: int
    failed_count: int
    triggered_by: uuid.UUID | None = None
    error_summary: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime

    @computed_field
    @property
    def remaining_count(self) -> int:
        return max(0, self.total_eligible - self.processed_count)

    @computed_field
    @property
    def progress_percent(self) -> float:
        if self.total_eligible <= 0:
            return 100.0 if self.status in ("COMPLETED", "PARTIAL") else 0.0
        return round(min(100.0, (self.processed_count / self.total_eligible) * 100.0), 1)

    model_config = ConfigDict(from_attributes=True)


class SkillEmbeddingFailureOut(BaseModel):
    skill_id: str
    skill_name: str
    sync_status: str
    embedding_model: str
    model_revision: str
    retry_count: int
    last_error: str | None = None
    requested_at: datetime
    synced_at: datetime | None = None


class SkillEmbeddingLifecycleSummaryOut(BaseModel):
    embedding_model: str
    model_revision: str
    embedding_dimension: int
    total_active_skills: int
    ready_count: int
    pending_count: int
    stale_count: int
    failed_count: int
    not_required_count: int
    missing_status_count: int
    last_synced_at: datetime | None = None
    last_failure_at: datetime | None = None
    latest_job: SkillEmbeddingJobOut | None = None


class SkillEmbeddingRegenerateOut(BaseModel):
    requeued_count: int
    skill_ids: list[str]
