import uuid
from datetime import date, datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator


# Request payload for initiating a career readiness analysis run
class AnalysisCreateRequest(BaseModel):
    user_skill_profile_id: uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("user_skill_profile_id", "userSkillProfileId"),
        description="UUID of the student's UserSkillProfile",
    )
    industry_profile_id: uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("industry_profile_id", "industryProfileId"),
        description="UUID of the target IndustryProfile",
    )
    user_id: uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("user_id", "userId"),
        description="User UUID used to resolve the latest active student profile",
    )
    role_id: str | None = Field(
        None,
        validation_alias=AliasChoices("role_id", "roleId"),
        description="Canonical or candidate role identifier (e.g., RL-000003)",
    )
    career_level: str | None = Field(
        None,
        validation_alias=AliasChoices("career_level", "careerLevel"),
        description="Target career level for ROLE resolution (e.g., INTERN, JUNIOR, MID_LEVEL, SENIOR)",
    )
    domain_id: str | None = Field(
        None,
        validation_alias=AliasChoices("domain_id", "domainId"),
        description="Optional domain identifier for server-side ROLE validation (e.g., DOM-IT)",
    )
    target_type: str | None = Field(
        None,
        validation_alias=AliasChoices("target_type", "targetType"),
        description="Optional explicit target type guard: ROLE or VACANCY",
    )
    matching_method: str | None = Field(
        None,
        validation_alias=AliasChoices("matching_method", "matchingMethod"),
        description="Optional matching method override; backend automatically controls dual matching",
    )
    scoring_config_version: str = Field(
        "1.0",
        validation_alias=AliasChoices("scoring_config_version", "scoringConfigVersion"),
        description="Configuration version for deterministic scoring reproducibility",
    )
    snapshot_id: uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("snapshot_id", "snapshotId"),
        description="Deprecated optional field retained for request compatibility; v1.2 queries live SSKS",
    )
    questionnaire_responses: list[dict[str, Any]] | None = Field(
        None,
        validation_alias=AliasChoices("questionnaire_responses", "questionnaireResponses"),
        description="Optional experience-oriented questionnaire responses captured for snapshot reproducibility",
    )

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    # Prevent ambiguous profile selection by requiring explicit student and role targets
    @model_validator(mode="after")
    def validate_profile_selection(self) -> "AnalysisCreateRequest":
        if self.user_skill_profile_id is None and self.user_id is None:
            raise ValueError(
                "Ambiguous profile selection: either 'user_skill_profile_id' or 'user_id' must be specified to select a student profile"
            )
        if self.industry_profile_id is None and self.role_id is None:
            raise ValueError(
                "Ambiguous profile selection: either 'industry_profile_id' or 'role_id' must be specified to select a target industry profile"
            )
        return self


# Item in the C04 prioritySkills list conforming to the v1.2 contract
class PrioritySkillOut(BaseModel):
    skillId: str = Field(..., description="Canonical skill identifier from SSKS")
    skillName: str = Field(..., description="Standardized preferred name of the skill")
    priorityRank: int = Field(..., description="1-indexed rank of learning priority")
    learningPriority: float = Field(
        ..., description="Computed priority score = demand_weight * gap (0.0 to 1.0)"
    )
    gap: float = Field(
        ..., description="Remaining capability gap to achieve required proficiency (0.0 to 1.0)"
    )
    requiredProficiencyLevel: str | None = Field(
        None,
        description="Required industry proficiency tier (BEGINNER, INTERMEDIATE, ADVANCED), if available",
    )
    gapLevel: str | None = Field(
        None,
        description="Gap classification status from readiness assessment (e.g. MISSING, PARTIALLY_COVERED)",
    )
    currentProficiencyLevel: str | None = Field(
        None,
        description="Student proficiency tier from matched profile skill (BEGINNER, INTERMEDIATE, ADVANCED), if available",
    )
    evidenceSource: str | None = Field(
        None,
        description="Source of student proficiency evidence (e.g. SELF_REPORTED, ASSESSMENT, INFERRED, NOT_ASSESSED)",
    )
    confidence: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Evidence confidence score on a 0-1 normalized scale",
    )
    demandWeight: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Industry demand weight for the skill requirement (0.0 to 1.0)",
    )
    studentProficiency: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Normalized student proficiency score (0.0 to 1.0)",
    )
    requiredProficiency: float | None = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Normalized required industry proficiency score (0.0 to 1.0)",
    )

    model_config = ConfigDict(populate_by_name=True)


