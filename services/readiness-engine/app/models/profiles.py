import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    and_,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class UserSkillProfile(Base):
    """Immutable snapshot of a C02 student profile version."""

    __tablename__ = "user_skill_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(40), nullable=False)
    domain_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    completeness_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    source_message_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    source_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "profile_version",
            name="uq_user_skill_profiles_user_version",
        ),
        UniqueConstraint(
            "source_profile_id",
            name="uq_user_skill_profiles_source_profile",
        ),
        UniqueConstraint(
            "source_message_id",
            name="uq_user_skill_profiles_source_message",
        ),
        CheckConstraint(
            "completeness_score IS NULL OR completeness_score BETWEEN 0 AND 1",
            name="chk_user_profile_completeness",
        ),
        Index("idx_user_profiles_history", "user_id", received_at.desc()),
        {"schema": "readiness"},
    )

    skills: Mapped[list["UserSkillProfileSkill"]] = relationship(
        back_populates="user_skill_profile"
    )
    education_records: Mapped[list["UserProfileEducation"]] = relationship(
        back_populates="user_skill_profile"
    )
    experience_records: Mapped[list["UserProfileExperience"]] = relationship(
        back_populates="user_skill_profile"
    )


class UserSkillProfileSkill(Base):
    """Student skill assertion copied from C02 profile_skills."""

    __tablename__ = "user_skill_profile_skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.user_skill_profiles.id",
            name="fk_user_skill_parent",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    skill_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    candidate_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    standard_name: Mapped[str] = mapped_column(String(255), nullable=False)
    primary_observed_term: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_terms: Mapped[list[str]] = mapped_column(
        ARRAY(Text).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    mapping_status: Mapped[str] = mapped_column(String(20), nullable=False)
    skill_type: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    proficiency_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    proficiency_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    proficiency_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "id", "user_skill_profile_id", name="uq_user_skill_id_profile"
        ),
        CheckConstraint(
            "(mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR "
            "(mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR "
            "(mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)",
            name="chk_user_skill_mapping",
        ),
        CheckConstraint(
            "mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')",
            name="chk_user_skill_mapping_status",
        ),
        CheckConstraint(
            "skill_type IN ('TECHNICAL','BEHAVIOURAL')",
            name="chk_user_skill_type",
        ),
        CheckConstraint(
            "evidence_confidence IS NULL OR evidence_confidence BETWEEN 0 AND 1",
            name="chk_user_skill_confidence",
        ),
        CheckConstraint(
            "proficiency_score IS NULL OR proficiency_score BETWEEN 0 AND 1",
            name="chk_user_skill_proficiency",
        ),
        CheckConstraint(
            "proficiency_level IS NULL OR proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')",
            name="chk_user_skill_level",
        ),
        CheckConstraint(
            "proficiency_source IS NULL OR proficiency_source IN "
            "('SELF_REPORTED','ASSESSMENT','INFERRED','NOT_ASSESSED')",
            name="chk_user_skill_proficiency_source",
        ),
        Index(
            "uq_user_skill_canonical_per_profile",
            "user_skill_profile_id",
            "skill_id",
            unique=True,
            postgresql_where=skill_id.is_not(None),
        ),
        Index(
            "uq_user_skill_candidate_per_profile",
            "user_skill_profile_id",
            "candidate_skill_id",
            unique=True,
            postgresql_where=candidate_skill_id.is_not(None),
        ),
        {"schema": "readiness"},
    )

    user_skill_profile: Mapped["UserSkillProfile"] = relationship(
        back_populates="skills"
    )
    evidence: Mapped[list["SkillEvidence"]] = relationship(
        back_populates="profile_skill"
    )


class SkillEvidence(Base):
    """Per-evidence verification and provenance row copied from C02 profile_evidence."""

    __tablename__ = "skill_evidence"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_skill_profile_skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.user_skill_profile_skills.id",
            name="fk_skill_evidence_skill",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "user_skill_profile_skill_id",
            "evidence_id",
            name="uq_skill_evidence_source",
        ),
        {"schema": "readiness"},
    )

    profile_skill: Mapped["UserSkillProfileSkill"] = relationship(
        back_populates="evidence"
    )


