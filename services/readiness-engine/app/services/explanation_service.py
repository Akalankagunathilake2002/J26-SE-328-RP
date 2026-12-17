from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.models.analysis import (
    Analysis,
    AnalysisEducationResult,
    AnalysisExperienceEvidence,
    AnalysisExperienceResult,
    AnalysisPrioritySkill,
    AnalysisSkillResult,
)
from app.schemas.report import (
    AnalysisReportResponse,
    EducationAssessmentOut,
    ExperienceAssessmentOut,
    ExperienceEvidenceReportOut,
    PriorityExplanationOut,
    ReadinessSummaryOut,
    RelationshipExplanationOut,
    SkillExplanationOut,
)
from app.services.presentation import (
    format_education_explanation,
    format_experience_explanation,
)


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _skill_req_name(
    sr: AnalysisSkillResult,
    req_override: Any | None = None,
) -> str:
    req = req_override or getattr(sr, "industry_requirement", None)
    if req is not None and getattr(req, "standard_name", None):
        return str(req.standard_name)
    return str(sr.industry_requirement_id)


def _skill_req_prof_label(
    sr: AnalysisSkillResult,
    req_override: Any | None = None,
) -> str | None:
    req = req_override or getattr(sr, "industry_requirement", None)
    if req is not None and getattr(req, "required_proficiency_level", None):
        return str(req.required_proficiency_level)
    score = _as_float(sr.required_proficiency_score)
    if score is not None:
        return f"{score:.2f}"
    return None


def _skill_matched_name(
    sr: AnalysisSkillResult,
    stu_override: Any | None = None,
) -> str | None:
    stu = stu_override or getattr(sr, "user_skill_profile_skill", None)
    if stu is not None and getattr(stu, "standard_name", None):
        return str(stu.standard_name)
    return None


def _format_proficiency_natural(level: str | None) -> str | None:
    if not level or not isinstance(level, str):
        return None
    norm = level.strip().upper()
    if norm in ("", "NONE", "NOT_ASSESSED", "UNSPECIFIED", "NULL"):
        return None
    mapping = {
        "BEGINNER": "Beginner",
        "BASIC": "Beginner",
        "INTERMEDIATE": "Intermediate",
        "PROFICIENT": "Proficient",
        "ADVANCED": "Advanced",
        "EXPERT": "Expert",
    }
    if norm in mapping:
        return mapping[norm]
    return norm.replace("_", " ").title()


def _describe_provenance_phrase(
    stu_obj: Any | None,
    evidence_conf: float | None,
    provenance: dict[str, Any] | None,
) -> str:
    source_raw = (
        (provenance or {}).get("proficiency_source")
        or (getattr(stu_obj, "proficiency_source", None) if stu_obj is not None else None)
        or ""
    ).strip().upper()
    conf_pct = f"{evidence_conf * 100:.0f}% confidence" if evidence_conf is not None else None

    if evidence_conf is None or evidence_conf <= 1e-6:
        if source_raw == "SELF_REPORTED":
            return "supported only by unverified self-reported input (0% evidence confidence applied)"
        return "missing supporting confidence evidence (conservative 0% factor applied)"
    if source_raw == "SELF_REPORTED":
        return f"based on self-reported profile or questionnaire exposure ({conf_pct})"
    if source_raw in ("ASSESSMENT", "VERIFIED_PROJECT", "PROJECT", "CERTIFICATE", "GITHUB", "VERIFIED"):
        source_labels = {
            "ASSESSMENT": "verified assessment",
            "VERIFIED_PROJECT": "verified project",
            "PROJECT": "project",
            "CERTIFICATE": "verified certificate",
            "GITHUB": "GitHub repository",
            "VERIFIED": "verified",
        }
        label = source_labels.get(source_raw, source_raw.replace("_", " ").lower())
        return f"backed by {label} evidence ({conf_pct})"
    if source_raw == "INFERRED":
        return f"inferred from related evidence ({conf_pct})"
    if conf_pct:
        return f"supported at {conf_pct}"
    return "with available profile evidence"


def _describe_requirement_scope(
    req_obj: Any | None,
    *,
    profile_type: str | None = None,
    is_extended: bool = False,
) -> str:
    if is_extended:
        return "supplementary extended role requirement outside primary scoring"
    importance = (getattr(req_obj, "importance", None) or "").strip().upper() if req_obj is not None else ""
    if profile_type == "VACANCY":
        if importance == "REQUIRED":
            return "mandatory vacancy requirement"
        if importance == "PREFERRED":
            return "preferred vacancy requirement"
        return "vacancy requirement"
    return "core role requirement"


def _skill_user_prof_label(
    sr: AnalysisSkillResult,
    stu_override: Any | None = None,
) -> str | None:
    stu = stu_override or getattr(sr, "user_skill_profile_skill", None)
    if stu is not None:
        if getattr(stu, "proficiency_level", None):
            return str(stu.proficiency_level)
        if getattr(stu, "proficiency_source", None) == "NOT_ASSESSED":
            return "NOT_ASSESSED"
    score = _as_float(sr.user_proficiency_score)
    if score is not None:
        return f"{score:.2f}"
    return None


