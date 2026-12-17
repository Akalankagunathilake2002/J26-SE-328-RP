"""Student-friendly presentation helpers for education and experience assessment outputs."""

from __future__ import annotations

import re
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
        if stu_comp_norm == "IN_PROGRESS" and req_comp_norm == "COMPLETED" and field_match is not False and not (field_match is None and fields):
            return (
                f"{stu_subject} is at the required level, but it is still in progress. "
                "This requirement asks for a completed qualification."
            )
        reasons: list[str] = []
        if stu_comp_norm == "IN_PROGRESS" and req_comp_norm == "COMPLETED":
            reasons.append("your study is still in progress while this requirement asks for a completed qualification")
        elif completion_match is False:
            reasons.append("completion status does not match the requirement")
        if field_match is False and fields:
            reasons.append(f"your field of study differs from the accepted fields ({', '.join(fields)})")
        elif field_match is None and fields:
            reasons.append(f"your field of study was not provided to confirm alignment with {', '.join(fields)}")

        if reasons:
            return f"{stu_subject} is at the required qualification level, though " + "; ".join(reasons) + "."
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


_PROFICIENCY_LABELS: dict[str, str] = {
    "BEGINNER": "Beginner",
    "BASIC": "Beginner",
    "INTERMEDIATE": "Intermediate",
    "PROFICIENT": "Proficient",
    "ADVANCED": "Advanced",
    "EXPERT": "Expert",
}


def format_skill_proficiency(level: str | None) -> str | None:
    """Convert raw skill proficiency codes into readable labels, hiding unset markers."""
    if not level or not isinstance(level, str):
        return None
    norm = level.strip().upper()
    if norm in ("", "NONE", "NOT_ASSESSED", "UNSPECIFIED", "NULL"):
        return None
    return _PROFICIENCY_LABELS.get(norm, norm.replace("_", " ").title())


def format_student_provenance(
    provenance: str | None,
    *,
    result_status: str | None = None,
    confidence: float | None = None,
) -> str:
    """Convert internal provenance codes into student-friendly descriptions."""
    norm_status = (result_status or "").strip().upper()
    if norm_status == "MISSING":
        return "No matching evidence found in your profile"
    if norm_status == "UNASSESSED":
        return "Not enough matching information to assess"

    norm_prov = (provenance or "").strip().upper()
    if norm_prov == "SELF_REPORTED":
        return "Based on your self-reported experience"
    if norm_prov in ("ASSESSMENT", "VERIFIED_PROJECT", "PROJECT", "CERTIFICATE", "GITHUB", "VERIFIED"):
        return "Supported by your submitted profile evidence"
    if norm_prov == "INFERRED":
        return "Inferred from related profile evidence"
    if norm_prov == "C01_JOB_AD_EXCERPT":
        return "From target role requirements"
    if norm_prov == "DETERMINISTIC_PRIORITY_RANKING":
        return "From prioritized skill recommendations"
    if norm_prov == "DETERMINISTIC_EDUCATION_COMPARISON":
        return "From your education comparison"
    if norm_prov == "DETERMINISTIC_EXPERIENCE_COMPARISON":
        return "From your experience comparison"
    if norm_prov == "PHASE2_ROLE_CORE_SELECTION":
        return "Additional industry requirement (not in score)"
    if confidence is not None and confidence >= 0.75:
        return "Supported by your submitted profile evidence"
    if confidence is not None and confidence <= 1e-6:
        return "Supporting evidence not yet recorded"
    return "From your completed assessment"


_UUID_IN_QUOTES_RE = re.compile(
    r"\s*['\"]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}['\"]?",
    re.IGNORECASE,
)


def format_student_skill_explanation(
    *,
    skill_name: str,
    result_status: str,
    match_type: str,
    matched_skill_name: str | None = None,
    required_proficiency: str | None = None,
    user_proficiency: str | None = None,
    proficiency_source: str | None = None,
    evidence_confidence: float | None = None,
    profile_type: str | None = None,
    importance: str | None = None,
    is_extended: bool = False,
) -> tuple[str, str]:
    """Generate ordinary-student skill explanation and score contribution text without internal jargon."""
    req_prof = format_skill_proficiency(required_proficiency)
    user_prof = format_skill_proficiency(user_proficiency)
    norm_status = (result_status or "").strip().upper()
    norm_match = (match_type or "").strip().upper()
    norm_imp = (importance or "").strip().upper()

    if is_extended:
        return (
            f"{skill_name} is an additional industry skill kept for reference and is not included in your primary readiness score.",
            "Not included in your primary readiness score.",
        )

    if norm_status == "UNASSESSED" or norm_match == "UNASSESSED":
        return (
            f"We couldn't reliably compare {skill_name} with the information currently available. It has therefore been excluded from your readiness score.",
            "Excluded from your readiness score because there was not enough matching information to assess it reliably.",
        )

    scope_note = ""
    if (profile_type or "").upper() == "VACANCY" and norm_imp == "REQUIRED":
        scope_note = " for this mandatory job requirement"
    elif (profile_type or "").upper() == "VACANCY" and norm_imp == "PREFERRED":
        scope_note = " for this preferred job requirement"

    if norm_status == "MISSING" or norm_match == "NONE":
        prof_part = f" (expected at the {req_prof} level)" if req_prof else ""
        return (
            f"Your profile does not currently show evidence of experience with {skill_name}{scope_note}{prof_part}.",
            "Counts for 0 points until matching experience or evidence is recorded.",
        )

    prov_phrase = format_student_provenance(
        proficiency_source,
        result_status=norm_status,
        confidence=evidence_confidence,
    ).lower()

    if norm_match in ("EQUIVALENT", "PARTIAL_RELATIONSHIP"):
        rel_src = matched_skill_name or "a related skill"
        return (
            f"{skill_name} is partially covered through your related experience with {rel_src}, {prov_phrase}.",
            "Partially counts toward your readiness score through related skill coverage.",
        )

    if user_prof and req_prof:
        if user_prof == req_prof or norm_status == "MATCHED":
            return (
                f"Your {user_prof} level in {skill_name} aligns with the {req_prof} expectation{scope_note}, {prov_phrase}.",
                "Counts toward your readiness score based on your level and supporting evidence."
                if evidence_confidence is None or evidence_confidence < 0.99
                else "Counts toward your readiness score at full satisfaction.",
            )
        return (
            f"Your profile shows {skill_name} at the {user_prof} level, while this target asks for {req_prof}{scope_note} ({prov_phrase}).",
            "Partially counts toward your readiness score while you build toward the target level.",
        )

    if user_prof:
        return (
            f"Your profile shows experience with {skill_name} at the {user_prof} level{scope_note}, {prov_phrase}.",
            "Counts toward your readiness score based on your recorded skill and supporting evidence.",
        )

    return (
        f"Your profile shows experience with {skill_name}{scope_note}, {prov_phrase}.",
        "Counts toward your readiness score based on your recorded evidence.",
    )


