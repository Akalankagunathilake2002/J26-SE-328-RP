from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SystemSetting(Base):
    """Persistent SSKS runtime configuration for AI provider and candidate analysis pipelines."""

    __tablename__ = "system_settings"

    setting_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    value_text: Mapped[str] = mapped_column(Text, nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False)
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_by: Mapped[str | None] = mapped_column(String(100), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "category IN ('AI_PROVIDER', 'ENTITY_ANALYSIS', 'RELATIONSHIP_ANALYSIS')",
            name="chk_ssks_system_setting_category",
        ),
        CheckConstraint(
            "value_type IN ('STRING', 'INTEGER', 'DECIMAL', 'BOOLEAN')",
            name="chk_ssks_system_setting_value_type",
        ),
        Index("ix_ssks_system_settings_category", "category", "setting_key"),
    )