def _is_alias_exact_match(
    sr: AnalysisSkillResult,
    provenance: dict[str, Any] | None = None,
    *,
    req_override: Any | None = None,
    stu_override: Any | None = None,
) -> bool:
    if provenance is not None and "matched_via_alias" in provenance:
        return bool(provenance["matched_via_alias"])
    if sr.match_type != "EXACT":
        return False
    stu = stu_override or getattr(sr, "user_skill_profile_skill", None)
    req = req_override or getattr(sr, "industry_requirement", None)
    if stu is None or req is None:
        return False
    return stu.skill_id != req.skill_id


# Classify readiness score into qualitative tiers and return interpretive narrative
def interpret_readiness_score(score: float | None) -> tuple[str, str]:
    if score is None:
        return (
            "Not Computed",
            "Readiness score is not available for this analysis.",
        )
    if score >= 85.0:
        return (
            "High Readiness",
            f"The candidate demonstrates strong readiness ({score:.1f}%), meeting or exceeding industry proficiency standards across core requirements.",
        )
    if score >= 70.0:
        return (
            "Moderate Readiness",
            f"The candidate demonstrates solid foundational competence ({score:.1f}%), with specific skill gaps remaining for full industry sufficiency.",
        )
    if score >= 50.0:
        return (
            "Developing Readiness",
            f"The candidate demonstrates developing competence ({score:.1f}%), but exhibits notable capability gaps across critical industry requirements.",
        )
    return (
        "Low Readiness",
        f"The candidate demonstrates early-stage competence ({score:.1f}%), with substantial capability gaps across key role requirements requiring targeted learning.",
    )


# Generate deterministic summary breakdown across all evaluated requirements
def build_readiness_summary(
    readiness_score: float | Decimal | None,
    skill_results: list[AnalysisSkillResult],
    role_name: str,
) -> ReadinessSummaryOut:
    score_val = _as_float(readiness_score)
    tier, interpretation = interpret_readiness_score(score_val)

    total_reqs = len(skill_results)
    unassessed_count = sum(
        1 for sr in skill_results if sr.result_status == "UNASSESSED"
    )
    assessable_reqs = total_reqs - unassessed_count

    satisfied_count = 0
    partial_count = 0
    deficient_count = 0
    missing_count = 0
    covered_with_evidence_discount = 0

    for sr in skill_results:
        if sr.result_status == "UNASSESSED":
            continue

        satisfaction = _as_float(sr.readiness_satisfaction)
        gap_val = _as_float(sr.gap)
        evidence_conf = _as_float(sr.evidence_confidence)

        if sr.result_status == "MISSING":
            missing_count += 1
        elif sr.result_status == "MATCHED":
            # Full capability coverage remains MATCHED regardless of confidence; reduced/zero/NULL
            # confidence is accounted for as a confidence-discounted match rather than deficient/missing.
            if gap_val is not None and gap_val > 1e-6:
                partial_count += 1
            elif (
                (satisfaction is not None and satisfaction >= 1.0 - 1e-6)
                or (
                    satisfaction is None
                    and (gap_val is None or gap_val <= 1e-6)
                    and (evidence_conf is None or evidence_conf >= 1.0 - 1e-6)
                )
            ):
                satisfied_count += 1
            else:
                partial_count += 1
                covered_with_evidence_discount += 1
        elif sr.result_status == "PARTIALLY_COVERED":
            partial_count += 1
        else:
            deficient_count += 1

    has_capability_gaps = any(
        (_as_float(sr.gap) or 0.0) > 1e-6
        for sr in skill_results
        if sr.result_status != "UNASSESSED"
    )

    if score_val is None:
        summary_text = (
            f"Evaluated {total_reqs} requirement(s) for role '{role_name}'. "
            f"Overall readiness score is unavailable because {unassessed_count} requirement(s) "
            f"are UNASSESSED ({assessable_reqs} assessable, {missing_count} missing)."
        )
    elif (
        covered_with_evidence_discount > 0
        and not has_capability_gaps
    ):
        interpretation = (
            f"The candidate demonstrates full skill capability coverage for '{role_name}', "
            f"meeting target proficiency across all evaluated requirements. The readiness score of "
            f"{score_val:.1f}% reflects developing evidence confidence rather than skill deficiencies."
        )
        if satisfied_count == 0 and missing_count == 0:
            summary_text = (
                f"Evaluated {total_reqs} requirement(s) for role '{role_name}'. "
                f"All {assessable_reqs} assessable skill requirement(s) are matched with zero capability gaps. "
                f"Your readiness score of {score_val:.1f}% reflects developing evidence confidence "
                f"rather than missing skills."
            )
        else:
            summary_text = (
                f"Evaluated {total_reqs} requirement(s) for role '{role_name}'. "
                f"{satisfied_count} fully satisfied, {partial_count} partial "
                f"({covered_with_evidence_discount} matched with evidence confidence below 100%), "
                f"{deficient_count} deficient, {missing_count} missing, and "
                f"{unassessed_count} unassessed."
            )
    else:
        summary_text = (
            f"Evaluated {total_reqs} requirement(s) for role '{role_name}'. "
            f"{satisfied_count} fully satisfied, {partial_count} partial, "
            f"{deficient_count} deficient, {missing_count} missing, and "
            f"{unassessed_count} unassessed."
        )

    # Preserve None rather than converting unavailable score to 0.0
    return ReadinessSummaryOut(
        readinessScore=round(score_val, 2) if score_val is not None else None,
        tier=tier,
        interpretation=interpretation,
        totalRequirements=total_reqs,
        assessableRequirements=assessable_reqs,
        satisfiedCount=satisfied_count,
        partialCount=partial_count,
        deficientCount=deficient_count,
        missingCount=missing_count,
        unassessedCount=unassessed_count,
        summaryText=summary_text,
    )


