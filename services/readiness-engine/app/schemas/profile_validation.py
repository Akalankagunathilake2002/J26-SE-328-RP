import math
import re
import uuid
from decimal import Decimal
from typing import Any

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

CANONICAL_SKILL_ID_REGEX = re.compile(r"^SK-\d{6}$")
CANONICAL_ROLE_ID_REGEX = re.compile(r"^RL-\d{6}$")

# Authoritative v1.2 mapping statuses matching deployed CHECK constraints
CANONICAL_MAPPING_STATUSES = {"VERIFIED"}
UNASSESSED_MAPPING_STATUSES = {"CANDIDATE", "UNMAPPED"}
VALID_MAPPING_STATUSES = CANONICAL_MAPPING_STATUSES | UNASSESSED_MAPPING_STATUSES

# Recognized v1.2 skill proficiency tiers, skill types, profile types, career levels, and sources
VALID_PROFICIENCY_LEVELS = {"BEGINNER", "INTERMEDIATE", "ADVANCED"}
VALID_SKILL_TYPES = {"TECHNICAL", "BEHAVIOURAL"}
VALID_PROFILE_TYPES = {"ROLE", "VACANCY"}
VALID_CAREER_LEVELS = {
    "INTERN",
    "TRAINEE",
    "JUNIOR",
    "MID_LEVEL",
    "SENIOR",
    "LEAD",
    "PRINCIPAL",
    "EXECUTIVE",
}
VALID_PROFICIENCY_SOURCES = {
    "SELF_REPORTED",
    "ASSESSMENT",
    "INFERRED",
    "NOT_ASSESSED",
}


# Specific validation error identifying affected profile, field, and constraint
class ProfileValidationError(ValueError):
    def __init__(
        self,
        message: str,
        profile_type: str | None = None,
        field: str | None = None,
        identifier: str | None = None,
    ):
        super().__init__(message)
        self.profile_type = profile_type
        self.field = field
        self.identifier = identifier


# Helper to check if a numeric value is finite and valid
def _check_finite_number(
    val: Any,
    field_name: str,
    profile_type: str,
    context: str,
) -> float:
    if val is None:
        raise ProfileValidationError(
            f"[{profile_type}] {context}: field '{field_name}' is required and cannot be null",
            profile_type=profile_type,
            field=field_name,
        )
    if isinstance(val, bool) or not isinstance(val, (int, float, Decimal)):
        raise ProfileValidationError(
            f"[{profile_type}] {context}: field '{field_name}' must be numeric, got {type(val).__name__}",
            profile_type=profile_type,
            field=field_name,
        )
    float_val = float(val)
    if math.isnan(float_val) or math.isinf(float_val):
        raise ProfileValidationError(
            f"[{profile_type}] {context}: field '{field_name}' must be finite, got {float_val}",
            profile_type=profile_type,
            field=field_name,
        )
    return float_val


# Validate mutually exclusive canonical/candidate identifiers for a v1.2 mapping_status
def _validate_mapping_identifiers(
    *,
    mapping_status: str,
    canonical_id: Any,
    candidate_id: Any,
    canonical_field: str,
    candidate_field: str,
    canonical_regex: re.Pattern[str],
    canonical_label: str,
    profile_type: str,
    context: str,
) -> None:
    if mapping_status == "VERIFIED":
        if not canonical_id or not isinstance(canonical_id, str):
            raise ProfileValidationError(
                f"[{profile_type}] {context}: mapping_status is 'VERIFIED' but canonical {canonical_field} is missing",
                profile_type=profile_type.lower(),
                field=canonical_field,
            )
        if not canonical_regex.match(canonical_id):
            raise ProfileValidationError(
                f"[{profile_type}] {context}: invalid canonical {canonical_field} '{canonical_id}' (must match {canonical_label})",
                profile_type=profile_type.lower(),
                field=canonical_field,
            )
        if candidate_id is not None:
            raise ProfileValidationError(
                f"[{profile_type}] {context}: {candidate_field} must be null when mapping_status is 'VERIFIED'",
                profile_type=profile_type.lower(),
                field=candidate_field,
            )
    elif mapping_status == "CANDIDATE":
        if canonical_id is not None:
            raise ProfileValidationError(
                f"[{profile_type}] {context}: {canonical_field} must be null when mapping_status is 'CANDIDATE'",
                profile_type=profile_type.lower(),
                field=canonical_field,
            )
        if not candidate_id:
            raise ProfileValidationError(
                f"[{profile_type}] {context}: {candidate_field} is required when mapping_status is 'CANDIDATE'",
                profile_type=profile_type.lower(),
                field=candidate_field,
            )
    elif mapping_status == "UNMAPPED":
        if canonical_id is not None or candidate_id is not None:
            raise ProfileValidationError(
                f"[{profile_type}] {context}: both {canonical_field} and {candidate_field} must be null when mapping_status is 'UNMAPPED'",
                profile_type=profile_type.lower(),
                field=canonical_field,
            )


