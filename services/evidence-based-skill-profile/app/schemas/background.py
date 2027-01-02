"""A student's education and work experience (TAF task 9): what C03 compares with job needs.

The values follow the education_records and experience_records tables (infrastructure/neon/
setup.sql) and the codes C01 and C03 already use:

- qualification_level is an SLQF level (Sri Lanka Qualifications Framework) "SLQF_1" ...
  "SLQF_12"; C03 compares a student's level with a job's required level by its number.
- completion_status and experience_type use the values the tables allow.

Every field may be empty: an unknown value stays unknown and is never guessed. A record found in a
CV is only a suggestion (`confirmed` false) until the student reviews it; only confirmed records
are written to the tables C03 reads.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

SLQF_LEVELS = [f"SLQF_{n}" for n in range(1, 13)]
# The choices shown to students: label -> SLQF level. C01's job profiles use the same codes
# (G.C.E. O/L = SLQF_1, A/L = SLQF_2, Diploma = SLQF_3, Bachelor's = SLQF_5, Master's = SLQF_9).
QUALIFICATION_LEVELS = {
    "SLQF_1": "G.C.E. O/L",
    "SLQF_2": "G.C.E. A/L",
    "SLQF_3": "Diploma",
    "SLQF_4": "Higher Diploma / HND",
    "SLQF_5": "Bachelor's degree",
    "SLQF_6": "Bachelor's degree (Honours)",
    "SLQF_7": "Postgraduate Certificate",
    "SLQF_8": "Postgraduate Diploma",
    "SLQF_9": "Master's degree",
    "SLQF_10": "Master's degree (research)",
    "SLQF_11": "MPhil",
    "SLQF_12": "PhD / Doctorate",
}
QualificationLevel = Literal[
    "SLQF_1", "SLQF_2", "SLQF_3", "SLQF_4", "SLQF_5", "SLQF_6",
    "SLQF_7", "SLQF_8", "SLQF_9", "SLQF_10", "SLQF_11", "SLQF_12"]
CompletionStatus = Literal["COMPLETED", "IN_PROGRESS", "NOT_COMPLETED"]
ExperienceType = Literal[
    "FULL_TIME_EMPLOYMENT", "PART_TIME_EMPLOYMENT", "INTERNSHIP", "APPRENTICESHIP", "FREELANCE",
    "SELF_EMPLOYMENT", "VOLUNTEERING", "CONTRACT"]
RecordSource = Literal["cv", "student"]


class _Record(BaseModel):
    source: RecordSource = Field("student", description="cv: found in a CV; student: typed in")
    confirmed: bool = Field(
        True, description="Reviewed by the student. Only confirmed records are saved for C03")
    document: str | None = Field(None, description="The CV it was found in")
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _dates_in_order(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must not be after end_date")
        return self


class EducationEntry(_Record):
    qualification_level: QualificationLevel | None = None
    field_of_study: str | None = Field(None, max_length=200)
    institution: str | None = Field(None, max_length=200)
    completion_status: CompletionStatus | None = None


class ExperienceEntry(_Record):
    position: str | None = Field(None, max_length=200,
                                 description="The job title in the student's own words")
    organisation: str | None = Field(None, max_length=200)
    experience_type: ExperienceType | None = None
    is_current: bool | None = Field(None, description="Still working there; then no end_date")
    description: str | None = Field(None, max_length=2000)
    # The SSKS role the student chose for this job (F-07); the position stays as they wrote it.
    role_id: str | None = Field(None, pattern=r"^RL-[A-Za-z0-9_-]{1,47}$",
                                description="SSKS role ID the student chose, e.g. RL-000045")
    role_name: str | None = Field(None, max_length=255, description="SSKS's name of that role")

    @model_validator(mode="after")
    def _current_has_no_end(self):
        if self.is_current and self.end_date:
            raise ValueError("a current position has no end_date")
        return self

    @model_validator(mode="after")
    def _role_name_needs_a_role(self):
        if not self.role_id:
            self.role_name = None
        return self


class BackgroundUpdate(BaseModel):
    """The student's reviewed education and experience: replaces what was saved before."""

    education: list[EducationEntry] = Field(default_factory=list, max_length=20)
    experience: list[ExperienceEntry] = Field(default_factory=list, max_length=30)
