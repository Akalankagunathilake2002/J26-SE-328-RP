from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EngineSetting(Base):
    """Persistent, typed administrator configuration parameter for the Career Readiness Engine."""

    __tablename__ = "engine_settings"

    setting_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    value_text: Mapped[str] = mapped_column(Text, nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False)
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "category IN ('SCORING', 'DISCOVERY')",
            name="chk_engine_setting_category",
        ),
        CheckConstraint(
            "value_type IN ('STRING', 'INTEGER', 'DECIMAL', 'BOOLEAN')",
            name="chk_engine_setting_value_type",
        ),
        {"schema": "readiness"},
    )


class ScoringConfigSnapshot(Base):
    """Immutable snapshot of engine settings bound to a scoring_config_version."""

    __tablename__ = "scoring_config_snapshots"

    config_version: Mapped[str] = mapped_column(String(40), primary_key=True)
    config_payload: Mapped[dict] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = ({"schema": "readiness"},)


class SyncStatus(Base):
    """Persisted checkpoint recording the most recent fully successful synchronisation."""

    __tablename__ = "sync_status"

    sync_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_successful_sync_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_successful_sync_by: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    last_active_catalogue_count: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "last_active_catalogue_count IS NULL OR last_active_catalogue_count >= 0",
            name="chk_sync_status_catalogue_count",
        ),
        {"schema": "readiness"},
    )