# Build deterministic explanation and readiness contribution for a single v1.2 skill result
def build_skill_explanation(
    sr: AnalysisSkillResult,
    total_assessable_weight: float,
    provenance: dict[str, Any] | None = None,
    req_override: Any | None = None,
    stu_override: Any | None = None,
    *,
    profile_type: str | None = None,
    is_extended: bool = False,
) -> SkillExplanationOut:
    req_obj = req_override or getattr(sr, "industry_requirement", None)
    stu_obj = stu_override or getattr(sr, "user_skill_profile_skill", None)
    is_unassessed = sr.result_status == "UNASSESSED"
    weight = _as_float(sr.industry_weight) or 0.0
    satisfaction_raw = _as_float(sr.readiness_satisfaction)
    satisfaction = satisfaction_raw if satisfaction_raw is not None else 0.0
    gap_raw = _as_float(sr.gap)
    gap_val = gap_raw if gap_raw is not None else 0.0
    coverage_coeff = _as_float(sr.coverage_coefficient) or 0.0
    evidence_conf = _as_float(sr.evidence_confidence)
    rel_coeff = _as_float(sr.relationship_coefficient)
    rel_id_str = str(sr.relationship_id) if sr.relationship_id else None

    is_fully_satisfied = (
        not is_unassessed
        and (
            (satisfaction_raw is not None and satisfaction_raw >= 1.0 - 1e-6)
            or (
                satisfaction_raw is None
                and sr.result_status == "MATCHED"
                and (gap_raw is not None and gap_raw <= 1e-6)
            )
        )
    )

    if is_extended:
        contribution = 0.0
        max_potential = 0.0
        contribution_expl = (
            "Retained as a supplementary extended industry requirement and excluded from "
            "the primary scored core readiness calculation."
        )
    elif is_unassessed or total_assessable_weight <= 0.0:
        contribution = 0.0
        max_potential = 0.0
        contribution_expl = (
            "Contributed 0.0 points to readiness score because unassessed "
            "requirements are excluded from the scoring denominator."
        )
    else:
        weight_share = (weight / total_assessable_weight) * 100.0
        max_potential = round(weight_share, 2)
        contribution = round(
            (weight * satisfaction / total_assessable_weight) * 100.0, 2
        )

        if is_fully_satisfied:
            contribution_expl = (
                f"Contributed {contribution:.1f} points ({weight_share:.1f}% role weight share) "
                f"with 100% proficiency satisfaction."
            )
        elif satisfaction > 0.0:
            conf_detail = ""
            if evidence_conf is not None and evidence_conf < 1.0 - 1e-6:
                conf_detail = (
                    f" (adjusted by {evidence_conf * 100:.0f}% evidence confidence)"
                )
            contribution_expl = (
                f"Contributed {contribution:.1f} out of {max_potential:.1f} potential points "
                f"({weight_share:.1f}% role weight share) based on {satisfaction * 100:.0f}% satisfaction{conf_detail}."
            )
        elif coverage_coeff > 0.0 and satisfaction <= 0.0:
            if evidence_conf is None:
                conf_reason = "due to unavailable evidence confidence (conservative 0% factor applied)"
            else:
                conf_reason = "due to 0% evidence confidence"
            contribution_expl = (
                f"Contributed 0.0 out of {max_potential:.1f} potential points "
                f"({weight_share:.1f}% role weight share) {conf_reason}."
            )
        else:
            contribution_expl = (
                f"Contributed 0.0 out of {max_potential:.1f} potential points "
                f"({weight_share:.1f}% role weight share) due to zero demonstrated coverage."
            )

    req_name = _skill_req_name(sr, req_obj)
    req_prof = _skill_req_prof_label(sr, req_obj)
    matched_name = _skill_matched_name(sr, stu_obj)
    user_prof = _skill_user_prof_label(sr, stu_obj)
    matched_via_alias = _is_alias_exact_match(
        sr, provenance, req_override=req_obj, stu_override=stu_obj
    )
    req_prof_natural = _format_proficiency_natural(req_prof)
    user_prof_natural = _format_proficiency_natural(user_prof)
    prov_phrase = _describe_provenance_phrase(stu_obj, evidence_conf, provenance)
    scope_phrase = _describe_requirement_scope(
        req_obj, profile_type=profile_type, is_extended=is_extended
    )
    target_clause = (
        f"at the {req_prof_natural} target level"
        if req_prof_natural
        else "where no fixed proficiency tier is specified by this profile"
    )

    if is_unassessed:
        if is_extended:
            match_expl = (
                f"'{req_name}' is a supplementary extended industry skill (weight {weight:.2f}) retained "
                f"outside the primary scored core set so lower-frequency skills do not dilute your score."
            )
        else:
            match_expl = (
                f"Skill requirement '{req_name}' is UNASSESSED because a verified canonical mapping "
                f"or assessable comparison basis was unavailable in this snapshot; "
                f"it is excluded from readiness scoring and learning priorities."
            )
    elif sr.result_status == "MISSING" or sr.match_type == "NONE":
        if req_prof_natural:
            match_expl = (
                f"No demonstrated skill found in your profile matching {scope_phrase} '{req_name}' "
                f"(expects {req_prof_natural} proficiency), leaving a full capability gap of {gap_val:.2f}."
            )
        else:
            match_expl = (
                f"No demonstrated skill found in your profile matching {scope_phrase} '{req_name}'. "
                f"Because this target does not specify a fixed proficiency tier, presence and evidence "
                f"proof determine readiness, leaving a capability gap of {gap_val:.2f}."
            )
    elif sr.match_type == "EXACT":
        if matched_via_alias:
            alias_term = (provenance or {}).get("matched_alias_text")
            alias_detail = f" ('{alias_term}')" if alias_term else ""
            match_prefix = f"Verified alias match{alias_detail} resolved to EXACT canonical identity"
        else:
            match_prefix = "Direct exact match"

        is_coverage_mode = _as_float(sr.proficiency_alignment) is None and (
            _as_float(sr.required_proficiency_score) is None
            or _as_float(sr.user_proficiency_score) is None
        )
        if is_coverage_mode:
            user_desc = (
                f"with {user_prof_natural} level stated"
                if user_prof_natural
                else "without a stated proficiency level"
            )
            match_expl = (
                f"{match_prefix} for {scope_phrase} '{req_name}' evaluated in coverage-based mode ({target_clause}), "
                f"{user_desc} and {prov_phrase}, yielding {satisfaction * 100:.0f}% readiness satisfaction."
            )
        elif is_fully_satisfied:
            user_desc = user_prof_natural or "Demonstrated"
            req_desc = req_prof_natural or "expected"
            match_expl = (
                f"{match_prefix} for {scope_phrase} '{req_name}'. Your {user_desc} proficiency "
                f"meets or exceeds the {req_desc} target with full coverage credit (1.00), {prov_phrase}."
            )
        elif gap_raw is not None and gap_raw <= 1e-6:
            user_desc = user_prof_natural or "Demonstrated"
            req_desc = req_prof_natural or "expected"
            match_expl = (
                f"{match_prefix} for {scope_phrase} '{req_name}'. Your {user_desc} proficiency "
                f"matches the {req_desc} target with full coverage credit (1.00), {prov_phrase}, "
                f"resulting in {satisfaction * 100:.0f}% readiness satisfaction."
            )
        else:
            user_desc = user_prof_natural or "current unassessed"
            req_desc = req_prof_natural or "target"
            match_expl = (
                f"{match_prefix} for {scope_phrase} '{req_name}'. Your {user_desc} level leaves a "
                f"capability gap of {gap_val:.2f} below the {req_desc} target ({prov_phrase})."
            )
    elif sr.match_type in ("EQUIVALENT", "PARTIAL_RELATIONSHIP") or rel_id_str:
        rel_desc = sr.relationship_type or sr.match_type
        if sr.relationship_direction:
            rel_desc = f"{rel_desc} ({sr.relationship_direction})"
        rel_label = f"{rel_desc} '{rel_id_str or 'VERIFIED_RELATIONSHIP'}'"
        matched_label = matched_name or "Related Skill"
        is_coverage_mode = _as_float(sr.proficiency_alignment) is None and (
            _as_float(sr.required_proficiency_score) is None
            or _as_float(sr.user_proficiency_score) is None
        )

        if is_coverage_mode:
            match_expl = (
                f"Matched {scope_phrase} '{req_name}' via verified semantic relationship {rel_label} "
                f"from your '{matched_label}' skill in coverage-based mode ({coverage_coeff * 100:.0f}% coverage credit, "
                f"{prov_phrase}; {target_clause}), resulting in {satisfaction * 100:.0f}% satisfaction "
                f"and capability gap {gap_val:.2f}."
            )
        elif is_fully_satisfied:
            req_desc = req_prof_natural or "target"
            match_expl = (
                f"Satisfied {scope_phrase} '{req_name}' via verified semantic relationship {rel_label} "
                f"from '{matched_label}' with {coverage_coeff * 100:.0f}% coverage credit against the "
                f"{req_desc} level ({prov_phrase})."
            )
        elif gap_raw is not None and gap_raw <= 1e-6:
            match_expl = (
                f"Matched {scope_phrase} '{req_name}' via verified semantic relationship {rel_label} "
                f"from '{matched_label}' with {coverage_coeff * 100:.0f}% coverage credit ({prov_phrase}), "
                f"resulting in {satisfaction * 100:.0f}% readiness satisfaction."
            )
        else:
            user_desc = user_prof_natural or "current"
            req_desc = req_prof_natural or "target"
            match_expl = (
                f"Matched {scope_phrase} '{req_name}' via verified semantic relationship {rel_label} "
                f"from '{matched_label}' with {coverage_coeff * 100:.0f}% coverage credit. "
                f"Your {user_desc} level leaves a capability gap of {gap_val:.2f} below {req_desc} ({prov_phrase})."
            )
    else:
        match_expl = f"Evaluated skill requirement '{req_name}' with status '{sr.result_status}'."

    return SkillExplanationOut(
        industryRequirementId=(
            str(sr.industry_requirement_id) if sr.industry_requirement_id else None
        ),
        skillName=req_name,
        matchedSkillName=matched_name,
        matchType=sr.match_type,
        relationshipId=rel_id_str,
        relationshipType=sr.relationship_type,
        relationshipDirection=sr.relationship_direction,
        relationshipCoefficient=rel_coeff,
        matchedViaAlias=matched_via_alias,
        coverageCredit=coverage_coeff,
        requiredProficiency=req_prof,
        userProficiency=user_prof,
        evidenceConfidence=evidence_conf,
        industryWeight=weight,
        satisfaction=satisfaction_raw,
        gap=gap_raw,
        resultStatus=sr.result_status,
        readinessContribution=contribution,
        maxPotentialContribution=max_potential,
        explanation=match_expl,
        contributionExplanation=contribution_expl,
    )


