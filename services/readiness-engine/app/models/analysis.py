import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.profiles import (
        IndustryProfile,
        IndustryProfileEducation,
        IndustryProfileExperience,
        IndustryProfileRequirement,
        UserProfileEducation,
        UserProfileExperience,
        UserSkillProfile,
        UserSkillProfileSkill,
    )


class AnalysisStatus(str, Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Analysis(Base):
    """One readiness analysis run against fixed student and industry snapshots."""

    __tablename__ = "analyses"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.user_skill_profiles.id",
            name="fk_analysis_student_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.industry_profiles.id",
            name="fk_analysis_industry_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    ssks_knowledge_version: Mapped[str] = mapped_column(String(100), nullable=False)
    matching_method: Mapped[str] = mapped_column(String(30), nullable=False)
    scoring_config_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default=text("'PENDING'"),
    )
    readiness_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True
    )
    total_demand_weight: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 4), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failure_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "user_skill_profile_id",
            "industry_profile_id",
            name="uq_analysis_profile_pair",
        ),
        CheckConstraint(
            "matching_method IN ('EXACT_BASELINE','RELATIONSHIP_AWARE')",
            name="chk_analysis_matching_method",
        ),
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','COMPLETED','FAILED')",
            name="chk_analysis_status",
        ),
        CheckConstraint(
            "readiness_percentage IS NULL OR readiness_percentage BETWEEN 0 AND 100",
            name="chk_analysis_score",
        ),
        CheckConstraint(
            "total_demand_weight IS NULL OR total_demand_weight >= 0",
            name="chk_analysis_weight_total",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="chk_analysis_timestamps",
        ),
        CheckConstraint(
            "status <> 'COMPLETED' OR (readiness_percentage IS NOT NULL AND completed_at IS NOT NULL)",
            name="chk_analysis_completed_fields",
        ),
        Index("idx_analyses_user_history", "user_id", started_at.desc()),
        Index("idx_analyses_status_history", "status", started_at.desc()),
        {"schema": "readiness"},
    )

    user_skill_profile: Mapped["UserSkillProfile"] = relationship("UserSkillProfile")
    industry_profile: Mapped["IndustryProfile"] = relationship("IndustryProfile")

    skill_results: Mapped[list["AnalysisSkillResult"]] = relationship(
        back_populates="analysis",
        foreign_keys="[AnalysisSkillResult.analysis_id, AnalysisSkillResult.user_skill_profile_id, AnalysisSkillResult.industry_profile_id]",
    )
    priority_skills: Mapped[list["AnalysisPrioritySkill"]] = relationship(
        back_populates="analysis",
        order_by="AnalysisPrioritySkill.priority_rank",
    )
    reports: Mapped[list["AnalysisReport"]] = relationship(
        back_populates="analysis",
        order_by="AnalysisReport.generated_at.desc()",
    )
    candidate_discovery_runs: Mapped[list["CandidateDiscoveryRun"]] = relationship(
        back_populates="analysis"
    )
    education_results: Mapped[list["AnalysisEducationResult"]] = relationship(
        back_populates="analysis",
        foreign_keys="[AnalysisEducationResult.analysis_id, AnalysisEducationResult.user_skill_profile_id, AnalysisEducationResult.industry_profile_id]",
    )
    experience_results: Mapped[list["AnalysisExperienceResult"]] = relationship(
        back_populates="analysis",
        foreign_keys="[AnalysisExperienceResult.analysis_id, AnalysisExperienceResult.user_skill_profile_id, AnalysisExperienceResult.industry_profile_id]",
    )


