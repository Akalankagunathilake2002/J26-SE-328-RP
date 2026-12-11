import re
from typing import Annotated, Literal
from datetime import datetime
import uuid
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

SkillType = Literal[
    "PROGRAMMING_LANGUAGE",
    "PROGRAMMING_SKILL",
    "PROGRAMMING_PARADIGM",
    "SOFTWARE_OR_TOOL",
    "KNOWLEDGE",
    "OTHER_SKILL",
]
SkillNature = Literal["TECHNICAL", "BEHAVIOURAL", "OTHER"]
EntityStatus = Literal["ACTIVE", "INACTIVE", "RETIRED"]

Id50 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Name255 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
DescriptionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]

_DOMAIN_ID_RE = re.compile(r"^DOM-[A-Za-z0-9_-]{1,46}$")
_SKILL_ID_RE = re.compile(r"^SK-[A-Za-z0-9_-]{1,47}$")
_ROLE_ID_RE = re.compile(r"^RL-[A-Za-z0-9_-]{1,47}$")


class DomainBase(BaseModel):
    name: Name255
    code: Id50
    description: str | None = None
    status: EntityStatus = "ACTIVE"


class DomainCreate(DomainBase):
    domain_id: Id50 | None = None
    description: DescriptionText

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not re.match(r"^[A-Z0-9_-]{2,46}$", cleaned):
            raise ValueError("Domain code must contain 2-46 uppercase alphanumeric, '_' or '-' characters")
        return cleaned

    @field_validator("domain_id")
    @classmethod
    def _validate_domain_id(cls, value: str | None) -> str | None:
        if value is not None and not _DOMAIN_ID_RE.match(value):
            raise ValueError("domain_id must follow DOM-<CODE> format")
        return value


class DomainUpdate(BaseModel):
    name: Name255 | None = None
    code: Id50 | None = None
    description: str | None = None
    status: EntityStatus | None = None

    @field_validator("code")
    @classmethod
    def _normalize_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not re.match(r"^[A-Z0-9_-]{2,46}$", cleaned):
            raise ValueError("Domain code must contain 2-46 uppercase alphanumeric, '_' or '-' characters")
        return cleaned

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str | None) -> str | None:
        if value is not None and len(value.strip()) < 10:
            raise ValueError("Domain description must be at least 10 characters when provided")
        return value.strip() if value is not None else None


class DomainOut(DomainBase):
    domain_id: str
    model_config = ConfigDict(from_attributes=True)


class SkillBase(BaseModel):
    preferred_name: Name255
    description: str | None = None
    skill_type: SkillType
    skill_nature: SkillNature | None = None
    status: EntityStatus = "ACTIVE"


class SkillCreate(SkillBase):
    skill_id: Id50 | None = None
    domain_ids: list[Id50] = Field(default_factory=list, max_length=20)

    @field_validator("skill_id")
    @classmethod
    def _validate_skill_id(cls, value: str | None) -> str | None:
        if value is not None and not _SKILL_ID_RE.match(value):
            raise ValueError("skill_id must start with 'SK-'")
        return value

    @field_validator("domain_ids")
    @classmethod
    def _validate_domain_ids(cls, values: list[str]) -> list[str]:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in values:
            if not _DOMAIN_ID_RE.match(item):
                raise ValueError(f"Invalid domain ID format: '{item}' (expected DOM-*)")
            if item not in seen:
                seen.add(item)
                deduped.append(item)
        return deduped


class SkillUpdate(BaseModel):
    preferred_name: Name255 | None = None
    description: str | None = None
    skill_type: SkillType | None = None
    skill_nature: SkillNature | None = None
    status: EntityStatus | None = None


class SkillOut(SkillBase):
    skill_id: str
    created_at: datetime
    updated_at: datetime
    merged_into_skill_id: str | None = None
    model_config = ConfigDict(from_attributes=True)


class RoleBase(BaseModel):
    preferred_name: Name255
    description: str | None = None
    domain_id: Id50 | None = None
    status: EntityStatus = "ACTIVE"


class RoleCreate(RoleBase):
    role_id: Id50 | None = None

    @field_validator("role_id")
    @classmethod
    def _validate_role_id(cls, value: str | None) -> str | None:
        if value is not None and not _ROLE_ID_RE.match(value):
            raise ValueError("role_id must start with 'RL-'")
        return value

    @field_validator("domain_id")
    @classmethod
    def _validate_domain_id(cls, value: str | None) -> str | None:
        if value is not None and not _DOMAIN_ID_RE.match(value):
            raise ValueError("domain_id must follow DOM-<CODE> format")
        return value


class RoleUpdate(BaseModel):
    preferred_name: Name255 | None = None
    description: str | None = None
    domain_id: Id50 | None = None
    status: EntityStatus | None = None

    @field_validator("domain_id")
    @classmethod
    def _validate_domain_id(cls, value: str | None) -> str | None:
        if value is not None and not _DOMAIN_ID_RE.match(value):
            raise ValueError("domain_id must follow DOM-<CODE> format")
        return value


class RoleOut(RoleBase):
    role_id: str
    created_at: datetime
    updated_at: datetime
    merged_into_role_id: str | None = None
    model_config = ConfigDict(from_attributes=True)


class SkillMergeMappingOut(BaseModel):
    mapping_id: uuid.UUID
    retired_skill_id: str
    surviving_skill_id: str
    merge_reason: str | None = None
    merged_by: uuid.UUID | None = None
    merged_at: datetime
    model_config = ConfigDict(from_attributes=True)


class RoleMergeMappingOut(BaseModel):
    mapping_id: uuid.UUID
    retired_role_id: str
    surviving_role_id: str
    merge_reason: str | None = None
    merged_by: uuid.UUID | None = None
    merged_at: datetime
    model_config = ConfigDict(from_attributes=True)