class UserProfileEducation(Base):
    """Student education record copied from C02 education_records."""

    __tablename__ = "user_profile_education"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.user_skill_profiles.id",
            name="fk_user_education_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_education_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    qualification_level: Mapped[str] = mapped_column(String(40), nullable=False)
    field_of_study: Mapped[str | None] = mapped_column(Text, nullable=True)
    completion_status: Mapped[str] = mapped_column(String(20), nullable=False)
    institution: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "user_skill_profile_id",
            "source_education_id",
            name="uq_user_education_source",
        ),
        UniqueConstraint(
            "id", "user_skill_profile_id", name="uq_user_education_id_profile"
        ),
        CheckConstraint(
            "completion_status IN ('COMPLETED','IN_PROGRESS','NOT_COMPLETED')",
            name="chk_user_education_completion",
        ),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date",
            name="chk_user_education_dates",
        ),
        Index("idx_user_education_profile", "user_skill_profile_id"),
        {"schema": "readiness"},
    )

    user_skill_profile: Mapped["UserSkillProfile"] = relationship(
        back_populates="education_records"
    )


class UserProfileExperience(Base):
    """Student work/internship experience record copied from C02 experience_records."""

    __tablename__ = "user_profile_experience"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.user_skill_profiles.id",
            name="fk_user_experience_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_experience_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    position: Mapped[str] = mapped_column(Text, nullable=False)
    role_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    candidate_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    mapping_status: Mapped[str] = mapped_column(String(20), nullable=False)
    experience_type: Mapped[str] = mapped_column(String(40), nullable=False)
    organisation: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "user_skill_profile_id",
            "source_experience_id",
            name="uq_user_experience_source",
        ),
        UniqueConstraint(
            "id", "user_skill_profile_id", name="uq_user_experience_id_profile"
        ),
        CheckConstraint(
            "(mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR "
            "(mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR "
            "(mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL)",
            name="chk_user_experience_mapping",
        ),
        CheckConstraint(
            "mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')",
            name="chk_user_experience_mapping_status",
        ),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date",
            name="chk_user_experience_dates",
        ),
        CheckConstraint(
            "NOT is_current OR end_date IS NULL",
            name="chk_current_experience_end",
        ),
        Index("idx_user_experience_profile", "user_skill_profile_id"),
        {"schema": "readiness"},
    )

    user_skill_profile: Mapped["UserSkillProfile"] = relationship(
        back_populates="experience_records"
    )