# Pydantic schema for validating C01 industry role/vacancy requirements
class IndustryRequirementInput(BaseModel):
    skill_id: str | None = Field(
        None,
        validation_alias=AliasChoices("skill_id", "skillId"),
    )
    candidate_skill_id: str | uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("candidate_skill_id", "candidateSkillId"),
    )
    standard_name: str
    primary_observed_term: str | None = None
    observed_terms: list[str] = Field(default_factory=list)
    mapping_status: str = "VERIFIED"
    skill_type: str = Field(
        "TECHNICAL",
        validation_alias=AliasChoices("skill_type", "skillType"),
    )
    required_proficiency_level: str | None = Field(
        None,
        validation_alias=AliasChoices(
            "required_proficiency_level", "requiredProficiencyLevel"
        ),
    )
    required_proficiency_score: float | None = Field(
        None,
        validation_alias=AliasChoices(
            "required_proficiency_score", "requiredProficiencyScore"
        ),
    )
    demand_weight: float = Field(
        ...,
        validation_alias=AliasChoices("demand_weight", "DemandWeight", "demandWeight"),
    )

    model_config = ConfigDict(populate_by_name=True)

    # Extract nested fields and validate requirement rules before instantiation
    @model_validator(mode="before")
    @classmethod
    def extract_nested_and_validate(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        # Extract nested required_proficiency object if flat score or level not provided
        if (
            "required_proficiency_score" not in data
            and "requiredProficiencyScore" not in data
        ):
            req_prof = data.get("required_proficiency") or data.get(
                "requiredProficiency"
            )
            if isinstance(req_prof, dict):
                if "score" in req_prof:
                    data["required_proficiency_score"] = req_prof["score"]
                if "level" in req_prof and "required_proficiency_level" not in data:
                    data["required_proficiency_level"] = req_prof["level"]
        elif (
            "required_proficiency_level" not in data
            and "requiredProficiencyLevel" not in data
        ):
            req_prof = data.get("required_proficiency") or data.get(
                "requiredProficiency"
            )
            if isinstance(req_prof, dict) and "level" in req_prof:
                data["required_proficiency_level"] = req_prof["level"]

        std_name = data.get("standard_name", "unknown")

        # Validate nullable required_proficiency_level when provided
        prof_level_raw = data.get("required_proficiency_level")
        if prof_level_raw is None:
            prof_level_raw = data.get("requiredProficiencyLevel")
        if prof_level_raw is not None:
            if not isinstance(prof_level_raw, str) or not prof_level_raw.strip():
                raise ProfileValidationError(
                    f"[IndustryProfile] requirement '{std_name}': required_proficiency_level cannot be empty",
                    profile_type="industry_profile",
                    field="required_proficiency_level",
                )
            normalized_level = prof_level_raw.strip().upper()
            if normalized_level not in VALID_PROFICIENCY_LEVELS:
                raise ProfileValidationError(
                    f"[IndustryProfile] requirement '{std_name}': invalid required_proficiency_level '{prof_level_raw}'",
                    profile_type="industry_profile",
                    field="required_proficiency_level",
                )
            data["required_proficiency_level"] = normalized_level

        # Validate skill_type against v1.2 CHECK constraint
        raw_skill_type = data.get("skill_type", data.get("skillType", "TECHNICAL"))
        if (
            not isinstance(raw_skill_type, str)
            or raw_skill_type.strip().upper() not in VALID_SKILL_TYPES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile] requirement '{std_name}': invalid skill_type '{raw_skill_type}'",
                profile_type="industry_profile",
                field="skill_type",
            )
        data["skill_type"] = raw_skill_type.strip().upper()

        # Validate mapping_status against v1.2 VERIFIED/CANDIDATE/UNMAPPED contract
        raw_status = data.get("mapping_status", "VERIFIED")
        if (
            not isinstance(raw_status, str)
            or raw_status.strip().upper() not in VALID_MAPPING_STATUSES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile] requirement '{std_name}': invalid mapping_status '{raw_status}'",
                profile_type="industry_profile",
                field="mapping_status",
            )
        normalized_status = raw_status.strip().upper()
        data["mapping_status"] = normalized_status

        skill_id = data.get("skill_id") if "skill_id" in data else data.get("skillId")
        candidate_skill_id = (
            data.get("candidate_skill_id")
            if "candidate_skill_id" in data
            else data.get("candidateSkillId")
        )
        _validate_mapping_identifiers(
            mapping_status=normalized_status,
            canonical_id=skill_id,
            candidate_id=candidate_skill_id,
            canonical_field="skill_id",
            candidate_field="candidate_skill_id",
            canonical_regex=CANONICAL_SKILL_ID_REGEX,
            canonical_label="SK-XXXXXX",
            profile_type="IndustryProfile",
            context=f"requirement '{std_name}'",
        )

        # Validate demand_weight: must be finite and within [0.0, 1.0]
        weight_raw = (
            data.get("demand_weight")
            if "demand_weight" in data
            else data.get("DemandWeight", data.get("demandWeight"))
        )
        weight = _check_finite_number(
            weight_raw, "demand_weight", "IndustryProfile", f"requirement '{std_name}'"
        )
        if weight < 0.0:
            raise ProfileValidationError(
                f"[IndustryProfile] requirement '{std_name}': demand_weight {weight} cannot be negative",
                profile_type="industry_profile",
                field="demand_weight",
            )
        if weight > 1.0:
            raise ProfileValidationError(
                f"[IndustryProfile] requirement '{std_name}': demand_weight {weight} cannot exceed 1.0",
                profile_type="industry_profile",
                field="demand_weight",
            )
        data["demand_weight"] = weight

        # Allow NULL required_proficiency_score (classified UNASSESSED downstream); validate if present
        score_raw = (
            data.get("required_proficiency_score")
            if "required_proficiency_score" in data
            else data.get("requiredProficiencyScore")
        )
        if score_raw is not None:
            score = _check_finite_number(
                score_raw,
                "required_proficiency_score",
                "IndustryProfile",
                f"requirement '{std_name}'",
            )
            if score <= 0.0 or score > 1.0:
                raise ProfileValidationError(
                    f"[IndustryProfile] requirement '{std_name}': required_proficiency_score {score} must be strictly > 0.0 and <= 1.0",
                    profile_type="industry_profile",
                    field="required_proficiency_score",
                )
            data["required_proficiency_score"] = score

        return data


