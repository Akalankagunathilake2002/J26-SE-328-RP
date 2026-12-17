"""Analysis-scoped snapshot retrieval for evidence-grounded RAG explanations."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import (
    Analysis,
    AnalysisExperienceResult,
    AnalysisSkillResult,
)
from app.models.profiles import (
    IndustryProfile,
    IndustryProfileRequirement,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.services.explanation_service import (
    build_priority_explanation,
    build_skill_explanation,
)
from app.services.presentation import (
    format_completion_status,
    format_duration_months,
    format_duration_years,
    format_education_explanation,
    format_experience_explanation,
    format_experience_type,
    resolve_qualification_name,
)

EXPLANATION_TYPES = frozenset(
    {
        "OVERALL",
        "SKILL",
        "PRIORITY",
        "EDUCATION",
        "EXPERIENCE",
        "EXTENDED_ROLE",
        "VACANCY",
    }
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_untrusted_text(value: str | None, max_len: int = 320) -> str:
    """Strip control characters and bound untrusted text length for safe prompt context."""
    if not value:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub(" ", str(value)).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


class RagRetrievalError(ValueError):
    """Base error for analysis-scoped RAG retrieval failures."""


class RagAnalysisNotFoundError(RagRetrievalError):
    pass


class RagAnalysisNotCompletedError(RagRetrievalError):
    pass


class RagTargetNotFoundError(RagRetrievalError):
    pass


class RagExplanationNotFoundError(RagRetrievalError):
    pass


@dataclass(frozen=True)
class RetrievedRagContext:
    analysis_id: uuid.UUID
    user_id: uuid.UUID
    explanation_type: str
    target_id: str | None
    profile_type: str
    authoritative_facts: dict[str, Any]
    evidence_items: list[dict[str, Any]]
    allowed_source_ids: frozenset[str]
    insufficient_evidence: bool
    limitations: list[str]
    fallback_summary: str
    fallback_explanation: str
    fallback_next_steps: list[str]


async def load_analysis_snapshot_for_rag(
    session: AsyncSession,
    analysis_id: uuid.UUID,
) -> Analysis:
    """Load completed analysis and its immutable snapshot children without touching C01/C02."""
    stmt = (
        select(Analysis)
        .where(Analysis.analysis_id == analysis_id)
        .options(
            selectinload(Analysis.user_skill_profile).selectinload(UserSkillProfile.skills).selectinload(UserSkillProfileSkill.evidence),
            selectinload(Analysis.user_skill_profile).selectinload(UserSkillProfile.education_records),
            selectinload(Analysis.user_skill_profile).selectinload(UserSkillProfile.experience_records),
            selectinload(Analysis.industry_profile).selectinload(IndustryProfile.requirements).selectinload(IndustryProfileRequirement.sample_evidence),
            selectinload(Analysis.industry_profile).selectinload(IndustryProfile.education_requirements),
            selectinload(Analysis.industry_profile).selectinload(IndustryProfile.experience_requirements),
            selectinload(Analysis.skill_results).selectinload(AnalysisSkillResult.industry_requirement),
            selectinload(Analysis.skill_results).selectinload(AnalysisSkillResult.user_skill_profile_skill),
            selectinload(Analysis.priority_skills),
            selectinload(Analysis.education_results),
            selectinload(Analysis.experience_results).selectinload(AnalysisExperienceResult.evidence),
            selectinload(Analysis.reports),
        )
    )
    analysis = (await session.execute(stmt)).scalar_one_or_none()
    if analysis is None:
        raise RagAnalysisNotFoundError(f"Analysis '{analysis_id}' not found.")
    return analysis


def _extract_explanation_report_payload(analysis: Analysis) -> dict[str, Any]:
    for rep in getattr(analysis, "reports", []) or []:
        if (
            rep.report_type == "EXPLANATION"
            and rep.report_version == "explanation_v1.2"
            and isinstance(rep.report_payload, dict)
        ):
            return rep.report_payload
    for rep in getattr(analysis, "reports", []) or []:
        if (
            rep.report_type == "EXPLANATION"
            and not str(getattr(rep, "report_version", "") or "").startswith("rag:")
            and isinstance(rep.report_payload, dict)
        ):
            return rep.report_payload
    return {}


def retrieve_grounded_context(
    analysis: Analysis,
    *,
    explanation_type: str,
    target_id: str | None = None,
) -> RetrievedRagContext:
    """Retrieve strictly analysis-scoped evidence and deterministic facts from the snapshot."""
    if analysis.status != "COMPLETED":
        raise RagAnalysisNotCompletedError(
            f"Explanations are only available for COMPLETED analyses (current status: {analysis.status})."
        )

    norm_type = (explanation_type or "OVERALL").strip().upper()
    if norm_type not in EXPLANATION_TYPES:
        raise RagRetrievalError(f"Unsupported explanation_type '{explanation_type}'.")

    ind_prof = analysis.industry_profile
    stu_prof = analysis.user_skill_profile
    profile_type = ind_prof.profile_type if ind_prof is not None else "ROLE"
    report_payload = _extract_explanation_report_payload(analysis)
    extended_reqs = list(report_payload.get("extendedRequirements") or [])
    extended_req_ids = {str(e.get("requirementId")) for e in extended_reqs if e.get("requirementId")}
    questionnaire_summary = report_payload.get("questionnaireSummary")
    selection_diag = report_payload.get("selectionDiagnostics")

    if norm_type == "VACANCY" and profile_type != "VACANCY":
        raise RagRetrievalError("VACANCY explanation is only valid for VACANCY analyses.")
    if norm_type == "EXTENDED_ROLE" and profile_type != "ROLE":
        raise RagRetrievalError("EXTENDED_ROLE explanation is only valid for ROLE analyses.")

    allowed_ids: set[str] = {str(analysis.analysis_id)}
    evidence_items: list[dict[str, Any]] = []
    limitations: list[str] = []

    req_by_id = {str(r.id): r for r in (ind_prof.requirements if ind_prof else [])}
    stu_skill_by_id = {str(s.id): s for s in (stu_prof.skills if stu_prof else [])}
    edu_req_by_id = {str(e.id): e for e in (ind_prof.education_requirements if ind_prof else [])}
    stu_edu_by_id = {str(e.id): e for e in (stu_prof.education_records if stu_prof else [])}
    exp_req_by_id = {str(x.id): x for x in (ind_prof.experience_requirements if ind_prof else [])}
    stu_exp_by_id = {str(x.id): x for x in (stu_prof.experience_records if stu_prof else [])}

    readiness_pct = float(analysis.readiness_percentage) if analysis.readiness_percentage is not None else None
    facts: dict[str, Any] = {
        "analysis_id": str(analysis.analysis_id),
        "profile_type": profile_type,
        "role_name": ind_prof.primary_observed_title if ind_prof else "Target Role",
        "role_id": ind_prof.role_id if ind_prof else None,
        "career_level": ind_prof.career_level if ind_prof else None,
        "readiness_percentage": readiness_pct,
    }

    if norm_type in ("OVERALL", "VACANCY"):
        core_srs = [
            sr for sr in analysis.skill_results
            if str(sr.industry_requirement_id) not in extended_req_ids
        ]
        matched_cnt = sum(1 for sr in core_srs if sr.result_status == "MATCHED")
        partial_cnt = sum(1 for sr in core_srs if sr.result_status == "PARTIALLY_COVERED")
        missing_cnt = sum(1 for sr in core_srs if sr.result_status == "MISSING")
        unassessed_cnt = sum(1 for sr in core_srs if sr.result_status == "UNASSESSED")
        facts.update(
            {
                "matched_count": matched_cnt,
                "partially_covered_count": partial_cnt,
                "missing_count": missing_cnt,
                "unassessed_count": unassessed_cnt,
                "extended_requirements_count": len(extended_reqs),
                "selection_policy": selection_diag.get("policyVersion") if isinstance(selection_diag, dict) else None,
            }
        )
        for sr in sorted(core_srs, key=lambda s: float(s.industry_weight), reverse=True)[:12]:
            req = req_by_id.get(str(sr.industry_requirement_id))
            stu_sk = stu_skill_by_id.get(str(sr.user_skill_profile_skill_id)) if sr.user_skill_profile_skill_id else None
            allowed_ids.add(str(sr.id))
            allowed_ids.add(str(sr.industry_requirement_id))
            if req and req.skill_id:
                allowed_ids.add(req.skill_id)
            if stu_sk:
                allowed_ids.add(str(stu_sk.id))
            evidence_items.append(
                {
                    "source_id": str(sr.id),
                    "source_type": "analysis_skill_result",
                    "provenance": stu_sk.proficiency_source if stu_sk and stu_sk.proficiency_source else "DETERMINISTIC_SNAPSHOT",
                    "skill_name": req.standard_name if req else "Unknown",
                    "result_status": sr.result_status,
                    "match_type": sr.match_type,
                    "demand_weight": float(sr.industry_weight),
                    "importance": req.importance if req else None,
                    "evidence_confidence": float(sr.evidence_confidence) if sr.evidence_confidence is not None else None,
                }
            )
        if not evidence_items:
            limitations.append("No core skill results were found in the snapshot.")
        fallback_summary = (
            f"Overall readiness is {readiness_pct:.2f}% for {facts['role_name']} ({profile_type})."
            if readiness_pct is not None
            else f"Overall readiness score is unavailable for {facts['role_name']}."
        )
        fallback_explanation = (
            f"Evaluated {len(core_srs)} target requirement(s): {matched_cnt} matched, "
            f"{partial_cnt} partially covered, {missing_cnt} missing, and {unassessed_cnt} unassessed."
            + (
                f" {len(extended_reqs)} extended ROLE requirement(s) were excluded from scoring."
                if profile_type == "ROLE" and extended_reqs
                else ""
            )
        )
        fallback_next_steps = [
            f"Focus first on top priority skill '{p.skill_name}'."
            for p in sorted(analysis.priority_skills, key=lambda x: x.priority_rank)[:3]
        ]

    elif norm_type == "SKILL":
        if not target_id:
            raise RagTargetNotFoundError("target_id is required for SKILL explanation.")
        cleaned = target_id.strip()
        if cleaned in extended_req_ids:
            raise RagRetrievalError(
                "Requested requirement is an extended ROLE skill; use explanation_type='EXTENDED_ROLE'."
            )
        matched_sr = next(
            (
                sr for sr in analysis.skill_results
                if str(sr.industry_requirement_id) == cleaned
                or str(sr.id) == cleaned
                or (req_by_id.get(str(sr.industry_requirement_id)) and req_by_id[str(sr.industry_requirement_id)].skill_id == cleaned)
            ),
            None,
        )
        if matched_sr is None:
            cleaned_lower = cleaned.lower()
            matched_sr = next(
                (
                    sr for sr in analysis.skill_results
                    if str(sr.industry_requirement_id) not in extended_req_ids
                    and req_by_id.get(str(sr.industry_requirement_id))
                    and (req_by_id[str(sr.industry_requirement_id)].standard_name or "").strip().lower() == cleaned_lower
                ),
                None,
            )
        if matched_sr is None:
            raise RagTargetNotFoundError(f"Skill or requirement '{target_id}' is not part of this analysis.")
        if str(matched_sr.industry_requirement_id) in extended_req_ids:
            raise RagRetrievalError(
                "Requested requirement is an extended ROLE skill; use explanation_type='EXTENDED_ROLE'."
            )
        req = req_by_id.get(str(matched_sr.industry_requirement_id))
        stu_sk = stu_skill_by_id.get(str(matched_sr.user_skill_profile_skill_id)) if matched_sr.user_skill_profile_skill_id else None
        allowed_ids.update({str(matched_sr.id), str(matched_sr.industry_requirement_id)})
        if req and req.skill_id:
            allowed_ids.add(req.skill_id)
        facts.update(
            {
                "skill_name": req.standard_name if req else cleaned,
                "result_status": matched_sr.result_status,
                "match_type": matched_sr.match_type,
                "demand_weight": float(matched_sr.industry_weight),
                "required_proficiency_score": float(matched_sr.required_proficiency_score) if matched_sr.required_proficiency_score is not None else None,
                "user_proficiency_score": float(matched_sr.user_proficiency_score) if matched_sr.user_proficiency_score is not None else None,
                "evidence_confidence": float(matched_sr.evidence_confidence) if matched_sr.evidence_confidence is not None else None,
                "gap": float(matched_sr.gap) if matched_sr.gap is not None else None,
            }
        )
        evidence_items.append(
            {
                "source_id": str(matched_sr.id),
                "source_type": "analysis_skill_result",
                "provenance": "DETERMINISTIC_SNAPSHOT",
                "result_status": matched_sr.result_status,
                "match_type": matched_sr.match_type,
            }
        )
        if stu_sk:
            allowed_ids.add(str(stu_sk.id))
            for ev in list(stu_sk.evidence or [])[:3]:
                allowed_ids.add(str(ev.id))
                evidence_items.append(
                    {
                        "source_id": str(ev.id),
                        "source_type": "student_skill_evidence",
                        "provenance": stu_sk.proficiency_source or ev.source_type,
                        "verified": bool(ev.verified),
                        "excerpt": sanitize_untrusted_text(ev.excerpt),
                    }
                )
        else:
            limitations.append("No matching student skill record was found in the snapshot.")
        if req:
            for ev in list(req.sample_evidence or [])[:3]:
                allowed_ids.add(str(ev.id))
                evidence_items.append(
                    {
                        "source_id": str(ev.id),
                        "source_type": "industry_requirement_evidence",
                        "provenance": "C01_JOB_AD_EXCERPT",
                        "excerpt": sanitize_untrusted_text(ev.text_excerpt),
                    }
                )
        total_assessable_w = sum(
            float(sr_item.industry_weight or 0.0)
            for sr_item in analysis.skill_results
            if sr_item.result_status != "UNASSESSED"
        )
        skill_expl_out = build_skill_explanation(
            matched_sr,
            total_assessable_w,
            req_override=req,
            stu_override=stu_sk,
            profile_type=profile_type,
            is_extended=str(matched_sr.industry_requirement_id) in extended_req_ids,
        )
        fallback_summary = (
            f"{facts['skill_name']}: {skill_expl_out.resultStatus.replace('_', ' ').title()} "
            f"(weight {facts['demand_weight']:.2f})."
        )
        fallback_explanation = f"{skill_expl_out.explanation} {skill_expl_out.contributionExplanation}"
        fallback_next_steps = (
            [
                f"Add project or assessment evidence for {facts['skill_name']} to close the {facts['gap']:.2f} capability gap."
                if matched_sr.result_status in ("MISSING", "DEFICIENT")
                else f"Strengthen direct verified work in {facts['skill_name']} to turn partial coverage into a full match."
            ]
            if matched_sr.result_status in ("MISSING", "PARTIALLY_COVERED", "DEFICIENT") and facts["gap"]
            else []
        )

    elif norm_type == "PRIORITY":
        if not target_id:
            raise RagTargetNotFoundError("target_id is required for PRIORITY explanation.")
        cleaned = target_id.strip()
        prio = next(
            (p for p in analysis.priority_skills if p.skill_id == cleaned or str(p.id) == cleaned),
            None,
        )
        if prio is None:
            raise RagTargetNotFoundError(f"Priority skill '{target_id}' is not part of this analysis.")
        allowed_ids.update({str(prio.id), prio.skill_id})
        facts.update(
            {
                "skill_id": prio.skill_id,
                "skill_name": prio.skill_name,
                "priority_rank": prio.priority_rank,
                "learning_priority": float(prio.learning_priority),
                "gap": float(prio.gap),
                "required_proficiency_level": prio.required_proficiency_level,
            }
        )
        evidence_items.append(
            {
                "source_id": str(prio.id),
                "source_type": "analysis_priority_skill",
                "provenance": "DETERMINISTIC_PRIORITY_RANKING",
                "priority_rank": prio.priority_rank,
                "learning_priority": float(prio.learning_priority),
                "gap": float(prio.gap),
            }
        )
        demand_map = {
            (req_by_id[str(s.industry_requirement_id)].standard_name if str(s.industry_requirement_id) in req_by_id else prio.skill_name): float(s.industry_weight)
            for s in analysis.skill_results
        }
        ctx_map: dict[str, dict[str, Any]] = {}
        for s in analysis.skill_results:
            r_obj = req_by_id.get(str(s.industry_requirement_id))
            st_obj = stu_skill_by_id.get(str(s.user_skill_profile_skill_id)) if s.user_skill_profile_skill_id else None
            if r_obj and r_obj.standard_name == prio.skill_name:
                ctx_map[prio.skill_name] = {
                    "user_prof": st_obj.proficiency_level if st_obj else None,
                    "match_type": s.match_type,
                    "result_status": s.result_status,
                    "matched_skill_name": st_obj.standard_name if st_obj else None,
                    "importance": r_obj.importance,
                    "proficiency_source": st_obj.proficiency_source if st_obj else None,
                    "evidence_confidence": float(s.evidence_confidence) if s.evidence_confidence is not None else None,
                }
        prio_out = build_priority_explanation(
            prio,
            demand_map,
            skill_context_map=ctx_map,
            profile_type=profile_type,
        )
        fallback_summary = f"{prio.skill_name} is ranked priority #{prio.priority_rank} for {facts['role_name']}."
        fallback_explanation = prio_out.explanation
        fallback_next_steps = [
            f"Build observable, evidence-backed practice in {prio.skill_name} aligned to {facts['role_name']}."
        ]

    elif norm_type == "EDUCATION":
        if not analysis.education_results:
            limitations.append("No education requirements were specified for this target.")
        education_fallbacks: list[str] = []
        for er in analysis.education_results:
            if target_id and str(er.id) != target_id and str(er.education_requirement_id) != target_id:
                continue
            allowed_ids.update({str(er.id), str(er.education_requirement_id)})
            edu_req = edu_req_by_id.get(str(er.education_requirement_id))
            stu_edu = stu_edu_by_id.get(str(er.matched_user_education_id)) if er.matched_user_education_id else None
            if stu_edu:
                allowed_ids.add(str(stu_edu.id))
            req_level_raw = edu_req.qualification_level if edu_req else None
            stu_level_raw = stu_edu.qualification_level if stu_edu else None
            req_name = resolve_qualification_name(req_level_raw)
            stu_name = resolve_qualification_name(stu_level_raw)
            stu_comp_label = format_completion_status(stu_edu.completion_status if stu_edu else None)
            readable_note = format_education_explanation(
                assessment_status=er.assessment_status,
                required_qualification_level=req_level_raw,
                accepted_fields=list(edu_req.accepted_fields or []) if edu_req else [],
                completion_requirement=edu_req.completion_requirement if edu_req else "COMPLETED",
                student_qualification_level=stu_level_raw,
                student_field_of_study=stu_edu.field_of_study if stu_edu else None,
                student_completion_status=stu_edu.completion_status if stu_edu else None,
                qualification_match=er.qualification_match,
                field_match=er.field_match,
                completion_match=er.completion_match,
                outcome_detail=getattr(er, "outcome_detail", None),
            )
            education_fallbacks.append(readable_note)
            evidence_items.append(
                {
                    "source_id": str(er.id),
                    "source_type": "analysis_education_result",
                    "provenance": "DETERMINISTIC_EDUCATION_COMPARISON",
                    "assessment_status": er.assessment_status,
                    "required_qualification": req_name,
                    "required_completion": format_completion_status(edu_req.completion_requirement if edu_req else None),
                    "accepted_fields": list(edu_req.accepted_fields or []) if edu_req else [],
                    "student_qualification": stu_name if stu_edu else None,
                    "student_field_of_study": stu_edu.field_of_study if stu_edu else None,
                    "student_completion": stu_comp_label,
                    "qualification_match": er.qualification_match,
                    "field_match": er.field_match,
                    "completion_match": er.completion_match,
                    "excerpt": sanitize_untrusted_text(readable_note),
                }
            )
        if target_id and not evidence_items:
            raise RagTargetNotFoundError(f"Education result '{target_id}' not found in this analysis.")
        fallback_summary = "Education requirements are evaluated separately from technical skill readiness."
        fallback_explanation = (
            " ".join(education_fallbacks)
            if education_fallbacks
            else "No education requirements were specified for this target."
        )
        fallback_next_steps = []

    elif norm_type == "EXPERIENCE":
        if not analysis.experience_results:
            limitations.append("No experience requirements were specified for this target.")
        experience_fallbacks: list[str] = []
        for xr in analysis.experience_results:
            if target_id and str(xr.id) != target_id and str(xr.experience_requirement_id) != target_id:
                continue
            allowed_ids.update({str(xr.id), str(xr.experience_requirement_id)})
            exp_req = exp_req_by_id.get(str(xr.experience_requirement_id))
            min_years = float(exp_req.minimum_years) if exp_req and exp_req.minimum_years is not None else None
            readable_note = format_experience_explanation(
                assessment_status=xr.assessment_status,
                required_months=xr.required_months,
                minimum_years=min_years,
                qualifying_months=xr.qualifying_months,
                has_evidence=len(list(xr.evidence or [])) > 0,
                relevant_experience_required=exp_req.relevant_experience_required if exp_req else None,
            )
            experience_fallbacks.append(readable_note)
            evidence_items.append(
                {
                    "source_id": str(xr.id),
                    "source_type": "analysis_experience_result",
                    "provenance": "DETERMINISTIC_EXPERIENCE_COMPARISON",
                    "assessment_status": xr.assessment_status,
                    "required_duration": format_duration_months(xr.required_months) or format_duration_years(min_years),
                    "qualifying_duration": format_duration_months(xr.qualifying_months),
                    "relevant_experience_required": exp_req.relevant_experience_required if exp_req else None,
                    "excerpt": sanitize_untrusted_text(readable_note),
                }
            )
            for ev in xr.evidence:
                allowed_ids.add(str(ev.id))
                stu_exp = stu_exp_by_id.get(str(ev.user_experience_id))
                evidence_items.append(
                    {
                        "source_id": str(ev.id),
                        "source_type": "analysis_experience_evidence",
                        "provenance": "C02_EXPERIENCE_RECORD",
                        "position": sanitize_untrusted_text(stu_exp.position if stu_exp else None, 120),
                        "experience_type": format_experience_type(stu_exp.experience_type if stu_exp else None),
                        "counted_duration": format_duration_months(ev.counted_months),
                        "is_excluded": ev.is_excluded,
                        "exclusion_reason": sanitize_untrusted_text(ev.exclusion_reason, 200),
                    }
                )
        if target_id and not evidence_items:
            raise RagTargetNotFoundError(f"Experience result '{target_id}' not found in this analysis.")
        fallback_summary = "Experience requirements are evaluated separately from technical skill readiness."
        fallback_explanation = (
            " ".join(experience_fallbacks)
            if experience_fallbacks
            else "No experience requirements were specified for this target."
        )
        fallback_next_steps = []

    else:  # EXTENDED_ROLE
        if not target_id:
            raise RagTargetNotFoundError("target_id is required for EXTENDED_ROLE explanation.")
        cleaned = target_id.strip()
        ext = next(
            (e for e in extended_reqs if str(e.get("requirementId")) == cleaned or str(e.get("skillId")) == cleaned),
            None,
        )
        if ext is None:
            raise RagTargetNotFoundError(f"Extended ROLE requirement '{target_id}' not found in this analysis.")
        if ext.get("requirementId"):
            allowed_ids.add(str(ext["requirementId"]))
        if ext.get("skillId"):
            allowed_ids.add(str(ext["skillId"]))
        facts.update(
            {
                "extended_skill_name": ext.get("standardName"),
                "demand_weight": ext.get("demandWeight"),
                "scored": False,
                "label": "Additional industry requirement — not included in the primary readiness score.",
            }
        )
        evidence_items.append(
            {
                "source_id": str(ext.get("requirementId") or ext.get("skillId")),
                "source_type": "extended_role_requirement",
                "provenance": "PHASE2_ROLE_CORE_SELECTION",
                "skill_name": ext.get("standardName"),
                "reason": ext.get("reason"),
                "label": "Additional industry requirement — not included in the primary readiness score.",
            }
        )
        fallback_summary = (
            f"{ext.get('standardName')}: Additional industry requirement — not included in the primary readiness score."
        )
        fallback_explanation = (
            f"This lower-demand requirement (weight {ext.get('demandWeight')}) was retained as supplementary context "
            "and excluded from primary scoring."
        )
        fallback_next_steps = []

    if questionnaire_summary and isinstance(questionnaire_summary, dict):
        facts["self_reported_questionnaire_count"] = questionnaire_summary.get("responseCount", 0)

    return RetrievedRagContext(
        analysis_id=analysis.analysis_id,
        user_id=analysis.user_id,
        explanation_type=norm_type,
        target_id=target_id,
        profile_type=profile_type,
        authoritative_facts=facts,
        evidence_items=evidence_items,
        allowed_source_ids=frozenset(allowed_ids),
        insufficient_evidence=len(evidence_items) == 0,
        limitations=limitations,
        fallback_summary=fallback_summary,
        fallback_explanation=fallback_explanation,
        fallback_next_steps=fallback_next_steps,
    )
