import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

AVG_DAYS_PER_MONTH = 365.25 / 12.0

_ACADEMIC_OR_PROJECT_TYPES = frozenset(
    {
        "ACADEMIC",
        "ACADEMIC_PROJECT",
        "PROJECT",
        "UNIVERSITY_PROJECT",
        "COURSEWORK",
    }
)


class ExperienceAssessmentStatus:
    MET = "MET"
    PARTIAL = "PARTIAL"
    NOT_MET = "NOT_MET"
    STUDENT_DATA_UNAVAILABLE = "STUDENT_DATA_UNAVAILABLE"


@dataclass(frozen=True)
class ExperienceRequirementInput:
    """Normalized industry experience requirement for deterministic assessment."""

    experience_requirement_id: UUID | str
    minimum_years: float | None = None
    relevant_experience_required: bool | None = None
    accepted_experience_types: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class StudentExperienceInput:
    """Normalized student experience record from an immutable snapshot."""

    user_experience_id: UUID | str
    position: str
    experience_type: str
    role_id: str | None = None
    candidate_role_id: UUID | str | None = None
    mapping_status: str = "UNMAPPED"
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False


@dataclass(frozen=True)
class ExperienceEvidenceAssessment:
    """Per-record experience evidence tracking counted months and exclusions."""

    user_experience_id: UUID | str
    counted_months: int
    is_excluded: bool
    exclusion_reason: str | None
    relevance_notes: str | None


@dataclass(frozen=True)
class ExperienceAssessmentResult:
    """Deterministic assessment outcome and evidence breakdown for one requirement."""

    experience_requirement_id: UUID | str
    assessment_status: str
    required_months: int | None
    qualifying_months: int | None
    experience_type_match: bool | None
    relevance_match: bool | None
    assessment_notes: str
    minimum_years: float | None
    relevant_experience_required: bool | None
    accepted_experience_types: tuple[str, ...]
    evidence: tuple[ExperienceEvidenceAssessment, ...] = field(default_factory=tuple)
    outcome_detail: str = "NOT_MET"


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _normalize_text(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.strip().lower().split())


def _is_relevant_experience(
    exp: StudentExperienceInput,
    relevant_required: bool | None,
    target_role_id: str | None,
    target_candidate_role_id: UUID | str | None,
    target_role_title: str | None,
) -> tuple[bool | None, str]:
    if relevant_required is None:
        return (
            None,
            "Relevance requirement is unspecified by the industry profile; evaluated on experience type and dates.",
        )
    if not relevant_required:
        return True, "Requirement accepts general experience regardless of role alignment."

    if target_role_id and exp.role_id and exp.role_id.strip() == target_role_id.strip():
        return True, f"Matches target canonical role '{target_role_id}'."

    if (
        target_candidate_role_id
        and exp.candidate_role_id
        and str(exp.candidate_role_id) == str(target_candidate_role_id)
    ):
        return True, f"Matches target candidate role '{target_candidate_role_id}'."

    norm_title = _normalize_text(target_role_title)
    norm_pos = _normalize_text(exp.position)
    if not norm_pos or (not norm_title and not target_role_id and not target_candidate_role_id):
        return (
            None,
            "Target role or student position details are missing; relevance cannot be confirmed.",
        )

    if norm_title and norm_pos:
        if norm_pos == norm_title:
            return True, f"Position '{exp.position}' matches target role '{target_role_title}'."
        title_pattern = re.compile(rf"(?:^|\b){re.escape(norm_title)}(?:\b|$)")
        if title_pattern.search(norm_pos):
            return True, f"Position '{exp.position}' aligns with target role '{target_role_title}'."

    return False, (
        f"Position '{exp.position}' does not match target role "
        f"'{target_role_title or target_role_id or 'unspecified'}'."
    )


def _merge_intervals(intervals: Sequence[tuple[date, date]]) -> list[tuple[date, date]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[date, date]] = [ordered[0]]
    for start_dt, end_excl in ordered[1:]:
        prev_start, prev_end_excl = merged[-1]
        if start_dt <= prev_end_excl:
            merged[-1] = (prev_start, max(prev_end_excl, end_excl))
        else:
            merged.append((start_dt, end_excl))
    return merged