class IndustryProfile(Base):
    """Immutable snapshot of a C01 ROLE or VACANCY profile version."""

    __tablename__ = "industry_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    source_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    source_message_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    profile_type: Mapped[str] = mapped_column(String(10), nullable=False)
    vacancy_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    role_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    candidate_role_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    primary_observed_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_titles: Mapped[list[str]] = mapped_column(
        ARRAY(Text).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    mapping_status: Mapped[str] = mapped_column(String(20), nullable=False)
    profile_status: Mapped[str] = mapped_column(String(20), nullable=False)
    profile_version: Mapped[str] = mapped_column(String(40), nullable=False)
    career_level: Mapped[str | None] = mapped_column(String(30), nullable=True)
    domain_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sector: Mapped[str | None] = mapped_column(String(50), nullable=True)
    job_posting_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ads_with_text: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observation_period_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    observation_period_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("source_profile_id", name="uq_industry_source_profile"),
        UniqueConstraint("source_message_id", name="uq_industry_source_message"),
        CheckConstraint(
            "profile_type IN ('ROLE','VACANCY')",
            name="chk_industry_profile_type",
        ),
        CheckConstraint(
            "profile_status IN ('DRAFT','PUBLISHED','ARCHIVED')",
            name="chk_industry_profile_status",
        ),
        CheckConstraint(
            "career_level IS NULL OR career_level IN "
            "('INTERN','TRAINEE','JUNIOR','MID_LEVEL','SENIOR','LEAD','PRINCIPAL','EXECUTIVE')",
            name="chk_industry_career_level",
        ),
        CheckConstraint(
            "mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')",
            name="chk_industry_role_mapping_status",
        ),
        CheckConstraint(
            "("
            "profile_type = 'ROLE' AND vacancy_id IS NULL AND career_level IS NOT NULL AND "
            "((mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR "
            "(mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL))"
            ") OR ("
            "profile_type = 'VACANCY' AND vacancy_id IS NOT NULL AND "
            "((mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR "
            "(mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR "
            "(mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL))"
            ")",
            name="chk_industry_role_vacancy_mapping",
        ),
        CheckConstraint(
            "(job_posting_count IS NULL OR job_posting_count >= 0) AND "
            "(ads_with_text IS NULL OR ads_with_text >= 0)",
            name="chk_industry_profile_counts",
        ),
        CheckConstraint(
            "observation_period_from IS NULL OR observation_period_to IS NULL OR "
            "observation_period_to >= observation_period_from",
            name="chk_industry_observation_dates",
        ),
        Index(
            "uq_industry_role_version",
            "role_id",
            "career_level",
            "profile_version",
            unique=True,
            postgresql_where=and_(profile_type == "ROLE", role_id.is_not(None)),
        ),
        Index(
            "uq_industry_candidate_role_version",
            "candidate_role_id",
            "career_level",
            "profile_version",
            unique=True,
            postgresql_where=and_(
                profile_type == "ROLE", candidate_role_id.is_not(None)
            ),
        ),
        Index(
            "uq_industry_vacancy_version",
            "vacancy_id",
            "profile_version",
            unique=True,
            postgresql_where=(profile_type == "VACANCY"),
        ),
        Index(
            "idx_industry_role_history",
            "role_id",
            received_at.desc(),
            postgresql_where=role_id.is_not(None),
        ),
        {"schema": "readiness"},
    )

    requirements: Mapped[list["IndustryProfileRequirement"]] = relationship(
        back_populates="industry_profile"
    )
    education_requirements: Mapped[list["IndustryProfileEducation"]] = relationship(
        back_populates="industry_profile"
    )
    experience_requirements: Mapped[list["IndustryProfileExperience"]] = relationship(
        back_populates="industry_profile"
    )


class IndustryProfileRequirement(Base):
    """Industry skill requirement copied from C01 role_profile_requirements."""

    __tablename__ = "industry_profile_requirements"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.industry_profiles.id",
            name="fk_industry_requirement_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    skill_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    candidate_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    standard_name: Mapped[str] = mapped_column(Text, nullable=False)
    primary_observed_term: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_terms: Mapped[list[str]] = mapped_column(
        ARRAY(Text).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    mapping_status: Mapped[str] = mapped_column(String(20), nullable=False)
    skill_type: Mapped[str] = mapped_column(String(20), nullable=False)
    importance: Mapped[str | None] = mapped_column(String(20), nullable=True)
    demand_weight: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    demand_frequency: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    job_ads_containing_skill: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    required_proficiency_level: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
    required_proficiency_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    required_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preferred_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mentioned_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "industry_profile_id",
            "source_requirement_id",
            name="uq_industry_requirement_source",
        ),
        UniqueConstraint(
            "id", "industry_profile_id", name="uq_industry_requirement_id_profile"
        ),
        CheckConstraint(
            "(mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR "
            "(mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR "
            "(mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)",
            name="chk_industry_requirement_mapping",
        ),
        CheckConstraint(
            "mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')",
            name="chk_industry_requirement_mapping_status",
        ),
        CheckConstraint(
            "skill_type IN ('TECHNICAL','BEHAVIOURAL')",
            name="chk_industry_requirement_type",
        ),
        CheckConstraint(
            "demand_weight BETWEEN 0 AND 1",
            name="chk_industry_demand_weight",
        ),
        CheckConstraint(
            "demand_frequency IS NULL OR demand_frequency BETWEEN 0 AND 1",
            name="chk_industry_demand_frequency",
        ),
        CheckConstraint(
            "required_proficiency_level IS NULL OR required_proficiency_level IN "
            "('BEGINNER','INTERMEDIATE','ADVANCED')",
            name="chk_required_proficiency_level",
        ),
        CheckConstraint(
            "required_proficiency_score IS NULL OR required_proficiency_score BETWEEN 0 AND 1",
            name="chk_required_proficiency_score",
        ),
        CheckConstraint(
            "importance IS NULL OR importance IN ('REQUIRED','PREFERRED')",
            name="chk_requirement_importance",
        ),
        CheckConstraint(
            "(job_ads_containing_skill IS NULL OR job_ads_containing_skill >= 0) AND "
            "(required_count IS NULL OR required_count >= 0) AND "
            "(preferred_count IS NULL OR preferred_count >= 0) AND "
            "(mentioned_count IS NULL OR mentioned_count >= 0)",
            name="chk_requirement_counts",
        ),
        Index(
            "uq_industry_requirement_skill",
            "industry_profile_id",
            "skill_id",
            unique=True,
            postgresql_where=skill_id.is_not(None),
        ),
        Index(
            "uq_industry_requirement_candidate",
            "industry_profile_id",
            "candidate_skill_id",
            unique=True,
            postgresql_where=candidate_skill_id.is_not(None),
        ),
        Index("idx_industry_requirements_profile", "industry_profile_id"),
        {"schema": "readiness"},
    )

    industry_profile: Mapped["IndustryProfile"] = relationship(
        back_populates="requirements"
    )
    sample_evidence: Mapped[list["IndustrySkillEvidence"]] = relationship(
        back_populates="requirement"
    )


