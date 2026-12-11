import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import UUID


class MatchingMethod(str, Enum):
    # Standard baseline: awards credit only on exact canonical skill ID or verified alias normalization
    EXACT_BASELINE = "EXACT_BASELINE"
    # Experimental method: augments exact matching with verified SSKS taxonomy relationships
    RELATIONSHIP_AWARE = "RELATIONSHIP_AWARE"


class MatchType(str, Enum):
    EXACT = "EXACT"
    EQUIVALENT = "EQUIVALENT"
    PARTIAL_RELATIONSHIP = "PARTIAL_RELATIONSHIP"
    NONE = "NONE"


class MatchResultStatus(str, Enum):
    MATCHED = "MATCHED"
    PARTIALLY_COVERED = "PARTIALLY_COVERED"
    MISSING = "MISSING"
    UNASSESSED = "UNASSESSED"


class RelationshipType(str, Enum):
    EQUIVALENT_TO = "EQUIVALENT_TO"
    BROADER_THAN = "BROADER_THAN"
    NARROWER_THAN = "NARROWER_THAN"
    PART_OF = "PART_OF"
    PREREQUISITE_OF = "PREREQUISITE_OF"
    RELATED_TO = "RELATED_TO"


class RelationshipDirection(str, Enum):
    # Student skill is source and required skill is target
    STUDENT_IS_SOURCE = "STUDENT_IS_SOURCE"
    # Student skill is target and required skill is source
    STUDENT_IS_TARGET = "STUDENT_IS_TARGET"


@dataclass(frozen=True)
class RequirementInput:
    requirement_id: UUID | str
    skill_id: str | None
    standard_name: str
    mapping_status: str
    required_proficiency: str | None = "INTERMEDIATE"
    demand_weight: float = 1.0
    required_proficiency_score: float | None = None


@dataclass(frozen=True)
class StudentSkillInput:
    skill_record_id: UUID | str
    skill_id: str | None
    standard_name: str
    primary_observed_term: str = ""
    observed_terms: list[str] = field(default_factory=list)
    mapping_status: str = "RESOLVED"
    proficiency_level: str | None = None
    evidence_confidence: float | None = None
    proficiency_score: float | None = None


_PROFICIENCY_LEVEL_RANK: dict[str, int] = {
    "ADVANCED": 3,
    "INTERMEDIATE": 2,
    "BEGINNER": 1,
}


def _proficiency_level_rank(raw_level: str | None) -> int:
    # Rank explicit proficiency tiers while keeping missing or unknown tiers lowest.
    if not raw_level:
        return 0
    return _PROFICIENCY_LEVEL_RANK.get(raw_level.strip().upper(), 0)


def _candidate_sort_key(
    candidate: "CandidateMatch",
    other_exact_skills: set[str],
) -> tuple[Any, ...]:
    skill = candidate.student_skill
    resolved_skill_id = candidate.student_canonical_skill_id or (
        str(skill.skill_id).strip()
        if skill.skill_id and str(skill.skill_id).strip()
        else None
    )
    overlap_penalty = (
        1
        if (
            candidate.priority > 2
            and resolved_skill_id
            and resolved_skill_id in other_exact_skills
        )
        else 0
    )
    has_conf = 0 if skill.evidence_confidence is not None else 1
    conf_val = -(float(skill.evidence_confidence) if skill.evidence_confidence is not None else 0.0)
    has_prof = 0 if skill.proficiency_score is not None else 1
    prof_val = -(float(skill.proficiency_score) if skill.proficiency_score is not None else 0.0)

    return (
        candidate.priority,
        -candidate.coverage_credit,
        overlap_penalty,
        has_conf,
        conf_val,
        has_prof,
        prof_val,
        -_proficiency_level_rank(skill.proficiency_level),
        candidate.relationship.relationship_id if candidate.relationship else "",
        normalize_term(skill.standard_name),
        normalize_term(skill.primary_observed_term),
        str(skill.skill_record_id),
    )


@dataclass(frozen=True)
class AliasInput:
    alias_id: str
    skill_id: str
    alias_text: str
    normalized_alias: str
    verification_status: str = "VERIFIED"


@dataclass(frozen=True)
class RelationshipInput:
    relationship_id: str
    source_skill_id: str
    target_skill_id: str
    relationship_type: str
    verification_status: str = "VERIFIED"
    evidence_note: str | None = None


