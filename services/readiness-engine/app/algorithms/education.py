import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

SLQF_PATTERN = re.compile(r"^SL(?:QF|FQ)[_\-\s]?(\d{1,2})$", re.IGNORECASE)


class EducationAssessmentStatus:
    MET = "MET"
    PARTIAL_OR_IN_PROGRESS = "PARTIAL_OR_IN_PROGRESS"
    NOT_MET = "NOT_MET"
    STUDENT_DATA_UNAVAILABLE = "STUDENT_DATA_UNAVAILABLE"


@dataclass(frozen=True)
class EducationRequirementInput:
    """Normalized industry education requirement for deterministic comparison."""

    education_requirement_id: UUID | str
    qualification_level: str
    accepted_fields: tuple[str, ...] = field(default_factory=tuple)
    completion_requirement: str = "COMPLETED"
    is_mandatory: bool | None = None


@dataclass(frozen=True)
class StudentEducationInput:
    """Normalized student education record from an immutable snapshot."""

    user_education_id: UUID | str
    qualification_level: str
    field_of_study: str | None = None
    completion_status: str = "COMPLETED"


@dataclass(frozen=True)
class EducationAssessmentResult:
    """Deterministic assessment outcome for one industry education requirement."""

    education_requirement_id: UUID | str
    matched_user_education_id: UUID | str | None
    assessment_status: str
    qualification_match: bool | None
    field_match: bool | None
    completion_match: bool | None
    assessment_notes: str
    required_qualification_level: str
    accepted_fields: tuple[str, ...]
    completion_requirement: str
    is_mandatory: bool | None
    outcome_detail: str = "NOT_MET"


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# Parse C01 SLQF strings (including SLFQ typo variant) into integer ranks 1..12
def parse_slqf_level(raw_level: str | None) -> int | None:
    if not raw_level or not isinstance(raw_level, str):
        return None
    cleaned = raw_level.strip()
    match = SLQF_PATTERN.match(cleaned)
    if not match:
        return None
    rank = int(match.group(1))
    if 1 <= rank <= 12:
        return rank
    return None


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.strip().lower().split())


def _match_field_of_study(
    accepted_fields: Sequence[str], student_field: str | None
) -> tuple[bool | None, str | None]:
    normalized_accepted = [_normalize_text(f) for f in accepted_fields if _normalize_text(f)]
    if not normalized_accepted:
        return None, "No accepted field restriction specified."

    norm_student = _normalize_text(student_field)
    if not norm_student:
        return None, "Student field of study is missing; field match could not be confirmed."

    for candidate in normalized_accepted:
        if norm_student == candidate:
            return True, f"Field of study '{student_field}' matches '{candidate}'."
        pattern = re.compile(rf"(?:^|\b){re.escape(candidate)}(?:\b|$)")
        if pattern.search(norm_student):
            return True, f"Field of study '{student_field}' matches accepted field '{candidate}'."

    return False, f"Field of study '{student_field}' does not match accepted fields."


def _check_completion(
    completion_requirement: str, student_completion: str | None
) -> bool:
    req_comp = (completion_requirement or "COMPLETED").strip().upper()
    stu_comp = (student_completion or "").strip().upper()
    if req_comp == "EITHER":
        return stu_comp in ("COMPLETED", "IN_PROGRESS")
    if req_comp == "IN_PROGRESS":
        return stu_comp in ("COMPLETED", "IN_PROGRESS")
    return stu_comp == "COMPLETED"