class AnalysisSkillResult(Base):
    """Per-requirement skill assessment result with full scoring and SSKS provenance."""

    __tablename__ = "analysis_skill_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    industry_requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    user_skill_profile_skill_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    match_type: Mapped[str] = mapped_column(String(30), nullable=False)
    relationship_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    relationship_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    relationship_direction: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )
    relationship_coefficient: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    industry_weight: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    required_proficiency_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    user_proficiency_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    coverage_coefficient: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    proficiency_alignment: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    evidence_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    capability_coverage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    readiness_satisfaction: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    gap: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    weighted_contribution: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 4), nullable=True
    )
    result_status: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "user_skill_profile_id", "industry_profile_id"],
            [
                "readiness.analyses.analysis_id",
                "readiness.analyses.user_skill_profile_id",
                "readiness.analyses.industry_profile_id",
            ],
            name="fk_skill_result_analysis_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["industry_requirement_id", "industry_profile_id"],
            [
                "readiness.industry_profile_requirements.id",
                "readiness.industry_profile_requirements.industry_profile_id",
            ],
            name="fk_skill_result_requirement_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["user_skill_profile_skill_id", "user_skill_profile_id"],
            [
                "readiness.user_skill_profile_skills.id",
                "readiness.user_skill_profile_skills.user_skill_profile_id",
            ],
            name="fk_skill_result_student_skill_pair",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "analysis_id",
            "industry_requirement_id",
            name="uq_analysis_requirement_result",
        ),
        CheckConstraint(
            "match_type IN ('EXACT','EQUIVALENT','PARTIAL_RELATIONSHIP','NONE')",
            name="chk_skill_result_match_type",
        ),
        CheckConstraint(
            "result_status IN ('MATCHED','PARTIALLY_COVERED','MISSING','UNASSESSED')",
            name="chk_skill_result_status",
        ),
        CheckConstraint(
            "(relationship_coefficient IS NULL OR relationship_coefficient BETWEEN 0 AND 1) AND "
            "(industry_weight BETWEEN 0 AND 1) AND "
            "(required_proficiency_score IS NULL OR required_proficiency_score BETWEEN 0 AND 1) AND "
            "(user_proficiency_score IS NULL OR user_proficiency_score BETWEEN 0 AND 1) AND "
            "(coverage_coefficient IS NULL OR coverage_coefficient BETWEEN 0 AND 1) AND "
            "(proficiency_alignment IS NULL OR proficiency_alignment BETWEEN 0 AND 1) AND "
            "(evidence_confidence IS NULL OR evidence_confidence BETWEEN 0 AND 1) AND "
            "(capability_coverage IS NULL OR capability_coverage BETWEEN 0 AND 1) AND "
            "(readiness_satisfaction IS NULL OR readiness_satisfaction BETWEEN 0 AND 1) AND "
            "(gap IS NULL OR gap BETWEEN 0 AND 1) AND "
            "(weighted_contribution IS NULL OR weighted_contribution >= 0)",
            name="chk_skill_result_numeric_ranges",
        ),
        Index("idx_skill_results_analysis", "analysis_id"),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(
        back_populates="skill_results",
        foreign_keys=[analysis_id, user_skill_profile_id, industry_profile_id],
    )
    industry_requirement: Mapped["IndustryProfileRequirement"] = relationship(
        "IndustryProfileRequirement",
        foreign_keys=[industry_requirement_id, industry_profile_id],
        overlaps="analysis,skill_results",
    )
    user_skill_profile_skill: Mapped["UserSkillProfileSkill | None"] = relationship(
        "UserSkillProfileSkill",
        foreign_keys=[user_skill_profile_skill_id, user_skill_profile_id],
        overlaps="analysis,skill_results",
    )


class AnalysisPrioritySkill(Base):
    """Ranked learning priorities serialized to C04."""

    __tablename__ = "analysis_priority_skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.analyses.analysis_id",
            name="fk_priority_analysis",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    skill_id: Mapped[str] = mapped_column(String(50), nullable=False)
    skill_name: Mapped[str] = mapped_column(String(255), nullable=False)
    priority_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    learning_priority: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    gap: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    required_proficiency_level: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("analysis_id", "priority_rank", name="uq_priority_rank"),
        UniqueConstraint("analysis_id", "skill_id", name="uq_priority_skill"),
        CheckConstraint("priority_rank > 0", name="chk_priority_rank"),
        CheckConstraint(
            "learning_priority BETWEEN 0 AND 1",
            name="chk_priority_learning_value",
        ),
        CheckConstraint("gap BETWEEN 0 AND 1", name="chk_priority_gap"),
        CheckConstraint(
            "required_proficiency_level IS NULL OR required_proficiency_level IN "
            "('BEGINNER','INTERMEDIATE','ADVANCED')",
            name="chk_priority_proficiency_level",
        ),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="priority_skills")