# Default calibrated partial coverage coefficients by relationship type and direction
DEFAULT_PARTIAL_COEFFICIENTS: dict[tuple[str, str], float] = {
    (RelationshipType.NARROWER_THAN.value, RelationshipDirection.STUDENT_IS_SOURCE.value): 0.75,
    (RelationshipType.BROADER_THAN.value, RelationshipDirection.STUDENT_IS_TARGET.value): 0.75,
    (RelationshipType.PART_OF.value, RelationshipDirection.STUDENT_IS_TARGET.value): 0.75,
    (RelationshipType.PART_OF.value, RelationshipDirection.STUDENT_IS_SOURCE.value): 0.50,
}


# Non-substitutable relationship types that must never receive direct readiness credit.
EXCLUDED_NON_COVERAGE_RELATIONSHIP_TYPES: frozenset[str] = frozenset(
    {
        RelationshipType.RELATED_TO.value,
        RelationshipType.PREREQUISITE_OF.value,
        "NO_RELATION",
        "INSUFFICIENT_EVIDENCE",
    }
)


# Immutable policy configuration encapsulating matching method and calibrated partial coefficients
@dataclass(frozen=True)
class MatchingPolicy:
    method: MatchingMethod = MatchingMethod.RELATIONSHIP_AWARE
    version: str = "1.0"
    exact_credit: float = 1.0
    equivalent_credit: float = 1.0
    # Stores the approved partial coverage credit for each relationship type and direction.
    partial_coefficients: dict[tuple[str, str], float] = field(
        default_factory=lambda: dict(DEFAULT_PARTIAL_COEFFICIENTS)
    )

    def __post_init__(self) -> None:
        if not isinstance(self.exact_credit, (int, float)) or isinstance(self.exact_credit, bool) or not (0.0 < float(self.exact_credit) <= 1.0):
            raise ValueError(
                f"Exact match credit must be in (0, 1], got {self.exact_credit}"
            )
        if not isinstance(self.equivalent_credit, (int, float)) or isinstance(self.equivalent_credit, bool) or not (0.0 < float(self.equivalent_credit) <= 1.0):
            raise ValueError(
                f"Equivalent relationship credit must be in (0, 1], got {self.equivalent_credit}"
            )
        # Partial relationship coefficients must be explicitly validated policy parameters
        for (rel_type, direction), coeff in self.partial_coefficients.items():
            if rel_type in EXCLUDED_NON_COVERAGE_RELATIONSHIP_TYPES:
                raise ValueError(
                    f"Relationship type '{rel_type}' cannot award direct readiness coverage by definition"
                )

            if not isinstance(coeff, (int, float)) or isinstance(coeff, bool) or not (0.0 < float(coeff) < 1.0):
                raise ValueError(
                    f"Partial coverage coefficient for ({rel_type}, {direction}) must be strictly between 0 and 1, got {coeff}"
                )


@dataclass
class CandidateMatch:
    # 1: canonical EXACT, 2: alias-normalized EXACT, 3: EQUIVALENT, 4: PARTIAL_RELATIONSHIP
    priority: int
    student_skill: StudentSkillInput
    match_type: MatchType
    coverage_credit: float
    relationship: RelationshipInput | None
    explanation: str
    matched_via_alias: bool = False
    matched_alias_id: str | None = None
    matched_alias_text: str | None = None
    relationship_direction: str | None = None
    relationship_coefficient: float | None = None
    student_canonical_skill_id: str | None = None


@dataclass(frozen=True)
class MatchingResult:
    industry_requirement_id: UUID | str
    required_canonical_skill_id: str | None
    required_skill_name: str
    requirement_mapping_status: str
    selected_student_skill_id: UUID | str | None
    matched_canonical_skill_id: str | None
    matched_skill_name: str | None
    match_type: str
    selected_relationship_id: str | None
    selected_relationship_type: str | None
    relationship_source_skill_id: str | None
    relationship_target_skill_id: str | None
    coverage_credit: float
    result_status: str
    explanation: str
    candidate_diagnostics: list[dict[str, Any]] = field(default_factory=list)
    relationship_direction: str | None = None
    relationship_coefficient: float | None = None
    student_canonical_skill_id: str | None = None
    matched_via_alias: bool = False
    matched_alias_id: str | None = None
    matched_alias_text: str | None = None

    @property
    def relationship_id(self) -> str | None:
        return self.selected_relationship_id

    @property
    def relationship_type(self) -> str | None:
        return self.selected_relationship_type