# Build deterministic learning priority explanation grounded in gap, evidence provenance, and demand weight
def build_priority_explanation(
    ps: AnalysisPrioritySkill,
    demand_weight_map: dict[str, float],
    user_prof_map: dict[str, str | None] | None = None,
    *,
    skill_context_map: dict[str, dict[str, Any]] | None = None,
    profile_type: str | None = None,
) -> PriorityExplanationOut:
    demand_weight = demand_weight_map.get(ps.skill_name)
    lp_val = _as_float(ps.learning_priority) or 0.0
    gap_val = _as_float(ps.gap) or 0.0
    ctx = (skill_context_map or {}).get(ps.skill_name) or {}
    user_prof = (user_prof_map or {}).get(ps.skill_id) or ctx.get("user_prof")
    req_prof_natural = _format_proficiency_natural(ps.required_proficiency_level)
    user_prof_natural = _format_proficiency_natural(user_prof)
    match_type = str(ctx.get("match_type") or "").upper()
    result_status = str(ctx.get("result_status") or "").upper()
    matched_skill = ctx.get("matched_skill_name")
    importance = str(ctx.get("importance") or "").upper()
    prof_source = str(ctx.get("proficiency_source") or "").upper()
    evidence_conf = ctx.get("evidence_confidence")

    if result_status == "MISSING" or match_type == "NONE":
        if req_prof_natural:
            gap_summary = (
                f"No profile evidence was found for {ps.skill_name}, leaving a full {gap_val:.2f} gap "
                f"against the {req_prof_natural} requirement."
            )
        else:
            gap_summary = (
                f"No profile evidence was found for {ps.skill_name} (capability gap {gap_val:.2f}); "
                f"adding verifiable project or coursework proof will directly raise readiness."
            )
    elif matched_skill and match_type in ("EQUIVALENT", "PARTIAL_RELATIONSHIP"):
        target_part = f" toward the {req_prof_natural} target" if req_prof_natural else ""
        gap_summary = (
            f"Only partially covered via your related skill '{matched_skill}'{target_part} "
            f"(remaining capability gap {gap_val:.2f}); building direct {ps.skill_name} evidence will close the gap."
        )
    elif user_prof_natural and req_prof_natural:
        gap_summary = (
            f"Demonstrated {user_prof_natural} level falls short of the expected {req_prof_natural} target "
            f"for {ps.skill_name} (capability gap {gap_val:.2f})."
        )
    elif prof_source == "SELF_REPORTED" or (evidence_conf is not None and evidence_conf < 0.99):
        conf_note = f"{evidence_conf * 100:.0f}% evidence confidence" if evidence_conf is not None else "limited evidence confidence"
        gap_summary = (
            f"Matched at {conf_note} (capability gap {gap_val:.2f}); supporting {ps.skill_name} with verified "
            f"projects or assessments will strengthen readiness."
        )
    else:
        gap_summary = f"Identified a capability gap of {gap_val:.2f} in {ps.skill_name}."

    scope_suffix = ""
    if profile_type == "VACANCY" and importance in ("REQUIRED", "PREFERRED"):
        scope_suffix = f" Marked as {importance.title()} in this job vacancy"
        if demand_weight is not None:
            scope_suffix += f" with demand weight {demand_weight:.2f}."
        else:
            scope_suffix += "."
    elif demand_weight is not None:
        scope_suffix = f" Driven by an industry demand weight of {demand_weight:.2f}."

    expl = f"Ranked #{ps.priority_rank} learning priority (priority score {lp_val:.4f}). {gap_summary}{scope_suffix}"

    return PriorityExplanationOut(
        skillId=ps.skill_id,
        skillName=ps.skill_name,
        priorityRank=ps.priority_rank,
        learningPriority=lp_val,
        gap=gap_val,
        requiredProficiency=ps.required_proficiency_level,
        userProficiency=user_prof,
        demandWeight=demand_weight,
        explanation=expl,
    )