# Target C04 external JSON response shape (normalized 0-1 readiness scale)
class C04AnalysisResponse(BaseModel):
    analysisId: str = Field(
        ..., description="Unique UUID string of the completed analysis"
    )
    user_id: str = Field(..., description="User UUID string")
    roleId: str = Field(..., description="Target role identifier")
    roleName: str = Field(..., description="Target role title")
    readinessScore: float | None = Field(
        None, description="Overall career readiness score on a 0-1 normalized scale"
    )
    baselineReadinessScore: float | None = Field(
        None,
        description="Baseline readiness score using exact matching only on a 0-1 normalized scale",
    )
    analysisType: str | None = Field(
        None, description="Target analysis profile type (ROLE or VACANCY)"
    )
    vacancyId: str | None = Field(
        None, description="Vacancy UUID string when analysisType is VACANCY"
    )
    careerLevel: str | None = Field(
        None, description="Target career level (e.g. INTERN, JUNIOR, MID_LEVEL, SENIOR)"
    )
    industryProfileId: str | None = Field(
        None, description="UUID string of the evaluated industry profile snapshot"
    )
    userSkillProfileId: str | None = Field(
        None, description="UUID string of the evaluated student skill profile snapshot"
    )
    profileVersionId: str | None = Field(
        None, description="Version identifier of the evaluated student skill profile"
    )
    industryProfileVersion: str | None = Field(
        None, description="Version identifier of the evaluated industry profile"
    )
    scoringConfigVersion: str | None = Field(
        None, description="Scoring configuration version used for this analysis"
    )
    generatedAt: datetime | None = Field(
        None, description="Timestamp when the analysis completed"
    )
    prioritySkills: list[PrioritySkillOut] = Field(
        default_factory=list,
        description="Ranked list of actionable skill gaps for learning",
    )

    model_config = ConfigDict(populate_by_name=True)


# Per-skill detailed assessment output aligned with v1.2 analysis_skill_results
class SkillResultDetailOut(BaseModel):
    id: uuid.UUID
    industry_requirement_id: uuid.UUID
    user_skill_profile_skill_id: uuid.UUID | None = None
    required_skill_name: str
    matched_skill_name: str | None = None
    match_type: str
    relationship_id: uuid.UUID | None = None
    relationship_type: str | None = None
    relationship_direction: str | None = None
    relationship_coefficient: float | None = None
    industry_weight: float
    required_proficiency_level: str | None = None
    required_proficiency_score: float | None = None
    user_proficiency_level: str | None = None
    user_proficiency_score: float | None = None
    proficiency_source: str | None = None
    coverage_coefficient: float | None = None
    proficiency_alignment: float | None = None
    evidence_confidence: float | None = None
    capability_coverage: float | None = None
    readiness_satisfaction: float | None = None
    gap: float | None = None
    weighted_contribution: float | None = None
    result_status: str

    model_config = ConfigDict(from_attributes=True)


# Detailed education assessment result aligned with v1.2 analysis_education_results
class EducationResultDetailOut(BaseModel):
    id: uuid.UUID
    education_requirement_id: uuid.UUID
    matched_user_education_id: uuid.UUID | None = None
    required_qualification_level: str | None = None
    accepted_fields: list[str] = Field(default_factory=list)
    completion_requirement: str | None = None
    is_mandatory: bool | None = None
    student_qualification_level: str | None = None
    student_field_of_study: str | None = None
    student_completion_status: str | None = None
    assessment_status: str
    qualification_match: bool | None = None
    field_match: bool | None = None
    completion_match: bool | None = None
    assessment_notes: str | None = None

    model_config = ConfigDict(from_attributes=True)


# Per-record experience evidence explaining counted and excluded months
class ExperienceEvidenceOut(BaseModel):
    id: uuid.UUID
    user_experience_id: uuid.UUID
    position: str | None = None
    experience_type: str | None = None
    organisation: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None
    counted_months: int
    is_excluded: bool
    exclusion_reason: str | None = None
    relevance_notes: str | None = None

    model_config = ConfigDict(from_attributes=True)


