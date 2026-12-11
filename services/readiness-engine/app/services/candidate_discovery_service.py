import asyncio
import logging
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config.settings import get_settings
from app.db.session import get_sessionmaker
from app.models.analysis import CandidateDiscoveryRun
from app.repositories.ssks_repo import SSKSRepository
from app.services.settings_service import ReadinessSettingsService

logger = logging.getLogger(__name__)

_AUTH_ERROR_OUTCOMES = {"HTTP_401", "HTTP_403"}


def compute_cosine_similarity(
    vec_a: Sequence[float] | None,
    vec_b: Sequence[float] | None,
    expected_dim: int | None = None,
) -> float | None:
    """Compute cosine similarity safely between two vectors, returning None for invalid inputs."""
    if vec_a is None or vec_b is None:
        return None
    if len(vec_a) == 0 or len(vec_b) == 0:
        return None
    if len(vec_a) != len(vec_b):
        return None
    if expected_dim is not None and len(vec_a) != expected_dim:
        return None

    dot_product = 0.0
    norm_a_sq = 0.0
    norm_b_sq = 0.0

    for a, b in zip(vec_a, vec_b):
        if not math.isfinite(a) or not math.isfinite(b):
            return None
        dot_product += a * b
        norm_a_sq += a * a
        norm_b_sq += b * b

    if norm_a_sq <= 0.0 or norm_b_sq <= 0.0:
        return 0.0

    similarity = dot_product / (math.sqrt(norm_a_sq) * math.sqrt(norm_b_sq))
    return max(-1.0, min(1.0, similarity))


@dataclass(frozen=True)
class CandidatePair:
    source_skill_id: str
    target_skill_id: str
    similarity_score: float


def filter_and_rank_candidates(
    candidate_pairs: Sequence[CandidatePair],
    threshold: float,
    max_candidates: int,
) -> list[CandidatePair]:
    """Filter candidate pairs meeting the similarity threshold and rank deterministically."""
    eligible = [cp for cp in candidate_pairs if cp.similarity_score >= threshold]
    eligible.sort(
        key=lambda c: (-c.similarity_score, c.source_skill_id, c.target_skill_id)
    )
    if max_candidates > 0:
        return eligible[:max_candidates]
    return eligible


def generate_candidate_skill_pairs(
    student_skill_ids: Sequence[str] | None = None,
    requirement_skill_ids: Sequence[str] | None = None,
    verified_relationship_pairs: set[tuple[str, str]] | None = None,
    unmatched_student_skill_ids: Sequence[str] | None = None,
    unmatched_requirement_skill_ids: Sequence[str] | None = None,
) -> list[tuple[str, str]]:
    """Generate unique candidate pairs excluding identical skills and verified taxonomy links."""
    stu_ids = (
        student_skill_ids
        if student_skill_ids is not None
        else (unmatched_student_skill_ids or [])
    )
    req_ids = (
        requirement_skill_ids
        if requirement_skill_ids is not None
        else (unmatched_requirement_skill_ids or [])
    )
    verified_pairs = verified_relationship_pairs or set()

    unique_pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for stu_id in stu_ids:
        clean_stu = stu_id.strip() if stu_id else ""
        if not clean_stu:
            continue
        for req_id in req_ids:
            clean_req = req_id.strip() if req_id else ""
            if not clean_req or clean_stu == clean_req:
                continue

            pair = (clean_stu, clean_req)
            reverse_pair = (clean_req, clean_stu)
            if pair in verified_pairs or reverse_pair in verified_pairs:
                continue

            # RELATED_TO is symmetric; deduplicate unordered pairs within a run.
            canonical_key = (
                (clean_stu, clean_req) if clean_stu < clean_req else (clean_req, clean_stu)
            )
            if canonical_key not in seen:
                seen.add(canonical_key)
                unique_pairs.append(pair)

    return unique_pairs


