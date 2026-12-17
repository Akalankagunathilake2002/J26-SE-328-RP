"""Deterministic ROLE core-skill selection and VACANCY full-scope separation."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

ROLE_CORE_POLICY_VERSION = "role-core-v1.0"
VACANCY_ALL_POLICY_VERSION = "vacancy-all-v1.0"

DEFAULT_DEMAND_WEIGHT_THRESHOLD = 0.10
DEFAULT_MAX_CORE_COUNT = 25
DEFAULT_MIN_FALLBACK_COUNT = 5


@dataclass(frozen=True)
class CoreSelectionRequirementDecision:
    requirement_id: str
    skill_id: str | None
    standard_name: str
    demand_weight: float | None
    demand_frequency: float | None
    skill_type: str | None
    mapping_status: str | None
    required_proficiency_level: str | None
    scope: str  # CORE | EXTENDED | EXCLUDED
    reason: str
    rank: int | None = None


@dataclass(frozen=True)
class CoreSelectionResult:
    profile_type: str
    policy_version: str
    demand_threshold: float | None
    max_core_count: int | None
    min_fallback_count: int | None
    original_requirement_count: int
    eligible_requirement_count: int
    selected_core_count: int
    extended_requirement_count: int
    excluded_invalid_count: int
    core_requirements: tuple[Any, ...]
    extended_requirements: tuple[Any, ...]
    excluded_requirements: tuple[Any, ...]
    core_requirement_ids: frozenset[str]
    decisions: tuple[CoreSelectionRequirementDecision, ...]


def _read_attr(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _to_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _req_id_str(req: Any) -> str:
    rid = _read_attr(req, "id", None) or _read_attr(req, "requirement_id", None)
    return str(rid)


def select_analysis_requirements(
    requirements: Sequence[Any],
    *,
    profile_type: str,
    active_skill_ids: Iterable[str] | None = None,
    inactive_skill_ids: Iterable[str] | None = None,
    demand_threshold: float = DEFAULT_DEMAND_WEIGHT_THRESHOLD,
    max_core_count: int = DEFAULT_MAX_CORE_COUNT,
    min_fallback_count: int = DEFAULT_MIN_FALLBACK_COUNT,
) -> CoreSelectionResult:
    """Select core requirements for ROLE analyses or preserve all requirements for VACANCY."""
    normalized_type = (profile_type or "ROLE").strip().upper()
    req_list = list(requirements)

    if normalized_type == "VACANCY":
        decisions = tuple(
            CoreSelectionRequirementDecision(
                requirement_id=_req_id_str(r),
                skill_id=(str(_read_attr(r, "skill_id")).strip() if _read_attr(r, "skill_id") else None),
                standard_name=str(_read_attr(r, "standard_name", "") or ""),
                demand_weight=_to_finite_float(_read_attr(r, "demand_weight")),
                demand_frequency=_to_finite_float(_read_attr(r, "demand_frequency")),
                skill_type=_read_attr(r, "skill_type"),
                mapping_status=_read_attr(r, "mapping_status"),
                required_proficiency_level=_read_attr(r, "required_proficiency_level"),
                scope="CORE",
                reason="VACANCY_ALL_INCLUDED",
                rank=idx + 1,
            )
            for idx, r in enumerate(req_list)
        )
        return CoreSelectionResult(
            profile_type="VACANCY",
            policy_version=VACANCY_ALL_POLICY_VERSION,
            demand_threshold=None,
            max_core_count=None,
            min_fallback_count=None,
            original_requirement_count=len(req_list),
            eligible_requirement_count=len(req_list),
            selected_core_count=len(req_list),
            extended_requirement_count=0,
            excluded_invalid_count=0,
            core_requirements=tuple(req_list),
            extended_requirements=(),
            excluded_requirements=(),
            core_requirement_ids=frozenset(_req_id_str(r) for r in req_list),
            decisions=decisions,
        )

    active_set = {str(s).strip() for s in active_skill_ids} if active_skill_ids is not None else None
    inactive_set = {str(s).strip() for s in inactive_skill_ids} if inactive_skill_ids is not None else set()

    eligible_raw: list[tuple[Any, str, float, str, str]] = []
    excluded_items: list[tuple[Any, str]] = []

    for req in req_list:
        mapping_status = str(_read_attr(req, "mapping_status", "") or "").strip().upper()
        raw_skill_id = _read_attr(req, "skill_id")
        skill_id = str(raw_skill_id).strip() if raw_skill_id is not None and str(raw_skill_id).strip() else None
        weight = _to_finite_float(_read_attr(req, "demand_weight"))

        if mapping_status != "VERIFIED":
            excluded_items.append((req, "EXCLUDED_UNVERIFIED_MAPPING"))
            continue
        if skill_id is None:
            excluded_items.append((req, "EXCLUDED_MISSING_SKILL_ID"))
            continue
        if skill_id in inactive_set or (active_set is not None and skill_id not in active_set):
            excluded_items.append((req, "EXCLUDED_INACTIVE_SKILL"))
            continue
        if weight is None or weight < 0.0:
            excluded_items.append((req, "EXCLUDED_INVALID_WEIGHT"))
            continue

        skill_type = str(_read_attr(req, "skill_type", "") or "").strip().upper()
        std_name = str(_read_attr(req, "standard_name", "") or "").strip().lower()
        eligible_raw.append((req, skill_id, weight, skill_type, std_name))

    # Deterministic ranking: higher weight first, TECHNICAL before BEHAVIOURAL, canonical skill_id, name, req_id
    eligible_raw.sort(
        key=lambda item: (
            -item[2],
            0 if item[3] == "TECHNICAL" else 1,
            item[1],
            item[4],
            _req_id_str(item[0]),
        )
    )

    # Deduplicate by canonical skill_id while preserving highest-ranked instance
    seen_skills: set[str] = set()
    deduped_eligible: list[tuple[Any, str, float]] = []
    for req, skill_id, weight, _stype, _sname in eligible_raw:
        if skill_id in seen_skills:
            excluded_items.append((req, "EXCLUDED_DUPLICATE_SKILL"))
            continue
        seen_skills.add(skill_id)
        deduped_eligible.append((req, skill_id, weight))

    above_threshold = [item for item in deduped_eligible if item[2] >= demand_threshold]
    use_fallback = len(above_threshold) < min_fallback_count

    if not use_fallback:
        selected_pairs = above_threshold[:max_core_count]
    else:
        selected_pairs = deduped_eligible[:min_fallback_count]

    selected_ids = {_req_id_str(req) for req, _sid, _w in selected_pairs}

    core_reqs: list[Any] = []
    extended_reqs: list[Any] = []
    decisions_list: list[CoreSelectionRequirementDecision] = []

    for rank_idx, (req, skill_id, weight) in enumerate(deduped_eligible, start=1):
        rid = _req_id_str(req)
        if rid in selected_ids:
            reason = "CORE_ABOVE_THRESHOLD" if weight >= demand_threshold else "CORE_MIN_FALLBACK"
            scope = "CORE"
            core_reqs.append(req)
        else:
            reason = "EXTENDED_RANK_CAP" if weight >= demand_threshold else "EXTENDED_BELOW_THRESHOLD"
            scope = "EXTENDED"
            extended_reqs.append(req)

        decisions_list.append(
            CoreSelectionRequirementDecision(
                requirement_id=rid,
                skill_id=skill_id,
                standard_name=str(_read_attr(req, "standard_name", "") or ""),
                demand_weight=weight,
                demand_frequency=_to_finite_float(_read_attr(req, "demand_frequency")),
                skill_type=_read_attr(req, "skill_type"),
                mapping_status=_read_attr(req, "mapping_status"),
                required_proficiency_level=_read_attr(req, "required_proficiency_level"),
                scope=scope,
                reason=reason,
                rank=rank_idx,
            )
        )

    for req, reason in excluded_items:
        raw_sid = _read_attr(req, "skill_id")
        decisions_list.append(
            CoreSelectionRequirementDecision(
                requirement_id=_req_id_str(req),
                skill_id=str(raw_sid).strip() if raw_sid is not None and str(raw_sid).strip() else None,
                standard_name=str(_read_attr(req, "standard_name", "") or ""),
                demand_weight=_to_finite_float(_read_attr(req, "demand_weight")),
                demand_frequency=_to_finite_float(_read_attr(req, "demand_frequency")),
                skill_type=_read_attr(req, "skill_type"),
                mapping_status=_read_attr(req, "mapping_status"),
                required_proficiency_level=_read_attr(req, "required_proficiency_level"),
                scope="EXCLUDED",
                reason=reason,
                rank=None,
            )
        )

    return CoreSelectionResult(
        profile_type="ROLE",
        policy_version=ROLE_CORE_POLICY_VERSION,
        demand_threshold=demand_threshold,
        max_core_count=max_core_count,
        min_fallback_count=min_fallback_count,
        original_requirement_count=len(req_list),
        eligible_requirement_count=len(deduped_eligible),
        selected_core_count=len(core_reqs),
        extended_requirement_count=len(extended_reqs),
        excluded_invalid_count=len(excluded_items),
        core_requirements=tuple(core_reqs),
        extended_requirements=tuple(extended_reqs),
        excluded_requirements=tuple(req for req, _reason in excluded_items),
        core_requirement_ids=frozenset(selected_ids),
        decisions=tuple(decisions_list),
    )
