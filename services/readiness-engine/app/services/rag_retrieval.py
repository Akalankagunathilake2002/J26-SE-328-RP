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
from app.services.presentation import (
    format_completion_status,
    format_duration_months,
    format_duration_years,
    format_education_explanation,
    format_experience_explanation,
    format_experience_type,
    format_skill_proficiency,
    format_student_priority_explanation,
    format_student_provenance,
    format_student_skill_explanation,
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


def _join_natural_names(names: list[str]) -> str:
    cleaned = [n.strip() for n in names if n and n.strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} and {cleaned[1]}"
    return ", ".join(cleaned[:-1]) + f", and {cleaned[-1]}"


def _build_priority_step(
    *,
    skill_name: str,
    result_status: str,
    match_type: str,
    matched_skill_name: str | None,
    req_prof: str | None,
    user_prof: str | None,
    prof_source: str | None,
    target_role: str,
) -> str:
    req_label = format_skill_proficiency(req_prof)
    user_label = format_skill_proficiency(user_prof)
    norm_status = result_status.upper()
    norm_match = match_type.upper()
    norm_source = (prof_source or "").upper()

    if norm_status in ("PARTIALLY_COVERED", "DEFICIENT") and norm_match in ("EQUIVALENT", "PARTIAL_RELATIONSHIP"):
        related = f" alongside your background in {matched_skill_name}" if matched_skill_name else ""
        return f"Build a small hands-on exercise directly using {skill_name}{related} so it counts as direct experience."
    if user_label and req_label and user_label != req_label:
        return f"Practice intermediate-to-{req_label.lower()} tasks in {skill_name} to bridge from your current {user_label} level for {target_role}."
    if norm_source == "SELF_REPORTED":
        return f"Add a project link, coursework example, or assessment for {skill_name} to turn self-reported exposure into stronger proof."
    if req_label:
        return f"Complete a guided project or practical exercise in {skill_name} reaching the {req_label} expectation."
    return f"Gain practical exposure in {skill_name} through a small real-world task or portfolio project and record it in your profile."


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
        "profile_type": profile_type,
        "role_name": ind_prof.primary_observed_title if ind_prof else "Target Role",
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
        matched_names: list[str] = []
        partial_names: list[str] = []
        assessed_skill_ids: set[str] = set()
        assessed_skill_names: set[str] = set()
        skill_ctx_by_name: dict[str, dict[str, Any]] = {}

        for sr in sorted(core_srs, key=lambda s: float(s.industry_weight), reverse=True):
            req = req_by_id.get(str(sr.industry_requirement_id))
            stu_sk = stu_skill_by_id.get(str(sr.user_skill_profile_skill_id)) if sr.user_skill_profile_skill_id else None
            skill_name = (req.standard_name if req else None) or "Skill requirement"
            if sr.result_status != "UNASSESSED":
                if req and req.skill_id:
                    assessed_skill_ids.add(str(req.skill_id))
                assessed_skill_names.add(skill_name.strip().lower())
            if sr.result_status == "MATCHED" and len(matched_names) < 4:
                matched_names.append(skill_name)
            elif sr.result_status in ("PARTIALLY_COVERED", "DEFICIENT") and len(partial_names) < 3:
                partial_names.append(skill_name)

            skill_ctx_by_name[skill_name.strip().lower()] = {
                "result_status": sr.result_status,
                "match_type": sr.match_type,
                "matched_skill_name": stu_sk.standard_name if stu_sk else None,
                "req_prof": req.required_proficiency_level if req else None,
                "user_prof": stu_sk.proficiency_level if stu_sk else None,
                "prof_source": stu_sk.proficiency_source if stu_sk else None,
            }

            if sr.result_status != "UNASSESSED":
                # Allow citing every assessed core requirement across the 25-skill core cap
                allowed_ids.add(str(sr.id))
                allowed_ids.add(str(sr.industry_requirement_id))
                if req and req.skill_id:
                    allowed_ids.add(req.skill_id)
                if stu_sk:
                    allowed_ids.add(str(stu_sk.id))
                if len(evidence_items) < 25:
                    raw_prov = (
                        stu_sk.proficiency_source
                        if stu_sk and stu_sk.proficiency_source
                        else "DETERMINISTIC_SNAPSHOT"
                    )
                    evidence_items.append(
                        {
                            "source_id": str(sr.id),
                            "source_type": "analysis_skill_result",
                            "provenance": raw_prov,
                            "provenance_description": format_student_provenance(
                                raw_prov,
                                result_status=sr.result_status,
                                confidence=float(sr.evidence_confidence) if sr.evidence_confidence is not None else None,
                            ),
                            "skill_name": skill_name,
                            "result_status": sr.result_status,
                            "match_type": sr.match_type,
                            "demand_weight": float(sr.industry_weight),
                            "importance": req.importance if req else None,
                            "evidence_confidence": float(sr.evidence_confidence) if sr.evidence_confidence is not None else None,
                        }
                    )

        if not evidence_items:
            limitations.append("No assessable core skill records were found in this analysis.")
        if unassessed_cnt > 0:
            limitations.append(
                f"{unassessed_cnt} requirement(s) could not be reliably compared with currently available information and were excluded from your score."
            )

        # Keep priority recommendations strictly scoped to assessed core gaps (never unassessed or extended)
        filtered_priorities: list[Any] = []
        seen_prio_names: set[str] = set()
        for p in sorted(analysis.priority_skills, key=lambda x: x.priority_rank):
            p_key = (p.skill_name or "").strip().lower()
            if not p_key or p_key in seen_prio_names:
                continue
            if assessed_skill_ids and p.skill_id not in assessed_skill_ids and p_key not in assessed_skill_names:
                continue
            seen_prio_names.add(p_key)
            filtered_priorities.append(p)

        for p in filtered_priorities[:5]:
            allowed_ids.update({str(p.id), p.skill_id})
            evidence_items.append(
                {
                    "source_id": str(p.id),
                    "source_type": "analysis_priority_skill",
                    "provenance": "DETERMINISTIC_SNAPSHOT",
                    "provenance_description": "Priority rank recorded in your saved snapshot",
                    "skill_name": p.skill_name,
                    "priority_rank": p.priority_rank,
                }
            )

        # Include compact education and experience snapshot outcomes so OVERALL truly reflects all dimensions
        overall_edu_notes: list[str] = []
        for er in list(analysis.education_results or [])[:3]:
            allowed_ids.update({str(er.id), str(er.education_requirement_id)})
            edu_req = edu_req_by_id.get(str(er.education_requirement_id))
            stu_edu = stu_edu_by_id.get(str(er.matched_user_education_id)) if er.matched_user_education_id else None
            if stu_edu:
                allowed_ids.add(str(stu_edu.id))
            readable_edu = format_education_explanation(
                assessment_status=er.assessment_status,
                required_qualification_level=edu_req.qualification_level if edu_req else None,
                accepted_fields=list(edu_req.accepted_fields or []) if edu_req else [],
                completion_requirement=edu_req.completion_requirement if edu_req else "COMPLETED",
                student_qualification_level=stu_edu.qualification_level if stu_edu else None,
                student_field_of_study=stu_edu.field_of_study if stu_edu else None,
                student_completion_status=stu_edu.completion_status if stu_edu else None,
                qualification_match=er.qualification_match,
                field_match=er.field_match,
                completion_match=er.completion_match,
                outcome_detail=getattr(er, "outcome_detail", None),
            )
            if readable_edu and readable_edu not in overall_edu_notes:
                overall_edu_notes.append(readable_edu)
            evidence_items.append(
                {
                    "source_id": str(er.id),
                    "source_type": "analysis_education_result",
                    "provenance": "DETERMINISTIC_SNAPSHOT",
                    "provenance_description": "Education comparison from your saved snapshot",
                    "assessment_status": er.assessment_status,
                    "excerpt": sanitize_untrusted_text(readable_edu, 220),
                }
            )

        overall_exp_notes: list[str] = []
        for xr in list(analysis.experience_results or [])[:2]:
            allowed_ids.update({str(xr.id), str(xr.experience_requirement_id)})
            exp_req = exp_req_by_id.get(str(xr.experience_requirement_id))
            min_years = float(exp_req.minimum_years) if exp_req and exp_req.minimum_years is not None else None
            readable_exp = format_experience_explanation(
                assessment_status=xr.assessment_status,
                required_months=xr.required_months,
                minimum_years=min_years,
                qualifying_months=xr.qualifying_months,
                has_evidence=len(list(xr.evidence or [])) > 0,
                relevant_experience_required=exp_req.relevant_experience_required if exp_req else None,
            )
            if readable_exp and readable_exp not in overall_exp_notes:
                overall_exp_notes.append(readable_exp)
            evidence_items.append(
                {
                    "source_id": str(xr.id),
                    "source_type": "analysis_experience_result",
                    "provenance": "DETERMINISTIC_SNAPSHOT",
                    "provenance_description": "Experience comparison from your saved snapshot",
                    "assessment_status": xr.assessment_status,
                    "excerpt": sanitize_untrusted_text(readable_exp, 220),
                }
            )

        top_prio_names = [p.skill_name for p in filtered_priorities[:3]]
        target_label = "this job vacancy" if profile_type == "VACANCY" else f"the {facts['role_name']} role"

        if readiness_pct is None:
            fallback_summary = f"An overall readiness percentage could not be calculated for {facts['role_name']}."
        elif top_prio_names and matched_names:
            fallback_summary = (
                f"Your readiness is {readiness_pct:.0f}% for {facts['role_name']}, showing strengths in "
                f"{_join_natural_names(matched_names[:2])} with room to grow in {_join_natural_names(top_prio_names[:2])}."
            )
        elif top_prio_names and matched_cnt == 0:
            fallback_summary = (
                f"Your profile shows {readiness_pct:.0f}% readiness for {facts['role_name']} because evidence for key areas like "
                f"{_join_natural_names(top_prio_names[:2])} has not yet been recorded."
            )
        elif matched_names:
            fallback_summary = (
                f"Your readiness is {readiness_pct:.0f}% for {facts['role_name']}, with solid evidence in "
                f"{_join_natural_names(matched_names[:3])}."
            )
        else:
            fallback_summary = (
                f"Your current readiness for {facts['role_name']} is {readiness_pct:.0f}% based on the skills recorded so far."
            )

        expl_parts: list[str] = []
        strength_list = matched_names[:3] or partial_names[:3]
        if strength_list:
            strength_verb = "demonstrates experience with" if matched_names else "shows partial alignment in"
            expl_parts.append(f"Your profile already {strength_verb} {_join_natural_names(strength_list)}.")
        if top_prio_names:
            expl_parts.append(
                f"At the moment, your profile does not yet show sufficient recorded evidence of {_join_natural_names(top_prio_names)}, "
                f"which are key focus areas in {target_label}."
            )
        elif missing_cnt == 0 and partial_cnt == 0 and matched_cnt > 0:
            expl_parts.append(f"All scored core requirements for {target_label} are currently covered in your profile.")
        if overall_edu_notes:
            expl_parts.append(overall_edu_notes[0])
        if overall_exp_notes:
            expl_parts.append(overall_exp_notes[0])
        if unassessed_cnt > 0:
            expl_parts.append(
                f"{unassessed_cnt} requirement(s) could not be reliably assessed with available information and were excluded from your score."
            )
        if profile_type == "ROLE" and extended_reqs:
            expl_parts.append(
                f"{len(extended_reqs)} additional lower-frequency industry skill(s) are listed separately for reference without affecting your score."
            )
        fallback_explanation = " ".join(expl_parts) if expl_parts else "Review your skill breakdown below for details."

        fallback_next_steps = []
        for p in filtered_priorities[:3]:
            s_ctx = skill_ctx_by_name.get((p.skill_name or "").strip().lower(), {})
            fallback_next_steps.append(
                _build_priority_step(
                    skill_name=p.skill_name,
                    result_status=str(s_ctx.get("result_status") or "MISSING"),
                    match_type=str(s_ctx.get("match_type") or "NONE"),
                    matched_skill_name=s_ctx.get("matched_skill_name"),
                    req_prof=p.required_proficiency_level or s_ctx.get("req_prof"),
                    user_prof=s_ctx.get("user_prof"),
                    prof_source=s_ctx.get("prof_source"),
                    target_role=facts["role_name"],
                )
            )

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
                "skill_name": str(facts["skill_name"]),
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
        stu_expl, stu_contrib = format_student_skill_explanation(
            skill_name=str(facts["skill_name"]),
            result_status=str(matched_sr.result_status),
            match_type=str(matched_sr.match_type),
            matched_skill_name=stu_sk.standard_name if stu_sk else None,
            required_proficiency=req.required_proficiency_level if req else None,
            user_proficiency=stu_sk.proficiency_level if stu_sk else None,
            proficiency_source=stu_sk.proficiency_source if stu_sk else None,
            evidence_confidence=float(matched_sr.evidence_confidence) if matched_sr.evidence_confidence is not None else None,
            profile_type=profile_type,
            importance=req.importance if req else None,
            is_extended=str(matched_sr.industry_requirement_id) in extended_req_ids,
        )
        status_human = {
            "MATCHED": "Matched",
            "PARTIALLY_COVERED": "Partially demonstrated",
            "DEFICIENT": "Needs development",
            "MISSING": "Not yet demonstrated",
            "UNASSESSED": "Not included in score",
        }.get((matched_sr.result_status or "").upper(), "Reviewed")
        fallback_summary = f"{facts['skill_name']}: {status_human}."
        fallback_explanation = f"{stu_expl} {stu_contrib}"
        fallback_next_steps = (
            [
                _build_priority_step(
                    skill_name=str(facts["skill_name"]),
                    result_status=str(matched_sr.result_status),
                    match_type=str(matched_sr.match_type),
                    matched_skill_name=stu_sk.standard_name if stu_sk else None,
                    req_prof=req.required_proficiency_level if req else None,
                    user_prof=stu_sk.proficiency_level if stu_sk else None,
                    prof_source=stu_sk.proficiency_source if stu_sk else None,
                    target_role=str(facts["role_name"]),
                )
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
        matched_ctx = ctx_map.get(prio.skill_name, {})
        fallback_summary = (
            f"{prio.skill_name} is a priority focus area (#{prio.priority_rank}) for {facts['role_name']}."
        )
        fallback_explanation = format_student_priority_explanation(
            rank=prio.priority_rank,
            skill_name=prio.skill_name,
            result_status=str(matched_ctx.get("result_status") or "MISSING"),
            match_type=str(matched_ctx.get("match_type") or "NONE"),
            matched_skill_name=matched_ctx.get("matched_skill_name"),
            required_proficiency=prio.required_proficiency_level,
            user_proficiency=matched_ctx.get("user_prof"),
            proficiency_source=matched_ctx.get("prof_source"),
            evidence_confidence=matched_ctx.get("evidence_confidence"),
            profile_type=profile_type,
            importance=matched_ctx.get("importance"),
            demand_weight=demand_map.get(prio.skill_name),
        )
        fallback_next_steps = [
            _build_priority_step(
                skill_name=prio.skill_name,
                result_status=str(matched_ctx.get("result_status") or "MISSING"),
                match_type=str(matched_ctx.get("match_type") or "NONE"),
                matched_skill_name=matched_ctx.get("matched_skill_name"),
                req_prof=prio.required_proficiency_level,
                user_prof=matched_ctx.get("user_prof"),
                prof_source=matched_ctx.get("proficiency_source"),
                target_role=str(facts["role_name"]),
            )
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
            f"{ext.get('standardName')} appears less frequently for this career level, so it is kept as helpful "
            "context without affecting your readiness score."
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
