import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.background import EducationEntry, ExperienceEntry
from app.schemas.evidence import SourceType
from app.schemas.extraction import (
    ConfidenceLevel, EvidenceContribution, SectionType, SkillMention, UnlinkedSpan,
)


class ProfileDocument(BaseModel):
    """One submitted document and what was found in it."""

    name: str
    source_type: SourceType
    type_detected_by: str | None = Field(
        None, description="How the type was detected: structure, model (certificate or experience "
                    "letter model), meaning, or "
                    "github; wording or layout when the certificate model is off")
    type_confidence: float | None = None
    sections: list[SectionType]
    skill_count: int


class ProfileSkill(BaseModel):
    """One skill with the evidence from every document fused into one confidence (TAF tasks 2, 7)."""

    skill_id: str
    name: str
    confidence: float
    confidence_level: ConfidenceLevel
    evidence: list[EvidenceContribution]
    documents: list[str] = Field(description="Documents that mention the skill")
    source_types: list[SourceType]
    mentions: list[SkillMention]
    # Where the skill stands in SSKS, set when SSKS was asked (app/profile/ssks_link.py).
    mapping_status: str | None = Field(
        None, description="VERIFIED, CANDIDATE or UNMAPPED in SSKS; empty when SSKS was not asked")
    ssks_skill_id: str | None = Field(
        None, description="The SSKS SK- ID, when SSKS knows a skill C02 has under another ID")
    candidate_skill_id: uuid.UUID | None = Field(
        None, description="SSKS's candidate ID while the skill waits for review")


class SkillProfile(BaseModel):
    """A user's skill profile built from all their documents (before the user verifies it)."""

    documents: list[ProfileDocument]
    skills: list[ProfileSkill]
    unlinked: list[UnlinkedSpan] = Field(default_factory=list,
                                         description="Skill-like phrases without a skill ID")
    education: list[EducationEntry] = Field(
        default_factory=list, description="Qualifications: the student's confirmed ones and "
                                          "suggestions found in CVs (confirmed false)")
    experience: list[ExperienceEntry] = Field(
        default_factory=list, description="Jobs, internships, volunteering...: confirmed ones and "
                                          "suggestions found in CVs (confirmed false)")
    saved_at: datetime | None = Field(
        None, description="When the profile was saved for the user; empty when not saved")
    profile_version: str | None = Field(
        None, description="The structured version saved for C03 (v1, v2, ...); empty when none "
                          "was saved")
