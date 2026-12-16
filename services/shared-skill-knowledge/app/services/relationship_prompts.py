from __future__ import annotations

import json
import math
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.relationships import CandidateSkillRelationship
from app.schemas.relationship_analyses import RelationshipAssessmentOutcome
from app.schemas.relationships import SkillRelationshipType
from app.services.candidate_prompts import sanitize_candidate_text


class RelationshipGeminiOutput(BaseModel):
    """Strict schema for validating raw structured JSON returned by Gemini for relationship analysis."""

    assessment_outcome: RelationshipAssessmentOutcome
    suggested_relationship_type: SkillRelationshipType | None = None
    source_skill_id: str = Field(min_length=1, max_length=50)
    target_skill_id: str = Field(min_length=1, max_length=50)
    confidence_score: float = Field(ge=0.0, le=1.0)
    explanation: str = Field(min_length=1, max_length=2000)
    supporting_evidence: list[str] = Field(default_factory=list, max_length=10)
    uncertainty_notes: str | None = Field(default=None, max_length=500)

    @field_validator("confidence_score")
    @classmethod
    def _validate_finite_confidence(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("confidence_score must be finite")
        return value

    @field_validator("suggested_relationship_type", mode="before")
    @classmethod
    def _blank_rel_type_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


def _serialize_relationship_payload(
    candidate_payload: dict[str, Any],
    context: dict[str, Any],
) -> str:
    return json.dumps(
        {
            "candidate_relationship": candidate_payload,
            "canonical_context": context,
        },
        separators=(",", ":"),
        ensure_ascii=True,
    )


def build_relationship_analysis_prompts(
    candidate: CandidateSkillRelationship,
    retrieved_context: dict[str, Any],
    *,
    prompt_version: str,
    max_input_characters: int = 2000,
) -> tuple[str, str]:
    """Construct versioned system and user prompts for skill relationship assessment."""
    system_prompt = (
        f"You are an advisory ontology analyst for Skillaro SSKS (prompt {prompt_version}). "
        "Assess the semantic relationship between the exact source_skill_id and target_skill_id supplied. "
        "CRITICAL DIRECTIONALITY: source_skill_id -> target_skill_id MUST NOT be reversed. "
        "Relationship types (ONLY when assessment_outcome is PROPOSE_RELATIONSHIP): "
        "EQUIVALENT_TO (same/equivalent concepts), "
        "BROADER_THAN (source is broader than target), "
        "NARROWER_THAN (source is narrower than target), "
        "PART_OF (source is a component/part of target), "
        "PREREQUISITE_OF (source is a prerequisite for learning/using target), "
        "RELATED_TO (meaningful association without a stronger supported relation). "
        "Assessment outcomes: "
        "PROPOSE_RELATIONSHIP (requires suggested_relationship_type from the 6 types above), "
        "NO_RELATION (skills are unrelated or only superficially similar; suggested_relationship_type MUST be null), "
        "INSUFFICIENT_EVIDENCE (not enough evidence to decide; suggested_relationship_type MUST be null), "
        "NEEDS_REVIEW (ambiguous or conflicting context; suggested_relationship_type MUST be null). "
        "Do NOT assume a relationship exists solely from embedding similarity. "
        "Return a single JSON object with keys: assessment_outcome, suggested_relationship_type, "
        "source_skill_id, target_skill_id, confidence_score (0..1), explanation, "
        "supporting_evidence (list of short strings), uncertainty_notes (string or null)."
    )

    candidate_payload: dict[str, Any] = {
        "source_skill_id": candidate.source_skill_id,
        "target_skill_id": candidate.target_skill_id,
        "proposed_relationship_type": candidate.proposed_relationship_type,
        "confidence_score": candidate.confidence_score,
        "evidence_description": sanitize_candidate_text(candidate.evidence_description, max_len=300),
        "review_note": sanitize_candidate_text(candidate.review_note, max_len=250),
    }

    bounded_context: dict[str, Any] = {
        "source_skill": dict(retrieved_context["source_skill"])
        if retrieved_context.get("source_skill")
        else None,
        "target_skill": dict(retrieved_context["target_skill"])
        if retrieved_context.get("target_skill")
        else None,
        "existing_direct_relationships": list(
            retrieved_context.get("existing_direct_relationships") or []
        ),
        "neighbour_relationships": list(retrieved_context.get("neighbour_relationships") or []),
    }

    user_prompt = _serialize_relationship_payload(candidate_payload, bounded_context)

    # Progressively trim auxiliary context while preserving source/target IDs and names.
    if len(user_prompt) > max_input_characters:
        bounded_context["neighbour_relationships"] = bounded_context["neighbour_relationships"][:2]
        user_prompt = _serialize_relationship_payload(candidate_payload, bounded_context)
    if len(user_prompt) > max_input_characters:
        bounded_context["neighbour_relationships"] = []
        user_prompt = _serialize_relationship_payload(candidate_payload, bounded_context)
    if len(user_prompt) > max_input_characters:
        candidate_payload["review_note"] = None
        candidate_payload["evidence_description"] = sanitize_candidate_text(
            candidate.evidence_description, max_len=100
        )
        for key in ("source_skill", "target_skill"):
            if isinstance(bounded_context.get(key), dict):
                bounded_context[key]["verified_aliases"] = []
                if isinstance(bounded_context[key].get("description"), str):
                    bounded_context[key]["description"] = bounded_context[key]["description"][:80]
        user_prompt = _serialize_relationship_payload(candidate_payload, bounded_context)
    if len(user_prompt) > max_input_characters:
        candidate_payload["evidence_description"] = None
        for key in ("source_skill", "target_skill"):
            if isinstance(bounded_context.get(key), dict):
                bounded_context[key]["description"] = None
                bounded_context[key]["domains"] = []
        user_prompt = _serialize_relationship_payload(candidate_payload, bounded_context)

    if len(user_prompt) > max_input_characters:
        raise ValueError(
            f"Relationship prompt ({len(user_prompt)} chars) exceeds configured RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS ({max_input_characters})"
        )

    return system_prompt, user_prompt