# Pydantic schema for validating C01 industry ROLE or VACANCY profiles
class IndustryProfileInput(BaseModel):
    profile_type: str = Field(
        "ROLE",
        validation_alias=AliasChoices("profile_type", "profileType"),
    )
    role_id: str | None = Field(
        None,
        validation_alias=AliasChoices("role_id", "roleId"),
    )
    candidate_role_id: str | uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices(
            "candidate_role_id", "candidate_roleId", "candidateRoleId"
        ),
    )
    vacancy_id: str | uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("vacancy_id", "vacancyId"),
    )
    primary_observed_title: str | None = None
    observed_titles: list[str] = Field(default_factory=list)
    mapping_status: str = "VERIFIED"
    career_level: str | None = Field(
        None,
        validation_alias=AliasChoices("career_level", "careerLevel"),
    )
    profile_version: str = Field(
        ...,
        validation_alias=AliasChoices("profile_version", "profileVersion"),
    )
    requirements: list[IndustryRequirementInput] = Field(..., min_length=1)

    model_config = ConfigDict(populate_by_name=True)

    # Validate role/vacancy identifiers, career level, mapping status, and uniqueness
    @model_validator(mode="before")
    @classmethod
    def validate_role_profile(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        raw_profile_type = data.get("profile_type", data.get("profileType", "ROLE"))
        if (
            not isinstance(raw_profile_type, str)
            or raw_profile_type.strip().upper() not in VALID_PROFILE_TYPES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile]: invalid profile_type '{raw_profile_type}'",
                profile_type="industry_profile",
                field="profile_type",
            )
        profile_type = raw_profile_type.strip().upper()
        data["profile_type"] = profile_type

        raw_status = data.get("mapping_status", "VERIFIED")
        if (
            not isinstance(raw_status, str)
            or raw_status.strip().upper() not in VALID_MAPPING_STATUSES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile]: invalid role mapping_status '{raw_status}'",
                profile_type="industry_profile",
                field="mapping_status",
            )
        normalized_status = raw_status.strip().upper()
        data["mapping_status"] = normalized_status

        raw_career_level = (
            data.get("career_level")
            if "career_level" in data
            else data.get("careerLevel")
        )
        if raw_career_level is not None:
            if not isinstance(raw_career_level, str) or not raw_career_level.strip():
                raise ProfileValidationError(
                    "[IndustryProfile]: career_level cannot be empty",
                    profile_type="industry_profile",
                    field="career_level",
                )
            normalized_career = raw_career_level.strip().upper()
            if normalized_career not in VALID_CAREER_LEVELS:
                raise ProfileValidationError(
                    f"[IndustryProfile]: invalid career_level '{raw_career_level}'",
                    profile_type="industry_profile",
                    field="career_level",
                )
            data["career_level"] = normalized_career

        role_id = data.get("role_id") if "role_id" in data else data.get("roleId")
        candidate_id = (
            data.get("candidate_role_id")
            if "candidate_role_id" in data
            else data.get("candidate_roleId", data.get("candidateRoleId"))
        )
        vacancy_id = (
            data.get("vacancy_id") if "vacancy_id" in data else data.get("vacancyId")
        )

        if profile_type == "ROLE":
            if vacancy_id is not None:
                raise ProfileValidationError(
                    "[IndustryProfile]: ROLE profile must have null vacancy_id",
                    profile_type="industry_profile",
                    field="vacancy_id",
                )
            if not data.get("career_level"):
                raise ProfileValidationError(
                    "[IndustryProfile]: ROLE profile requires a valid career_level",
                    profile_type="industry_profile",
                    field="career_level",
                )
            if normalized_status == "UNMAPPED":
                raise ProfileValidationError(
                    "[IndustryProfile]: ROLE profile mapping_status must be VERIFIED or CANDIDATE",
                    profile_type="industry_profile",
                    field="mapping_status",
                )
        elif profile_type == "VACANCY" and not vacancy_id:
            raise ProfileValidationError(
                "[IndustryProfile]: VACANCY profile requires vacancy_id",
                profile_type="industry_profile",
                field="vacancy_id",
            )

        _validate_mapping_identifiers(
            mapping_status=normalized_status,
            canonical_id=role_id,
            candidate_id=candidate_id,
            canonical_field="role_id",
            candidate_field="candidate_role_id",
            canonical_regex=CANONICAL_ROLE_ID_REGEX,
            canonical_label="RL-XXXXXX",
            profile_type="IndustryProfile",
            context="profile",
        )

        # Validate requirements list structure and absence of duplicate canonical/candidate skills
        reqs = data.get("requirements")
        if not isinstance(reqs, list) or len(reqs) == 0:
            raise ProfileValidationError(
                "[IndustryProfile]: requirements must be a non-empty list",
                profile_type="industry_profile",
                field="requirements",
            )

        seen_skills = set()
        seen_candidates = set()
        for r in reqs:
            if not isinstance(r, dict):
                continue
            s_id = r.get("skill_id") or r.get("skillId")
            c_id = r.get("candidate_skill_id") or r.get("candidateSkillId")
            if s_id:
                if s_id in seen_skills:
                    raise ProfileValidationError(
                        f"[IndustryProfile]: duplicate requirement for canonical skill_id '{s_id}'",
                        profile_type="industry_profile",
                        field="requirements",
                    )
                seen_skills.add(s_id)
            if c_id:
                c_key = str(c_id)
                if c_key in seen_candidates:
                    raise ProfileValidationError(
                        f"[IndustryProfile]: duplicate requirement for candidate_skill_id '{c_key}'",
                        profile_type="industry_profile",
                        field="requirements",
                    )
                seen_candidates.add(c_key)

        return data


