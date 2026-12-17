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
) -> SkillExplanationOut:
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

    if is_unassessed or total_assessable_weight <= 0.0:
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

    req_name = _skill_req_name(sr, req_override)
    req_prof = _skill_req_prof_label(sr, req_override)
    matched_name = _skill_matched_name(sr, stu_override)
    user_prof = _skill_user_prof_label(sr, stu_override)
    matched_via_alias = _is_alias_exact_match(
        sr, provenance, req_override=req_override, stu_override=stu_override
    )

    if is_unassessed:
        match_expl = (
            f"Skill requirement '{req_name}' is UNASSESSED because required proficiency, "
            f"student proficiency assessment, or canonical taxonomy mapping is unavailable. "
            f"It is excluded from readiness scoring and learning priorities."
        )
    elif sr.result_status == "MISSING" or sr.match_type == "NONE":
        match_expl = (
            f"No demonstrated skill found matching required skill '{req_name}' "
            f"(Required: {req_prof or 'UNSPECIFIED'}). Leaves a full capability gap of {gap_val:.2f}."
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
            conf_str = (
                f"{evidence_conf * 100:.0f}% evidence confidence"
                if evidence_conf is not None
                else "unspecified evidence confidence"
            )
            match_expl = (
                f"{match_prefix} for '{req_name}'. Evaluated in coverage-based mode "
                f"(Required: {req_prof or 'UNSPECIFIED'}, Demonstrated: {user_prof or 'NOT_ASSESSED'}) "
                f"with {conf_str}, resulting in {satisfaction * 100:.0f}% readiness satisfaction."
            )
        elif is_fully_satisfied:
            match_expl = (
                f"{match_prefix} for '{req_name}'. Demonstrated proficiency "
                f"({user_prof or 'UNSPECIFIED'}) meets or exceeds required proficiency "
                f"({req_prof or 'UNSPECIFIED'}) with full coverage credit (1.00)."
            )
        elif gap_raw is not None and gap_raw <= 1e-6:
            conf_str = (
                f" with {evidence_conf * 100:.0f}% evidence confidence"
                if evidence_conf is not None
                else " with unavailable evidence confidence (conservative 0% factor)"
            )
            match_expl = (
                f"{match_prefix} for '{req_name}'. Demonstrated proficiency "
                f"({user_prof or 'UNSPECIFIED'}) meets required proficiency ({req_prof or 'UNSPECIFIED'}) "
                f"with full coverage credit (1.00){conf_str}, resulting in {satisfaction * 100:.0f}% readiness satisfaction."
            )
        else:
            match_expl = (
                f"{match_prefix} for '{req_name}'. Demonstrated proficiency "
                f"({user_prof or 'None'}) leaves a capability gap of {gap_val:.2f} "
                f"against required proficiency ({req_prof or 'UNSPECIFIED'})."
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
            conf_str = (
                f" and {evidence_conf * 100:.0f}% evidence confidence"
                if evidence_conf is not None
                else " and unavailable evidence confidence (conservative 0% factor)"
            )
            match_expl = (
                f"Matched via verified semantic relationship {rel_label} from demonstrated skill "
                f"'{matched_label}' in coverage-based mode ({coverage_coeff * 100:.0f}% coverage credit"
                f"{conf_str}; Required: {req_prof or 'UNSPECIFIED'}, Demonstrated: {user_prof or 'NOT_ASSESSED'}), "
                f"resulting in {satisfaction * 100:.0f}% readiness satisfaction and capability gap {gap_val:.2f}."
            )
        elif is_fully_satisfied:
            match_expl = (
                f"Satisfied via verified semantic relationship {rel_label} from demonstrated skill "
                f"'{matched_label}'. Full coverage credit ({coverage_coeff:.2f}) achieved "
                f"against required proficiency ({req_prof or 'UNSPECIFIED'})."
            )
        elif gap_raw is not None and gap_raw <= 1e-6:
            conf_str = (
                f" with {evidence_conf * 100:.0f}% evidence confidence"
                if evidence_conf is not None
                else " with unavailable evidence confidence (conservative 0% factor)"
            )
            match_expl = (
                f"Matched via verified semantic relationship {rel_label} from demonstrated skill "
                f"'{matched_label}' with {coverage_coeff * 100:.0f}% coverage credit{conf_str}, "
                f"resulting in {satisfaction * 100:.0f}% readiness satisfaction."
            )
        else:
            match_expl = (
                f"Matched via verified semantic relationship {rel_label} from demonstrated skill "
                f"'{matched_label}' with {coverage_coeff * 100:.0f}% coverage credit. "
                f"Demonstrated proficiency ({user_prof or 'None'}) leaves a capability gap of "
                f"{gap_val:.2f} against required proficiency ({req_prof or 'UNSPECIFIED'})."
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


# Build deterministic learning priority explanation grounded in gap and demand weight
def build_priority_explanation(
    ps: AnalysisPrioritySkill,
    demand_weight_map: dict[str, float],
    user_prof_map: dict[str, str | None] | None = None,
) -> PriorityExplanationOut:
    demand_weight = demand_weight_map.get(ps.skill_name)
    lp_val = _as_float(ps.learning_priority) or 0.0
    gap_val = _as_float(ps.gap) or 0.0
    user_prof = (user_prof_map or {}).get(ps.skill_id)
    user_prof_str = user_prof if user_prof else "None"
    req_prof_str = ps.required_proficiency_level or "UNSPECIFIED"

    if demand_weight is not None:
        expl = (
            f"Ranked #{ps.priority_rank} learning priority with score {lp_val:.4f}. "
            f"Driven by a capability gap of {gap_val:.2f} (Required: {req_prof_str}, "
            f"Demonstrated: {user_prof_str}) and an industry demand weight of {demand_weight:.2f}."
        )
    else:
        expl = (
            f"Ranked #{ps.priority_rank} learning priority with score {lp_val:.4f}. "
            f"Driven by a capability gap of {gap_val:.2f} (Required: {req_prof_str}, "
            f"Demonstrated: {user_prof_str})."
        )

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

    demand_weight_map: dict[str, float] = {}
    user_prof_map: dict[str, str | None] = {}
    for sr in skill_results:
        req_obj = req_map.get(str(sr.industry_requirement_id)) or getattr(
            sr, "industry_requirement", None
        )
        stu_obj = stu_map.get(str(sr.user_skill_profile_skill_id))
        req_name = _skill_req_name(sr, req_obj)
        weight_val = _as_float(sr.industry_weight)
        if weight_val is not None:
            demand_weight_map[req_name] = weight_val
        if req_obj is not None and getattr(req_obj, "skill_id", None):
            user_prof_map[str(req_obj.skill_id)] = _skill_user_prof_label(sr, stu_obj)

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
        )
        for sr in sorted(
            skill_results,
            key=lambda s: _skill_req_name(s, req_map.get(str(s.industry_requirement_id))),
        )
    ]

    priority_explanations = [
        build_priority_explanation(ps, demand_weight_map, user_prof_map=user_prof_map)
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
