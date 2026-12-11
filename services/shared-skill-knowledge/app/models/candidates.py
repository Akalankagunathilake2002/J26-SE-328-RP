from datetime import datetime, timezone
import uuid
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class CandidateEntity(Base):
    __tablename__ = "candidate_entities"

    candidate_entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(20))
    submitted_name: Mapped[str] = mapped_column(String(255))
    normalized_name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_skill_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    proposed_skill_nature: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_component: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    review_status: Mapped[str] = mapped_column(String(50), default="PENDING")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    matched_entity_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    proposed_domain_ids: Mapped[list[str] | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    submission_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalization_context: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    resolution_outcome: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_alias_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    submission_count: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    is_quarantined: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    submissions: Mapped[list["CandidateEntitySubmission"]] = relationship(
        back_populates="candidate",
        cascade="all, delete-orphan",
        order_by="CandidateEntitySubmission.created_at.asc()",
    )

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('SKILL', 'ROLE')",
            name="check_valid_candidate_entity_type",
        ),
        CheckConstraint(
            "review_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="check_valid_candidate_review_status",
        ),
        CheckConstraint(
            "proposed_skill_type IN ('PROGRAMMING_LANGUAGE', 'PROGRAMMING_SKILL', 'PROGRAMMING_PARADIGM', 'SOFTWARE_OR_TOOL', 'KNOWLEDGE', 'OTHER_SKILL') OR proposed_skill_type IS NULL",
            name="check_valid_proposed_skill_type",
        ),
        CheckConstraint(
            "proposed_skill_nature IN ('TECHNICAL', 'BEHAVIOURAL', 'OTHER') OR proposed_skill_nature IS NULL",
            name="check_valid_proposed_skill_nature",
        ),
        CheckConstraint(
            "(entity_type = 'SKILL') OR (proposed_skill_type IS NULL AND proposed_skill_nature IS NULL)",
            name="check_candidate_role_no_skill_fields",
        ),
        CheckConstraint(
            "resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING', 'REJECTED') OR resolution_outcome IS NULL",
            name="check_valid_candidate_resolution_outcome",
        ),
        CheckConstraint(
            "submission_count >= 1",
            name="check_candidate_submission_count_positive",
        ),
        Index("ix_candidate_entities_is_quarantined", "is_quarantined"),
        CheckConstraint(
            "(review_status = 'PENDING' AND resolution_outcome IS NULL AND matched_entity_id IS NULL AND resolved_name IS NULL AND created_alias_id IS NULL) OR "
            "(review_status = 'APPROVED' AND matched_entity_id IS NOT NULL AND resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING') AND resolved_name IS NOT NULL) OR "
            "(review_status = 'REJECTED' AND resolution_outcome = 'REJECTED' AND matched_entity_id IS NULL AND resolved_name IS NULL AND created_alias_id IS NULL)",
            name="check_candidate_lifecycle_consistency",
        ),
        Index("ix_candidate_entities_review_status", "review_status"),
        Index("ix_candidate_entities_source_component", "source_component"),
        Index("ix_candidate_entities_matched_entity_id", "matched_entity_id"),
        Index(
            "uq_candidate_entities_pending_type_norm",
            "entity_type",
            "normalized_name",
            unique=True,
            sqlite_where=text("review_status = 'PENDING'"),
            postgresql_where=text("review_status = 'PENDING'"),
        ),
    )


class CandidateEntitySubmission(Base):
    __tablename__ = "candidate_entity_submissions"

    submission_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("candidate_entities.candidate_entity_id", ondelete="CASCADE"),
        index=True,
    )
    source_component: Mapped[str] = mapped_column(String(50))
    source_reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    submission_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalization_context: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    submission_method: Mapped[str] = mapped_column(
        String(30), default="SERVICE", server_default=text("'SERVICE'")
    )
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(500), nullable=True)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )

    candidate: Mapped["CandidateEntity"] = relationship(back_populates="submissions")

    __table_args__ = (
        CheckConstraint(
            "submission_method IN ('MANUAL', 'SERVICE', 'LLM_PROPOSAL')",
            name="check_valid_submission_method",
        ),
        CheckConstraint(
            "(confidence_score IS NULL) OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="check_valid_submission_confidence_score",
        ),
        Index("ix_candidate_entity_submissions_source_component", "source_component"),
    )