# Generate explanation records for verified relationships that contributed to matching
def build_relationship_explanations(
    skill_results: list[AnalysisSkillResult],
    requirements_by_id: dict[str, Any] | None = None,
    student_skills_by_id: dict[str, Any] | None = None,
) -> list[RelationshipExplanationOut]:
    relationships = []
    seen_relations: set[str] = set()
    req_map = requirements_by_id or {}
    stu_map = student_skills_by_id or {}

    for sr in skill_results:
        rel_id_str = str(sr.relationship_id) if sr.relationship_id else None
        if rel_id_str and (
            sr.match_type in ("EQUIVALENT", "PARTIAL_RELATIONSHIP") or sr.relationship_id
        ):
            req_name = _skill_req_name(sr, req_map.get(str(sr.industry_requirement_id)))
            matched_name = (
                _skill_matched_name(sr, stu_map.get(str(sr.user_skill_profile_skill_id)))
                or "Unknown Skill"
            )
            coverage_coeff = (
                _as_float(sr.coverage_coefficient)
                if sr.coverage_coefficient is not None
                else (_as_float(sr.relationship_coefficient) or 0.0)
            )
            rel_coeff = _as_float(sr.relationship_coefficient)
            rel_key = f"{rel_id_str}:{matched_name}:{req_name}"
            if rel_key not in seen_relations:
                seen_relations.add(rel_key)
                type_part = sr.relationship_type or sr.match_type
                dir_part = (
                    f" ({sr.relationship_direction})"
                    if sr.relationship_direction
                    else ""
                )
                expl = (
                    f"Verified {type_part}{dir_part} relationship '{rel_id_str}' mapped "
                    f"demonstrated skill '{matched_name}' to required skill '{req_name}', "
                    f"granting {coverage_coeff * 100:.0f}% coverage credit."
                )

                relationships.append(
                    RelationshipExplanationOut(
                        relationshipId=rel_id_str,
                        relationshipType=sr.relationship_type,
                        relationshipDirection=sr.relationship_direction,
                        relationshipCoefficient=rel_coeff,
                        requiredSkillName=req_name,
                        matchedSkillName=matched_name,
                        coverageCredit=coverage_coeff,
                        explanation=expl,
                    )
                )

    return relationships