async def submit_candidate_to_ssks(
    client: httpx.AsyncClient,
    ssks_base_url: str,
    source_skill_id: str,
    target_skill_id: str,
    similarity_score: float,
    analysis_id: uuid.UUID,
    max_retries: int = 3,
    service_key: str | None = None,
) -> tuple[bool, str]:
    """Submit a proposed RELATED_TO candidate pair to SSKS with bounded transient retries."""
    if service_key is None:
        service_key = get_settings().ssks_internal_service_key
    endpoint = f"{ssks_base_url.rstrip('/')}/ssks/candidates/relationships"
    headers = (
        {"X-Internal-Service-Key": service_key.strip()}
        if service_key and service_key.strip()
        else None
    )
    payload = {
        "source_skill_id": source_skill_id,
        "target_skill_id": target_skill_id,
        "proposed_relationship_type": "RELATED_TO",
        "confidence_score": round(similarity_score, 4),
        "source_id": None,
        "source_component": "C03",
        "source_reference": str(analysis_id),
        "review_note": (
            f"Discovered by C03 Readiness Engine (Analysis: {analysis_id}) "
            f"with cosine similarity {similarity_score:.4f}"
        ),
    }

    for attempt in range(max_retries):
        try:
            response = await client.post(endpoint, json=payload, headers=headers)
            if response.status_code == 201:
                return True, "CREATED"
            if response.status_code == 409:
                logger.info(
                    "Candidate pair (%s, %s) already registered in SSKS (409 Conflict)",
                    source_skill_id,
                    target_skill_id,
                )
                return True, "ALREADY_EXISTS"
            if response.status_code in (401, 403):
                logger.warning(
                    "SSKS candidate submission blocked by authorization (%d): %s",
                    response.status_code,
                    response.text,
                )
                return False, f"HTTP_{response.status_code}"
            if 400 <= response.status_code < 500:
                logger.warning(
                    "SSKS rejected candidate submission with status %d: %s",
                    response.status_code,
                    response.text,
                )
                return False, f"HTTP_{response.status_code}"

            logger.warning(
                "SSKS server error %d on attempt %d: %s",
                response.status_code,
                attempt + 1,
                response.text,
            )
        except (httpx.TimeoutException, httpx.NetworkError) as net_err:
            logger.warning(
                "SSKS network exception on attempt %d/%d: %s",
                attempt + 1,
                max_retries,
                net_err,
            )

        if attempt < max_retries - 1:
            await asyncio.sleep(0.5 * (2**attempt))

    return False, "MAX_RETRIES_EXCEEDED"


def _build_error_summary(
    *,
    newly_submitted_count: int,
    failed_count: int,
    outcomes: list[str],
) -> str | None:
    if failed_count == 0 and not outcomes:
        return None
    if any(outcome in _AUTH_ERROR_OUTCOMES for outcome in outcomes):
        auth_code = next(o for o in outcomes if o in _AUTH_ERROR_OUTCOMES)
        return (
            f"SSKS candidate relationship submission rejected ({auth_code}): "
            "verify SSKS_INTERNAL_SERVICE_KEY matches SSKS configuration. "
            "Discovery stopped without affecting readiness scoring."
        )
    if newly_submitted_count > 0:
        return (
            f"Partial submission failures: {newly_submitted_count} created, "
            f"{failed_count} failed ({', '.join(dict.fromkeys(outcomes))})"
        )
    return (
        f"All {failed_count} SSKS candidate submission(s) failed "
        f"({', '.join(dict.fromkeys(outcomes))})"
    )