# Determine whether an industry requirement has valid canonical identity for assessment
def is_requirement_assessable(req: RequirementInput) -> bool:
    if not req.skill_id or not str(req.skill_id).strip():
        return False
    status = (req.mapping_status or "").strip().upper()
    if status not in ("RESOLVED", "VERIFIED", "CANONICAL"):
        return False
    if req.required_proficiency_score is not None and (
        req.required_proficiency_score <= 0.0 or req.required_proficiency_score > 1.0
    ):
        return False
    return True


_DASH_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u2032": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
)


# Match SSKS normalize_name: strip format chars, NFKC normalize, translate dashes/quotes, casefold, collapse spaces.
def normalize_term(term: str | None) -> str:
    if not term:
        return ""
    cleaned = "".join(ch for ch in term if unicodedata.category(ch) != "Cf")
    normalized = unicodedata.normalize("NFKC", cleaned).translate(_DASH_TRANSLATION)
    return " ".join(normalized.casefold().split())


# Index verified aliases by normalized alias text mapping to canonical skill ID
def build_alias_index(aliases: Sequence[AliasInput]) -> dict[str, str]:
    # Only verified aliases normalize distinct surface expressions to canonical identity
    index: dict[str, str] = {}
    for a in aliases:
        if (a.verification_status or "VERIFIED").strip().upper() != "VERIFIED":
            continue
        if a.skill_id and a.normalized_alias:
            index[normalize_term(a.normalized_alias)] = a.skill_id
        elif a.skill_id and a.alias_text:
            index[normalize_term(a.alias_text)] = a.skill_id
    return index


# Index verified alias metadata by normalized alias text for provenance tracking
def _build_alias_metadata_index(
    aliases: Sequence[AliasInput],
) -> dict[str, tuple[str, str | None, str | None]]:
    index: dict[str, tuple[str, str | None, str | None]] = {}
    for a in aliases:
        if (a.verification_status or "VERIFIED").strip().upper() != "VERIFIED":
            continue
        if a.skill_id and a.normalized_alias:
            index[normalize_term(a.normalized_alias)] = (
                a.skill_id,
                a.alias_id,
                a.alias_text,
            )
        elif a.skill_id and a.alias_text:
            index[normalize_term(a.alias_text)] = (
                a.skill_id,
                a.alias_id,
                a.alias_text,
            )
    return index


# Index relationships by participating canonical skill IDs for constant-time lookup
def build_relationship_index(
    relationships: Sequence[RelationshipInput],
) -> dict[str, list[RelationshipInput]]:
    index: dict[str, list[RelationshipInput]] = {}
    for r in relationships:
        if not r.source_skill_id or not r.target_skill_id:
            continue
        index.setdefault(r.source_skill_id, []).append(r)
        if r.target_skill_id != r.source_skill_id:
            index.setdefault(r.target_skill_id, []).append(r)
    return index


# Resolve student skill canonical ID directly or through verified alias normalization
def resolve_student_skill_id(
    student_skill: StudentSkillInput,
    alias_index: dict[str, str],
) -> tuple[str | None, bool]:
    # Canonical ID takes precedence over alias dictionary lookup
    if student_skill.skill_id and str(student_skill.skill_id).strip():
        return str(student_skill.skill_id).strip(), False

    # Check observed surface terms against verified aliases
    candidate_terms = [
        student_skill.primary_observed_term,
        student_skill.standard_name,
        *student_skill.observed_terms,
    ]
    for term in candidate_terms:
        norm = normalize_term(term)
        if norm and norm in alias_index:
            return alias_index[norm], True

    return None, False


