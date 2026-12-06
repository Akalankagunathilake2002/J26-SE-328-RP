import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.algorithms.readiness import (
    OverallReadinessResult,
    RequirementAssessmentStatus,
)
from app.algorithms.skill_gaps import (
    GapClassification,
    SkillGapResult,
    calculate_skill_gaps,
)


VALID_PRIORITY_PROFICIENCY_LEVELS = {"BEGINNER", "INTERMEDIATE", "ADVANCED"}


# Evaluated and ranked learning priority item for downstream consumption
@dataclass(frozen=True)
class PrioritySkillResult:
    priority_rank: int
    industry_requirement_id: UUID | str
    required_canonical_skill_id: str
    required_skill_name: str
    learning_priority: float
    capability_gap: float
    demand_weight: float
    required_proficiency: float | None
    student_proficiency: float | None
    gap_classification: str
    explanation: str = ""
    required_proficiency_level: str | None = None


# Validate non-negative finite numeric field
def _validate_non_negative(field_name: str, value: Any, requirement_id: Any) -> float:
    if value is None:
        raise ValueError(
            f"Requirement '{requirement_id}': field '{field_name}' cannot be None"
        )
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise TypeError(
            f"Requirement '{requirement_id}': field '{field_name}' must be a float or int, got {type(value).__name__}"
        )
    float_val = float(value)
    if not math.isfinite(float_val):
        raise ValueError(
            f"Requirement '{requirement_id}': field '{field_name}' must be finite, got {float_val}"
        )
    if float_val < 0.0:
        raise ValueError(
            f"Requirement '{requirement_id}': field '{field_name}' cannot be negative, got {float_val}"
        )
    return float_val


# Extract first non-None field value supporting dataclasses, objects, and dictionaries
def _extract_val(obj: Any, *keys: str, default: Any = None) -> Any:
    for k in keys:
        if isinstance(obj, dict) and k in obj and obj[k] is not None:
            return obj[k]
        if hasattr(obj, k):
            val = getattr(obj, k)
            if val is not None:
                return val
    return default


# Normalize optional proficiency tier to v1.2 DB vocabulary
def _normalize_priority_proficiency_level(raw_level: Any) -> str | None:
    if raw_level is None:
        return None
    if not isinstance(raw_level, str) or not raw_level.strip():
        raise ValueError(
            f"required_proficiency_level must be a non-empty string or None, got {raw_level!r}"
        )
    normalized = raw_level.strip().upper()
    if normalized not in VALID_PRIORITY_PROFICIENCY_LEVELS:
        raise ValueError(
            f"Unsupported required_proficiency_level '{raw_level}'; allowed values are {sorted(VALID_PRIORITY_PROFICIENCY_LEVELS)}"
        )
    return normalized


# Rank assessable skill gaps by industry importance and gap size
def calculate_learning_priorities(
    skill_gaps: Sequence[SkillGapResult | Any],
    include_covered: bool = False,
) -> list[PrioritySkillResult]:
    candidates: list[dict[str, Any]] = []

    for item in skill_gaps:
        req_id = _extract_val(item, "industry_requirement_id", "requirement_id", "id")
        skill_id = _extract_val(item, "required_canonical_skill_id", "skill_id")
        standard_name = _extract_val(
            item, "required_skill_name", "standard_name", default=""
        )
        assessment_status = str(
            _extract_val(
                item,
                "assessment_status",
                default=RequirementAssessmentStatus.ASSESSED.value,
            )
        )
        gap_class = str(
            _extract_val(
                item,
                "gap_classification",
                default=GapClassification.MISSING.value,
            )
        )
        explanation = str(_extract_val(item, "explanation", default=""))
        req_prof = _extract_val(
            item, "required_proficiency", "required_proficiency_score", default=None
        )
        req_prof_level = _normalize_priority_proficiency_level(
            _extract_val(item, "required_proficiency_level", default=None)
        )
        stu_prof = _extract_val(item, "student_proficiency", "proficiency_score")

        # Unassessed requirements stay excluded; Path B coverage gaps with NULL proficiency remain rankable
        if (
            assessment_status == RequirementAssessmentStatus.UNASSESSED.value
            or gap_class == GapClassification.UNASSESSED.value
        ):
            continue

        raw_gap = _extract_val(item, "capability_gap", "gap")
        raw_demand_weight = _extract_val(
            item, "demand_weight", "industry_weight", default=1.0
        )

        capability_gap = _validate_non_negative("capability_gap", raw_gap, req_id)
        demand_weight = _validate_non_negative(
            "demand_weight", raw_demand_weight, req_id
        )

        # Exclude fully matched skills from actionable priority list unless explicitly requested
        is_matched = (
            gap_class == GapClassification.MATCHED.value or capability_gap <= 1e-9
        )
        if is_matched and not include_covered:
            continue

        # Algorithm 3B: learning_priority = demand_weight * capability_gap
        learning_priority = round(demand_weight * capability_gap, 6)

        candidates.append(
            {
                "requirement_id": req_id,
                "skill_id": str(skill_id or ""),
                "skill_name": standard_name,
                "learning_priority": learning_priority,
                "capability_gap": capability_gap,
                "demand_weight": demand_weight,
                "required_proficiency": (
                    float(req_prof) if req_prof is not None else None
                ),
                "required_proficiency_level": req_prof_level,
                "student_proficiency": float(stu_prof)
                if stu_prof is not None
                else None,
                "gap_classification": gap_class,
                "explanation": explanation,
            }
        )

    # Deterministic sorting: descending priority, descending demand weight, ascending canonical skill ID
    candidates.sort(
        key=lambda c: (
            -c["learning_priority"],
            -c["demand_weight"],
            c["skill_id"],
            str(c["requirement_id"]),
        )
    )

    # 1-indexed priority ranking starting at 1
    ranked_results: list[PrioritySkillResult] = []
    for rank, cand in enumerate(candidates, start=1):
        ranked_results.append(
            PrioritySkillResult(
                priority_rank=rank,
                industry_requirement_id=cand["requirement_id"],
                required_canonical_skill_id=cand["skill_id"],
                required_skill_name=cand["skill_name"],
                learning_priority=cand["learning_priority"],
                capability_gap=cand["capability_gap"],
                demand_weight=cand["demand_weight"],
                required_proficiency=cand["required_proficiency"],
                student_proficiency=cand["student_proficiency"],
                gap_classification=cand["gap_classification"],
                explanation=cand["explanation"]
                or f"Rank #{rank}: priority {cand['learning_priority']:.4f} (weight={cand['demand_weight']:.2f}, gap={cand['capability_gap']:.2f})",
                required_proficiency_level=cand["required_proficiency_level"],
            )
        )

    return ranked_results


