import uuid
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SkillAlias(Base):
    __tablename__ = "skill_aliases"

    alias_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    skill_id: Mapped[str] = mapped_column(String(50), ForeignKey("skills.skill_id", ondelete="CASCADE"), index=True)
    alias_text: Mapped[str] = mapped_column(String(255))
    normalized_alias: Mapped[str] = mapped_column(String(255), index=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("knowledge_sources.source_id", ondelete="SET NULL"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(String(50), default="UNVERIFIED")

    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('VERIFIED', 'UNVERIFIED')",
            name="check_valid_skill_alias_verification_status",
        ),
        UniqueConstraint("skill_id", "normalized_alias", name="uq_skill_aliases_entity_norm"),
        Index(
            "uq_skill_aliases_verified_norm",
            "normalized_alias",
            unique=True,
            sqlite_where=text("verification_status = 'VERIFIED'"),
            postgresql_where=text("verification_status = 'VERIFIED'"),
        ),
    )


class RoleAlias(Base):
    __tablename__ = "role_aliases"

    alias_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    role_id: Mapped[str] = mapped_column(String(50), ForeignKey("roles.role_id", ondelete="CASCADE"), index=True)
    alias_text: Mapped[str] = mapped_column(String(255))
    normalized_alias: Mapped[str] = mapped_column(String(255), index=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("knowledge_sources.source_id", ondelete="SET NULL"), nullable=True
    )
    verification_status: Mapped[str] = mapped_column(String(50), default="UNVERIFIED")

    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('VERIFIED', 'UNVERIFIED')",
            name="check_valid_role_alias_verification_status",
        ),
        UniqueConstraint("role_id", "normalized_alias", name="uq_role_aliases_entity_norm"),
        Index(
            "uq_role_aliases_verified_norm",
            "normalized_alias",
            unique=True,
            sqlite_where=text("verification_status = 'VERIFIED'"),
            postgresql_where=text("verification_status = 'VERIFIED'"),
        ),
    )