# Attribute covered days cleanly across overlapping intervals using earliest-start ownership
def _deduplicated_days_by_record(
    eligible_intervals: Sequence[tuple[int, date, date]],
) -> tuple[int, dict[int, int], set[int]]:
    boundaries = sorted(
        {start_dt for _, start_dt, _ in eligible_intervals}
        | {end_excl for _, _, end_excl in eligible_intervals}
    )
    days_by_idx: dict[int, int] = {idx: 0 for idx, _, _ in eligible_intervals}
    overlapped_indices: set[int] = set()

    for pos in range(len(boundaries) - 1):
        seg_start = boundaries[pos]
        seg_end = boundaries[pos + 1]
        seg_days = (seg_end - seg_start).days
        if seg_days <= 0:
            continue

        covering = [
            (idx, rec_start, rec_end)
            for idx, rec_start, rec_end in eligible_intervals
            if rec_start <= seg_start and rec_end >= seg_end
        ]
        if not covering:
            continue

        # Assign shared segment to deterministic primary interval (earliest start, longest end, lowest index)
        covering.sort(key=lambda item: (item[1], -item[2].toordinal(), item[0]))
        owner_idx = covering[0][0]
        days_by_idx[owner_idx] += seg_days
        if len(covering) > 1:
            for other_idx, _, _ in covering[1:]:
                overlapped_indices.add(other_idx)

    merged = _merge_intervals([(s, e) for _, s, e in eligible_intervals])
    total_merged_days = sum((end_excl - start_dt).days for start_dt, end_excl in merged)
    return total_merged_days, days_by_idx, overlapped_indices


# Apportion integer total_months across records proportional to attributed days without drift
def _apportion_months(total_months: int, days_by_idx: dict[int, int]) -> dict[int, int]:
    total_days = sum(days_by_idx.values())
    allocated = {idx: 0 for idx in days_by_idx}
    if total_months <= 0 or total_days <= 0:
        return allocated

    remainders: list[tuple[float, int, int]] = []
    assigned_sum = 0
    for idx, days in days_by_idx.items():
        if days <= 0:
            continue
        exact = (total_months * days) / total_days
        whole = int(exact)
        allocated[idx] = whole
        assigned_sum += whole
        remainders.append((exact - whole, days, idx))

    remaining = total_months - assigned_sum
    remainders.sort(key=lambda item: (-item[0], -item[1], item[2]))
    for _, _, idx in remainders[:remaining]:
        allocated[idx] += 1
    return allocated


def _coerce_requirement(raw: Any) -> ExperienceRequirementInput:
    if isinstance(raw, ExperienceRequirementInput):
        return raw
    raw_years = _extract_attr(raw, "minimum_years", None)
    raw_relevant = _extract_attr(raw, "relevant_experience_required", None)
    types = _extract_attr(raw, "accepted_experience_types", []) or []
    return ExperienceRequirementInput(
        experience_requirement_id=_extract_attr(
            raw, "id", _extract_attr(raw, "experience_requirement_id")
        ),
        minimum_years=float(raw_years) if raw_years is not None else None,
        relevant_experience_required=(
            bool(raw_relevant) if raw_relevant is not None else None
        ),
        accepted_experience_types=tuple(str(t) for t in types if t is not None),
    )


def _coerce_student(raw: Any) -> StudentExperienceInput:
    if isinstance(raw, StudentExperienceInput):
        return raw
    return StudentExperienceInput(
        user_experience_id=_extract_attr(raw, "id", _extract_attr(raw, "user_experience_id")),
        position=str(_extract_attr(raw, "position", "") or ""),
        experience_type=str(_extract_attr(raw, "experience_type", "") or ""),
        role_id=_extract_attr(raw, "role_id", None),
        candidate_role_id=_extract_attr(raw, "candidate_role_id", None),
        mapping_status=str(_extract_attr(raw, "mapping_status", "UNMAPPED") or "UNMAPPED"),
        start_date=_extract_attr(raw, "start_date", None),
        end_date=_extract_attr(raw, "end_date", None),
        is_current=bool(_extract_attr(raw, "is_current", False)),
    )