# Evaluate directional eligibility for verified hierarchical or compositional relationships
def evaluate_relationship_eligibility(
    rel: RelationshipInput,
    student_canonical_id: str,
    required_canonical_id: str,
    policy: MatchingPolicy,
) -> tuple[bool, float, str, str]:
    # Unverified relationships are rejected to uphold knowledge snapshot integrity
    if (rel.verification_status or "").upper() != "VERIFIED":
        return False, 0.0, "", "Relationship is unverified in knowledge snapshot"

    rel_type = (rel.relationship_type or "").upper()

    # Reject excluded non-substitutable relationship types before evaluating direction.
    if rel_type in EXCLUDED_NON_COVERAGE_RELATIONSHIP_TYPES:
        return (
            False,
            0.0,
            "",
            f"{rel_type} relationships provide no direct readiness coverage",
        )

    # EQUIVALENT_TO represents bidirectional semantic equivalence across taxonomies
    if rel_type == RelationshipType.EQUIVALENT_TO.value:
        is_match = (
            rel.source_skill_id == student_canonical_id
            and rel.target_skill_id == required_canonical_id
        ) or (
            rel.source_skill_id == required_canonical_id
            and rel.target_skill_id == student_canonical_id
        )
        if is_match:
            return True, float(policy.equivalent_credit), "EQUIVALENT", "Verified equivalent skill relationship"
        return False, 0.0, "", "Relationship does not connect candidate and requirement"

    # Determine relationship direction relative to student and industry requirement
    direction: RelationshipDirection | None = None
    if (
        rel.source_skill_id == student_canonical_id
        and rel.target_skill_id == required_canonical_id
    ):
        direction = RelationshipDirection.STUDENT_IS_SOURCE
    elif (
        rel.source_skill_id == required_canonical_id
        and rel.target_skill_id == student_canonical_id
    ):
        direction = RelationshipDirection.STUDENT_IS_TARGET

    if not direction:
        return False, 0.0, "", "Relationship endpoints do not match skills"

    # Validate directional semantics to prevent invalid generalization assumptions
    is_direction_valid = False
    if (
        rel_type == RelationshipType.NARROWER_THAN.value
        and direction == RelationshipDirection.STUDENT_IS_SOURCE
    ):
        # Student possesses a specialized skill (e.g. React) satisfying a general requirement (e.g. JavaScript)
        is_direction_valid = True
    elif (
        rel_type == RelationshipType.BROADER_THAN.value
        and direction == RelationshipDirection.STUDENT_IS_TARGET
    ):
        # Requirement is broad (source) and student possesses a narrower specialization (target)
        is_direction_valid = True
    elif (
        rel_type == RelationshipType.PART_OF.value
        and direction == RelationshipDirection.STUDENT_IS_TARGET
    ):
        # Student possesses a composite stack (e.g. MERN) containing the required component (e.g. MongoDB)
        is_direction_valid = True
    elif (
        rel_type == RelationshipType.PART_OF.value
        and direction == RelationshipDirection.STUDENT_IS_SOURCE
    ):
        # Student possesses a component skill (e.g. React) partially satisfying a composite stack requirement (e.g. MERN Stack)
        is_direction_valid = True

    if not is_direction_valid:
        return (
            False,
            0.0,
            "",
            f"Inverse direction for {rel_type} ({direction.value}) does not justify requirement coverage",
        )

    # Check whether an approved numeric coefficient has been configured for this type and direction
    policy_key = (rel_type, direction.value)
    if policy_key in policy.partial_coefficients:
        credit = float(policy.partial_coefficients[policy_key])
        return (
            True,
            credit,
            "PARTIAL_RELATIONSHIP",
            f"Verified {rel_type} relationship in valid direction ({direction.value}) with calibrated credit {credit}",
        )

    return (
        False,
        0.0,
        "",
        f"Verified {rel_type} relationship found, but no approved partial coefficient configured for {policy_key}",
    )


# Resolve relationship direction relative to the student skill and requirement
def _resolve_relationship_direction(
    rel: RelationshipInput,
    student_canonical_id: str,
    required_canonical_id: str,
) -> str | None:
    if (
        rel.source_skill_id == student_canonical_id
        and rel.target_skill_id == required_canonical_id
    ):
        return RelationshipDirection.STUDENT_IS_SOURCE.value
    if (
        rel.source_skill_id == required_canonical_id
        and rel.target_skill_id == student_canonical_id
    ):
        return RelationshipDirection.STUDENT_IS_TARGET.value
    return None


# Find verified alias metadata for provenance tracking when resolved via alias
def _resolve_alias_provenance(
    student_skill: StudentSkillInput,
    alias_meta_index: dict[str, tuple[str, str | None, str | None]] | None,
) -> tuple[str | None, str | None]:
    if not alias_meta_index:
        return None, None
    candidate_terms = [
        student_skill.primary_observed_term,
        student_skill.standard_name,
        *student_skill.observed_terms,
    ]
    for term in candidate_terms:
        norm = normalize_term(term)
        if norm and norm in alias_meta_index:
            _, alias_id, alias_text = alias_meta_index[norm]
            return alias_id, alias_text or term
    return None, None


