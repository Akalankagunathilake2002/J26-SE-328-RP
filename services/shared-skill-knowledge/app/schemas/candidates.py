from datetime import datetime
import math
import re
from typing import Annotated, Literal
import unicodedata
import uuid
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from app.schemas.core import SkillType, SkillNature, Id50, Name255
from app.schemas.normalization import SuggestedMatch

CandidateEntityType = Literal["SKILL", "ROLE"]
CandidateReviewStatus = Literal["PENDING", "APPROVED", "REJECTED"]
CandidateResolutionOutcome = Literal["NEW_CANONICAL", "MAPPED_EXISTING", "REJECTED"]
SubmissionMethod = Literal["MANUAL", "SERVICE", "LLM_PROPOSAL"]
ReviewAction = Literal["APPROVE_NEW", "MAP_EXISTING", "REJECT", "APPROVE"]
AliasVerificationStatus = Literal["VERIFIED", "UNVERIFIED"]

SubmittedName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
_DOMAIN_ID_RE = re.compile(r"^DOM-[A-Za-z0-9_-]{1,46}$")
_INTERNAL_SENTENCE_BREAK_RE = re.compile(r"\.\s+[A-Za-z]")
_MAX_NAME_WORDS = 12


def _ensure_no_control_chars(value: str, field_name: str) -> str:
    if any(unicodedata.category(ch) == "Cc" for ch in value):
        raise ValueError(f"{field_name} must not contain control characters or line breaks")
    return value


def _dedupe_domain_ids(values: list[str]) -> list[str]:
    deduped: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not _DOMAIN_ID_RE.match(item):
            raise ValueError(f"Invalid domain ID format: '{item}' (expected DOM-*)")
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def validate_candidate_submitted_name(raw_value: object) -> str:
    """Validate candidate names conservatively, rejecting control chars and sentence-like prose."""
    if not isinstance(raw_value, str):
        raise ValueError("submitted_name must be a string")
    if any(unicodedata.category(ch) == "Cc" for ch in raw_value):
        raise ValueError("submitted_name must not contain control characters or line breaks")

    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError("submitted_name must not be empty")
    if len(cleaned) > 255:
        raise ValueError("submitted_name must be at most 255 characters")
    if not any(ch.isalnum() for ch in cleaned):
        raise ValueError("submitted_name must contain at least one alphanumeric character")
    if len(cleaned.split()) > _MAX_NAME_WORDS:
        raise ValueError(f"submitted_name must not exceed {_MAX_NAME_WORDS} words")
    if cleaned.endswith(("?", "!", ".")) or ";" in cleaned or _INTERNAL_SENTENCE_BREAK_RE.search(cleaned):
        raise ValueError("submitted_name must be a concise skill or role name, not a sentence or description")
    return cleaned


class CandidateNormalizationContext(BaseModel):
    status: Literal["SUGGESTED", "UNMATCHED"]
    matching_method: Literal["FUZZY_SUGGESTION"] | None = None
    suggestions: list[SuggestedMatch] = Field(default_factory=list, max_length=10)