# Pydantic schema for validating C02 student skill items
class UserSkillInput(BaseModel):
    skill_id: str | None = Field(
        None,
        validation_alias=AliasChoices("skill_id", "skillId"),
    )
    candidate_skill_id: str | uuid.UUID | None = Field(
        None,
        validation_alias=AliasChoices("candidate_skill_id", "candidateSkillId"),
    )
    standard_name: str
    primary_observed_term: str | None = None
    observed_terms: list[str] = Field(default_factory=list)
    mapping_status: str = "VERIFIED"
    skill_type: str = Field(
        "TECHNICAL",
        validation_alias=AliasChoices("skill_type", "skillType"),
    )
    proficiency_level: str | None = Field(
        None,
        validation_alias=AliasChoices("proficiency_level", "proficiencyLevel"),
    )
    proficiency_score: float | None = Field(
        None,
        validation_alias=AliasChoices("proficiency_score", "proficiencyScore"),
    )
    proficiency_source: str | None = Field(
        None,
        validation_alias=AliasChoices("proficiency_source", "proficiencySource"),
    )
    evidence_confidence: float | None = Field(
        None,
        validation_alias=AliasChoices("evidence_confidence", "evidenceConfidence"),
    )

    model_config = ConfigDict(populate_by_name=True)

    # Extract nested fields and validate student skill rules before instantiation
    @model_validator(mode="before")
    @classmethod
    def extract_nested_and_validate(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        # Extract nested proficiency object if flat score or level not provided
        if "proficiency_score" not in data and "proficiencyScore" not in data:
            prof = data.get("proficiency")
            if isinstance(prof, dict):
                if "score" in prof:
                    data["proficiency_score"] = prof["score"]
                if "level" in prof and "proficiency_level" not in data:
                    data["proficiency_level"] = prof["level"]
        elif "proficiency_level" not in data and "proficiencyLevel" not in data:
            prof = data.get("proficiency")
            if isinstance(prof, dict) and "level" in prof:
                data["proficiency_level"] = prof["level"]

        std_name = data.get("standard_name", "unknown")

        # Validate nullable proficiency_level when provided
        prof_level_raw = data.get("proficiency_level")
        if prof_level_raw is None:
            prof_level_raw = data.get("proficiencyLevel")
        if prof_level_raw is not None:
            if not isinstance(prof_level_raw, str) or not prof_level_raw.strip():
                raise ProfileValidationError(
                    f"[UserSkillProfile] skill '{std_name}': proficiency_level cannot be empty",
                    profile_type="user_skill_profile",
                    field="proficiency_level",
                )
            normalized_level = prof_level_raw.strip().upper()
            if normalized_level not in VALID_PROFICIENCY_LEVELS:
                raise ProfileValidationError(
                    f"[UserSkillProfile] skill '{std_name}': invalid proficiency_level '{prof_level_raw}'",
                    profile_type="user_skill_profile",
                    field="proficiency_level",
                )
            data["proficiency_level"] = normalized_level

        # Validate nullable proficiency_source when provided
        raw_source = (
            data.get("proficiency_source")
            if "proficiency_source" in data
            else data.get("proficiencySource")
        )
        if raw_source is not None:
            if (
                not isinstance(raw_source, str)
                or raw_source.strip().upper() not in VALID_PROFICIENCY_SOURCES
            ):
                raise ProfileValidationError(
                    f"[UserSkillProfile] skill '{std_name}': invalid proficiency_source '{raw_source}'",
                    profile_type="user_skill_profile",
                    field="proficiency_source",
                )
            data["proficiency_source"] = raw_source.strip().upper()

        # Validate skill_type against v1.2 CHECK constraint
        raw_skill_type = data.get("skill_type", data.get("skillType", "TECHNICAL"))
        if (
            not isinstance(raw_skill_type, str)
            or raw_skill_type.strip().upper() not in VALID_SKILL_TYPES
        ):
            raise ProfileValidationError(
                f"[UserSkillProfile] skill '{std_name}': invalid skill_type '{raw_skill_type}'",
                profile_type="user_skill_profile",
                field="skill_type",
            )
        data["skill_type"] = raw_skill_type.strip().upper()

        # Validate mapping_status against v1.2 VERIFIED/CANDIDATE/UNMAPPED contract
        raw_status = data.get("mapping_status", "VERIFIED")
        if (
            not isinstance(raw_status, str)
            or raw_status.strip().upper() not in VALID_MAPPING_STATUSES
        ):
            raise ProfileValidationError(
                f"[UserSkillProfile] skill '{std_name}': invalid mapping_status '{raw_status}'",
                profile_type="user_skill_profile",
                field="mapping_status",
            )
        normalized_status = raw_status.strip().upper()
        data["mapping_status"] = normalized_status

        skill_id = data.get("skill_id") if "skill_id" in data else data.get("skillId")
        candidate_skill_id = (
            data.get("candidate_skill_id")
            if "candidate_skill_id" in data
            else data.get("candidateSkillId")
        )
        _validate_mapping_identifiers(
            mapping_status=normalized_status,
            canonical_id=skill_id,
            candidate_id=candidate_skill_id,
            canonical_field="skill_id",
            candidate_field="candidate_skill_id",
            canonical_regex=CANONICAL_SKILL_ID_REGEX,
            canonical_label="SK-XXXXXX",
            profile_type="UserSkillProfile",
            context=f"skill '{std_name}'",
        )

        # Allow NULL proficiency_score (NOT_ASSESSED); validate bounds if present
        prof_raw = (
            data.get("proficiency_score")
            if "proficiency_score" in data
            else data.get("proficiencyScore")
        )
        if prof_raw is not None:
            score = _check_finite_number(
                prof_raw, "proficiency_score", "UserSkillProfile", f"skill '{std_name}'"
            )
            if score < 0.0 or score > 1.0:
                raise ProfileValidationError(
                    f"[UserSkillProfile] skill '{std_name}': proficiency_score {score} must be between 0.0 and 1.0",
                    profile_type="user_skill_profile",
                    field="proficiency_score",
                )
            data["proficiency_score"] = score

        # Allow NULL evidence_confidence when unavailable; validate bounds if supplied
        conf_raw = (
            data.get("evidence_confidence")
            if "evidence_confidence" in data
            else data.get("evidenceConfidence")
        )
        if conf_raw is not None:
            conf = _check_finite_number(
                conf_raw,
                "evidence_confidence",
                "UserSkillProfile",
                f"skill '{std_name}'",
            )
            if conf < 0.0 or conf > 1.0:
                raise ProfileValidationError(
                    f"[UserSkillProfile] skill '{std_name}': evidence_confidence {conf} must be between 0.0 and 1.0",
                    profile_type="user_skill_profile",
                    field="evidence_confidence",
                )
            data["evidence_confidence"] = conf

        return data


# Pydantic schema for validating C02 student skill profiles
class UserSkillProfileInput(BaseModel):
    user_id: uuid.UUID = Field(
        ...,
        validation_alias=AliasChoices("user_id", "userId"),
    )
    profile_version: str = Field(
        ...,
        validation_alias=AliasChoices("profile_version", "profileVersion"),
    )
    skills: list[UserSkillInput] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)

    # Validate skills list and ensure no duplicate canonical or candidate skills exist
    @model_validator(mode="before")
    @classmethod
    def validate_user_profile(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        skills = data.get("skills", [])
        if not isinstance(skills, list):
            raise ProfileValidationError(
                "[UserSkillProfile]: skills must be a list",
                profile_type="user_skill_profile",
                field="skills",
            )

        seen_skills = set()
        seen_candidates = set()
        for s in skills:
            if not isinstance(s, dict):
                continue
            s_id = s.get("skill_id") or s.get("skillId")
            c_id = s.get("candidate_skill_id") or s.get("candidateSkillId")
            if s_id:
                if s_id in seen_skills:
                    raise ProfileValidationError(
                        f"[UserSkillProfile]: duplicate skill entry for canonical skill_id '{s_id}'",
                        profile_type="user_skill_profile",
                        field="skills",
                    )
                seen_skills.add(s_id)
            if c_id:
                c_key = str(c_id)
                if c_key in seen_candidates:
                    raise ProfileValidationError(
                        f"[UserSkillProfile]: duplicate skill entry for candidate_skill_id '{c_key}'",
                        profile_type="user_skill_profile",
                        field="skills",
                    )
                seen_candidates.add(c_key)

        return data


# Validate an existing IndustryProfile SQLAlchemy model against v1.2 constraints
def validate_industry_profile(profile: Any) -> None:
    raw_profile_type = getattr(profile, "profile_type", "ROLE") or "ROLE"
    profile_type = str(raw_profile_type).strip().upper()
    if profile_type not in VALID_PROFILE_TYPES:
        raise ProfileValidationError(
            f"[IndustryProfile]: invalid profile_type '{raw_profile_type}'",
            profile_type="industry_profile",
            field="profile_type",
        )

    raw_status = getattr(profile, "mapping_status", "VERIFIED")
    if not raw_status or str(raw_status).strip().upper() not in VALID_MAPPING_STATUSES:
        raise ProfileValidationError(
            f"[IndustryProfile: role_id={getattr(profile, 'role_id', None)}]: invalid mapping_status '{raw_status}'",
            profile_type="industry_profile",
            field="mapping_status",
            identifier=str(getattr(profile, "role_id", None)),
        )
    normalized_status = str(raw_status).strip().upper()

    career_level = getattr(profile, "career_level", None)
    if career_level is not None:
        if not isinstance(career_level, str) or not career_level.strip():
            raise ProfileValidationError(
                "[IndustryProfile]: career_level cannot be empty",
                profile_type="industry_profile",
                field="career_level",
            )
        if career_level.strip().upper() not in VALID_CAREER_LEVELS:
            raise ProfileValidationError(
                f"[IndustryProfile]: invalid career_level '{career_level}'",
                profile_type="industry_profile",
                field="career_level",
            )

    role_id = getattr(profile, "role_id", None)
    candidate_id = getattr(profile, "candidate_role_id", None)
    vacancy_id = getattr(profile, "vacancy_id", None)

    if profile_type == "ROLE":
        if vacancy_id is not None:
            raise ProfileValidationError(
                "[IndustryProfile]: ROLE profile must have null vacancy_id",
                profile_type="industry_profile",
                field="vacancy_id",
            )
        if not career_level:
            raise ProfileValidationError(
                "[IndustryProfile]: ROLE profile requires a valid career_level",
                profile_type="industry_profile",
                field="career_level",
            )
        if normalized_status == "UNMAPPED":
            raise ProfileValidationError(
                "[IndustryProfile]: ROLE profile mapping_status must be VERIFIED or CANDIDATE",
                profile_type="industry_profile",
                field="mapping_status",
            )
    elif profile_type == "VACANCY" and not vacancy_id:
        raise ProfileValidationError(
            "[IndustryProfile]: VACANCY profile requires vacancy_id",
            profile_type="industry_profile",
            field="vacancy_id",
        )

    _validate_mapping_identifiers(
        mapping_status=normalized_status,
        canonical_id=role_id,
        candidate_id=candidate_id,
        canonical_field="role_id",
        candidate_field="candidate_role_id",
        canonical_regex=CANONICAL_ROLE_ID_REGEX,
        canonical_label="RL-XXXXXX",
        profile_type="IndustryProfile",
        context=f"role_id={role_id}",
    )

    requirements = getattr(profile, "requirements", [])
    if not requirements:
        raise ProfileValidationError(
            f"[IndustryProfile: role_id={role_id}]: requirements cannot be empty",
            profile_type="industry_profile",
            field="requirements",
            identifier=str(role_id),
        )

    seen_skills = set()
    seen_candidates = set()
    for req in requirements:
        std_name = getattr(req, "standard_name", "unknown")
        req_status = getattr(req, "mapping_status", "VERIFIED")
        if (
            not req_status
            or str(req_status).strip().upper() not in VALID_MAPPING_STATUSES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': invalid mapping_status '{req_status}'",
                profile_type="industry_profile",
                field="mapping_status",
            )
        norm_req_status = str(req_status).strip().upper()

        req_skill_type = getattr(req, "skill_type", "TECHNICAL")
        if (
            not isinstance(req_skill_type, str)
            or req_skill_type.strip().upper() not in VALID_SKILL_TYPES
        ):
            raise ProfileValidationError(
                f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': invalid skill_type '{req_skill_type}'",
                profile_type="industry_profile",
                field="skill_type",
            )

        skill_id = getattr(req, "skill_id", None)
        cand_skill_id = getattr(req, "candidate_skill_id", None)
        _validate_mapping_identifiers(
            mapping_status=norm_req_status,
            canonical_id=skill_id,
            candidate_id=cand_skill_id,
            canonical_field="skill_id",
            candidate_field="candidate_skill_id",
            canonical_regex=CANONICAL_SKILL_ID_REGEX,
            canonical_label="SK-XXXXXX",
            profile_type="IndustryProfile",
            context=f"role_id={role_id}, requirement '{std_name}'",
        )

        weight = _check_finite_number(
            getattr(req, "demand_weight", None),
            "demand_weight",
            "IndustryProfile",
            f"role_id={role_id}, requirement='{std_name}'",
        )
        if weight < 0.0:
            raise ProfileValidationError(
                f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': demand_weight {weight} cannot be negative",
                profile_type="industry_profile",
                field="demand_weight",
            )
        if weight > 1.0:
            raise ProfileValidationError(
                f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': demand_weight {weight} cannot exceed 1.0",
                profile_type="industry_profile",
                field="demand_weight",
            )

        score_val = getattr(req, "required_proficiency_score", None)
        if score_val is not None:
            score = _check_finite_number(
                score_val,
                "required_proficiency_score",
                "IndustryProfile",
                f"role_id={role_id}, requirement='{std_name}'",
            )
            if score <= 0.0 or score > 1.0:
                raise ProfileValidationError(
                    f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': required_proficiency_score {score} must be strictly > 0.0 and <= 1.0",
                    profile_type="industry_profile",
                    field="required_proficiency_score",
                )

        prof_level = getattr(req, "required_proficiency_level", None)
        if prof_level is not None:
            if not isinstance(prof_level, str) or not prof_level.strip():
                raise ProfileValidationError(
                    f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': required_proficiency_level cannot be empty",
                    profile_type="industry_profile",
                    field="required_proficiency_level",
                )
            if prof_level.strip().upper() not in VALID_PROFICIENCY_LEVELS:
                raise ProfileValidationError(
                    f"[IndustryProfile: role_id={role_id}] requirement '{std_name}': invalid required_proficiency_level '{prof_level}'",
                    profile_type="industry_profile",
                    field="required_proficiency_level",
                )

        if skill_id:
            if skill_id in seen_skills:
                raise ProfileValidationError(
                    f"[IndustryProfile: role_id={role_id}]: duplicate requirement for canonical skill_id '{skill_id}'",
                    profile_type="industry_profile",
                    field="requirements",
                )
            seen_skills.add(skill_id)
        if cand_skill_id:
            cand_key = str(cand_skill_id)
            if cand_key in seen_candidates:
                raise ProfileValidationError(
                    f"[IndustryProfile: role_id={role_id}]: duplicate requirement for candidate_skill_id '{cand_key}'",
                    profile_type="industry_profile",
                    field="requirements",
                )
            seen_candidates.add(cand_key)


# Validate an existing UserSkillProfile SQLAlchemy model against v1.2 constraints
def validate_user_skill_profile(profile: Any) -> None:
    user_id = getattr(profile, "user_id", None)
    if not user_id:
        raise ProfileValidationError(
            "[UserSkillProfile]: user_id is required",
            profile_type="user_skill_profile",
            field="user_id",
        )

    skills = getattr(profile, "skills", [])
    seen_skills = set()
    seen_candidates = set()
    for sk in skills:
        std_name = getattr(sk, "standard_name", "unknown")
        sk_status = getattr(sk, "mapping_status", "VERIFIED")
        if (
            not sk_status
            or str(sk_status).strip().upper() not in VALID_MAPPING_STATUSES
        ):
            raise ProfileValidationError(
                f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': invalid mapping_status '{sk_status}'",
                profile_type="user_skill_profile",
                field="mapping_status",
            )
        norm_sk_status = str(sk_status).strip().upper()

        sk_type = getattr(sk, "skill_type", "TECHNICAL")
        if not isinstance(sk_type, str) or sk_type.strip().upper() not in VALID_SKILL_TYPES:
            raise ProfileValidationError(
                f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': invalid skill_type '{sk_type}'",
                profile_type="user_skill_profile",
                field="skill_type",
            )

        skill_id = getattr(sk, "skill_id", None)
        cand_skill_id = getattr(sk, "candidate_skill_id", None)
        _validate_mapping_identifiers(
            mapping_status=norm_sk_status,
            canonical_id=skill_id,
            candidate_id=cand_skill_id,
            canonical_field="skill_id",
            candidate_field="candidate_skill_id",
            canonical_regex=CANONICAL_SKILL_ID_REGEX,
            canonical_label="SK-XXXXXX",
            profile_type="UserSkillProfile",
            context=f"user_id={user_id}, skill '{std_name}'",
        )

        score_val = getattr(sk, "proficiency_score", None)
        if score_val is not None:
            score = _check_finite_number(
                score_val,
                "proficiency_score",
                "UserSkillProfile",
                f"user_id={user_id}, skill='{std_name}'",
            )
            if score < 0.0 or score > 1.0:
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': proficiency_score {score} must be between 0.0 and 1.0",
                    profile_type="user_skill_profile",
                    field="proficiency_score",
                )

        conf_raw = getattr(sk, "evidence_confidence", None)
        if conf_raw is not None:
            conf = _check_finite_number(
                conf_raw,
                "evidence_confidence",
                "UserSkillProfile",
                f"user_id={user_id}, skill='{std_name}'",
            )
            if conf < 0.0 or conf > 1.0:
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': evidence_confidence {conf} must be between 0.0 and 1.0",
                    profile_type="user_skill_profile",
                    field="evidence_confidence",
                )

        prof_level = getattr(sk, "proficiency_level", None)
        if prof_level is not None:
            if not isinstance(prof_level, str) or not prof_level.strip():
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': proficiency_level cannot be empty",
                    profile_type="user_skill_profile",
                    field="proficiency_level",
                )
            if prof_level.strip().upper() not in VALID_PROFICIENCY_LEVELS:
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': invalid proficiency_level '{prof_level}'",
                    profile_type="user_skill_profile",
                    field="proficiency_level",
                )

        prof_source = getattr(sk, "proficiency_source", None)
        if prof_source is not None:
            if (
                not isinstance(prof_source, str)
                or prof_source.strip().upper() not in VALID_PROFICIENCY_SOURCES
            ):
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}] skill '{std_name}': invalid proficiency_source '{prof_source}'",
                    profile_type="user_skill_profile",
                    field="proficiency_source",
                )

        if skill_id:
            if skill_id in seen_skills:
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}]: duplicate skill entry for canonical skill_id '{skill_id}'",
                    profile_type="user_skill_profile",
                    field="skills",
                )
            seen_skills.add(skill_id)
        if cand_skill_id:
            cand_key = str(cand_skill_id)
            if cand_key in seen_candidates:
                raise ProfileValidationError(
                    f"[UserSkillProfile: user_id={user_id}]: duplicate skill entry for candidate_skill_id '{cand_key}'",
                    profile_type="user_skill_profile",
                    field="skills",
                )
            seen_candidates.add(cand_key)