# Build separate education comparison outputs without modifying skill readiness
def build_education_assessments(
    education_results: list[AnalysisEducationResult],
    edu_reqs_by_id: dict[str, Any] | None = None,
    user_edus_by_id: dict[str, Any] | None = None,
) -> list[EducationAssessmentOut]:
    req_map = edu_reqs_by_id or {}
    stu_map = user_edus_by_id or {}
    outputs: list[EducationAssessmentOut] = []
    for er in education_results:
        req_obj = req_map.get(str(er.education_requirement_id)) or getattr(
            er, "education_requirement", None
        )
        stu_obj = (
            stu_map.get(str(er.matched_user_education_id))
            if er.matched_user_education_id
            else None
        ) or getattr(er, "matched_user_education", None)
        outputs.append(
            EducationAssessmentOut(
                educationRequirementId=str(er.education_requirement_id),
                requiredQualificationLevel=(
                    getattr(req_obj, "qualification_level", None)
                    if req_obj is not None
                    else None
                ),
                acceptedFields=(
                    list(getattr(req_obj, "accepted_fields", []) or [])
                    if req_obj is not None
                    else []
                ),
                completionRequirement=(
                    getattr(req_obj, "completion_requirement", None)
                    if req_obj is not None
                    else None
                ),
                isMandatory=(
                    getattr(req_obj, "is_mandatory", None)
                    if req_obj is not None
                    else None
                ),
                matchedStudentQualification=(
                    getattr(stu_obj, "qualification_level", None)
                    if stu_obj is not None
                    else None
                ),
                matchedStudentField=(
                    getattr(stu_obj, "field_of_study", None)
                    if stu_obj is not None
                    else None
                ),
                matchedStudentCompletionStatus=(
                    getattr(stu_obj, "completion_status", None)
                    if stu_obj is not None
                    else None
                ),
                assessmentStatus=er.assessment_status,
                qualificationMatch=er.qualification_match,
                fieldMatch=er.field_match,
                completionMatch=er.completion_match,
                explanation=format_education_explanation(
                    assessment_status=er.assessment_status,
                    required_qualification_level=(
                        getattr(req_obj, "qualification_level", None)
                        if req_obj is not None
                        else None
                    ),
                    accepted_fields=(
                        list(getattr(req_obj, "accepted_fields", []) or [])
                        if req_obj is not None
                        else []
                    ),
                    completion_requirement=(
                        getattr(req_obj, "completion_requirement", None)
                        if req_obj is not None
                        else None
                    ),
                    student_qualification_level=(
                        getattr(stu_obj, "qualification_level", None)
                        if stu_obj is not None
                        else None
                    ),
                    student_field_of_study=(
                        getattr(stu_obj, "field_of_study", None)
                        if stu_obj is not None
                        else None
                    ),
                    student_completion_status=(
                        getattr(stu_obj, "completion_status", None)
                        if stu_obj is not None
                        else None
                    ),
                    qualification_match=er.qualification_match,
                    field_match=er.field_match,
                    completion_match=er.completion_match,
                ),
            )
        )
    return outputs


