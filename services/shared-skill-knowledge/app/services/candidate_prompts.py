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


def build_candidate_analysis_prompts(
    candidate: CandidateEntity,
    retrieved_candidates: list[dict[str, Any]],
    active_domains: list[dict[str, str]],
    *,
    prompt_version: str,
) -> tuple[str, str]:
    """Construct compact, versioned system and user prompts for candidate classification."""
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

    candidate_payload = {
        "entity_type": candidate.entity_type,
        "submitted_name": sanitize_candidate_text(candidate.submitted_name, max_len=150),
        "description": sanitize_candidate_text(candidate.description, max_len=300),
        "proposed_skill_type": candidate.proposed_skill_type if candidate.entity_type == "SKILL" else None,
        "proposed_skill_nature": candidate.proposed_skill_nature if candidate.entity_type == "SKILL" else None,
        "proposed_domain_ids": list(candidate.proposed_domain_ids or [])[:5],
        "submission_context": sanitize_candidate_text(candidate.submission_context, max_len=250),
    }

    user_payload = {
        "candidate": candidate_payload,
        "retrieved_candidates": retrieved_candidates,
        "active_domains": active_domains[:25],
    }
    user_prompt = json.dumps(user_payload, separators=(",", ":"), ensure_ascii=True)
    return system_prompt, user_prompt
