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


class CandidateRelationshipAnalysis(Base):
    """Advisory AI analysis record for a candidate skill relationship, separate from human review."""

    __tablename__ = "candidate_relationship_analyses"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    candidate_relationship_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_skill_relationships.candidate_relationship_id", ondelete="RESTRICT"),
        nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    analysis_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default=text("'PENDING'")
    )
    assessment_outcome: Mapped[str | None] = mapped_column(String(30), nullable=True)
    suggested_relationship_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    supporting_evidence: Mapped[list[str] | dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    retrieved_context: Mapped[dict | list | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "analysis_status IN ('PENDING', 'COMPLETED', 'FAILED')",
            name="check_candidate_rel_analysis_status",
        ),
        CheckConstraint(
            "assessment_outcome IN ('PROPOSE_RELATIONSHIP', 'NO_RELATION', 'INSUFFICIENT_EVIDENCE', 'NEEDS_REVIEW') OR assessment_outcome IS NULL",
            name="check_candidate_rel_analysis_outcome",
        ),
        CheckConstraint(
            "suggested_relationship_type IN ('EQUIVALENT_TO', 'BROADER_THAN', 'NARROWER_THAN', 'PART_OF', 'PREREQUISITE_OF', 'RELATED_TO') OR suggested_relationship_type IS NULL",
            name="check_candidate_rel_analysis_type",
        ),
        CheckConstraint(
            "(confidence_score IS NULL) OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="check_candidate_rel_analysis_confidence",
        ),
        CheckConstraint(
            "(analysis_status = 'PENDING' AND assessment_outcome IS NULL AND suggested_relationship_type IS NULL AND confidence_score IS NULL AND error_message IS NULL AND completed_at IS NULL) OR "
            "(analysis_status = 'COMPLETED' AND assessment_outcome IS NOT NULL AND error_message IS NULL AND completed_at IS NOT NULL AND ((assessment_outcome = 'PROPOSE_RELATIONSHIP' AND suggested_relationship_type IS NOT NULL) OR (assessment_outcome <> 'PROPOSE_RELATIONSHIP' AND suggested_relationship_type IS NULL))) OR "
            "(analysis_status = 'FAILED' AND assessment_outcome IS NULL AND suggested_relationship_type IS NULL AND confidence_score IS NULL AND completed_at IS NOT NULL)",
            name="check_candidate_rel_analysis_status_consistency",
        ),
        Index("ix_candidate_rel_analyses_candidate_id", "candidate_relationship_id"),
        Index(
            "ix_candidate_rel_analyses_candidate_hash_prompt",
            "candidate_relationship_id",
            "content_hash",
            "prompt_version",
        ),
        Index(
            "ix_candidate_rel_analyses_candidate_latest",
            "candidate_relationship_id",
            "analyzed_at",
            "analysis_id",
        ),
        Index("ix_candidate_rel_analyses_status", "analysis_status"),
        Index(
            "uq_candidate_rel_analyses_pending",
            "candidate_relationship_id",
            unique=True,
            sqlite_where=text("analysis_status = 'PENDING'"),
            postgresql_where=text("analysis_status = 'PENDING'"),
        ),
    )
