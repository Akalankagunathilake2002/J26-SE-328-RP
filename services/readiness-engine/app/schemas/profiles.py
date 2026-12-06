from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field


# Read-only schema representing an industry role profile for selection and evaluation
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
    role_id: str | None = Field(
        None, description="Canonical or candidate role identifier from SSKS/C01"
    )
    role_name: str = Field(
        ..., description="The current role name stored in the industry profile"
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
    profile_version: str | None = Field(
        None, description="Profile version string"
    )
    profile_status: str | None = Field(
        None, description="Authoritative current status (PUBLISHED, ARCHIVED, DRAFT)"
    )
    published_at: datetime | None = Field(
        None, description="Publication timestamp of the source version"
    )

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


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
    items: list[IndustryProfileSyncItem] = Field(default_factory=list)