# Compute prioritized skill gaps directly from an overall readiness result
def prioritize_from_readiness(
    overall_readiness: OverallReadinessResult,
    include_covered: bool = False,
) -> list[PrioritySkillResult]:
    skill_gaps = calculate_skill_gaps(overall_readiness.requirement_results)
    return calculate_learning_priorities(skill_gaps, include_covered=include_covered)


# Convert a 0-100 DB readiness_percentage cleanly once to the C04 0-1 readinessScore scale
def percentage_to_unit_readiness_score(
    readiness_percentage: float | None,
) -> float | None:
    if readiness_percentage is None:
        return None
    if isinstance(readiness_percentage, bool) or not isinstance(
        readiness_percentage, (int, float)
    ):
        raise TypeError(
            f"readiness_percentage must be numeric, got {type(readiness_percentage).__name__}"
        )
    pct = float(readiness_percentage)
    if not math.isfinite(pct) or pct < 0.0 or pct > 100.0:
        raise ValueError(
            f"readiness_percentage must be finite and within [0.0, 100.0], got {pct}"
        )
    return round(pct / 100.0, 4)


# Convert prioritized results into the agreed external C04 target payload structure
def format_c04_payload(
    priority_skills: Sequence[PrioritySkillResult],
    role_name: str,
    readiness_score: float | None = None,
    analysis_id: UUID | str | None = None,
    user_id: UUID | str | None = None,
    role_id: UUID | str | None = None,
    *,
    readiness_percentage: float | None = None,
    score_scale: str = "PERCENTAGE",
) -> dict[str, Any]:
    normalized_score: float | None
    if readiness_percentage is not None:
        if readiness_score is not None:
            raise ValueError(
                "Pass either 'readiness_percentage' or 'readiness_score', not both"
            )
        if score_scale != "PERCENTAGE":
            raise ValueError(
                "'readiness_percentage' explicitly denotes a 0-100 scale and cannot be paired with score_scale!='PERCENTAGE'"
            )
        normalized_score = percentage_to_unit_readiness_score(readiness_percentage)
    elif readiness_score is not None:
        if score_scale == "PERCENTAGE":
            normalized_score = percentage_to_unit_readiness_score(readiness_score)
        elif score_scale == "UNIT":
            if isinstance(readiness_score, bool) or not isinstance(
                readiness_score, (int, float)
            ):
                raise TypeError(
                    f"readiness_score must be numeric, got {type(readiness_score).__name__}"
                )
            unit_val = float(readiness_score)
            if not math.isfinite(unit_val) or unit_val < 0.0 or unit_val > 1.0:
                raise ValueError(
                    f"Unit readiness_score must be finite and within [0.0, 1.0], got {unit_val}"
                )
            normalized_score = round(unit_val, 4)
        else:
            raise ValueError(
                f"Unsupported score_scale '{score_scale}'; expected 'PERCENTAGE' or 'UNIT'"
            )
    else:
        normalized_score = None

    return {
        "analysisId": str(analysis_id) if analysis_id is not None else None,
        "user_id": str(user_id) if user_id is not None else None,
        "roleId": str(role_id) if role_id is not None else None,
        "roleName": str(role_name),
        "readinessScore": normalized_score,
        "prioritySkills": [
            {
                "skillId": item.required_canonical_skill_id,
                "skillName": item.required_skill_name,
                "priorityRank": item.priority_rank,
                "learningPriority": round(float(item.learning_priority), 4),
                "gap": round(float(item.capability_gap), 4),
                "requiredProficiencyLevel": item.required_proficiency_level,
            }
            for item in priority_skills
        ],
    }
