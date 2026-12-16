from __future__ import annotations

import asyncio
import inspect
import logging
import time
from typing import Any
import uuid

from fastapi import HTTPException
from pydantic import ValidationError

from app.config.settings import Settings, get_settings
from app.core.text import compute_candidate_relationship_analysis_content_hash
from app.models.relationships import CandidateSkillRelationship
from app.repositories.base import ConflictError
from app.repositories.core import SkillRepository
from app.repositories.relationship_analyses import CandidateRelationshipAnalysisRepository
from app.repositories.relationships import CandidateRelationshipRepository
from app.schemas.relationship_analyses import (
    CandidateRelationshipAnalysisHistoryOut,
    CandidateRelationshipAnalysisOut,
    CandidateRelationshipBatchAnalyzeItem,
    CandidateRelationshipBatchAnalyzeResponse,
)
from app.services.gemini_provider import (
    CandidateAnalysisProvider,
    CandidateAnalysisProviderError,
    ProviderConfigurationError,
    ProviderQuotaError,
    ProviderResponseFormatError,
    ProviderTimeoutError,
    ProviderTransientError,
)
from app.services.relationship_context import RelationshipContextRetriever
from app.services.relationship_prompts import (
    RelationshipGeminiOutput,
    build_relationship_analysis_prompts,
)
from app.services.system_settings import RelationshipAnalysisRuntimeConfig, SsksSettingsService

logger = logging.getLogger("ssks.services.relationship_analyses")

_ALLOWED_RELATIONSHIP_TYPES = frozenset(
    {
        "EQUIVALENT_TO",
        "BROADER_THAN",
        "NARROWER_THAN",
        "PART_OF",
        "PREREQUISITE_OF",
        "RELATED_TO",
    }
)