# Build separate experience comparison outputs without modifying skill readiness
def build_experience_assessments(
    experience_results: list[AnalysisExperienceResult],
    exp_reqs_by_id: dict[str, Any] | None = None,
    user_exps_by_id: dict[str, Any] | None = None,
    evidence_by_result_id: dict[str, list[AnalysisExperienceEvidence]] | None = None,
) -> list[ExperienceAssessmentOut]:
    req_map = exp_reqs_by_id or {}
    stu_map = user_exps_by_id or {}
    ev_map = evidence_by_result_id or {}
    outputs: list[ExperienceAssessmentOut] = []
    for xr in experience_results:
        req_obj = req_map.get(str(xr.experience_requirement_id)) or getattr(
            xr, "experience_requirement", None
        )
        ev_rows = ev_map.get(str(xr.id)) or list(getattr(xr, "evidence", []) or [])
        ev_out: list[ExperienceEvidenceReportOut] = []
        for ev in ev_rows:
            stu_exp = stu_map.get(str(ev.user_experience_id)) or getattr(
                ev, "user_experience", None
            )
            ev_out.append(
                ExperienceEvidenceReportOut(
                    userExperienceId=str(ev.user_experience_id),
                    position=getattr(stu_exp, "position", None)
                    if stu_exp is not None
                    else None,
                    experienceType=getattr(stu_exp, "experience_type", None)
                    if stu_exp is not None
                    else None,
                    countedMonths=int(ev.counted_months),
                    isExcluded=bool(ev.is_excluded),
                    exclusionReason=ev.exclusion_reason,
                    relevanceNotes=ev.relevance_notes,
                )
            )
        outputs.append(
            ExperienceAssessmentOut(
                experienceRequirementId=str(xr.experience_requirement_id),
                minimumYears=(
                    _as_float(getattr(req_obj, "minimum_years", None))
                    if req_obj is not None
                    else None
                ),
                requiredMonths=xr.required_months,
                qualifyingMonths=xr.qualifying_months,
                relevantExperienceRequired=(
                    getattr(req_obj, "relevant_experience_required", None)
                    if req_obj is not None
                    else None
                ),
                acceptedExperienceTypes=(
                    list(getattr(req_obj, "accepted_experience_types", []) or [])
                    if req_obj is not None
                    else []
                ),
                experienceTypeMatch=xr.experience_type_match,
                relevanceMatch=xr.relevance_match,
                assessmentStatus=xr.assessment_status,
                explanation=format_experience_explanation(
                    assessment_status=xr.assessment_status,
                    required_months=xr.required_months,
                    minimum_years=(
                        _as_float(getattr(req_obj, "minimum_years", None))
                        if req_obj is not None
                        else None
                    ),
                    qualifying_months=xr.qualifying_months,
                    has_evidence=len(ev_out) > 0,
                    relevant_experience_required=(
                        getattr(req_obj, "relevant_experience_required", None)
                        if req_obj is not None
                        else None
                    ),
                ),
                evidence=ev_out,
            )
        )
    return outputs


