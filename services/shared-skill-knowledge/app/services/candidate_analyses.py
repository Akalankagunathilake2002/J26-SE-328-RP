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
from app.core.text import compute_candidate_analysis_content_hash
from app.models.candidates import CandidateEntity
from app.repositories.base import ConflictError
from app.repositories.candidate_analyses import CandidateAnalysisRepository
from app.repositories.candidates import CandidateRepository
from app.repositories.core import RoleRepository, SkillRepository
from app.schemas.candidate_analyses import (
    CandidateAnalysisHistoryOut,
    CandidateAnalysisOut,
    CandidateBatchAnalyzeItem,
    CandidateBatchAnalyzeResponse,
)
from app.services.candidate_context import CandidateContextRetriever
from app.services.candidate_prompts import (
    GeminiStructuredOutput,
    build_candidate_analysis_prompts,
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
from app.services.system_settings import EntityAnalysisRuntimeConfig, SsksSettingsService

logger = logging.getLogger("ssks.services.candidate_analyses")


class CandidateEntityAnalysisService:
    """Orchestrates sequential, advisory-only AI analysis of pending candidate entities."""

    def __init__(
        self,
        *,
        candidate_repo: CandidateRepository,
        analysis_repo: CandidateAnalysisRepository,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        context_retriever: CandidateContextRetriever,
        provider: CandidateAnalysisProvider,
        settings: Settings | None = None,
        settings_service: SsksSettingsService | None = None,
    ):
        self.candidate_repo = candidate_repo
        self.analysis_repo = analysis_repo
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.context_retriever = context_retriever
        self.provider = provider
        self.settings = settings or get_settings()
        self.settings_service = settings_service or SsksSettingsService(
            session=analysis_repo.session,
            env_settings=self.settings,
        )

    async def get_analysis_history(
        self,
        candidate_entity_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> CandidateAnalysisHistoryOut:
        candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=False)
        if candidate is None:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        rows = await self.analysis_repo.get_history_for_candidate(
            candidate_entity_id, limit=limit, offset=offset
        )
        total = await self.analysis_repo.count_for_candidate(candidate_entity_id)
        return CandidateAnalysisHistoryOut(
            candidate_entity_id=candidate_entity_id,
            total=total,
            items=[CandidateAnalysisOut.model_validate(r) for r in rows],
        )

    async def get_latest_analysis(self, candidate_entity_id: uuid.UUID) -> CandidateAnalysisOut:
        candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=False)
        if candidate is None:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        latest = await self.analysis_repo.get_latest_for_candidate(candidate_entity_id)
        if latest is None:
            raise HTTPException(status_code=404, detail="No AI analysis found for candidate entity")
        return CandidateAnalysisOut.model_validate(latest)

    async def _post_validate_recommendation(
        self,
        *,
        candidate: CandidateEntity,
        parsed: GeminiStructuredOutput,
        retrieved_candidates: list[dict[str, Any]],
    ) -> tuple[str, str | None, float, str, dict[str, Any]]:
        outcome = parsed.outcome
        suggested_id = parsed.suggested_canonical_id
        confidence = parsed.confidence_score
        explanation = parsed.explanation
        evidence_payload: dict[str, Any] = {
            "evidence": list(parsed.supporting_evidence),
            "suggested_domains": list(parsed.suggested_domains),
            "uncertainty_notes": parsed.uncertainty_notes,
        }

        if outcome == "MAP_EXISTING":
            retrieved_ids = {item["canonical_id"] for item in retrieved_candidates}
            valid_target = False
            if suggested_id and suggested_id in retrieved_ids:
                if candidate.entity_type == "SKILL":
                    entity = await self.skill_repo.get_by_id(suggested_id)
                else:
                    entity = await self.role_repo.get_by_id(suggested_id)
                valid_target = entity is not None and entity.status == "ACTIVE"

            if not valid_target:
                outcome = "NEEDS_REVIEW"
                suggested_id = None
                confidence = min(confidence, 0.4)
                explanation = (
                    f"{explanation} [Downgraded to NEEDS_REVIEW: suggested canonical ID was missing, "
                    "not in retrieved candidates, or not an active entity of matching type.]"
                )
                evidence_payload["validation_downgraded"] = True
        else:
            suggested_id = None

        return outcome, suggested_id, confidence, explanation, evidence_payload

    async def _call_provider_with_retries(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        model_id: str | None = None,
    ) -> dict[str, Any]:
        eff_max_retries = (
            self.settings.gemini_max_retries if max_retries is None else max_retries
        )
        eff_timeout = (
            self.settings.gemini_timeout_seconds if timeout_seconds is None else timeout_seconds
        )
        accepts_model_id = "model_id" in inspect.signature(self.provider.classify_candidate).parameters
        last_exc: CandidateAnalysisProviderError | None = None

        for attempt in range(eff_max_retries + 1):
            try:
                kwargs: dict[str, Any] = {
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                    "timeout_seconds": eff_timeout,
                }
                if accepts_model_id and model_id:
                    kwargs["model_id"] = model_id
                return await self.provider.classify_candidate(**kwargs)
            except (ProviderQuotaError, ProviderConfigurationError, ProviderResponseFormatError):
                raise
            except (ProviderTimeoutError, ProviderTransientError) as exc:
                last_exc = exc
                if attempt >= eff_max_retries:
                    raise
                await asyncio.sleep(min(2.0, 0.25 * (2**attempt)))

        assert last_exc is not None
        raise last_exc

    async def analyze_batch(self, candidate_entity_ids: list[uuid.UUID]) -> CandidateBatchAnalyzeResponse:
        unique_ids = list(dict.fromkeys(candidate_entity_ids))
        runtime_cfg: EntityAnalysisRuntimeConfig = (
            await self.settings_service.load_entity_analysis_runtime_config()
        )
        max_batch = runtime_cfg.max_batch_size
        if not unique_ids or len(unique_ids) > max_batch:
            raise HTTPException(
                status_code=422,
                detail=f"Batch size must be between 1 and {max_batch} unique candidate IDs",
            )

        session = self.analysis_repo.session
        prompt_version = self.settings.candidate_analysis_prompt_version
        active_domains = await self.context_retriever.get_active_domains_summary()
        batch_started = time.monotonic()

        results: list[CandidateBatchAnalyzeItem] = []
        completed_count = 0
        reused_count = 0
        failed_count = 0
        skipped_count = 0
        quota_exhausted = False

        for cid in unique_ids:
            if quota_exhausted:
                skipped_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="SKIPPED_QUOTA_EXHAUSTED",
                        message="Skipped because Gemini API quota was exhausted earlier in the batch",
                    )
                )
                continue

            candidate = await self.candidate_repo.get_by_id(cid, include_submissions=False)
            if candidate is None:
                skipped_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="NOT_FOUND",
                        message="Candidate entity not found",
                    )
                )
                continue

            if candidate.review_status != "PENDING":
                skipped_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="SKIPPED_NON_PENDING",
                        message=f"Candidate review_status is {candidate.review_status}, not PENDING",
                    )
                )
                continue

            if getattr(candidate, "is_quarantined", False):
                skipped_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="SKIPPED_QUARANTINED",
                        message="Quarantined candidate excluded from AI analysis",
                    )
                )
                continue

            content_hash = compute_candidate_analysis_content_hash(
                entity_type=candidate.entity_type,
                submitted_name=candidate.submitted_name,
                description=candidate.description,
                proposed_skill_type=candidate.proposed_skill_type,
                proposed_skill_nature=candidate.proposed_skill_nature,
                proposed_domain_ids=candidate.proposed_domain_ids,
                submission_context=candidate.submission_context,
            )

            reusable = await self.analysis_repo.find_reusable_completed(
                cid, content_hash, prompt_version
            )
            if reusable is not None:
                reused_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="REUSED_COMPLETED",
                        message="Reused existing completed analysis for unchanged content and prompt version",
                        analysis=CandidateAnalysisOut.model_validate(reusable),
                    )
                )
                continue

            try:
                pending_row = await self.analysis_repo.create_pending(
                    candidate_entity_id=cid,
                    entity_type=candidate.entity_type,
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
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="SKIPPED_IN_PROGRESS",
                        message="An analysis is already PENDING for this candidate",
                    )
                )
                continue

            retrieved_candidates: list[dict[str, Any]] = []
            try:
                retrieved_candidates = await self.context_retriever.retrieve_context(
                    candidate,
                    top_k=runtime_cfg.top_k_context,
                )
                system_prompt, user_prompt = build_candidate_analysis_prompts(
                    candidate,
                    retrieved_candidates,
                    active_domains,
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
                parsed = GeminiStructuredOutput.model_validate(raw_response)
                (
                    outcome,
                    suggested_id,
                    confidence,
                    explanation,
                    evidence_payload,
                ) = await self._post_validate_recommendation(
                    candidate=candidate,
                    parsed=parsed,
                    retrieved_candidates=retrieved_candidates,
                )
                completed = await self.analysis_repo.mark_completed(
                    pending_analysis_id,
                    recommended_outcome=outcome,
                    suggested_canonical_id=suggested_id,
                    confidence_score=confidence,
                    explanation=explanation,
                    supporting_evidence=evidence_payload,
                    retrieved_candidates=retrieved_candidates,
                )
                await session.commit()
                completed_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="COMPLETED",
                        analysis=CandidateAnalysisOut.model_validate(completed),
                    )
                )
            except ProviderQuotaError as exc:
                quota_exhausted = True
                await session.rollback()
                failed_row = await self.analysis_repo.mark_failed(
                    pending_analysis_id,
                    error_message=exc.sanitized_message,
                    retrieved_candidates=retrieved_candidates,
                )
                await session.commit()
                failed_count += 1
                msg = "Gemini API quota exhausted; remaining candidates skipped"
                if exc.retry_after_seconds is not None:
                    msg = f"{msg} (retry after ~{int(exc.retry_after_seconds)}s)"
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="FAILED",
                        message=msg,
                        analysis=CandidateAnalysisOut.model_validate(failed_row),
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
                    retrieved_candidates=retrieved_candidates,
                )
                await session.commit()
                failed_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="FAILED",
                        message="AI analysis failed; candidate remains PENDING for retry or manual review",
                        analysis=CandidateAnalysisOut.model_validate(failed_row),
                    )
                )
            except Exception:
                await session.rollback()
                logger.exception("Unexpected error analyzing candidate %s", cid)
                failed_row = await self.analysis_repo.mark_failed(
                    pending_analysis_id,
                    error_message="Unexpected internal analysis error",
                    retrieved_candidates=retrieved_candidates,
                )
                await session.commit()
                failed_count += 1
                results.append(
                    CandidateBatchAnalyzeItem(
                        candidate_entity_id=cid,
                        status="FAILED",
                        message="AI analysis failed due to an unexpected internal error",
                        analysis=CandidateAnalysisOut.model_validate(failed_row),
                    )
                )
            except asyncio.CancelledError:
                # Ensure cancelled requests do not leave permanent PENDING locks, then re-raise.
                await session.rollback()
                try:
                    await self.analysis_repo.mark_failed(
                        pending_analysis_id,
                        error_message="Analysis request was interrupted",
                        retrieved_candidates=retrieved_candidates,
                    )
                    await session.commit()
                except Exception:
                    await session.rollback()
                raise

        logger.info(
            "Entity analyze-batch finished: total=%d completed=%d reused=%d failed=%d skipped=%d model=%s elapsed_ms=%d",
            len(unique_ids),
            completed_count,
            reused_count,
            failed_count,
            skipped_count,
            runtime_cfg.model_id,
            int((time.monotonic() - batch_started) * 1000),
        )
        return CandidateBatchAnalyzeResponse(
            total_requested=len(unique_ids),
            completed_count=completed_count,
            reused_count=reused_count,
            failed_count=failed_count,
            skipped_count=skipped_count,
            quota_exhausted=quota_exhausted,
            results=results,
        )
