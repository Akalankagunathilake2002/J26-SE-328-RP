from datetime import datetime, timezone
import json
from typing import Any
import uuid
from sqlalchemy import CHAR, CheckConstraint, DateTime, ForeignKey, Index, Integer, SmallInteger, String, Text, TypeDecorator, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import cast as sa_cast
from sqlalchemy.types import UserDefinedType

from app.db.base import Base


class VectorPGType(UserDefinedType):
    """PostgreSQL pgvector column mapping without requiring a separate pgvector package."""

    cache_ok = True

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dimensions})"

    def bind_expression(self, bindvalue):
        return sa_cast(bindvalue, self)


class VectorType(TypeDecorator):
    """Stores 384-d float vectors as pgvector on PostgreSQL and JSON text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dimensions: int = 384) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(VectorPGType(self.dimensions))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return "[" + ",".join(repr(float(x)) for x in value) + "]"

    def process_result_value(self, value: Any, dialect) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, (list, tuple)):
            return [float(x) for x in value]
        return [float(x) for x in json.loads(str(value))]


class SkillEmbedding(Base):
    __tablename__ = "skill_embeddings"

    skill_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("skills.skill_id", ondelete="CASCADE"), primary_key=True
    )
    embedding_model: Mapped[str] = mapped_column(String(150), primary_key=True)
    model_revision: Mapped[str] = mapped_column(
        String(64),
        default="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        server_default=text("'1110a243fdf4706b3f48f1d95db1a4f5529b4d41'"),
    )
    embedding_dimension: Mapped[int] = mapped_column(SmallInteger, default=384, server_default=text("384"))
    embedding_text_hash: Mapped[str] = mapped_column(CHAR(64))
    embedding: Mapped[list[float]] = mapped_column(VectorType(384))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint("embedding_dimension = 384", name="chk_skill_embedding_dimension"),
        Index("idx_skill_embeddings_model", "embedding_model"),
    )


class SkillEmbeddingStatus(Base):
    """Synchronous tracker and durable worker queue for canonical skill embeddings."""

    __tablename__ = "skill_embedding_status"

    skill_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("skills.skill_id", ondelete="CASCADE"), primary_key=True
    )
    embedding_model: Mapped[str] = mapped_column(
        String(150),
        primary_key=True,
        default="sentence-transformers/all-MiniLM-L6-v2",
        server_default=text("'sentence-transformers/all-MiniLM-L6-v2'"),
    )
    model_revision: Mapped[str] = mapped_column(
        String(64),
        default="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        server_default=text("'1110a243fdf4706b3f48f1d95db1a4f5529b4d41'"),
    )
    sync_status: Mapped[str] = mapped_column(
        String(30), default="PENDING", server_default=text("'PENDING'")
    )
    expected_text_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "sync_status IN ('PENDING', 'STALE', 'READY', 'FAILED', 'NOT_REQUIRED')",
            name="chk_skill_embedding_sync_status",
        ),
        CheckConstraint("retry_count >= 0", name="chk_skill_embedding_retry_count"),
        Index("idx_skill_embedding_status_sync_status", "sync_status"),
        Index(
            "idx_skill_embedding_status_due",
            "next_retry_at",
            "requested_at",
            postgresql_where=text("sync_status IN ('PENDING', 'STALE')"),
        ),
    )


class SkillEmbeddingJob(Base):
    """Persisted batch-generation job for admin-triggered skill embedding runs."""

    __tablename__ = "skill_embedding_jobs"

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    embedding_model: Mapped[str] = mapped_column(String(150), nullable=False)
    model_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=32)
    total_eligible: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED')",
            name="chk_skill_embedding_job_status",
        ),
        CheckConstraint(
            "trigger_type IN ('PENDING_STALE', 'RETRY_FAILED', 'SINGLE_RETRY')",
            name="chk_skill_embedding_job_trigger_type",
        ),
        Index(
            "uq_skill_embedding_jobs_active",
            "embedding_model",
            unique=True,
            postgresql_where=text("status IN ('QUEUED', 'RUNNING')"),
            sqlite_where=text("status IN ('QUEUED', 'RUNNING')"),
        ),
        Index("idx_skill_embedding_jobs_created_at", "created_at"),
    )
