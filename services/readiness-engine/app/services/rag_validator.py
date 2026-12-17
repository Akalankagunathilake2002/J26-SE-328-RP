"""Strict grounding and anti-mutation validator for Gemini RAG explanations."""

from __future__ import annotations

from datetime import UTC, datetime
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.services.rag_retrieval import RetrievedRagContext


class RagValidationError(ValueError):
    """Raised when an LLM output violates grounding, schema, or immutability rules."""


class SupportingEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1)
    source_type: str = Field(..., min_length=1)
    provenance: str = Field(..., min_length=1)
    fact: str = Field(..., min_length=1)


class RagStructuredResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    supporting_evidence: list[SupportingEvidenceItem] = Field(default_factory=list)
    evidence_limitations: list[str] = Field(default_factory=list)
    practical_next_steps: list[str] = Field(default_factory=list)
    source_references: list[str] = Field(default_factory=list)
    facts_vs_recommendations_separated: bool = True
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    model_version: str = ""
    prompt_version: str = ""
    is_fallback: bool = False
    fallback_reason: str | None = None


_ALLOWED_LLM_KEYS = frozenset(
    {
        "summary",
        "explanation",
        "supporting_evidence",
        "evidence_limitations",
        "practical_next_steps",
        "source_references",
        "facts_vs_recommendations_separated",
    }
)


_NEGATED_VERIFIED_RE = re.compile(
    r"\b(?:UNVERIFIED|NON[-\s]?VERIFIED|(?:NOT|NEVER|NO|WITHOUT)\s+(?:BEEN\s+|INDEPENDENTLY\s+)?VERIFIED)\b"
)


def _claims_verified_provenance(provenance_text: str) -> bool:
    """Detect affirmative claims that evidence was verified while allowing explicit negations."""
    normalized = _NEGATED_VERIFIED_RE.sub(" ", (provenance_text or "").upper())
    return bool(re.search(r"\bVERIFIED\b", normalized))


def validate_grounded_llm_output(
    raw_payload: dict[str, Any],
    context: RetrievedRagContext,
    *,
    model_version: str,
    prompt_version: str,
) -> RagStructuredResponse:
    """Validate LLM JSON strictly against an allowlist, retrieved IDs, and immutability rules."""
    if not isinstance(raw_payload, dict):
        raise RagValidationError("LLM output must be a JSON object.")

    unexpected_keys = {str(k) for k in raw_payload.keys()} - _ALLOWED_LLM_KEYS
    if unexpected_keys:
        raise RagValidationError(
            f"LLM output contains unexpected or forbidden fields: {sorted(unexpected_keys)}"
        )

    try:
        parsed = RagStructuredResponse.model_validate(
            {
                **raw_payload,
                "generated_at": datetime.now(UTC),
                "model_version": model_version,
                "prompt_version": prompt_version,
                "is_fallback": False,
                "fallback_reason": None,
            }
        )
    except Exception as exc:  # noqa: BLE001
        raise RagValidationError(f"LLM output failed schema validation: {exc}") from exc

    if not parsed.facts_vs_recommendations_separated:
        raise RagValidationError("LLM output must separate observed facts from recommendations.")

    provenance_by_source = {
        str(item["source_id"]): str(item.get("provenance") or "").upper()
        for item in context.evidence_items
        if item.get("source_id")
    }

    for ev in parsed.supporting_evidence:
        if ev.source_id not in context.allowed_source_ids:
            raise RagValidationError(
                f"Hallucinated source_id '{ev.source_id}' not present in retrieved analysis snapshot."
            )
        expected_prov = provenance_by_source.get(ev.source_id, "")
        if expected_prov == "SELF_REPORTED" and _claims_verified_provenance(ev.provenance):
            raise RagValidationError(
                f"LLM output attempted to reclassify self-reported source '{ev.source_id}' as verified."
            )

    for ref in parsed.source_references:
        if ref not in context.allowed_source_ids:
            raise RagValidationError(
                f"Hallucinated source_reference '{ref}' not present in retrieved analysis snapshot."
            )

    if context.evidence_items and not parsed.supporting_evidence and not parsed.source_references:
        raise RagValidationError(
            "LLM output must cite at least one retrieved source_id when evidence is available."
        )

    if context.explanation_type == "EXTENDED_ROLE":
        combined = f"{parsed.summary} {parsed.explanation}".lower()
        if "not included in the primary readiness score" not in combined:
            raise RagValidationError(
                "EXTENDED_ROLE explanation must explicitly state it is not included in the primary readiness score."
            )

    return parsed
