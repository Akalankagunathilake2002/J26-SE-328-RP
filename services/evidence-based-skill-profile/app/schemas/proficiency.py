from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

PROFICIENCY_SCORE_BY_LEVEL: dict[str, Decimal] = {
    "BEGINNER": Decimal("0.3333"),
    "INTERMEDIATE": Decimal("0.6667"),
    "ADVANCED": Decimal("1.0000"),
}


class SkillProficiencyUpdateItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_id: str = Field(..., min_length=1, max_length=50)
    proficiency_level: Literal["BEGINNER", "INTERMEDIATE", "ADVANCED"] | None = None
    proficiency_source: Literal["SELF_REPORTED", "NOT_ASSESSED"]
    proficiency_score: Decimal | None = None

    @model_validator(mode="after")
    def validate_proficiency_combination(self) -> "SkillProficiencyUpdateItem":
        cleaned_id = self.skill_id.strip()
        if not cleaned_id:
            raise ValueError("skill_id must not be blank")
        self.skill_id = cleaned_id

        if self.proficiency_source == "NOT_ASSESSED":
            if self.proficiency_level is not None or self.proficiency_score is not None:
                raise ValueError(
                    "NOT_ASSESSED skills must not include proficiency_level or proficiency_score"
                )
            return self

        if self.proficiency_level is None:
            raise ValueError(
                "SELF_REPORTED skills require proficiency_level (BEGINNER, INTERMEDIATE, or ADVANCED)"
            )

        expected_score = PROFICIENCY_SCORE_BY_LEVEL[self.proficiency_level]
        if self.proficiency_score is not None:
            if abs(self.proficiency_score - expected_score) > Decimal("0.0001"):
                raise ValueError(
                    f"proficiency_score for {self.proficiency_level} must be {expected_score}"
                )
        self.proficiency_score = expected_score
        return self


class ProficiencyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skills: list[SkillProficiencyUpdateItem] = Field(..., min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_unique_skills(self) -> "ProficiencyUpdateRequest":
        seen: set[str] = set()
        for item in self.skills:
            if item.skill_id in seen:
                raise ValueError(f"Duplicate skill_id in request: {item.skill_id}")
            seen.add(item.skill_id)
        return self


class SkillProficiencyOut(BaseModel):
    skill_id: str
    standard_name: str
    proficiency_level: str | None = None
    proficiency_score: float | None = None
    proficiency_source: str | None = None
    evidence_confidence: float


class ProficiencyUpdateResponse(BaseModel):
    user_id: uuid.UUID
    profile_id: uuid.UUID
    profile_version: str
    previous_profile_version: str
    version_created: bool
    updated_count: int
    skills: list[SkillProficiencyOut]


class LatestProficiencyResponse(BaseModel):
    user_id: uuid.UUID
    profile_id: uuid.UUID
    profile_version: str
    skills: list[SkillProficiencyOut]
