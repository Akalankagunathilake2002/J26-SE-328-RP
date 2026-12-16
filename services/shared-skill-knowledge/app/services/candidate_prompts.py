from __future__ import annotations

import json
import math
import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.candidates import CandidateEntity
from app.schemas.candidate_analyses import RecommendedOutcome

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
_URL_RE = re.compile(r"https?://[^\s]+", re.IGNORECASE)


def sanitize_candidate_text(value: str | None, *, max_len: int = 300) -> str | None:
    """Strip PII-like patterns (emails, phones, URLs) and bound length before LLM prompts."""
    if not value:
        return None
    cleaned = _EMAIL_RE.sub("[redacted-email]", value)
    cleaned = _URL_RE.sub("[redacted-url]", cleaned)
    cleaned = _PHONE_RE.sub("[redacted-phone]", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


class GeminiStructuredOutput(BaseModel):
    """Strict schema for validating raw structured JSON returned by the LLM provider."""

    outcome: RecommendedOutcome
    suggested_canonical_id: str | None = Field(default=None, max_length=50)
    confidence_score: float = Field(ge=0.0, le=1.0)
    explanation: str = Field(min_length=1, max_length=2000)
    supporting_evidence: list[str] = Field(default_factory=list, max_length=10)
    suggested_domains: list[str] = Field(default_factory=list, max_length=10)
    uncertainty_notes: str | None = Field(default=None, max_length=500)

    @field_validator("confidence_score")
    @classmethod
    def _validate_finite_confidence(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("confidence_score must be finite")
        return value

    @field_validator("suggested_canonical_id")
    @classmethod
    def _blank_id_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


def _serialize_user_payload(
    candidate_payload: dict[str, Any],
    retrieved_candidates: list[dict[str, Any]],
    active_domains: list[dict[str, str]],
) -> str:
    return json.dumps(
        {
            "candidate": candidate_payload,
            "retrieved_candidates": retrieved_candidates,
            "active_domains": active_domains,
        },
        separators=(",", ":"),
        ensure_ascii=True,
    )


def build_candidate_analysis_prompts(
    candidate: CandidateEntity,
    retrieved_candidates: list[dict[str, Any]],
    active_domains: list[dict[str, str]],
    *,
    prompt_version: str,
    max_input_characters: int = 2000,
) -> tuple[str, str]:
    """Construct compact, versioned system and user prompts bounded by max_input_characters."""
    system_prompt = (
        f"You are an advisory taxonomy analyst for Skillaro SSKS (prompt {prompt_version}). "
        "Analyse ONLY the supplied candidate entity and retrieved canonical candidates. "
        "Rules: "
        "1. Distinguish spelling/alias variations from genuinely distinct concepts. "
        "2. Do NOT treat related or adjacent concepts as equivalent. "
        "3. NEVER invent canonical IDs or entities not present in retrieved_candidates. "
        "4. Recommend MAP_EXISTING ONLY when a supplied canonical entity is a defensible match. "
        "5. Recommend NEW_ENTITY if the candidate is a valid, distinct skill/role absent from retrieved_candidates. "
        "6. Recommend REJECT if the candidate is noisy, invalid, or unsuitable for a skill/role taxonomy. "
        "7. Recommend NEEDS_REVIEW when evidence is insufficient or ambiguous. "
        "Return a single JSON object with keys: outcome, suggested_canonical_id, confidence_score (0..1), "
        "explanation, supporting_evidence (list of short strings), suggested_domains (list of domain_ids), "
        "uncertainty_notes (string or null)."
    )

    candidate_payload: dict[str, Any] = {
        "entity_type": candidate.entity_type,
        "submitted_name": sanitize_candidate_text(candidate.submitted_name, max_len=150),
        "description": sanitize_candidate_text(candidate.description, max_len=300),
        "proposed_skill_type": candidate.proposed_skill_type if candidate.entity_type == "SKILL" else None,
        "proposed_skill_nature": candidate.proposed_skill_nature if candidate.entity_type == "SKILL" else None,
        "proposed_domain_ids": list(candidate.proposed_domain_ids or [])[:5],
        "submission_context": sanitize_candidate_text(candidate.submission_context, max_len=250),
    }

    bounded_domains = list(active_domains[:25])
    bounded_retrieved = [dict(item) for item in retrieved_candidates]
    user_prompt = _serialize_user_payload(candidate_payload, bounded_retrieved, bounded_domains)

    # Progressively trim auxiliary context if over budget while preserving submitted_name and entity_type.
    if len(user_prompt) > max_input_characters:
        bounded_domains = bounded_domains[:10]
        user_prompt = _serialize_user_payload(candidate_payload, bounded_retrieved, bounded_domains)
    if len(user_prompt) > max_input_characters:
        bounded_domains = []
        user_prompt = _serialize_user_payload(candidate_payload, bounded_retrieved, bounded_domains)
    if len(user_prompt) > max_input_characters:
        candidate_payload["submission_context"] = sanitize_candidate_text(
            candidate.submission_context, max_len=100
        )
        candidate_payload["description"] = sanitize_candidate_text(
            candidate.description, max_len=120
        )
        for item in bounded_retrieved:
            if isinstance(item.get("description"), str) and len(item["description"]) > 80:
                item["description"] = item["description"][:77].rstrip() + "..."
        user_prompt = _serialize_user_payload(candidate_payload, bounded_retrieved, bounded_domains)
    if len(user_prompt) > max_input_characters:
        candidate_payload["submission_context"] = None
        candidate_payload["description"] = None
        while bounded_retrieved and len(user_prompt) > max_input_characters:
            bounded_retrieved.pop()
            user_prompt = _serialize_user_payload(candidate_payload, bounded_retrieved, bounded_domains)

    if len(user_prompt) > max_input_characters:
        raise ValueError(
            f"Candidate prompt ({len(user_prompt)} chars) exceeds configured ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS ({max_input_characters})"
        )

    return system_prompt, user_prompt