class IndustrySkillEvidence(Base):
    """Job-ad evidence row keyed by C01 composite requirement, site, and job identity."""

    __tablename__ = "industry_skill_evidence"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.industry_profile_requirements.id",
            name="fk_industry_evidence_requirement",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    site: Mapped[str] = mapped_column(String(50), nullable=False)
    job_id: Mapped[str] = mapped_column(String(50), nullable=False)
    company: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    text_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "requirement_id", "site", "job_id", name="uq_industry_evidence_source"
        ),
        Index("idx_industry_evidence_requirement", "requirement_id"),
        {"schema": "readiness"},
    )

    requirement: Mapped["IndustryProfileRequirement"] = relationship(
        back_populates="sample_evidence"
    )


class IndustryProfileEducation(Base):
    """Education requirement copied from C01 role_profile_education."""

    __tablename__ = "industry_profile_education"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.industry_profiles.id",
            name="fk_industry_education_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_education_req_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    qualification_level: Mapped[str] = mapped_column(String(40), nullable=False)
    accepted_fields: Mapped[list[str]] = mapped_column(
        ARRAY(Text).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    completion_requirement: Mapped[str] = mapped_column(String(30), nullable=False)
    is_mandatory: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    job_ads_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "industry_profile_id",
            "source_education_req_id",
            name="uq_industry_education_source",
        ),
        UniqueConstraint(
            "id", "industry_profile_id", name="uq_industry_education_id_profile"
        ),
        CheckConstraint(
            "completion_requirement IN ('COMPLETED','IN_PROGRESS','EITHER')",
            name="chk_industry_education_completion",
        ),
        CheckConstraint(
            "job_ads_count IS NULL OR job_ads_count >= 0",
            name="chk_industry_education_count",
        ),
        Index("idx_industry_education_profile", "industry_profile_id"),
        {"schema": "readiness"},
    )

    industry_profile: Mapped["IndustryProfile"] = relationship(
        back_populates="education_requirements"
    )


class IndustryProfileExperience(Base):
    """Experience requirement copied from C01 role_profile_experience."""

    __tablename__ = "industry_profile_experience"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.industry_profiles.id",
            name="fk_industry_experience_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_experience_req_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    minimum_years: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 1), nullable=True
    )
    relevant_experience_required: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True
    )
    accepted_experience_types: Mapped[list[str]] = mapped_column(
        ARRAY(Text).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    job_ads_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "industry_profile_id",
            "source_experience_req_id",
            name="uq_industry_experience_source",
        ),
        UniqueConstraint(
            "id", "industry_profile_id", name="uq_industry_experience_id_profile"
        ),
        CheckConstraint(
            "minimum_years IS NULL OR minimum_years >= 0",
            name="chk_industry_minimum_years",
        ),
        CheckConstraint(
            "job_ads_count IS NULL OR job_ads_count >= 0",
            name="chk_industry_experience_count",
        ),
        Index("idx_industry_experience_profile", "industry_profile_id"),
        {"schema": "readiness"},
    )

    industry_profile: Mapped["IndustryProfile"] = relationship(
        back_populates="experience_requirements"
    )