# Compare industry experience requirements against student history with overlap deduplication
def assess_experience_requirements(
    industry_requirements: Sequence[ExperienceRequirementInput | Any],
    student_experiences: Sequence[StudentExperienceInput | Any],
    *,
    target_role_id: str | None = None,
    target_candidate_role_id: UUID | str | None = None,
    target_role_title: str | None = None,
    reference_date: date | None = None,
) -> list[ExperienceAssessmentResult]:
    cutoff_date = reference_date or datetime.now(UTC).date()
    reqs = [_coerce_requirement(r) for r in industry_requirements]
    exps = [_coerce_student(e) for e in student_experiences]

    results: list[ExperienceAssessmentResult] = []
    for req in reqs:
        required_months = (
            int(round(req.minimum_years * 12)) if req.minimum_years is not None else None
        )

        if not exps:
            results.append(
                ExperienceAssessmentResult(
                    experience_requirement_id=req.experience_requirement_id,
                    assessment_status=ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE,
                    required_months=required_months,
                    qualifying_months=None,
                    experience_type_match=None,
                    relevance_match=None,
                    assessment_notes=(
                        "Student profile contains no experience records; experience requirement cannot be verified."
                    ),
                    minimum_years=req.minimum_years,
                    relevant_experience_required=req.relevant_experience_required,
                    accepted_experience_types=req.accepted_experience_types,
                    evidence=(),
                    outcome_detail="NO_STUDENT_EXPERIENCE",
                )
            )
            continue

        accepted_types = {
            t.strip().upper()
            for t in req.accepted_experience_types
            if t and str(t).strip()
        }

        any_type_match = False
        any_relevance_match = False
        unclear_relevance_count = 0
        missing_date_count = 0
        eligible_intervals: list[tuple[int, date, date]] = []
        preliminary_evidence: dict[int, tuple[bool, str | None, str | None]] = {}

        for idx, exp in enumerate(exps):
            eff_start = exp.start_date
            eff_end = cutoff_date if exp.is_current else exp.end_date
            exp_type_upper = exp.experience_type.strip().upper()

            if accepted_types and exp_type_upper not in accepted_types:
                preliminary_evidence[idx] = (
                    True,
                    f"Experience type '{exp.experience_type}' is not in accepted types {sorted(accepted_types)}.",
                    None,
                )
                continue

            if not accepted_types and exp_type_upper in _ACADEMIC_OR_PROJECT_TYPES:
                preliminary_evidence[idx] = (
                    True,
                    (
                        f"Academic or project experience ('{exp.experience_type}') is not counted as "
                        "professional employment unless explicitly accepted by the target requirement."
                    ),
                    None,
                )
                continue

            any_type_match = True
            is_relevant, rel_note = _is_relevant_experience(
                exp,
                req.relevant_experience_required,
                target_role_id,
                target_candidate_role_id,
                target_role_title,
            )
            if is_relevant is False:
                preliminary_evidence[idx] = (True, rel_note, rel_note)
                continue
            if is_relevant is None and req.relevant_experience_required is True:
                unclear_relevance_count += 1
                preliminary_evidence[idx] = (True, rel_note, rel_note)
                continue

            any_relevance_match = True
            if eff_start is None or eff_end is None or eff_end < eff_start:
                missing_date_count += 1
                preliminary_evidence[idx] = (
                    True,
                    "Missing or invalid start/end dates; duration cannot be verified.",
                    rel_note,
                )
                continue

            # Add 1 day for inclusive date spans (e.g. Jan 1 .. Dec 31 -> full calendar year)
            end_excl = eff_end + timedelta(days=1)
            eligible_intervals.append((idx, eff_start, end_excl))
            preliminary_evidence[idx] = (False, None, rel_note)

        total_merged_days, days_by_idx, overlapped_indices = _deduplicated_days_by_record(
            eligible_intervals
        )
        qualifying_months = (
            int(round(total_merged_days / AVG_DAYS_PER_MONTH))
            if total_merged_days > 0
            else 0
        )
        allocated_months = _apportion_months(qualifying_months, days_by_idx)

        evidence_items: list[ExperienceEvidenceAssessment] = []
        for idx, exp in enumerate(exps):
            is_excluded, exclusion_reason, rel_note = preliminary_evidence[idx]
            counted = allocated_months.get(idx, 0) if not is_excluded else 0
            note_parts = [rel_note] if rel_note else []
            if not is_excluded and exp.is_current:
                note_parts.append(f"Current role counted through {cutoff_date.isoformat()}.")
            if not is_excluded and idx in overlapped_indices:
                note_parts.append(
                    "Overlapping date interval deduplicated against concurrent qualifying experience."
                )
            evidence_items.append(
                ExperienceEvidenceAssessment(
                    user_experience_id=exp.user_experience_id,
                    counted_months=counted,
                    is_excluded=is_excluded,
                    exclusion_reason=exclusion_reason,
                    relevance_notes=" ".join(note_parts) if note_parts else None,
                )
            )

        if not accepted_types and exps:
            experience_type_match = True
        else:
            experience_type_match = any_type_match

        if req.relevant_experience_required is None:
            relevance_match = None
        elif req.relevant_experience_required is False and exps:
            relevance_match = any_type_match
        else:
            relevance_match = any_relevance_match

        if required_months is None:
            if qualifying_months > 0:
                status = ExperienceAssessmentStatus.MET
                outcome_detail = "MET"
                notes = (
                    f"Minimum years not specified; student demonstrates {qualifying_months} "
                    f"qualifying month(s)."
                )
            elif missing_date_count > 0 or unclear_relevance_count > 0:
                status = ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
                outcome_detail = (
                    "RELEVANCE_UNCLEAR"
                    if unclear_relevance_count > 0 and missing_date_count == 0
                    else "INSUFFICIENT_INFORMATION"
                )
                notes = (
                    "Student has recorded experience, but duration or role relevance could not be "
                    "verified from the available evidence."
                )
            else:
                status = ExperienceAssessmentStatus.NOT_MET
                outcome_detail = "NOT_MET"
                notes = (
                    "Minimum years not specified, and no student experience records met "
                    "type, relevance, and date verification checks."
                )
        elif required_months == 0:
            status = ExperienceAssessmentStatus.MET
            outcome_detail = "MET"
            notes = (
                f"Requirement specifies 0 months minimum; student demonstrates "
                f"{qualifying_months} qualifying month(s)."
            )
        elif qualifying_months >= required_months:
            status = ExperienceAssessmentStatus.MET
            outcome_detail = "MET"
            notes = (
                f"Meets minimum {required_months} month(s) requirement with "
                f"{qualifying_months} qualifying month(s)."
            )
        elif qualifying_months > 0:
            status = ExperienceAssessmentStatus.PARTIAL
            outcome_detail = "PARTIAL"
            notes = (
                f"Partially meets minimum {required_months} month(s) requirement with "
                f"{qualifying_months} qualifying month(s)."
            )
        elif missing_date_count > 0 or unclear_relevance_count > 0:
            status = ExperienceAssessmentStatus.STUDENT_DATA_UNAVAILABLE
            outcome_detail = (
                "RELEVANCE_UNCLEAR"
                if unclear_relevance_count > 0 and missing_date_count == 0
                else "INSUFFICIENT_INFORMATION"
            )
            notes = (
                f"Minimum {required_months} month(s) required, but student experience duration or "
                "relevance could not be verified from available evidence."
            )
        else:
            status = ExperienceAssessmentStatus.NOT_MET
            outcome_detail = "NOT_MET"
            notes = (
                f"Does not meet minimum {required_months} month(s) requirement: "
                f"0 qualifying months verified."
            )

        results.append(
            ExperienceAssessmentResult(
                experience_requirement_id=req.experience_requirement_id,
                assessment_status=status,
                required_months=required_months,
                qualifying_months=qualifying_months,
                experience_type_match=experience_type_match,
                relevance_match=relevance_match,
                assessment_notes=notes,
                minimum_years=req.minimum_years,
                relevant_experience_required=req.relevant_experience_required,
                accepted_experience_types=req.accepted_experience_types,
                evidence=tuple(evidence_items),
                outcome_detail=outcome_detail,
            )
        )

    return results
