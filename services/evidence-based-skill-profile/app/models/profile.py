"""Tables in profile_db (on Neon: the skill_profile schema, owned by skill_profile_svc).

- user_profiles: each user's latest profile as JSON, for the Skills Profile page (TAF task 8).
- student_profiles, profile_skills, profile_evidence, education_records, experience_records: the
  structured, versioned profile that C03 reads directly (TAF task 9). Columns, types and
  constraints follow infrastructure/neon/setup.sql, so the same rows are valid locally and on Neon.

Tables have no schema name: on Neon the login's search_path is skill_profile, so they land there.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, Text,
    UniqueConstraint, Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# PostgreSQL types, with SQLite stand-ins so the store can be tested without a database server.
JSON_DOCUMENT = JSONB().with_variant(JSON(), "sqlite")
TEXT_ARRAY = ARRAY(Text).with_variant(JSON(), "sqlite")


class SavedProfile(Base):
    """A user's latest skill profile (TAF task 8); building again replaces it."""

    __tablename__ = "user_profiles"

    # The auth-service ID of the logged-in user.
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The whole SkillProfile as JSON: skills, evidence, documents and unlinked phrases.
    profile: Mapped[dict] = mapped_column(JSON_DOCUMENT)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StudentProfile(Base):
    """One saved version of a student's profile. Each build adds a version; none is changed."""

    __tablename__ = "student_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", "profile_version", name="uq_student_profiles_version"),
        CheckConstraint("completeness_score IS NULL OR completeness_score BETWEEN 0 AND 1",
                        name="chk_student_profiles_completeness"),
    )

    profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    profile_version: Mapped[str] = mapped_column(String(40))
    domain_id: Mapped[str | None] = mapped_column(String(50))
    completeness_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProfileSkillRecord(Base):
    """One skill in a profile version, with its evidence confidence (proficiency kept apart)."""

    __tablename__ = "profile_skills"
    __table_args__ = (
        CheckConstraint(
            "(mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL)"
            " OR (mapping_status = 'CANDIDATE' AND skill_id IS NULL"
            " AND candidate_skill_id IS NOT NULL)"
            " OR (mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)",
            name="chk_profile_skills_mapping"),
        CheckConstraint("skill_type IN ('TECHNICAL', 'BEHAVIOURAL')",
                        name="chk_profile_skills_skill_type"),
        CheckConstraint("proficiency_level IS NULL OR proficiency_level IN "
                        "('BEGINNER', 'INTERMEDIATE', 'ADVANCED')",
                        name="chk_profile_skills_level"),
        CheckConstraint("proficiency_source IS NULL OR proficiency_source IN "
                        "('SELF_REPORTED', 'ASSESSMENT', 'INFERRED', 'NOT_ASSESSED')",
                        name="chk_profile_skills_source"),
        CheckConstraint("evidence_confidence BETWEEN 0 AND 1 AND "
                        "(proficiency_score IS NULL OR proficiency_score BETWEEN 0 AND 1)",
                        name="chk_profile_skills_unit_values"),
        Index("idx_profile_skills_profile", "student_profile_id"),
    )

    profile_skill_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    student_profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("student_profiles.profile_id", ondelete="CASCADE"))
    skill_id: Mapped[str | None] = mapped_column(String(50))
    candidate_skill_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    standard_name: Mapped[str] = mapped_column(String(255))
    primary_observed_term: Mapped[str | None] = mapped_column(Text)
    observed_terms: Mapped[list[str]] = mapped_column(TEXT_ARRAY, default=list)
    mapping_status: Mapped[str] = mapped_column(String(50))
    skill_type: Mapped[str] = mapped_column(String(50))
    evidence_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    proficiency_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    proficiency_level: Mapped[str | None] = mapped_column(String(20))
    proficiency_source: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProfileEvidenceRecord(Base):
    """One piece of evidence for a skill: which document, what kind, and the sentence."""

    __tablename__ = "profile_evidence"

    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    profile_skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("profile_skills.profile_skill_id", ondelete="CASCADE"))
    source_type: Mapped[str | None] = mapped_column(String(30))
    source_name: Mapped[str | None] = mapped_column(Text)
    evidence_type: Mapped[str | None] = mapped_column(String(40))
    excerpt: Mapped[str | None] = mapped_column(Text)
    # Set when the student confirms the evidence (TAF task 8, verification).
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class EducationRecord(Base):
    """A qualification from the student's documents (filled from TAF task 9, step 3)."""

    __tablename__ = "education_records"
    __table_args__ = (
        CheckConstraint("completion_status IS NULL OR completion_status IN "
                        "('COMPLETED', 'IN_PROGRESS', 'NOT_COMPLETED')",
                        name="chk_education_completion"),
        CheckConstraint("start_date IS NULL OR end_date IS NULL OR start_date <= end_date",
                        name="chk_education_dates"),
    )

    education_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("student_profiles.profile_id", ondelete="CASCADE"))
    qualification_level: Mapped[str | None] = mapped_column(String(40))
    field_of_study: Mapped[str | None] = mapped_column(Text)
    completion_status: Mapped[str | None] = mapped_column(String(20))
    institution: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)


class ExperienceRecord(Base):
    """A job, internship or similar from the student's documents (filled from step 3)."""

    __tablename__ = "experience_records"
    __table_args__ = (
        CheckConstraint(
            "mapping_status IS NULL OR ("
            "(mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL)"
            " OR (mapping_status = 'CANDIDATE' AND role_id IS NULL"
            " AND candidate_role_id IS NOT NULL)"
            " OR (mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL))",
            name="chk_experience_mapping"),
        CheckConstraint(
            "experience_type IS NULL OR experience_type IN ('FULL_TIME_EMPLOYMENT', "
            "'PART_TIME_EMPLOYMENT', 'INTERNSHIP', 'APPRENTICESHIP', 'FREELANCE', "
            "'SELF_EMPLOYMENT', 'VOLUNTEERING', 'CONTRACT')",
            name="chk_experience_type"),
        CheckConstraint("start_date IS NULL OR end_date IS NULL OR start_date <= end_date",
                        name="chk_experience_dates"),
    )

    experience_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("student_profiles.profile_id", ondelete="CASCADE"))
    position: Mapped[str | None] = mapped_column(Text)
    role_id: Mapped[str | None] = mapped_column(String(50))
    candidate_role_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    mapping_status: Mapped[str | None] = mapped_column(String(50))
    experience_type: Mapped[str | None] = mapped_column(String(40))
    organisation: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    is_current: Mapped[bool | None] = mapped_column(Boolean)
    description: Mapped[str | None] = mapped_column(Text)