# Detailed experience assessment result aligned with v1.2 analysis_experience_results
class ExperienceResultDetailOut(BaseModel):
    id: uuid.UUID
    experience_requirement_id: uuid.UUID
    minimum_years: float | None = None
    relevant_experience_required: bool | None = None
    accepted_experience_types: list[str] = Field(default_factory=list)
    assessment_status: str
    required_months: int | None = None
    qualifying_months: int | None = None
    experience_type_match: bool | None = None
    relevance_match: bool | None = None
    assessment_notes: str | None = None
    evidence: list[ExperienceEvidenceOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


# Detailed analysis status and persistence record aligned with v1.2 readiness.analyses
class AnalysisDetailResponse(BaseModel):
    analysis_id: uuid.UUID
    user_id: uuid.UUID
    user_skill_profile_id: uuid.UUID
    user_profile_version: str | None = None
    industry_profile_id: uuid.UUID
    industry_profile_version: str | None = None
    ssks_knowledge_version: str
    role_id: str | None = None
    role_name: str | None = None
    profile_type: str | None = None
    career_level: str | None = None
    matching_method: str
    scoring_config_version: str
    readiness_percentage: float | None = None
    baseline_readiness_percentage: float | None = None
    total_demand_weight: float | None = None
    status: str
    started_at: datetime
    completed_at: datetime | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    skill_results: list[SkillResultDetailOut] = Field(default_factory=list)
    priority_skills: list[PrioritySkillOut] = Field(default_factory=list)
    education_results: list[EducationResultDetailOut] = Field(default_factory=list)
    experience_results: list[ExperienceResultDetailOut] = Field(default_factory=list)
    c04_payload: dict[str, Any] | None = None
    selection_diagnostics: dict[str, Any] | None = None
    extended_requirements: list[dict[str, Any]] = Field(default_factory=list)
    questionnaire_summary: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


# Summary item returned by analysis history endpoints (0-100 UI scale with compatibility aliases)
class AnalysisHistoryItem(BaseModel):
    # Core identifiers and profile relationships
    analysis_id: uuid.UUID = Field(
        ..., description="Unique UUID identifier of the analysis"
    )
    analysisId: str = Field(..., description="Compatibility alias for analysis_id")
    user_id: uuid.UUID = Field(
        ..., description="User UUID associated with student skill profile"
    )
    user_skill_profile_id: uuid.UUID = Field(
        ..., description="UUID of the student skill profile snapshot evaluated"
    )
    industry_profile_id: uuid.UUID = Field(
        ..., description="UUID of the target industry profile snapshot evaluated"
    )
    ssks_knowledge_version: str | None = Field(
        None, description="Analysis-scoped SSKS provenance descriptor used during execution"
    )

    # Target role or vacancy information
    role_id: str = Field(
        ..., description="Target role or vacancy identifier (e.g. RL-000003)"
    )
    roleId: str = Field(..., description="Compatibility alias for role_id")
    role_name: str | None = Field(
        None, description="Target role observed title if available"
    )
    roleName: str | None = Field(None, description="Compatibility alias for role_name")
    profile_type: str | None = Field(
        None, description="Industry snapshot type: ROLE or VACANCY"
    )
    career_level: str | None = Field(
        None, description="Career level of the target role (e.g. JUNIOR, MID_LEVEL)"
    )

    # Configuration, UI 0-100 readiness percentages, and v1.2 lifecycle status
    matching_method: str = Field(
        "RELATIONSHIP_AWARE", description="Matching method used in analysis"
    )
    scoring_config_version: str | None = Field(
        None, description="Scoring configuration version"
    )
    readiness_percentage: float | None = Field(
        None,
        description="Overall career readiness percentage on a 0-100 scale, or None if uncalculated",
    )
    readinessScore: float | None = Field(
        None,
        description="UI compatibility alias mapped to readiness_percentage (0-100 scale)",
    )
    baseline_readiness_percentage: float | None = Field(
        None,
        description="Baseline readiness percentage using exact matching on a 0-100 scale",
    )
    baselineReadinessScore: float | None = Field(
        None,
        description="UI compatibility alias mapped to baseline_readiness_percentage (0-100 scale)",
    )
    status: str = Field(
        ..., description="Analysis status: PENDING, PROCESSING, COMPLETED, or FAILED"
    )
    failure_code: str | None = Field(
        None, description="Structured failure code if status is FAILED"
    )
    failure_message: str | None = Field(
        None, description="Failure diagnostic details if status is FAILED"
    )
    started_at: datetime = Field(
        ..., description="Timestamp when analysis was created or started"
    )
    createdAt: datetime = Field(..., description="Compatibility alias for started_at")
    completed_at: datetime | None = Field(
        None, description="Timestamp when analysis completed or failed"
    )
    completedAt: datetime | None = Field(
        None, description="Compatibility alias for completed_at"
    )

    model_config = ConfigDict(populate_by_name=True)


# Paginated list of analysis history items
class AnalysisHistoryResponse(BaseModel):
    items: list[AnalysisHistoryItem] = Field(
        default_factory=list, description="Paginated analysis history items"
    )
    total: int = Field(..., ge=0, description="Total number of matching analyses")
    limit: int = Field(..., ge=1, description="Page size limit")
    offset: int = Field(..., ge=0, description="Page offset")

    model_config = ConfigDict(populate_by_name=True)


# Candidate discovery execution record for audit and tracking
class CandidateDiscoveryRunOut(BaseModel):
    id: uuid.UUID
    analysis_id: uuid.UUID
    embedding_model: str
    similarity_threshold: float
    max_submissions: int | None = None
    status: str
    candidates_submitted_count: int
    skills_requested_count: int = 0
    skills_missing_embedding_count: int = 0
    skills_unready_embedding_count: int = 0
    pairs_evaluated_count: int = 0
    pairs_above_threshold_count: int = 0
    already_exists_count: int = 0
    failed_submissions_count: int = 0
    started_at: datetime
    completed_at: datetime | None = None
    error_summary: str | None = None

    model_config = ConfigDict(from_attributes=True)