# Orchestrate generation of complete explanation report payload from persisted analysis
def build_analysis_explanation_report(
    analysis: Analysis,
    match_provenance_by_req_id: dict[str, dict[str, Any]] | None = None,
    *,
    industry_profile_override: Any | None = None,
    skill_results_override: list[AnalysisSkillResult] | None = None,
    priority_skills_override: list[AnalysisPrioritySkill] | None = None,
    readiness_percentage_override: float | Decimal | None = None,
    status_override: str | None = None,
    completed_at_override: datetime | None = None,
    requirements_by_id: dict[str, Any] | None = None,
    student_skills_by_id: dict[str, Any] | None = None,
    education_results_override: list[AnalysisEducationResult] | None = None,
    experience_results_override: list[AnalysisExperienceResult] | None = None,
    edu_reqs_by_id: dict[str, Any] | None = None,
    user_edus_by_id: dict[str, Any] | None = None,
    exp_reqs_by_id: dict[str, Any] | None = None,
    user_exps_by_id: dict[str, Any] | None = None,
    evidence_by_result_id: dict[str, list[AnalysisExperienceEvidence]] | None = None,
    selection_result: Any | None = None,
    questionnaire_responses: list[dict[str, Any]] | None = None,
) -> AnalysisReportResponse:
    ind_prof = industry_profile_override or analysis.industry_profile
    skill_results = (
        skill_results_override
        if skill_results_override is not None
        else list(analysis.skill_results)
    )
    priority_skills = (
        priority_skills_override
        if priority_skills_override is not None
        else list(analysis.priority_skills)
    )
    education_results = (
        education_results_override
        if education_results_override is not None
        else list(getattr(analysis, "education_results", []) or [])
    )
    experience_results = (
        experience_results_override
        if experience_results_override is not None
        else list(getattr(analysis, "experience_results", []) or [])
    )
    readiness_pct = (
        readiness_percentage_override
        if readiness_percentage_override is not None
        else analysis.readiness_percentage
    )
    status_val = status_override or analysis.status
    completed_at_val = (
        completed_at_override
        if completed_at_override is not None
        else analysis.completed_at
    )
    req_map = requirements_by_id or {}
    stu_map = student_skills_by_id or {}

    role_id_str = (
        (
            ind_prof.role_id
            or (str(ind_prof.candidate_role_id) if ind_prof.candidate_role_id else None)
            or (str(ind_prof.vacancy_id) if ind_prof.vacancy_id else None)
            or str(ind_prof.id)
        )
        if ind_prof
        else str(analysis.industry_profile_id)
    )
    role_name_str = (
        (ind_prof.primary_observed_title or role_id_str or "Target Industry Role")
        if ind_prof
        else "Target Industry Role"
    )

    total_assessable_weight = sum(
        (_as_float(sr.industry_weight) or 0.0)
        for sr in skill_results
        if sr.result_status != "UNASSESSED"
    )

    profile_type_str = str(getattr(ind_prof, "profile_type", "") or "").upper() or None
    extended_req_ids: set[str] = set()
    if selection_result is not None:
        extended_req_ids = {
            str(d.requirement_id)
            for d in getattr(selection_result, "decisions", []) or []
            if getattr(d, "scope", None) == "EXTENDED"
        }

    demand_weight_map: dict[str, float] = {}
    user_prof_map: dict[str, str | None] = {}
    skill_context_map: dict[str, dict[str, Any]] = {}
    for sr in skill_results:
        req_obj = req_map.get(str(sr.industry_requirement_id)) or getattr(
            sr, "industry_requirement", None
        )
        stu_obj = stu_map.get(str(sr.user_skill_profile_skill_id)) or getattr(
            sr, "user_skill_profile_skill", None
        )
        req_name = _skill_req_name(sr, req_obj)
        weight_val = _as_float(sr.industry_weight)
        if weight_val is not None:
            demand_weight_map[req_name] = weight_val
        u_prof = _skill_user_prof_label(sr, stu_obj)
        if req_obj is not None and getattr(req_obj, "skill_id", None):
            user_prof_map[str(req_obj.skill_id)] = u_prof
        skill_context_map[req_name] = {
            "user_prof": u_prof,
            "match_type": sr.match_type,
            "result_status": sr.result_status,
            "matched_skill_name": _skill_matched_name(sr, stu_obj),
            "importance": getattr(req_obj, "importance", None) if req_obj is not None else None,
            "proficiency_source": getattr(stu_obj, "proficiency_source", None) if stu_obj is not None else None,
            "evidence_confidence": _as_float(sr.evidence_confidence),
        }

    readiness_summary = build_readiness_summary(
        readiness_score=readiness_pct,
        skill_results=skill_results,
        role_name=role_name_str,
    )

    prov_map = match_provenance_by_req_id or {}
    skill_explanations = [
        build_skill_explanation(
            sr,
            total_assessable_weight,
            provenance=prov_map.get(str(sr.industry_requirement_id)),
            req_override=req_map.get(str(sr.industry_requirement_id)),
            stu_override=stu_map.get(str(sr.user_skill_profile_skill_id)),
            profile_type=profile_type_str,
            is_extended=str(sr.industry_requirement_id) in extended_req_ids,
        )
        for sr in sorted(
            skill_results,
            key=lambda s: _skill_req_name(s, req_map.get(str(s.industry_requirement_id))),
        )
    ]

    priority_explanations = [
        build_priority_explanation(
            ps,
            demand_weight_map,
            user_prof_map=user_prof_map,
            skill_context_map=skill_context_map,
            profile_type=profile_type_str,
        )
        for ps in sorted(priority_skills, key=lambda p: p.priority_rank)
    ]

    relationship_explanations = build_relationship_explanations(
        skill_results,
        requirements_by_id=req_map,
        student_skills_by_id=stu_map,
    )

    education_assessments = build_education_assessments(
        education_results,
        edu_reqs_by_id=edu_reqs_by_id,
        user_edus_by_id=user_edus_by_id,
    )
    experience_assessments = build_experience_assessments(
        experience_results,
        exp_reqs_by_id=exp_reqs_by_id,
        user_exps_by_id=user_exps_by_id,
        evidence_by_result_id=evidence_by_result_id,
    )

    selection_diagnostics_payload: dict[str, Any] | None = None
    extended_requirements_payload: list[dict[str, Any]] = []
    if selection_result is not None:
        selection_diagnostics_payload = {
            "policyVersion": selection_result.policy_version,
            "profileType": selection_result.profile_type,
            "demandThreshold": selection_result.demand_threshold,
            "maxCoreCount": selection_result.max_core_count,
            "minFallbackCount": selection_result.min_fallback_count,
            "originalRequirementCount": selection_result.original_requirement_count,
            "eligibleRequirementCount": selection_result.eligible_requirement_count,
            "selectedCoreCount": selection_result.selected_core_count,
            "extendedRequirementCount": selection_result.extended_requirement_count,
            "excludedInvalidCount": selection_result.excluded_invalid_count,
            "requirementDecisions": [
                {
                    "requirementId": d.requirement_id,
                    "skillId": d.skill_id,
                    "standardName": d.standard_name,
                    "demandWeight": d.demand_weight,
                    "demandFrequency": d.demand_frequency,
                    "skillType": d.skill_type,
                    "mappingStatus": d.mapping_status,
                    "requiredProficiencyLevel": d.required_proficiency_level,
                    "scope": d.scope,
                    "reason": d.reason,
                    "rank": d.rank,
                }
                for d in selection_result.decisions
            ],
        }
        extended_requirements_payload = [
            {
                "requirementId": d.requirement_id,
                "skillId": d.skill_id,
                "standardName": d.standard_name,
                "demandWeight": d.demand_weight,
                "demandFrequency": d.demand_frequency,
                "skillType": d.skill_type,
                "requiredProficiencyLevel": d.required_proficiency_level,
                "reason": d.reason,
                "rank": d.rank,
            }
            for d in selection_result.decisions
            if d.scope == "EXTENDED"
        ]

    questionnaire_summary_payload: dict[str, Any] | None = None
    if questionnaire_responses is not None:
        questionnaire_summary_payload = {
            "rubricVersion": "experience-exposure-v1.0",
            "selfReportedDisclaimer": (
                "Questionnaire responses reflect self-reported practical exposure, "
                "not independently verified assessments."
            ),
            "responseCount": len(questionnaire_responses),
            "responses": list(questionnaire_responses),
        }

    return AnalysisReportResponse(
        analysisId=str(analysis.analysis_id),
        user_id=str(analysis.user_id),
        roleId=role_id_str,
        roleName=role_name_str,
        status=status_val,
        startedAt=analysis.started_at,
        completedAt=completed_at_val,
        reportVersion="1.0",
        generatedAt=datetime.now(UTC),
        readinessSummary=readiness_summary,
        skillExplanations=skill_explanations,
        priorityExplanations=priority_explanations,
        relationshipExplanations=relationship_explanations,
        educationAssessments=education_assessments,
        experienceAssessments=experience_assessments,
        selectionDiagnostics=selection_diagnostics_payload,
        extendedRequirements=extended_requirements_payload,
        questionnaireSummary=questionnaire_summary_payload,
    )