def _evaluate_pair(
    req: EducationRequirementInput,
    stu: StudentEducationInput,
) -> tuple[tuple[int, int, int, int, int, str], EducationAssessmentResult]:
    req_rank = parse_slqf_level(req.qualification_level)
    stu_rank = parse_slqf_level(stu.qualification_level)

    if req_rank is not None and stu_rank is not None:
        qualification_match: bool | None = stu_rank >= req_rank
        qual_note = (
            f"Qualification {stu.qualification_level} (SLQF {stu_rank}) meets target "
            f"{req.qualification_level} (SLQF {req_rank})."
            if qualification_match
            else f"Qualification {stu.qualification_level} (SLQF {stu_rank}) is below target "
            f"{req.qualification_level} (SLQF {req_rank})."
        )
    else:
        norm_req = _normalize_text(req.qualification_level)
        norm_stu = _normalize_text(stu.qualification_level)
        if norm_req and norm_stu and norm_req == norm_stu:
            qualification_match = True
            qual_note = f"Qualification '{stu.qualification_level}' matches required level."
        else:
            # Do not invent equivalence rules across non-SLQF or unmapped qualification frameworks
            qualification_match = None
            qual_note = (
                f"Equivalence between '{stu.qualification_level or 'unspecified'}' and "
                f"'{req.qualification_level or 'unspecified'}' is not supported by an authoritative mapping; "
                "cannot confirm qualification match."
            )

    completion_match = _check_completion(req.completion_requirement, stu.completion_status)
    field_match, field_note = _match_field_of_study(req.accepted_fields, stu.field_of_study)
    has_field_restriction = any(_normalize_text(f) for f in req.accepted_fields)

    stu_comp_upper = (stu.completion_status or "").strip().upper()
    req_comp_upper = (req.completion_requirement or "COMPLETED").strip().upper()

    if (
        qualification_match is True
        and completion_match
        and (field_match is True or (field_match is None and not has_field_restriction))
    ):
        status = EducationAssessmentStatus.MET
        outcome_detail = "MET"
        status_rank = 3
    elif qualification_match is None:
        if stu_comp_upper == "NOT_COMPLETED":
            status = EducationAssessmentStatus.NOT_MET
            outcome_detail = "NOT_MET"
            status_rank = 1
        else:
            status = EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
            outcome_detail = "INSUFFICIENT_INFORMATION"
            status_rank = 2
    elif qualification_match is True and stu_comp_upper != "NOT_COMPLETED":
        # Meets qualification level but still studying or field differs / missing
        status = EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
        if not completion_match and stu_comp_upper == "IN_PROGRESS":
            outcome_detail = "IN_PROGRESS"
        elif field_match is None and has_field_restriction:
            outcome_detail = "INSUFFICIENT_INFORMATION"
        else:
            outcome_detail = "PARTIAL"
        status_rank = 2
    else:
        status = EducationAssessmentStatus.NOT_MET
        outcome_detail = "NOT_MET"
        status_rank = 1

    notes: list[str] = [qual_note]
    if req_comp_upper == "COMPLETED" and stu_comp_upper == "IN_PROGRESS":
        notes.append("Candidate qualification is currently IN_PROGRESS while COMPLETED is required.")
    elif not completion_match:
        notes.append(f"Completion status '{stu.completion_status}' does not satisfy '{req.completion_requirement}'.")
    if field_note:
        notes.append(field_note)
    if req.is_mandatory is False:
        notes.append("Requirement is marked preferred/non-mandatory.")
    elif req.is_mandatory is None:
        notes.append("Mandatory flag is unspecified.")

    sort_key = (
        status_rank,
        1 if qualification_match else 0,
        1 if completion_match else 0,
        1 if field_match is True else (0 if field_match is None else -1),
        stu_rank or 0,
        str(stu.user_education_id),
    )
    result = EducationAssessmentResult(
        education_requirement_id=req.education_requirement_id,
        matched_user_education_id=stu.user_education_id,
        assessment_status=status,
        qualification_match=qualification_match,
        field_match=field_match,
        completion_match=completion_match,
        assessment_notes=" ".join(notes),
        required_qualification_level=req.qualification_level,
        accepted_fields=tuple(req.accepted_fields),
        completion_requirement=req.completion_requirement,
        is_mandatory=req.is_mandatory,
        outcome_detail=outcome_detail,
    )
    return sort_key, result


def _coerce_requirement(raw: Any) -> EducationRequirementInput:
    if isinstance(raw, EducationRequirementInput):
        return raw
    fields = _extract_attr(raw, "accepted_fields", []) or []
    return EducationRequirementInput(
        education_requirement_id=_extract_attr(raw, "id", _extract_attr(raw, "education_requirement_id")),
        qualification_level=str(_extract_attr(raw, "qualification_level", "")),
        accepted_fields=tuple(str(f) for f in fields if f is not None),
        completion_requirement=str(_extract_attr(raw, "completion_requirement", "COMPLETED") or "COMPLETED"),
        is_mandatory=_extract_attr(raw, "is_mandatory", None),
    )


def _coerce_student(raw: Any) -> StudentEducationInput:
    if isinstance(raw, StudentEducationInput):
        return raw
    return StudentEducationInput(
        user_education_id=_extract_attr(raw, "id", _extract_attr(raw, "user_education_id")),
        qualification_level=str(_extract_attr(raw, "qualification_level", "")),
        field_of_study=_extract_attr(raw, "field_of_study", None),
        completion_status=str(_extract_attr(raw, "completion_status", "COMPLETED") or "COMPLETED"),
    )


# Compare industry education requirements against student education records deterministically
def assess_education_requirements(
    industry_requirements: Sequence[EducationRequirementInput | Any],
    student_educations: Sequence[StudentEducationInput | Any],
) -> list[EducationAssessmentResult]:
    reqs = [_coerce_requirement(r) for r in industry_requirements]
    stus = [_coerce_student(s) for s in student_educations]

    results: list[EducationAssessmentResult] = []
    for req in reqs:
        if not stus:
            mandatory_note = (
                "Mandatory requirement."
                if req.is_mandatory is True
                else "Preferred/non-mandatory requirement."
                if req.is_mandatory is False
                else "Mandatory flag unspecified."
            )
            results.append(
                EducationAssessmentResult(
                    education_requirement_id=req.education_requirement_id,
                    matched_user_education_id=None,
                    assessment_status=EducationAssessmentStatus.STUDENT_DATA_UNAVAILABLE,
                    qualification_match=None,
                    field_match=None,
                    completion_match=None,
                    assessment_notes=(
                        "Student profile contains no education records; requirement cannot be verified. "
                        + mandatory_note
                    ),
                    required_qualification_level=req.qualification_level,
                    accepted_fields=req.accepted_fields,
                    completion_requirement=req.completion_requirement,
                    is_mandatory=req.is_mandatory,
                    outcome_detail=EducationAssessmentStatus.STUDENT_DATA_UNAVAILABLE,
                )
            )
            continue

        best_key: tuple[int, int, int, int, int, str] | None = None
        best_res: EducationAssessmentResult | None = None
        for stu in stus:
            cand_key, cand_res = _evaluate_pair(req, stu)
            if best_key is None or cand_key > best_key:
                best_key = cand_key
                best_res = cand_res

        assert best_res is not None
        results.append(best_res)

    return results