class CandidateRelationshipAnalysisService:
    """Orchestrates sequential, advisory-only AI analysis of pending candidate relationships."""

    def __init__(
        self,
        *,
        candidate_repo: CandidateRelationshipRepository,
        analysis_repo: CandidateRelationshipAnalysisRepository,
        skill_repo: SkillRepository,
        context_retriever: RelationshipContextRetriever,
        provider: CandidateAnalysisProvider,
        settings: Settings | None = None,
        settings_service: SsksSettingsService | None = None,
    ) -> None:
        self.candidate_repo = candidate_repo
        self.analysis_repo = analysis_repo
        self.skill_repo = skill_repo
        self.context_retriever = context_retriever
        self.provider = provider
        self.settings = settings or get_settings()
        self.settings_service = settings_service or SsksSettingsService(
            session=analysis_repo.session,
            env_settings=self.settings,
        )

    async def get_analysis_history(
        self,
        candidate_relationship_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> CandidateRelationshipAnalysisHistoryOut:
        candidate = await self.candidate_repo.get_by_id(candidate_relationship_id)
        if candidate is None:
            raise HTTPException(status_code=404, detail="Candidate relationship not found")
        rows = await self.analysis_repo.get_history_for_candidate(
            candidate_relationship_id, limit=limit, offset=offset
        )
        total = await self.analysis_repo.count_for_candidate(candidate_relationship_id)
        return CandidateRelationshipAnalysisHistoryOut(
            candidate_relationship_id=candidate_relationship_id,
            total=total,
            items=[CandidateRelationshipAnalysisOut.model_validate(r) for r in rows],
        )

    async def get_latest_analysis(
        self, candidate_relationship_id: uuid.UUID
    ) -> CandidateRelationshipAnalysisOut:
        candidate = await self.candidate_repo.get_by_id(candidate_relationship_id)
        if candidate is None:
            raise HTTPException(status_code=404, detail="Candidate relationship not found")
        latest = await self.analysis_repo.get_latest_for_candidate(candidate_relationship_id)
        if latest is None:
            raise HTTPException(
                status_code=404, detail="No AI analysis found for candidate relationship"
            )
        return CandidateRelationshipAnalysisOut.model_validate(latest)

    async def _post_validate_recommendation(
        self,
        *,
        candidate: CandidateSkillRelationship,
        parsed: RelationshipGeminiOutput,
    ) -> tuple[str, str | None, float, str, dict[str, Any]]:
        outcome = parsed.assessment_outcome
        rel_type = parsed.suggested_relationship_type
        confidence = parsed.confidence_score
        explanation = parsed.explanation
        evidence_payload: dict[str, Any] = {
            "evidence": list(parsed.supporting_evidence),
            "uncertainty_notes": parsed.uncertainty_notes,
        }

        # Reject silent direction reversal or mismatched/inactive canonical endpoints.
        source_skill = await self.skill_repo.get_by_id(candidate.source_skill_id)
        target_skill = await self.skill_repo.get_by_id(candidate.target_skill_id)
        endpoints_active = (
            source_skill is not None
            and source_skill.status == "ACTIVE"
            and target_skill is not None
            and target_skill.status == "ACTIVE"
        )
        ids_match = (
            parsed.source_skill_id.strip() == candidate.source_skill_id
            and parsed.target_skill_id.strip() == candidate.target_skill_id
        )

        contradiction = False
        reason = ""
        if not endpoints_active:
            contradiction = True
            reason = "One or both canonical skills are missing or inactive."
        elif not ids_match:
            contradiction = True
            reason = "Model output altered or reversed source/target skill IDs."
        elif outcome == "PROPOSE_RELATIONSHIP" and rel_type not in _ALLOWED_RELATIONSHIP_TYPES:
            contradiction = True
            reason = "PROPOSE_RELATIONSHIP lacked a valid relationship type."
        elif outcome != "PROPOSE_RELATIONSHIP" and rel_type is not None:
            contradiction = True
            reason = f"{outcome} cannot carry a suggested_relationship_type."

        if contradiction:
            outcome = "NEEDS_REVIEW"
            rel_type = None
            confidence = min(confidence, 0.4)
            explanation = f"{explanation} [Downgraded to NEEDS_REVIEW: {reason}]"
            evidence_payload["validation_downgraded"] = True

        return outcome, rel_type, confidence, explanation, evidence_payload

    async def _call_provider_with_retries(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
        max_retries: int,
        model_id: str,
    ) -> dict[str, Any]:
        accepts_model_id = "model_id" in inspect.signature(self.provider.classify_candidate).parameters
        last_exc: CandidateAnalysisProviderError | None = None

        for attempt in range(max_retries + 1):
            try:
                kwargs: dict[str, Any] = {
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "timeout_seconds": timeout_seconds,
                }
                if accepts_model_id and model_id:
                    kwargs["model_id"] = model_id
                return await self.provider.classify_candidate(**kwargs)
            except (ProviderQuotaError, ProviderConfigurationError, ProviderResponseFormatError):
                raise
            except (ProviderTimeoutError, ProviderTransientError) as exc:
                last_exc = exc
                if attempt >= max_retries:
                    raise
                await asyncio.sleep(min(2.0, 0.25 * (2**attempt)))

        assert last_exc is not None
        raise last_exc

    async def analyze_batch(
        self, candidate_relationship_ids: list[uuid.UUID]
    ) -> CandidateRelationshipBatchAnalyzeResponse:
        unique_ids = list(dict.fromkeys(candidate_relationship_ids))
        runtime_cfg: RelationshipAnalysisRuntimeConfig = (
            await self.settings_service.load_relationship_analysis_runtime_config()
        )
        max_batch = runtime_cfg.max_batch_size
        if not unique_ids or len(unique_ids) > max_batch:
            raise HTTPException(
                status_code=422,
                detail=f"Batch size must be between 1 and {max_batch} unique candidate relationship IDs",
            )

        session = self.analysis_repo.session
        prompt_version = self.settings.relationship_analysis_prompt_version
        batch_started = time.monotonic()

        results: list[CandidateRelationshipBatchAnalyzeItem] = []
        completed_count = 0
        reused_count = 0
        failed_count = 0
        skipped_count = 0
        quota_exhausted = False

        for cid in unique_ids:
            if quota_exhausted:
                skipped_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="SKIPPED_QUOTA_EXHAUSTED",
                        message="Skipped because Gemini API quota was exhausted earlier in the batch",
                    )
                )
                continue

            candidate = await self.candidate_repo.get_by_id(cid)
            if candidate is None:
                skipped_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="NOT_FOUND",
                        message="Candidate relationship not found",
                    )
                )
                continue

            if candidate.review_status != "PENDING":
                skipped_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="SKIPPED_NON_PENDING",
                        message=f"Candidate review_status is {candidate.review_status}, not PENDING",
                    )
                )
                continue

            content_hash = compute_candidate_relationship_analysis_content_hash(
                source_skill_id=candidate.source_skill_id,
                target_skill_id=candidate.target_skill_id,
                proposed_relationship_type=candidate.proposed_relationship_type,
                evidence_description=candidate.evidence_description,
                review_note=candidate.review_note,
            )

            reusable = await self.analysis_repo.find_reusable_completed(
                cid, content_hash, prompt_version
            )
            if reusable is not None:
                reused_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="REUSED_COMPLETED",
                        message="Reused existing completed analysis for unchanged content and prompt version",
                        analysis=CandidateRelationshipAnalysisOut.model_validate(reusable),
                    )
                )
                continue

            try:
                pending_row = await self.analysis_repo.create_pending(
                    candidate_relationship_id=cid,
                    content_hash=content_hash,
                    prompt_version=prompt_version,
                    model_id=runtime_cfg.model_id,
                )
                pending_analysis_id = pending_row.analysis_id
                await session.commit()
            except ConflictError:
                await session.rollback()
                skipped_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="SKIPPED_IN_PROGRESS",
                        message="An analysis is already PENDING for this candidate relationship",
                    )
                )
                continue

            retrieved_context: dict[str, Any] = {}
            try:
                retrieved_context = await self.context_retriever.retrieve_context(
                    candidate,
                    top_k=runtime_cfg.top_k_context,
                )
                system_prompt, user_prompt = build_relationship_analysis_prompts(
                    candidate,
                    retrieved_context,
                    prompt_version=prompt_version,
                    max_input_characters=runtime_cfg.max_input_characters,
                )
                raw_response = await self._call_provider_with_retries(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    timeout_seconds=runtime_cfg.timeout_seconds,
                    max_retries=runtime_cfg.max_retries,
                    model_id=runtime_cfg.model_id,
                )
                parsed = RelationshipGeminiOutput.model_validate(raw_response)
                (
                    outcome,
                    rel_type,
                    confidence,
                    explanation,
                    evidence_payload,
                ) = await self._post_validate_recommendation(
                    candidate=candidate,
                    parsed=parsed,
                )
                completed = await self.analysis_repo.mark_completed(
                    pending_analysis_id,
                    assessment_outcome=outcome,
                    suggested_relationship_type=rel_type,
                    confidence_score=confidence,
                    explanation=explanation,
                    supporting_evidence=evidence_payload,
                    retrieved_context=retrieved_context,
                )
                await session.commit()
                completed_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="COMPLETED",
                        analysis=CandidateRelationshipAnalysisOut.model_validate(completed),
                    )
                )
            except ProviderQuotaError as exc:
                quota_exhausted = True
                await session.rollback()
                failed_row = await self.analysis_repo.mark_failed(
                    pending_analysis_id,
                    error_message=exc.sanitized_message,
                    retrieved_context=retrieved_context,
                )
                await session.commit()
                failed_count += 1
                msg = "Gemini API quota exhausted; remaining candidates skipped"
                if exc.retry_after_seconds is not None:
                    msg = f"{msg} (retry after ~{int(exc.retry_after_seconds)}s)"
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="FAILED",
                        message=msg,
                        analysis=CandidateRelationshipAnalysisOut.model_validate(failed_row),
                    )
                )
            except (CandidateAnalysisProviderError, ValidationError, ValueError) as exc:
                await session.rollback()
                if isinstance(exc, CandidateAnalysisProviderError):
                    err_msg = exc.sanitized_message
                elif isinstance(exc, ValidationError):
                    err_msg = "Provider response failed structured schema validation"
                else:
                    err_msg = str(exc)
                failed_row = await self.analysis_repo.mark_failed(
                    pending_analysis_id,
                    error_message=err_msg,
                    retrieved_context=retrieved_context,
                )
                await session.commit()
                failed_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="FAILED",
                        message="AI analysis failed; candidate remains PENDING for retry or manual review",
                        analysis=CandidateRelationshipAnalysisOut.model_validate(failed_row),
                    )
                )
            except Exception:
                await session.rollback()
                logger.exception("Unexpected error analyzing candidate relationship %s", cid)
                failed_row = await self.analysis_repo.mark_failed(
                    pending_analysis_id,
                    error_message="Unexpected internal analysis error",
                    retrieved_context=retrieved_context,
                )
                await session.commit()
                failed_count += 1
                results.append(
                    CandidateRelationshipBatchAnalyzeItem(
                        candidate_relationship_id=cid,
                        status="FAILED",
                        message="Unexpected error during AI analysis",
                        analysis=CandidateRelationshipAnalysisOut.model_validate(failed_row),
                    )
                )

        logger.info(
            "Relationship analyze-batch finished: total=%d completed=%d reused=%d failed=%d skipped=%d model=%s elapsed_ms=%d",
            len(unique_ids),
            completed_count,
            reused_count,
            failed_count,
            skipped_count,
            runtime_cfg.model_id,
            int((time.monotonic() - batch_started) * 1000),
        )
        return CandidateRelationshipBatchAnalyzeResponse(
            total_requested=len(unique_ids),
            completed_count=completed_count,
            reused_count=reused_count,
            failed_count=failed_count,
            skipped_count=skipped_count,
            quota_exhausted=quota_exhausted,
            results=results,
        )
