from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# Deterministic explanation and impact metrics for an evaluated skill requirement
class SkillExplanationOut(BaseModel):
    industryRequirementId: str | None = Field(
        None, description="UUID string of target industry requirement"
    )
    skillName: str = Field(..., description="Required skill standard name")
    matchedSkillName: str | None = Field(
        None, description="Student demonstrated skill name if matched"
    )
    matchType: str = Field(
        ...,
        description="Matching category: EXACT, EQUIVALENT, PARTIAL_RELATIONSHIP, or NONE",
    )
    relationshipId: str | None = Field(
        None, description="Verified SSKS relationship identifier if relationship match"
    )
    relationshipType: str | None = Field(
        None, description="Verified SSKS relationship type if matched via relationship"
    )
    relationshipDirection: str | None = Field(
        None, description="Direction of verified relationship relative to student skill"
    )
    relationshipCoefficient: float | None = Field(
        None, description="Calibrated relationship coefficient between 0.0 and 1.0"
    )
    matchedViaAlias: bool = Field(
        False, description="True when an EXACT match resolved through verified alias normalization"
    )
    coverageCredit: float = Field(
        ..., description="Capability coverage credit between 0.0 and 1.0"
    )
    requiredProficiency: str | None = Field(
        None, description="Target proficiency tier required by industry, if available"
    )
    userProficiency: str | None = Field(
        None, description="Demonstrated proficiency tier from student profile"
    )
    evidenceConfidence: float | None = Field(
        None, description="Confidence score of student skill evidence (0.0 to 1.0)"
    )
    industryWeight: float | None = Field(
        None, description="Demand weight assigned to the industry requirement"
    )
    satisfaction: float | None = Field(
        None, description="Proficiency satisfaction ratio (0.0 to 1.0)"
    )
    gap: float | None = Field(None, description="Remaining capability gap (0.0 to 1.0)")
    resultStatus: str = Field(
        ...,
        description="Assessment status: MATCHED, PARTIALLY_COVERED, MISSING, or UNASSESSED",
    )
    readinessContribution: float | None = Field(
        None,
        description="Absolute score points contributed by this skill to overall readiness",
    )
    maxPotentialContribution: float | None = Field(
        None,
        description="Maximum potential score points this requirement could contribute",
    )
    explanation: str = Field(
        ..., description="Deterministic human-readable explanation of match and gap"
    )
    contributionExplanation: str = Field(
        ..., description="Deterministic explanation of readiness contribution"
    )

    model_config = ConfigDict(populate_by_name=True)


# Deterministic rationale for a ranked learning priority recommendation
class PriorityExplanationOut(BaseModel):
    skillId: str = Field(
        ..., description="Canonical skill identifier from SSKS (e.g., SK-000088)"
    )
    skillName: str = Field(..., description="Standardized preferred skill name")
    priorityRank: int = Field(..., description="1-indexed rank of learning priority")
    learningPriority: float = Field(
        ..., description="Computed priority score = demand_weight * gap"
    )
    gap: float = Field(
        ..., description="Remaining capability gap to achieve required proficiency"
    )
    requiredProficiency: str | None = Field(
        None, description="Required proficiency tier if available"
    )
    userProficiency: str | None = Field(
        None, description="Demonstrated proficiency tier if present"
    )
    demandWeight: float | None = Field(
        None, description="Industry demand weight of the requirement"
    )
    explanation: str = Field(
        ..., description="Deterministic explanation for learning priority ranking"
    )

    model_config = ConfigDict(populate_by_name=True)


# Explanation of a verified semantic relationship used during matching
class RelationshipExplanationOut(BaseModel):
    relationshipId: str = Field(
        ..., description="Verified SSKS relationship identifier"
    )
    relationshipType: str | None = Field(
        None, description="Verified SSKS relationship type"
    )
    relationshipDirection: str | None = Field(
        None, description="Relationship direction relative to student skill"
    )
    relationshipCoefficient: float | None = Field(
        None, description="Calibrated relationship coefficient"
    )
    requiredSkillName: str = Field(
        ..., description="Target required industry skill name"
    )
    matchedSkillName: str = Field(
        ..., description="Demonstrated student skill name providing coverage"
    )
    coverageCredit: float = Field(
        ..., description="Coverage credit granted by the verified relationship"
    )
    explanation: str = Field(
        ..., description="Deterministic explanation of verified relationship match"
    )

    model_config = ConfigDict(populate_by_name=True)


