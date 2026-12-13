from datetime import datetime
import uuid

from pydantic import BaseModel, Field


class ExcludedEmbeddingSkillOut(BaseModel):
    skill_id: str
    preferred_name: str
    skill_status: str
    sync_status: str | None = None
    exclusion_reason: str
    exclusion_detail: str
    embedding_model: str
    status_revision: str | None = None
    embedding_revision: str | None = None
    embedding_dimension: int | None = None


class EmbeddingConsumptionDiagnosticsOut(BaseModel):
    embedding_model: str
    expected_dimension: int = 384
    scope: str = "all"
    total_relevant_skills: int
    ready_compatible_count: int
    excluded_from_discovery_count: int
    missing_embedding_count: int
    pending_count: int
    stale_count: int
    failed_count: int
    inactive_or_retired_count: int
    revision_mismatch_count: int
    hash_mismatch_count: int
    dimension_mismatch_count: int
    excluded_skills: list[ExcludedEmbeddingSkillOut] = Field(default_factory=list)
    excluded_total: int
    limit: int
    offset: int


class DiscoveryDiagnosticsSummaryOut(BaseModel):
    total_runs: int
    completed_runs: int
    partial_runs: int
    failed_runs: int
    total_skills_requested: int
    total_missing_embeddings: int
    total_unready_embeddings: int
    total_pairs_evaluated: int
    total_pairs_above_threshold: int
    total_pairs_below_threshold: int
    total_candidates_submitted: int
    total_duplicates_suppressed: int
    total_failed_submissions: int


class DiscoveryDiagnosticRunOut(BaseModel):
    id: uuid.UUID
    analysis_id: uuid.UUID
    role_id: str | None = None
    role_name: str | None = None
    career_level: str | None = None
    embedding_model: str
    similarity_threshold: float
    max_submissions: int | None = None
    status: str
    candidates_submitted_count: int
    skills_requested_count: int = 0
    skills_missing_embedding_count: int = 0
    skills_unready_embedding_count: int = 0
    pairs_evaluated_count: int = 0
    pairs_above_threshold_count: int = 0
    pairs_below_threshold_count: int = 0
    already_exists_count: int = 0
    failed_submissions_count: int = 0
    started_at: datetime
    completed_at: datetime | None = None
    error_summary: str | None = None


class DiscoveryDiagnosticsResponse(BaseModel):
    summary: DiscoveryDiagnosticsSummaryOut
    items: list[DiscoveryDiagnosticRunOut] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