# Find the single winning student skill for an industry requirement
def match_single_requirement(
    req: RequirementInput,
    student_skills: Sequence[StudentSkillInput],
    alias_index: dict[str, str],
    rel_index: dict[str, list[RelationshipInput]],
    policy: MatchingPolicy,
    exact_req_skill_ids: set[str] | None = None,
    alias_meta_index: dict[str, tuple[str, str | None, str | None]] | None = None,
) -> MatchingResult:
    # Unmapped or proficiency-missing requirements cannot be assessed fairly
    if not is_requirement_assessable(req):
        return MatchingResult(
            industry_requirement_id=req.requirement_id,
            required_canonical_skill_id=req.skill_id,
            required_skill_name=req.standard_name,
            requirement_mapping_status=req.mapping_status,
            selected_student_skill_id=None,
            matched_canonical_skill_id=None,
            matched_skill_name=None,
            match_type=MatchType.NONE.value,
            selected_relationship_id=None,
            selected_relationship_type=None,
            relationship_source_skill_id=None,
            relationship_target_skill_id=None,
            coverage_credit=0.0,
            result_status=MatchResultStatus.UNASSESSED.value,
            explanation="Requirement lacks verified canonical skill mapping and cannot be assessed",
            candidate_diagnostics=[],
            relationship_direction=None,
            relationship_coefficient=None,
            matched_via_alias=False,
        )

    required_canonical_id = str(req.skill_id).strip()
    candidates: list[CandidateMatch] = []

    # Evaluate each student skill independently against the current requirement
    for student_skill in student_skills:
        student_canonical_id, matched_via_alias = resolve_student_skill_id(
            student_skill, alias_index
        )

        if not student_canonical_id:
            continue

        # 1. Exact canonical identity (direct canonical ID or verified alias normalization)
        if student_canonical_id == required_canonical_id:
            if not matched_via_alias:
                candidates.append(
                    CandidateMatch(
                        priority=1,
                        student_skill=student_skill,
                        match_type=MatchType.EXACT,
                        coverage_credit=float(policy.exact_credit),
                        relationship=None,
                        explanation=f"Exact canonical skill match ({required_canonical_id})",
                        matched_via_alias=False,
                        student_canonical_skill_id=student_canonical_id,
                    )
                )
            else:
                alias_id, alias_text = _resolve_alias_provenance(
                    student_skill, alias_meta_index
                )
                # Persist DB-valid match_type='EXACT' while preserving alias provenance
                candidates.append(
                    CandidateMatch(
                        priority=2,
                        student_skill=student_skill,
                        match_type=MatchType.EXACT,
                        coverage_credit=float(policy.exact_credit),
                        relationship=None,
                        explanation=f"Verified alias normalized to required canonical skill ({required_canonical_id})",
                        matched_via_alias=True,
                        matched_alias_id=alias_id,
                        matched_alias_text=alias_text,
                        student_canonical_skill_id=student_canonical_id,
                    )
                )
            continue

        # Exact baseline mode strictly prohibits relationship and similarity credit
        if policy.method == MatchingMethod.EXACT_BASELINE:
            continue

        # 2. Relationship-aware matching using verified SSKS graph edges
        related_edges = rel_index.get(student_canonical_id, [])
        for rel in related_edges:
            eligible, credit, match_cat, reason = evaluate_relationship_eligibility(
                rel=rel,
                student_canonical_id=student_canonical_id,
                required_canonical_id=required_canonical_id,
                policy=policy,
            )
            if eligible:
                prio = 3 if match_cat == "EQUIVALENT" else 4
                mtype = (
                    MatchType.EQUIVALENT
                    if match_cat == "EQUIVALENT"
                    else MatchType.PARTIAL_RELATIONSHIP
                )
                direction_str = _resolve_relationship_direction(
                    rel, student_canonical_id, required_canonical_id
                )
                candidates.append(
                    CandidateMatch(
                        priority=prio,
                        student_skill=student_skill,
                        match_type=mtype,
                        coverage_credit=credit,
                        relationship=rel,
                        explanation=reason,
                        matched_via_alias=matched_via_alias,
                        relationship_direction=direction_str,
                        relationship_coefficient=credit,
                        student_canonical_skill_id=student_canonical_id,
                    )
                )

    # Missing requirement case when no candidate satisfies the criteria
    if not candidates:
        return MatchingResult(
            industry_requirement_id=req.requirement_id,
            required_canonical_skill_id=req.skill_id,
            required_skill_name=req.standard_name,
            requirement_mapping_status=req.mapping_status,
            selected_student_skill_id=None,
            matched_canonical_skill_id=None,
            matched_skill_name=None,
            match_type=MatchType.NONE.value,
            selected_relationship_id=None,
            selected_relationship_type=None,
            relationship_source_skill_id=None,
            relationship_target_skill_id=None,
            coverage_credit=0.0,
            result_status=MatchResultStatus.MISSING.value,
            explanation="No matching student skill found for this requirement",
            candidate_diagnostics=[],
            relationship_direction=None,
            relationship_coefficient=None,
            matched_via_alias=False,
        )

    # Sort candidates deterministically by match quality, evidence strength, proficiency, then stable identifiers.
    other_exact_skills = (exact_req_skill_ids or set()) - {required_canonical_id}
    candidates.sort(key=lambda c: _candidate_sort_key(c, other_exact_skills))

    winner = candidates[0]
    matched_canonical_id, _ = resolve_student_skill_id(
        winner.student_skill, alias_index
    )

    # Compile diagnostic records for all evaluated candidates
    diagnostics = [
        {
            "student_skill_record_id": str(c.student_skill.skill_record_id),
            "student_skill_name": c.student_skill.standard_name,
            "match_type": c.match_type.value,
            "match_origin": "VERIFIED_ALIAS" if c.matched_via_alias else c.match_type.value,
            "matched_via_alias": c.matched_via_alias,
            "matched_alias_id": c.matched_alias_id,
            "relationship_direction": c.relationship_direction,
            "relationship_coefficient": c.relationship_coefficient,
            "coverage_credit": c.coverage_credit,
            "is_selected": (c is winner),
            "explanation": c.explanation,
        }
        for c in candidates
    ]

    result_status = (
        MatchResultStatus.MATCHED.value
        if winner.coverage_credit >= 1.0
        else MatchResultStatus.PARTIALLY_COVERED.value
    )

    return MatchingResult(
        industry_requirement_id=req.requirement_id,
        required_canonical_skill_id=req.skill_id,
        required_skill_name=req.standard_name,
        requirement_mapping_status=req.mapping_status,
        selected_student_skill_id=winner.student_skill.skill_record_id,
        matched_canonical_skill_id=matched_canonical_id,
        matched_skill_name=winner.student_skill.standard_name,
        match_type=winner.match_type.value,
        selected_relationship_id=winner.relationship.relationship_id
        if winner.relationship
        else None,
        selected_relationship_type=winner.relationship.relationship_type
        if winner.relationship
        else None,
        relationship_source_skill_id=winner.relationship.source_skill_id
        if winner.relationship
        else None,
        relationship_target_skill_id=winner.relationship.target_skill_id
        if winner.relationship
        else None,
        coverage_credit=winner.coverage_credit,
        result_status=result_status,
        explanation=winner.explanation,
        candidate_diagnostics=diagnostics,
        relationship_direction=winner.relationship_direction,
        relationship_coefficient=winner.relationship_coefficient,
        matched_via_alias=winner.matched_via_alias,
        matched_alias_id=winner.matched_alias_id,
        matched_alias_text=winner.matched_alias_text,
    )


# Pure matching engine evaluating industry requirements against student profile skills
def match_skills(
    requirements: Sequence[RequirementInput],
    student_skills: Sequence[StudentSkillInput],
    aliases: Sequence[AliasInput] = (),
    relationships: Sequence[RelationshipInput] = (),
    policy: MatchingPolicy | None = None,
) -> list[MatchingResult]:
    # Industry requirements are the starting point; student skills must never dictate requirements
    if not requirements:
        return []

    active_policy = policy or MatchingPolicy()
    alias_index = build_alias_index(aliases)
    alias_meta_index = _build_alias_metadata_index(aliases)
    rel_index = build_relationship_index(relationships)
    exact_req_skill_ids = {
        str(r.skill_id).strip()
        for r in requirements
        if is_requirement_assessable(r)
    }

    # Iterate over every industry requirement to guarantee full demand coverage
    results: list[MatchingResult] = []
    for req in requirements:
        result = match_single_requirement(
            req=req,
            student_skills=student_skills,
            alias_index=alias_index,
            rel_index=rel_index,
            policy=active_policy,
            exact_req_skill_ids=exact_req_skill_ids,
            alias_meta_index=alias_meta_index,
        )
        results.append(result)

    return results