class CandidateEntityCreate(BaseModel):
    entity_type: CandidateEntityType
    submitted_name: str
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    proposed_skill_type: SkillType | None = None
    proposed_skill_nature: SkillNature | None = None
    proposed_domain_id: Id50 | None = None
    proposed_domain_ids: list[Id50] = Field(default_factory=list, max_length=20)
    source_component: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = None
    source_reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None
    submission_context: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    normalization_context: CandidateNormalizationContext | None = None
    submission_method: SubmissionMethod | None = None
    confidence_score: float | None = Field(default=None, ge=0.0, le=1.0)
    model_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)] | None = None
    evidence_reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @field_validator("submitted_name", mode="before")
    @classmethod
    def _validate_submitted_name(cls, value: object) -> str:
        return validate_candidate_submitted_name(value)

    @field_validator("proposed_domain_id")
    @classmethod
    def _validate_domain_id(cls, value: str | None) -> str | None:
        if value is not None and not _DOMAIN_ID_RE.match(value):
            raise ValueError(f"Invalid domain ID format: '{value}' (expected DOM-*)")
        return value

    @field_validator("proposed_domain_ids")
    @classmethod
    def _validate_domain_ids(cls, values: list[str]) -> list[str]:
        return _dedupe_domain_ids(values)

    @field_validator("confidence_score")
    @classmethod
    def _validate_finite_confidence(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("confidence_score must be finite")
        return value

    @field_validator("description", "source_reference", "submission_context", "model_name", "evidence_reference")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_role_fields(self):
        if self.entity_type == "ROLE":
            if self.proposed_skill_type is not None or self.proposed_skill_nature is not None:
                raise ValueError(
                    "Skill-specific fields (proposed_skill_type, proposed_skill_nature) cannot be set for ROLE candidates"
                )
            if len(self.proposed_domain_ids) > 1:
                raise ValueError("ROLE candidates can propose at most one domain")
            if (
                self.proposed_domain_id is not None
                and self.proposed_domain_ids
                and self.proposed_domain_ids[0] != self.proposed_domain_id
            ):
                raise ValueError("proposed_domain_id and proposed_domain_ids conflict")
            if self.proposed_domain_id is not None and not self.proposed_domain_ids:
                self.proposed_domain_ids = [self.proposed_domain_id]
            elif self.proposed_domain_ids and self.proposed_domain_id is None:
                self.proposed_domain_id = self.proposed_domain_ids[0]
        elif self.proposed_domain_id is not None:
            raise ValueError("proposed_domain_id is only supported for ROLE candidates; use proposed_domain_ids for SKILL")
        return self


class CandidateReviewAliasItem(BaseModel):
    alias_text: Name255
    verification_status: AliasVerificationStatus = "VERIFIED"
    source_id: uuid.UUID | None = None

    @field_validator("alias_text")
    @classmethod
    def _check_alias_text(cls, value: str) -> str:
        return _ensure_no_control_chars(value, "alias_text")


class CandidateReviewExternalIdItem(BaseModel):
    source_id: uuid.UUID
    external_identifier: Name255

    @field_validator("external_identifier")
    @classmethod
    def _check_external_identifier(cls, value: str) -> str:
        return _ensure_no_control_chars(value, "external_identifier")


class CandidateEntityReview(BaseModel):
    action: ReviewAction
    preferred_name: Name255 | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    skill_type: SkillType | None = None
    skill_nature: SkillNature | None = None
    domain_id: Id50 | None = None
    domain_ids: list[Id50] | None = Field(default=None, max_length=20)
    aliases: list[CandidateReviewAliasItem] = Field(default_factory=list, max_length=20)
    add_submitted_name_as_alias: bool = False
    external_ids: list[CandidateReviewExternalIdItem] = Field(default_factory=list, max_length=20)
    target_entity_id: Id50 | None = None
    canonical_id: Id50 | None = None
    create_alias: bool = False
    alias_name: Name255 | None = None
    alias_text: Name255 | None = None
    alias_verification_status: AliasVerificationStatus = "VERIFIED"
    source_id: uuid.UUID | None = None
    review_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @field_validator("preferred_name")
    @classmethod
    def _check_preferred_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _ensure_no_control_chars(value, "preferred_name")

    @field_validator("alias_name", "alias_text")
    @classmethod
    def _check_map_alias_name(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        return _ensure_no_control_chars(value, info.field_name)

    @field_validator("domain_id")
    @classmethod
    def _validate_domain_id(cls, value: str | None) -> str | None:
        if value is not None and not _DOMAIN_ID_RE.match(value):
            raise ValueError(f"Invalid domain ID format: '{value}' (expected DOM-*)")
        return value

    @field_validator("domain_ids")
    @classmethod
    def _validate_domain_ids(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return _dedupe_domain_ids(values)

    @field_validator("description", "review_note")
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value

    @property
    def effective_action(self) -> Literal["APPROVE_NEW", "MAP_EXISTING", "REJECT"]:
        if self.action in ("APPROVE", "APPROVE_NEW"):
            return "APPROVE_NEW"
        return self.action  # type: ignore[return-value]

    @property
    def resolved_target_entity_id(self) -> str | None:
        return self.target_entity_id or self.canonical_id

    @property
    def resolved_alias_text(self) -> str | None:
        return self.alias_name or self.alias_text

    @model_validator(mode="after")
    def _validate_action_payload(self):
        act = self.effective_action
        if act == "APPROVE_NEW":
            if (
                self.target_entity_id is not None
                or self.canonical_id is not None
                or self.create_alias
                or self.alias_name is not None
                or self.alias_text is not None
            ):
                raise ValueError(
                    "Mapping fields (target_entity_id, canonical_id, create_alias, alias_name, alias_text) are not allowed for APPROVE_NEW"
                )
        elif act == "MAP_EXISTING":
            if (
                self.preferred_name is not None
                or ("description" in self.model_fields_set and self.description is not None)
                or self.skill_type is not None
                or self.skill_nature is not None
                or self.aliases
                or self.add_submitted_name_as_alias
            ):
                raise ValueError(
                    "Canonical creation fields (preferred_name, description, skill_type, skill_nature, aliases, add_submitted_name_as_alias) are not allowed for MAP_EXISTING"
                )
            if self.target_entity_id is not None and self.canonical_id is not None and self.target_entity_id != self.canonical_id:
                raise ValueError("target_entity_id and canonical_id must match when both are provided")
            if self.resolved_target_entity_id is None:
                raise ValueError("target_entity_id (or canonical_id) is required for MAP_EXISTING")
            if self.alias_name is not None and self.alias_text is not None and self.alias_name != self.alias_text:
                raise ValueError("alias_name and alias_text must match when both are provided")
            if self.create_alias and self.resolved_alias_text is None:
                raise ValueError("alias_name (or alias_text) is required when create_alias is true")
            if not self.create_alias and self.resolved_alias_text is not None:
                raise ValueError("alias_name/alias_text cannot be set when create_alias is false")
        elif act == "REJECT":
            if not self.review_note:
                raise ValueError("review_note is required when rejecting a candidate")
            if (
                self.preferred_name is not None
                or ("description" in self.model_fields_set and self.description is not None)
                or self.skill_type is not None
                or self.skill_nature is not None
                or self.domain_id is not None
                or self.domain_ids is not None
                or self.aliases
                or self.add_submitted_name_as_alias
                or self.external_ids
                or self.target_entity_id is not None
                or self.canonical_id is not None
                or self.create_alias
                or self.alias_name is not None
                or self.alias_text is not None
                or self.source_id is not None
            ):
                raise ValueError("Canonical creation, mapping, domain, and alias fields are not allowed for REJECT")
        return self


class CandidateSubmissionOut(BaseModel):
    submission_id: uuid.UUID
    source_component: str
    source_reference: str | None = None
    submission_context: str | None = None
    normalization_context: dict | None = None
    submission_method: SubmissionMethod
    confidence_score: float | None = None
    model_name: str | None = None
    evidence_reference: str | None = None
    submitted_by: uuid.UUID | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CandidateEntityOut(BaseModel):
    candidate_entity_id: uuid.UUID
    entity_type: CandidateEntityType
    submitted_name: str
    normalized_name: str
    description: str | None = None
    proposed_skill_type: str | None = None
    proposed_skill_nature: str | None = None
    proposed_domain_id: str | None = None
    proposed_domain_ids: list[str] = Field(default_factory=list)
    source_component: str | None = None
    source_reference: str | None = None
    submission_context: str | None = None
    normalization_context: dict | None = None
    review_status: CandidateReviewStatus
    resolution_outcome: CandidateResolutionOutcome | None = None
    canonical_id: str | None = None
    matched_entity_id: str | None = None
    canonical_preferred_name: str | None = None
    resolved_name: str | None = None
    created_alias_id: uuid.UUID | None = None
    assigned_domain_id: str | None = None
    assigned_domain_ids: list[str] = Field(default_factory=list)
    created_alias_ids: list[uuid.UUID] = Field(default_factory=list)
    review_note: str | None = None
    is_quarantined: bool = False
    quarantine_reason: str | None = None
    submission_count: int = 1
    submitted_by: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime
    reviewed_at: datetime | None = None
    reviewed_by: uuid.UUID | None = None
    submissions: list[CandidateSubmissionOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)

    @field_validator("proposed_domain_ids", mode="before")
    @classmethod
    def _coerce_domain_ids(cls, value: object) -> list[str]:
        if value is None:
            return []
        return list(value)  # type: ignore[arg-type]

    @model_validator(mode="after")
    def _sync_canonical_id(self):
        if self.canonical_id is None and self.matched_entity_id is not None:
            self.canonical_id = self.matched_entity_id
        if self.entity_type == "ROLE":
            if self.proposed_domain_id is None and self.proposed_domain_ids:
                self.proposed_domain_id = self.proposed_domain_ids[0]
            if self.assigned_domain_id is None and self.assigned_domain_ids:
                self.assigned_domain_id = self.assigned_domain_ids[0]
        return self


class CandidateServiceReadOut(BaseModel):
    """Minimal candidate reconciliation contract exposed to internal services."""

    candidate_entity_id: uuid.UUID
    entity_type: CandidateEntityType
    submitted_name: str
    normalized_name: str
    review_status: CandidateReviewStatus
    resolution_outcome: CandidateResolutionOutcome | None = None
    canonical_id: str | None = None
    matched_entity_id: str | None = None
    canonical_preferred_name: str | None = None
    created_at: datetime
    updated_at: datetime
    reviewed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)

    # Fixed 11 Dec 2026 (Salma's review): this minimal contract carries no domain fields at all, unlike
    # CandidateEntityOut below, so the ROLE-only domain-sync block that used to live here (copied from there)
    # read undeclared attributes and raised AttributeError for every ROLE candidate. Removed, not added to,
    # since widening what a service can see here is a contract change of its own.
    @model_validator(mode="after")
    def _sync_canonical_id(self):
        if self.canonical_id is None and self.matched_entity_id is not None:
            self.canonical_id = self.matched_entity_id
        return self


class CandidateBatchStatusRequest(BaseModel):
    candidate_entity_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=500)


class CandidateBatchStatusItem(BaseModel):
    candidate_entity_id: uuid.UUID
    entity_type: CandidateEntityType
    submitted_name: str
    review_status: CandidateReviewStatus
    resolution_outcome: CandidateResolutionOutcome | None = None
    canonical_id: str | None = None
    matched_entity_id: str | None = None
    canonical_preferred_name: str | None = None
    updated_at: datetime
    reviewed_at: datetime | None = None


class CandidateBatchStatusResponse(BaseModel):
    results: list[CandidateBatchStatusItem]
    not_found_ids: list[uuid.UUID] = Field(default_factory=list)


class CandidateMergeAsAliasRequest(BaseModel):
    target_entity_id: Id50
    alias_text: Name255 | None = None
    verification_status: AliasVerificationStatus = "VERIFIED"
    source_id: uuid.UUID | None = None
    review_note: str | None = None
    retire_previous_canonical: bool = True


class CandidateMergeAsAliasResponse(BaseModel):
    candidate: CandidateEntityOut
    alias_id: uuid.UUID
    target_entity_id: str
    alias_text: str
    normalized_alias: str
    verification_status: AliasVerificationStatus
    retired_entity_id: str | None = None


class CandidateQuarantineRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