class CandidateDiscoveryService:
    """Orchestrate candidate similarity discovery using live SSKS skill embeddings."""

    def __init__(
        self,
        ssks_repo: SSKSRepository | None = None,
        settings_service: ReadinessSettingsService | None = None,
    ) -> None:
        self.ssks_repo = ssks_repo or SSKSRepository()
        self.settings_service = settings_service or ReadinessSettingsService()

    async def run_candidate_discovery(
        self,
        analysis_id: uuid.UUID,
        requirement_skill_ids: list[str] | None = None,
        student_skill_ids: list[str] | None = None,
        verified_relationship_pairs: set[tuple[str, str]] | None = None,
        threshold: float | None = None,
        max_candidates: int | None = None,
        embedding_model: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        unmatched_requirement_skill_ids: list[str] | None = None,
        unmatched_student_skill_ids: list[str] | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> CandidateDiscoveryRun | None:
        """Compute embedding similarity for candidate pairs and record a v1.2 audit run."""
        settings = get_settings()
        model_id = embedding_model or settings.candidate_discovery_embedding_model

        effective_req_ids = (
            requirement_skill_ids
            if requirement_skill_ids is not None
            else (unmatched_requirement_skill_ids or [])
        )
        effective_stu_ids = (
            student_skill_ids
            if student_skill_ids is not None
            else (unmatched_student_skill_ids or [])
        )
        verified_pairs = verified_relationship_pairs or set()

        factory = session_factory or get_sessionmaker()
        run_id = uuid.uuid4()
        started_at = datetime.now(UTC)

        async with factory() as session:
            runtime_cfg = await self.settings_service.load_runtime_config(session)
            effective_threshold = (
                threshold
                if threshold is not None
                else runtime_cfg.candidate_similarity_threshold
            )
            effective_max = max(
                0,
                int(
                    max_candidates
                    if max_candidates is not None
                    else runtime_cfg.candidate_max_submissions_per_run
                ),
            )
            effective_timeout = (
                timeout_seconds
                if timeout_seconds is not None
                else runtime_cfg.candidate_discovery_timeout_seconds
            )
            effective_retries = max(
                0,
                int(
                    max_retries
                    if max_retries is not None
                    else runtime_cfg.candidate_discovery_max_retries
                ),
            )

            # Create audit record in PENDING, then advance to PROCESSING before finalization.
            discovery_run = CandidateDiscoveryRun(
                id=run_id,
                analysis_id=analysis_id,
                status="PENDING",
                embedding_model=model_id,
                similarity_threshold=Decimal(str(effective_threshold)),
                max_submissions=effective_max,
                candidates_submitted_count=0,
                started_at=started_at,
            )
            session.add(discovery_run)
            await session.commit()

            discovery_run.status = "PROCESSING"
            await session.commit()

            try:
                candidate_skill_pairs = generate_candidate_skill_pairs(
                    student_skill_ids=effective_stu_ids,
                    requirement_skill_ids=effective_req_ids,
                    verified_relationship_pairs=verified_pairs,
                )

                if not candidate_skill_pairs:
                    discovery_run.status = "COMPLETED"
                    discovery_run.completed_at = max(started_at, datetime.now(UTC))
                    discovery_run.candidates_submitted_count = 0
                    await session.commit()
                    return discovery_run

                all_needed_skills = sorted(
                    {skill_id for pair in candidate_skill_pairs for skill_id in pair}
                )
                diag = await self.ssks_repo.get_skill_embedding_diagnostics(
                    session,
                    skill_ids=all_needed_skills,
                    embedding_model=model_id,
                )
                discovery_run.skills_requested_count = diag["skills_requested_count"]
                discovery_run.skills_missing_embedding_count = diag["skills_missing_embedding_count"]
                discovery_run.skills_unready_embedding_count = diag["skills_unready_embedding_count"]

                embedding_records = await self.ssks_repo.get_skill_embeddings(
                    session,
                    skill_ids=all_needed_skills,
                    embedding_model=model_id,
                )
                embedding_map: dict[str, tuple[Sequence[float], int]] = {
                    rec.skill_id: (rec.embedding, rec.embedding_dimension)
                    for rec in embedding_records
                    if rec.embedding
                }

                scored_pairs: list[CandidatePair] = []
                for stu_id, req_id in candidate_skill_pairs:
                    stu_emb_info = embedding_map.get(stu_id)
                    req_emb_info = embedding_map.get(req_id)
                    if not stu_emb_info or not req_emb_info:
                        continue

                    stu_vec, stu_dim = stu_emb_info
                    req_vec, req_dim = req_emb_info
                    if stu_dim != req_dim:
                        continue

                    similarity = compute_cosine_similarity(
                        stu_vec, req_vec, expected_dim=stu_dim
                    )
                    if similarity is not None:
                        scored_pairs.append(
                            CandidatePair(
                                source_skill_id=stu_id,
                                target_skill_id=req_id,
                                similarity_score=similarity,
                            )
                        )

                discovery_run.pairs_evaluated_count = len(scored_pairs)
                above_threshold_all = filter_and_rank_candidates(
                    candidate_pairs=scored_pairs,
                    threshold=effective_threshold,
                    max_candidates=0,
                )
                discovery_run.pairs_above_threshold_count = len(above_threshold_all)
                eligible_candidates = (
                    above_threshold_all[:effective_max] if effective_max > 0 else []
                )

                if not eligible_candidates or effective_max == 0:
                    discovery_run.status = "COMPLETED"
                    discovery_run.completed_at = max(started_at, datetime.now(UTC))
                    discovery_run.candidates_submitted_count = 0
                    await session.commit()
                    return discovery_run

                newly_submitted_count = 0
                already_exists_count = 0
                failed_count = 0
                failure_outcomes: list[str] = []
                auth_blocked = False

                async def _perform_submissions(client: httpx.AsyncClient) -> None:
                    nonlocal newly_submitted_count, already_exists_count, failed_count, auth_blocked
                    for cand in eligible_candidates:
                        success, outcome = await submit_candidate_to_ssks(
                            client=client,
                            ssks_base_url=settings.ssks_base_url,
                            source_skill_id=cand.source_skill_id,
                            target_skill_id=cand.target_skill_id,
                            similarity_score=cand.similarity_score,
                            analysis_id=analysis_id,
                            max_retries=max(1, effective_retries),
                            service_key=settings.ssks_internal_service_key,
                        )
                        if success:
                            if outcome == "CREATED":
                                newly_submitted_count += 1
                            elif outcome == "ALREADY_EXISTS":
                                already_exists_count += 1
                        else:
                            failed_count += 1
                            failure_outcomes.append(outcome)
                            if outcome in _AUTH_ERROR_OUTCOMES:
                                auth_blocked = True
                                break

                if http_client is not None:
                    await _perform_submissions(http_client)
                else:
                    async with httpx.AsyncClient(
                        timeout=effective_timeout
                    ) as client:
                        await _perform_submissions(client)

                if auth_blocked or (failed_count > 0 and newly_submitted_count == 0):
                    final_status = "FAILED"
                elif failed_count > 0 and newly_submitted_count > 0:
                    final_status = "PARTIAL"
                else:
                    final_status = "COMPLETED"

                discovery_run.status = final_status
                discovery_run.candidates_submitted_count = newly_submitted_count
                discovery_run.already_exists_count = already_exists_count
                discovery_run.failed_submissions_count = failed_count
                discovery_run.error_summary = _build_error_summary(
                    newly_submitted_count=newly_submitted_count,
                    failed_count=failed_count,
                    outcomes=failure_outcomes,
                )
                discovery_run.completed_at = max(started_at, datetime.now(UTC))
                await session.commit()
                return discovery_run

            except Exception as err:  # noqa: BLE001
                logger.exception(
                    "Unexpected error during candidate discovery for analysis %s: %s",
                    analysis_id,
                    err,
                )
                try:
                    await session.rollback()
                except Exception:  # noqa: BLE001
                    pass
                discovery_run.status = "FAILED"
                discovery_run.error_summary = str(err)[:1000]
                discovery_run.completed_at = max(started_at, datetime.now(UTC))
                try:
                    await session.commit()
                except Exception as commit_err:  # noqa: BLE001
                    logger.warning(
                        "Failed to persist FAILED status for discovery run %s: %s",
                        run_id,
                        commit_err,
                    )
                return None