# Qualitative summary and requirement breakdown of the overall readiness score
class ReadinessSummaryOut(BaseModel):
    readinessScore: float | None = Field(
        None,
        description="Overall career readiness score on a 0-100 percentage scale, or None if unavailable",
    )
    tier: str = Field(
        ...,
        description="Qualitative tier: High Readiness, Moderate Readiness, Developing Readiness, or Low Readiness",
    )
    interpretation: str = Field(
        ..., description="Deterministic interpretation of the overall score"
    )
    totalRequirements: int = Field(
        ..., description="Total industry requirements evaluated"
    )
    assessableRequirements: int = Field(
        ..., description="Assessable requirements included in readiness scoring"
    )
    satisfiedCount: int = Field(
        ..., description="Number of requirements fully satisfied"
    )
    partialCount: int = Field(
        ..., description="Number of requirements partially satisfied"
    )
    deficientCount: int = Field(
        ..., description="Number of requirements with deficient satisfaction"
    )
    missingCount: int = Field(
        ..., description="Number of requirements with no demonstrated skills"
    )
    unassessedCount: int = Field(
        ..., description="Number of requirements excluded due to unresolved mapping"
    )
    summaryText: str = Field(
        ..., description="Comprehensive deterministic summary narrative"
    )

    model_config = ConfigDict(populate_by_name=True)


# Separate education comparison outcome exposed alongside skill readiness
class EducationAssessmentOut(BaseModel):
    educationRequirementId: str
    requiredQualificationLevel: str | None = None
    acceptedFields: list[str] = Field(default_factory=list)
    completionRequirement: str | None = None
    isMandatory: bool | None = None
    matchedStudentQualification: str | None = None
    matchedStudentField: str | None = None
    matchedStudentCompletionStatus: str | None = None
    assessmentStatus: str
    qualificationMatch: bool | None = None
    fieldMatch: bool | None = None
    completionMatch: bool | None = None
    explanation: str

    model_config = ConfigDict(populate_by_name=True)


# Per-record evidence item attached to an experience requirement explanation
class ExperienceEvidenceReportOut(BaseModel):
    userExperienceId: str
    position: str | None = None
    experienceType: str | None = None
    countedMonths: int
    isExcluded: bool
    exclusionReason: str | None = None
    relevanceNotes: str | None = None

    model_config = ConfigDict(populate_by_name=True)


# Separate experience duration and relevance outcome exposed alongside skill readiness
class ExperienceAssessmentOut(BaseModel):
    experienceRequirementId: str
    minimumYears: float | None = None
    requiredMonths: int | None = None
    qualifyingMonths: int | None = None
    relevantExperienceRequired: bool | None = None
    acceptedExperienceTypes: list[str] = Field(default_factory=list)
    experienceTypeMatch: bool | None = None
    relevanceMatch: bool | None = None
    assessmentStatus: str
    explanation: str
    evidence: list[ExperienceEvidenceReportOut] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


# Complete explanation report response payload for C04 and diagnostic consumers
class AnalysisReportResponse(BaseModel):
    analysisId: str = Field(
        ..., description="Unique UUID string of the completed analysis"
    )
    user_id: str = Field(..., description="User UUID string")
    roleId: str = Field(..., description="Target industry role identifier")
    roleName: str = Field(..., description="Target industry role title")
    status: str = Field(..., description="Analysis lifecycle status (COMPLETED)")
    startedAt: datetime = Field(
        ..., description="Timestamp when analysis was created or started"
    )
    completedAt: datetime | None = Field(
        None, description="Timestamp when analysis finished"
    )
    reportVersion: str = Field(
        "1.0", description="Version of the explanation report schema"
    )
    generatedAt: datetime = Field(
        ..., description="Timestamp when explanation report was generated"
    )
    readinessSummary: ReadinessSummaryOut = Field(
        ..., description="Overall readiness evaluation and qualitative summary"
    )
    skillExplanations: list[SkillExplanationOut] = Field(
        default_factory=list,
        description="Per-skill match, gap, and contribution explanations",
    )
    priorityExplanations: list[PriorityExplanationOut] = Field(
        default_factory=list,
        description="Ranked learning priority explanations",
    )
    relationshipExplanations: list[RelationshipExplanationOut] = Field(
        default_factory=list,
        description="Verified skill relationship explanations",
    )
    educationAssessments: list[EducationAssessmentOut] = Field(
        default_factory=list,
        description="Separate education requirement comparisons (excluded from skill score)",
    )
    experienceAssessments: list[ExperienceAssessmentOut] = Field(
        default_factory=list,
        description="Separate experience requirement comparisons (excluded from skill score)",
    )
    selectionDiagnostics: dict[str, Any] | None = Field(
        None,
        description="Core-skill selection policy metadata, counts, and per-requirement decisions",
    )
    extendedRequirements: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Lower-demand or supplementary industry requirements excluded from core scoring",
    )
    questionnaireSummary: dict[str, Any] | None = Field(
        None,
        description="Persisted questionnaire questions, submitted answers, and self-reported provenance",
    )

    model_config = ConfigDict(populate_by_name=True)
