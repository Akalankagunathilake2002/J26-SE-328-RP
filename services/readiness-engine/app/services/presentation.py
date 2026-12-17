"""Student-friendly presentation helpers for education and experience assessment outputs."""

from __future__ import annotations

from collections.abc import Sequence

from app.algorithms.education import parse_slqf_level

# Authoritative qualification names aligned with C02 background schema and frontend profileApi.
QUALIFICATION_LEVEL_NAMES: dict[int, str] = {
    1: "G.C.E. O/L",
    2: "G.C.E. A/L",
    3: "Diploma",
    4: "Higher Diploma / HND",
    5: "Bachelor's degree",
    6: "Bachelor's degree (Honours)",
    7: "Postgraduate Certificate",
    8: "Postgraduate Diploma",
    9: "Master's degree",
    10: "Master's degree (research)",
    11: "MPhil",
    12: "PhD / Doctorate",
}

UNSPECIFIED_QUALIFICATION_LABEL = "Qualification level not specified"


def resolve_qualification_name(raw_level: str | None) -> str:
    """Resolve an authoritative SLQF code into its recognised qualification name without guessing."""
    rank = parse_slqf_level(raw_level)
    if rank is None:
        return UNSPECIFIED_QUALIFICATION_LABEL
    return QUALIFICATION_LEVEL_NAMES.get(rank, UNSPECIFIED_QUALIFICATION_LABEL)


def format_completion_status(status: str | None) -> str | None:
    """Format completion status codes into readable phrases."""
    if not status or not isinstance(status, str):
        return None
    norm = status.strip().upper()
    if norm == "COMPLETED":
        return "Completed"
    if norm == "IN_PROGRESS":
        return "Still in progress"
    if norm == "NOT_COMPLETED":
        return "Not completed"
    if norm == "EITHER":
        return "Completed or in progress"
    return None


def format_duration_months(months: int | None) -> str | None:
    """Convert a month count into readable years and months without altering meaning."""
    if months is None:
        return None
    if months < 0:
        return None
    if months == 0:
        return "0 months"
    years, rem_months = divmod(int(months), 12)
    parts: list[str] = []
    if years > 0:
        parts.append(f"{years} {'year' if years == 1 else 'years'}")
    if rem_months > 0:
        parts.append(f"{rem_months} {'month' if rem_months == 1 else 'months'}")
    return " and ".join(parts)


def format_duration_years(years: float | int | None) -> str | None:
    """Convert a year duration (possibly fractional) into readable years and months."""
    if years is None:
        return None
    val = float(years)
    if val < 0:
        return None
    if val == 0:
        return "0 years"
    total_months = round(val * 12)
    if abs(val * 12 - total_months) < 1e-6:
        return format_duration_months(total_months)
    whole_years = int(val)
    if abs(val - whole_years) < 1e-6:
        return f"{whole_years} {'year' if whole_years == 1 else 'years'}"
    return f"{val:g} years"


def format_experience_type(raw_type: str | None) -> str:
    """Format internal experience type enums into readable labels."""
    if not raw_type or not isinstance(raw_type, str):
        return "Experience"
    norm = raw_type.strip().upper()
    mapping = {
        "FULL_TIME_EMPLOYMENT": "Full-time employment",
        "PART_TIME_EMPLOYMENT": "Part-time employment",
        "INTERNSHIP": "Internship",
        "APPRENTICESHIP": "Apprenticeship",
        "FREELANCE": "Freelance",
        "SELF_EMPLOYMENT": "Self-employment",
        "VOLUNTEERING": "Volunteering",
        "CONTRACT": "Contract",
        "ACADEMIC_PROJECT": "Academic project",
    }
    return mapping.get(norm, raw_type.replace("_", " ").title())