# Validate an industry role profile dictionary payload
def validate_industry_profile_data(data: dict[str, Any]) -> IndustryProfileInput:
    try:
        return IndustryProfileInput.model_validate(data)
    except ProfileValidationError:
        raise
    except ValidationError as val_err:
        first_err = val_err.errors()[0] if val_err.errors() else {}
        loc = ".".join(str(k) for k in first_err.get("loc", []))
        msg = first_err.get("msg", str(val_err)).replace("Value error, ", "")
        raise ProfileValidationError(
            msg, profile_type="industry_profile", field=loc
        ) from val_err


# Validate an industry requirement dictionary payload
def validate_industry_requirement_data(
    data: dict[str, Any],
) -> IndustryRequirementInput:
    try:
        return IndustryRequirementInput.model_validate(data)
    except ProfileValidationError:
        raise
    except ValidationError as val_err:
        first_err = val_err.errors()[0] if val_err.errors() else {}
        loc = ".".join(str(k) for k in first_err.get("loc", []))
        msg = first_err.get("msg", str(val_err)).replace("Value error, ", "")
        raise ProfileValidationError(
            msg, profile_type="industry_profile", field=loc
        ) from val_err


# Validate a user skill profile dictionary payload
def validate_user_skill_profile_data(data: dict[str, Any]) -> UserSkillProfileInput:
    try:
        return UserSkillProfileInput.model_validate(data)
    except ProfileValidationError:
        raise
    except ValidationError as val_err:
        first_err = val_err.errors()[0] if val_err.errors() else {}
        loc = ".".join(str(k) for k in first_err.get("loc", []))
        msg = first_err.get("msg", str(val_err)).replace("Value error, ", "")
        raise ProfileValidationError(
            msg, profile_type="user_skill_profile", field=loc
        ) from val_err


# Validate a user skill dictionary payload
def validate_user_skill_data(data: dict[str, Any]) -> UserSkillInput:
    try:
        return UserSkillInput.model_validate(data)
    except ProfileValidationError:
        raise
    except ValidationError as val_err:
        first_err = val_err.errors()[0] if val_err.errors() else {}
        loc = ".".join(str(k) for k in first_err.get("loc", []))
        msg = first_err.get("msg", str(val_err)).replace("Value error, ", "")
        raise ProfileValidationError(
            msg, profile_type="user_skill_profile", field=loc
        ) from val_err
