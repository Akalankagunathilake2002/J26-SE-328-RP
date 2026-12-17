from datetime import date, datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


# Read-only schema representing an industry role or vacancy profile for selection and evaluation
class IndustryProfileListItem(BaseModel):
    industry_profile_id: uuid.UUID = Field(
        ..., description="Unique ID of the saved industry profile"
    )
    id: uuid.UUID | None = Field(
        None, description="Alias matching industry_profile_id"
    )
    source_profile_id: uuid.UUID | None = Field(
        None, description="Upstream C01 job_market.role_profiles profile_id"
    )
    profile_type: str | None = Field(
        None, description="Source profile classification: ROLE or VACANCY"
    )
    vacancy_id: uuid.UUID | None = Field(
        None, description="Upstream vacancy UUID for VACANCY profiles"
    )
    role_id: str | None = Field(
        None, description="Canonical or candidate role identifier from SSKS/C01"
    )
    candidate_role_id: uuid.UUID | None = Field(
        None, description="Candidate role UUID when mapping_status is CANDIDATE"
    )
    role_name: str = Field(
        ..., description="The current role or vacancy title stored in the industry profile"
    )
    career_level: str | None = Field(
        None, description="Career-level classification (e.g., INTERN, JUNIOR)"
    )
    domain_id: str | None = Field(
        None, description="Domain identifier (e.g., DOM-IT)"
    )
    domain_name: str | None = Field(
        None, description="Domain name (e.g., Information Technology)"
    )
    domain: str | None = Field(
        None, description="Domain category summary"
    )
    primary_observed_title: str | None = Field(
        None, description="Original observed job title from industry postings"
    )
    mapping_status: str | None = Field(
        None, description="Mapping status: VERIFIED, CANDIDATE, or UNMAPPED"
    )
    profile_version: str | None = Field(
        None, description="Profile version string"
    )
    profile_status: str | None = Field(
        None, description="Authoritative current status (PUBLISHED, ARCHIVED, DRAFT)"
    )
    is_eligible_for_readiness: bool = Field(
        True, description="Whether the live upstream profile currently meets readiness eligibility rules"
    )
    job_posting_count: int | None = None
    ads_with_text: int | None = None
    observation_period_from: date | None = None
    observation_period_to: date | None = None
    published_at: datetime | None = Field(
        None, description="Publication timestamp of the source version"
    )
    source_created_at: datetime | None = None
    received_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class IndustrySkillEvidenceOut(BaseModel):
    id: uuid.UUID
    site: str
    job_id: str
    company: str | None = None
    job_title: str | None = None
    source_date: date | None = None
    text_excerpt: str

    model_config = ConfigDict(from_attributes=True)


class IndustryProfileRequirementOut(BaseModel):
    id: uuid.UUID
    source_requirement_id: uuid.UUID
    skill_id: str | None = None
    candidate_skill_id: uuid.UUID | None = None
    standard_name: str
    primary_observed_term: str | None = None
    observed_terms: list[str] = Field(default_factory=list)
    mapping_status: str
    skill_type: str
    importance: str | None = None
    demand_weight: float
    demand_frequency: float | None = None
    job_ads_containing_skill: int | None = None
    required_proficiency_level: str | None = None
    required_proficiency_score: float | None = None
    sample_evidence: list[IndustrySkillEvidenceOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class IndustryProfileEducationOut(BaseModel):
    id: uuid.UUID
    source_education_req_id: uuid.UUID
    qualification_level: str
    accepted_fields: list[str] = Field(default_factory=list)
    completion_requirement: str
    is_mandatory: bool | None = None
    job_ads_count: int | None = None

    model_config = ConfigDict(from_attributes=True)


class IndustryProfileExperienceOut(BaseModel):
    id: uuid.UUID
    source_experience_req_id: uuid.UUID
    minimum_years: float | None = None
    relevant_experience_required: bool | None = None
    accepted_experience_types: list[str] = Field(default_factory=list)
    job_ads_count: int | None = None

    model_config = ConfigDict(from_attributes=True)


class IndustryProfileVersionOut(BaseModel):
    industry_profile_id: uuid.UUID
    source_profile_id: uuid.UUID
    profile_version: str
    profile_status: str
    is_eligible_for_readiness: bool
    published_at: datetime | None = None
    source_created_at: datetime | None = None
    received_at: datetime
    is_current: bool = False


class ProfileGovernanceCapabilitiesOut(BaseModel):
    owner_component: str = "Job Market Intelligence (C01)"
    snapshot_immutable: bool = True
    can_publish: bool = False
    can_unpublish_or_archive: bool = False
    can_edit_metadata: bool = False
    can_recover_version: bool = False
    can_inspect_history: bool = True
    missing_upstream_contracts: list[str] = Field(default_factory=list)


class IndustryProfileDetailResponse(IndustryProfileListItem):
    description: str | None = None
    observed_titles: list[str] = Field(default_factory=list)
    snapshot_profile_status: str | None = None
    eligibility_reason: str | None = None
    requirements: list[IndustryProfileRequirementOut] = Field(default_factory=list)
    core_requirement_ids: list[str] = Field(default_factory=list)
    selection_preview: dict[str, Any] | None = None
    education_requirements: list[IndustryProfileEducationOut] = Field(default_factory=list)
    experience_requirements: list[IndustryProfileExperienceOut] = Field(default_factory=list)
    version_history: list[IndustryProfileVersionOut] = Field(default_factory=list)
    governance_capabilities: ProfileGovernanceCapabilitiesOut = Field(
        default_factory=ProfileGovernanceCapabilitiesOut
    )


class IndustryProfileSyncItem(BaseModel):
    """Per-profile outcome recorded during manual industry profile synchronization."""

    source_profile_id: uuid.UUID
    snapshot_id: uuid.UUID | None = None
    profile_type: str
    role_id: str | None = None
    vacancy_id: uuid.UUID | None = None
    primary_observed_title: str
    profile_version: str
    mapping_status: str
    profile_status: str
    outcome: str
    reason: str | None = None


class IndustryProfileSyncSummary(BaseModel):
    """Summary returned after an admin-triggered industry profile synchronization."""

    synchronized_at: datetime
    triggered_by: str | None = None
    newly_discovered_count: int
    created_snapshots_count: int
    already_synchronized_count: int
    no_longer_published_count: int
    excluded_count: int
    conflict_count: int
    failed_count: int
    active_catalogue_count: int
    sync_succeeded: bool = True
    sync_status_updated: bool = False
    items: list[IndustryProfileSyncItem] = Field(default_factory=list)


class IndustryProfileSyncStatusOut(BaseModel):
    """Persisted last successful synchronisation checkpoint metadata."""

    last_successful_sync_at: datetime | None = None
    last_successful_sync_by: str | None = None
    last_active_catalogue_count: int | None = None
    history_persisted: bool = False
