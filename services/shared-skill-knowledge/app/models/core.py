from datetime import datetime, timezone
import uuid
from sqlalchemy import String, Text, DateTime, ForeignKey, func, CheckConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

class Skill(Base):
    __tablename__ = "skills"
    
    skill_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    preferred_name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    skill_type: Mapped[str] = mapped_column(String(100))
    skill_nature: Mapped[str | None] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        CheckConstraint(
            "skill_type IN ('PROGRAMMING_LANGUAGE', 'PROGRAMMING_SKILL', 'PROGRAMMING_PARADIGM', 'SOFTWARE_OR_TOOL', 'KNOWLEDGE', 'OTHER_SKILL')",
            name="check_valid_skill_type"
        ),
        CheckConstraint(
            "skill_nature IN ('TECHNICAL', 'BEHAVIOURAL', 'OTHER') OR skill_nature IS NULL",
            name="check_valid_skill_nature"
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'RETIRED')",
            name="check_valid_skill_status"
        ),
    )

class Role(Base):
    __tablename__ = "roles"
    
    role_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    preferred_name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain_id: Mapped[str | None] = mapped_column(
        String(50), ForeignKey("domains.domain_id"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(50), default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'RETIRED')",
            name="check_valid_role_status"
        ),
    )

class Domain(Base):
    __tablename__ = "domains"
    
    domain_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="ACTIVE")

    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE', 'RETIRED')",
            name="check_valid_domain_status"
        ),
    )


class RoleMergeMapping(Base):
    """Historical redirect record mapping a retired duplicate role to its surviving canonical role."""

    __tablename__ = "role_merge_mappings"

    mapping_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    retired_role_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("roles.role_id", ondelete="RESTRICT"), unique=True, index=True
    )
    surviving_role_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("roles.role_id", ondelete="RESTRICT"), index=True
    )
    merge_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    merged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    merged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint("retired_role_id != surviving_role_id", name="chk_role_merge_no_self"),
    )


class SkillMergeMapping(Base):
    """Historical redirect record mapping a retired duplicate skill to its surviving canonical skill."""

    __tablename__ = "skill_merge_mappings"

    mapping_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    retired_skill_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("skills.skill_id", ondelete="RESTRICT"), unique=True, index=True
    )
    surviving_skill_id: Mapped[str] = mapped_column(
        String(50), ForeignKey("skills.skill_id", ondelete="RESTRICT"), index=True
    )
    merge_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    merged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    merged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (
        CheckConstraint("retired_skill_id != surviving_skill_id", name="chk_skill_merge_no_self"),
    )