class AnalysisReport(Base):
    """Versioned report or serialized payload generated for an analysis."""

    __tablename__ = "analysis_reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.analyses.analysis_id",
            name="fk_report_analysis",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    generation_method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="GENERATED",
        server_default=text("'GENERATED'"),
    )
    report_type: Mapped[str] = mapped_column(String(30), nullable=False)
    report_version: Mapped[str] = mapped_column(String(30), nullable=False)
    report_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "report_type",
            "report_version",
            name="uq_analysis_report_version",
        ),
        CheckConstraint(
            "report_type IN ('BASELINE','EXPLANATION','C04_PAYLOAD')",
            name="chk_report_type",
        ),
        CheckConstraint(
            "generation_method IN ('RULE_BASED','TEMPLATE','SERIALIZED_PAYLOAD')",
            name="chk_report_generation_method",
        ),
        CheckConstraint(
            "status IN ('GENERATED','FAILED')",
            name="chk_report_status",
        ),
        CheckConstraint(
            "jsonb_typeof(report_payload) = 'object'",
            name="chk_report_payload_object",
        ),
        Index("idx_reports_analysis_type", "analysis_id", "report_type"),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(back_populates="reports")


class CandidateDiscoveryRun(Base):
    """Audit record for optional embedding-based candidate relationship discovery."""

    __tablename__ = "candidate_discovery_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "readiness.analyses.analysis_id",
            name="fk_discovery_analysis",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
        server_default=text("'PENDING'"),
    )
    embedding_model: Mapped[str] = mapped_column(String(150), nullable=False)
    similarity_threshold: Mapped[Decimal] = mapped_column(
        Numeric(6, 5), nullable=False
    )
    max_submissions: Mapped[int] = mapped_column(Integer, nullable=False)
    candidates_submitted_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    skills_requested_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    skills_missing_embedding_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    skills_unready_embedding_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    pairs_evaluated_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    pairs_above_threshold_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    already_exists_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    failed_submissions_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','PROCESSING','COMPLETED','PARTIAL','FAILED')",
            name="chk_discovery_status",
        ),
        CheckConstraint(
            "similarity_threshold BETWEEN -1 AND 1",
            name="chk_discovery_threshold",
        ),
        CheckConstraint(
            "max_submissions >= 0 AND candidates_submitted_count >= 0",
            name="chk_discovery_counts",
        ),
        CheckConstraint(
            "skills_requested_count >= 0 AND skills_missing_embedding_count >= 0 "
            "AND skills_unready_embedding_count >= 0 AND pairs_evaluated_count >= 0 "
            "AND pairs_above_threshold_count >= 0 AND already_exists_count >= 0 "
            "AND failed_submissions_count >= 0",
            name="chk_discovery_telemetry_counts",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="chk_discovery_timestamps",
        ),
        Index("idx_candidate_runs_history", "analysis_id", started_at.desc()),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(
        back_populates="candidate_discovery_runs"
    )


class AnalysisEducationResult(Base):
    """Per-requirement education assessment outcome; excluded from skill readiness."""

    __tablename__ = "analysis_education_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    education_requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    matched_user_education_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    assessment_status: Mapped[str] = mapped_column(String(35), nullable=False)
    qualification_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    field_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    completion_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    assessment_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "user_skill_profile_id", "industry_profile_id"],
            [
                "readiness.analyses.analysis_id",
                "readiness.analyses.user_skill_profile_id",
                "readiness.analyses.industry_profile_id",
            ],
            name="fk_education_result_analysis_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["education_requirement_id", "industry_profile_id"],
            [
                "readiness.industry_profile_education.id",
                "readiness.industry_profile_education.industry_profile_id",
            ],
            name="fk_education_result_requirement_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["matched_user_education_id", "user_skill_profile_id"],
            [
                "readiness.user_profile_education.id",
                "readiness.user_profile_education.user_skill_profile_id",
            ],
            name="fk_education_result_student_record_pair",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "analysis_id",
            "education_requirement_id",
            name="uq_analysis_education_requirement",
        ),
        CheckConstraint(
            "assessment_status IN "
            "('MET','PARTIAL_OR_IN_PROGRESS','NOT_MET','STUDENT_DATA_UNAVAILABLE')",
            name="chk_education_assessment_status",
        ),
        Index("idx_education_results_analysis", "analysis_id"),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(
        back_populates="education_results",
        foreign_keys=[analysis_id, user_skill_profile_id, industry_profile_id],
    )
    education_requirement: Mapped["IndustryProfileEducation"] = relationship(
        "IndustryProfileEducation",
        foreign_keys=[education_requirement_id, industry_profile_id],
        overlaps="analysis,education_results",
    )
    matched_user_education: Mapped["UserProfileEducation | None"] = relationship(
        "UserProfileEducation",
        foreign_keys=[matched_user_education_id, user_skill_profile_id],
        overlaps="analysis,education_results",
    )