def format_education_explanation(
    *,
    assessment_status: str,
    required_qualification_level: str | None,
    accepted_fields: Sequence[str] | None,
    completion_requirement: str | None,
    student_qualification_level: str | None,
    student_field_of_study: str | None,
    student_completion_status: str | None,
    qualification_match: bool | None,
    field_match: bool | None,
    completion_match: bool | None,
    outcome_detail: str | None = None,
) -> str:
    """Build a natural, student-friendly explanation of an education assessment outcome."""
    req_name = resolve_qualification_name(required_qualification_level)
    stu_name = resolve_qualification_name(student_qualification_level)
    stu_comp_norm = (student_completion_status or "").strip().upper()
    req_comp_norm = (completion_requirement or "COMPLETED").strip().upper()
    fields = [f.strip() for f in (accepted_fields or []) if f and f.strip()]
    norm_status = (assessment_status or "").strip().upper()
    norm_detail = (outcome_detail or "").strip().upper()

    if norm_status == "STUDENT_DATA_UNAVAILABLE":
        req_clause = (
            f"This target asks for a {req_name}."
            if req_name != UNSPECIFIED_QUALIFICATION_LABEL
            else "This target specifies an education requirement."
        )
        return (
            f"{req_clause} No academic qualification was found in your profile to compare against it."
        )

    stu_subject = (
        f"Your {stu_name} in {student_field_of_study.strip()}"
        if stu_name != UNSPECIFIED_QUALIFICATION_LABEL and student_field_of_study
        else (
            f"Your {stu_name}"
            if stu_name != UNSPECIFIED_QUALIFICATION_LABEL
            else "Your recorded qualification"
        )
    )

    if norm_status == "MET":
        if req_name == UNSPECIFIED_QUALIFICATION_LABEL:
            return f"{stu_subject} meets this education requirement."
        return f"{stu_subject} meets the {req_name} requirement."

    if norm_status == "PARTIAL_OR_IN_PROGRESS":
        if qualification_match is None or norm_detail == "INSUFFICIENT_INFORMATION":
            if field_match is None and fields:
                return (
                    f"{stu_subject} meets the qualification level, but your field of study was not specified "
                    f"to confirm alignment with accepted fields ({', '.join(fields)})."
                )
            return (
                f"{stu_subject} could not be matched automatically to the target qualification "
                "because no verified equivalence mapping applies."
            )
        reasons: list[str] = []
        if stu_comp_norm == "IN_PROGRESS" and req_comp_norm == "COMPLETED":
            reasons.append("your study is still in progress while this requirement expects a completed qualification")
        elif completion_match is False:
            reasons.append("completion status does not match the requirement")
        if field_match is False and fields:
            reasons.append(f"your field of study differs from the accepted fields ({', '.join(fields)})")
        elif field_match is None and fields:
            reasons.append(f"your field of study was not provided to confirm alignment with {', '.join(fields)}")

        if reasons:
            return f"{stu_subject} meets the qualification level, however " + "; ".join(reasons) + "."
        return f"{stu_subject} partially meets this education requirement."

    # NOT_MET
    if qualification_match is False and req_name != UNSPECIFIED_QUALIFICATION_LABEL:
        return f"{stu_subject} is below the required {req_name}."
    if stu_comp_norm == "NOT_COMPLETED":
        return f"{stu_subject} is marked as not completed."
    if field_match is False and fields:
        return f"{stu_subject} does not match the accepted fields ({', '.join(fields)})."
    return f"{stu_subject} does not satisfy this education requirement."


def format_experience_explanation(
    *,
    assessment_status: str,
    required_months: int | None,
    minimum_years: float | int | None,
    qualifying_months: int | None,
    outcome_detail: str | None = None,
    has_evidence: bool = False,
    relevant_experience_required: bool | None = None,
) -> str:
    """Build a natural, student-friendly explanation of an experience assessment outcome."""
    req_duration = format_duration_months(required_months) or format_duration_years(minimum_years)
    qual_duration = format_duration_months(qualifying_months)
    norm_status = (assessment_status or "").strip().upper()
    norm_detail = (outcome_detail or "").strip().upper()

    if norm_status == "MET":
        if req_duration and qual_duration:
            rel_phrase = "relevant experience" if relevant_experience_required else "recorded experience"
            return f"You have {qual_duration} of {rel_phrase}, meeting the {req_duration} requested for this role."
        if qual_duration:
            return f"You have {qual_duration} of recorded experience meeting this requirement."
        return "Your recorded experience meets this requirement."

    if norm_status == "PARTIAL":
        if qual_duration and req_duration:
            return f"You have {qual_duration} of experience counted towards the {req_duration} requested for this role."
        if qual_duration:
            return f"You have {qual_duration} of experience counted, which partially meets the requirement."
        return "Your recorded experience partially meets this requirement."

    if norm_status == "STUDENT_DATA_UNAVAILABLE":
        if norm_detail == "RELEVANCE_UNCLEAR" or has_evidence:
            if req_duration:
                return (
                    f"Your recorded experience is not sufficient to confirm whether you meet the {req_duration} "
                    "experience requirement for this role."
                )
            return "Your recorded experience is not sufficient to confirm relevance for this requirement."
        if req_duration:
            return (
                f"No professional experience has been recorded in your profile; this role asks for at least {req_duration}."
            )
        return "No professional experience has been recorded in your profile."

    # NOT_MET
    if req_duration:
        return (
            f"Your recorded experience does not include qualifying experience towards the {req_duration} requested for this role."
        )
    return "Your recorded experience does not meet the specified experience requirement."
