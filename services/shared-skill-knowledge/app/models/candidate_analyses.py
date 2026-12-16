from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class CandidateEntityAnalysis(Base):
    """Advisory AI analysis record for a candidate entity, kept separate from human review."""

    __tablename__ = "candidate_entity_analyses"

    analysis_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # RESTRICT prevents deleting candidate records that still carry AI audit history.
    candidate_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_entities.candidate_entity_id", ondelete="RESTRICT"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    analysis_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    recommended_outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    suggested_canonical_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    supporting_evidence: Mapped[list[str] | dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    retrieved_candidates: Mapped[list[dict] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('SKILL', 'ROLE')",
            name="check_candidate_analysis_entity_type",
        ),
        CheckConstraint(
            "analysis_status IN ('PENDING', 'COMPLETED', 'FAILED')",
            name="check_candidate_analysis_status",
        ),
        CheckConstraint(
            "recommended_outcome IN ('MAP_EXISTING', 'NEW_ENTITY', 'REJECT', 'NEEDS_REVIEW') OR recommended_outcome IS NULL",
            name="check_candidate_analysis_outcome",
        ),
        CheckConstraint(
            "(confidence_score IS NULL) OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="check_candidate_analysis_confidence",
        ),
        CheckConstraint(
            "(analysis_status = 'PENDING' AND recommended_outcome IS NULL AND suggested_canonical_id IS NULL AND confidence_score IS NULL AND error_message IS NULL AND completed_at IS NULL) OR "
            "(analysis_status = 'COMPLETED' AND recommended_outcome IS NOT NULL AND error_message IS NULL AND completed_at IS NOT NULL) OR "
            "(analysis_status = 'FAILED' AND recommended_outcome IS NULL AND suggested_canonical_id IS NULL AND confidence_score IS NULL AND completed_at IS NOT NULL)",
            name="check_candidate_analysis_status_consistency",
        ),
        Index("ix_candidate_entity_analyses_candidate_id", "candidate_entity_id"),
        Index(
            "ix_candidate_entity_analyses_candidate_hash_prompt",
            "candidate_entity_id",
            "content_hash",
            "prompt_version",
        ),
        Index(
            "ix_candidate_entity_analyses_candidate_latest",
            "candidate_entity_id",
            "analyzed_at",
            "analysis_id",
        ),
        Index("ix_candidate_entity_analyses_status", "analysis_status"),
        Index(
            "uq_candidate_entity_analyses_pending",
            "candidate_entity_id",
            unique=True,
            sqlite_where=text("analysis_status = 'PENDING'"),
            postgresql_where=text("analysis_status = 'PENDING'"),
        ),
    )