class AnalysisExperienceResult(Base):
    """Per-requirement experience assessment outcome; excluded from skill readiness."""

    __tablename__ = "analysis_experience_results"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    industry_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    experience_requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    assessment_status: Mapped[str] = mapped_column(String(35), nullable=False)
    required_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qualifying_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    experience_type_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    relevance_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    assessment_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "user_skill_profile_id", "industry_profile_id"],
            [
                "readiness.analyses.analysis_id",
                "readiness.analyses.user_skill_profile_id",
                "readiness.analyses.industry_profile_id",
            ],
            name="fk_experience_result_analysis_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["experience_requirement_id", "industry_profile_id"],
            [
                "readiness.industry_profile_experience.id",
                "readiness.industry_profile_experience.industry_profile_id",
            ],
            name="fk_experience_result_requirement_pair",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "analysis_id",
            "experience_requirement_id",
            name="uq_analysis_experience_requirement",
        ),
        UniqueConstraint(
            "id",
            "user_skill_profile_id",
            name="uq_experience_result_id_profile",
        ),
        CheckConstraint(
            "assessment_status IN ('MET','PARTIAL','NOT_MET','STUDENT_DATA_UNAVAILABLE')",
            name="chk_experience_assessment_status",
        ),
        CheckConstraint(
            "(required_months IS NULL OR required_months >= 0) AND "
            "(qualifying_months IS NULL OR qualifying_months >= 0)",
            name="chk_experience_months",
        ),
        Index("idx_experience_results_analysis", "analysis_id"),
        {"schema": "readiness"},
    )

    analysis: Mapped["Analysis"] = relationship(
        back_populates="experience_results",
        foreign_keys=[analysis_id, user_skill_profile_id, industry_profile_id],
    )
    experience_requirement: Mapped["IndustryProfileExperience"] = relationship(
        "IndustryProfileExperience",
        foreign_keys=[experience_requirement_id, industry_profile_id],
        overlaps="analysis,experience_results",
    )
    evidence: Mapped[list["AnalysisExperienceEvidence"]] = relationship(
        back_populates="experience_result",
        foreign_keys="[AnalysisExperienceEvidence.analysis_experience_result_id, AnalysisExperienceEvidence.user_skill_profile_id]",
    )


class AnalysisExperienceEvidence(Base):
    """Per-record experience evidence explaining counted and excluded months."""

    __tablename__ = "analysis_experience_evidence"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    analysis_experience_result_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    user_skill_profile_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    user_experience_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    counted_months: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    is_excluded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    exclusion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevance_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_experience_result_id", "user_skill_profile_id"],
            [
                "readiness.analysis_experience_results.id",
                "readiness.analysis_experience_results.user_skill_profile_id",
            ],
            name="fk_experience_evidence_result_pair",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["user_experience_id", "user_skill_profile_id"],
            [
                "readiness.user_profile_experience.id",
                "readiness.user_profile_experience.user_skill_profile_id",
            ],
            name="fk_experience_evidence_student_record_pair",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "analysis_experience_result_id",
            "user_experience_id",
            name="uq_experience_evidence_record",
        ),
        CheckConstraint(
            "counted_months >= 0",
            name="chk_experience_evidence_months",
        ),
        CheckConstraint(
            "NOT is_excluded OR (counted_months = 0 AND exclusion_reason IS NOT NULL)",
            name="chk_experience_evidence_exclusion",
        ),
        Index("idx_experience_evidence_result", "analysis_experience_result_id"),
        {"schema": "readiness"},
    )

    experience_result: Mapped["AnalysisExperienceResult"] = relationship(
        back_populates="evidence",
        foreign_keys=[analysis_experience_result_id, user_skill_profile_id],
    )
    user_experience: Mapped["UserProfileExperience"] = relationship(
        "UserProfileExperience",
        foreign_keys=[user_experience_id, user_skill_profile_id],
        overlaps="evidence,experience_result",
    )
