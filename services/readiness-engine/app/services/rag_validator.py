"""Strict grounding and anti-mutation validator for Gemini RAG explanations."""

from __future__ import annotations

from datetime import UTC, datetime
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


_FORBIDDEN_MUTATION_KEYS = frozenset(
    {
        "readiness_percentage",
        "readinessscore",
        "result_status",
        "priority_rank",
        "demand_weight",
        "new_requirements",
        "modified_score",
    }
)


def validate_grounded_llm_output(
    raw_payload: dict[str, Any],
    context: RetrievedRagContext,
    *,
    model_version: str,
    prompt_version: str,
) -> RagStructuredResponse:
    """Validate LLM JSON strictly against retrieved snapshot IDs and immutability rules."""
    if not isinstance(raw_payload, dict):
        raise RagValidationError("LLM output must be a JSON object.")

    lowered_keys = {str(k).strip().lower() for k in raw_payload.keys()}
    forbidden_hits = lowered_keys & _FORBIDDEN_MUTATION_KEYS
    if forbidden_hits:
        raise RagValidationError(
            f"LLM output attempted to include forbidden authoritative fields: {sorted(forbidden_hits)}"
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

    for ev in parsed.supporting_evidence:
        if ev.source_id not in context.allowed_source_ids:
            raise RagValidationError(
                f"Hallucinated source_id '{ev.source_id}' not present in retrieved analysis snapshot."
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