def format_student_priority_explanation(
    *,
    rank: int,
    skill_name: str,
    result_status: str = "MISSING",
    match_type: str = "NONE",
    matched_skill_name: str | None = None,
    required_proficiency: str | None = None,
    user_proficiency: str | None = None,
    proficiency_source: str | None = None,
    evidence_confidence: float | None = None,
    profile_type: str | None = None,
    importance: str | None = None,
    demand_weight: float | None = None,
) -> str:
    """Build a natural student-facing explanation of why a priority skill matters."""
    req_prof = format_skill_proficiency(required_proficiency)
    user_prof = format_skill_proficiency(user_proficiency)
    norm_status = (result_status or "").upper()
    norm_match = (match_type or "").upper()
    norm_source = (proficiency_source or "").upper()
    norm_imp = (importance or "").upper()

    if norm_status == "MISSING" or norm_match == "NONE":
        prof_part = f" (expected at the {req_prof} level)" if req_prof else ""
        core = f"Your profile does not currently show evidence of {skill_name}{prof_part}."
    elif matched_skill_name and norm_match in ("EQUIVALENT", "PARTIAL_RELATIONSHIP"):
        core = f"Only partially covered through your related experience with {matched_skill_name}; direct experience in {skill_name} will strengthen your match."
    elif user_prof and req_prof and user_prof != req_prof:
        core = f"Your current {user_prof} level in {skill_name} is below the expected {req_prof} level."
    elif norm_source == "SELF_REPORTED" or (evidence_confidence is not None and evidence_confidence < 0.99):
        core = f"Your profile includes {skill_name} based on limited or self-reported evidence; adding project or assessment proof will strengthen readiness."
    else:
        core = f"{skill_name} has room for further practical development."

    if (profile_type or "").upper() == "VACANCY" and norm_imp in ("REQUIRED", "PREFERRED"):
        scope = f" This is a {norm_imp.lower()} requirement in this job vacancy."
    elif demand_weight is not None and demand_weight >= 0.35:
        scope = " It is frequently requested across roles at this career level."
    else:
        scope = ""
    return f"Priority #{rank}: {core}{scope}"


def humanize_legacy_student_text(text: str | None) -> str:
    """Replace any historical snapshot enum tokens or technical phrases with readable prose."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = re.sub(r"\(Required:\s*UNSPECIFIED[^)]*\)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\bSL(?:QF|FQ)[_\-\s]?(\d{1,2})\b",
        lambda m: resolve_qualification_name(m.group(0)),
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = _UUID_IN_QUOTES_RE.sub("", cleaned)
    replacements = [
        (
            r"Skill requirement '([^']+)' is UNASSESSED because [^;.]*(?:;\s*it is excluded[^.]*)?\.?",
            r"We couldn't reliably compare \1 with the information currently available, so it was excluded from your readiness score.",
        ),
        (r"\bDETERMINISTIC_SNAPSHOT\b", "your saved assessment"),
        (r"\bSELF_REPORTED\b", "self-reported experience"),
        (r"\bIN_PROGRESS\b", "in progress"),
        (r"\bSTUDENT_DATA_UNAVAILABLE\b", "information not available in your profile"),
        (r"\bPARTIAL_OR_IN_PROGRESS\b", "partially met or still in progress"),
        (r"\bRELEVANCE_UNCLEAR\b", "relevance unclear from available details"),
        (r"\bUNASSESSED\b", "not included due to limited information"),
        (r"\bUNSPECIFIED\b", "not specified"),
        (r"\bEXACT canonical identity\b", "an exact match"),
        (r"\bcanonical taxonomy mapping\b", "matching skill information"),
        (r"\bverified semantic relationship\b", "related skill match"),
        (r"\bin coverage-based mode\b", "based on skill presence"),
        (r",?\s*leaving a (?:full )?capability gap of [\d.]+\b", ""),
        (r"\(capability gap [\d.]+\)", ""),
        (r"Ranked #\d+ learning priority \(priority score [\d.]+\)\.\s*", ""),
        (r"\s*with demand weight [\d.]+\.", "."),
        (r"\s*Driven by an industry demand weight of [\d.]+\.", ""),
        (r"Focus first on top priority skill '([^']+)'\.", r"Strengthen your practical evidence in \1."),
    ]
    for pattern, repl in replacements:
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned
