from datetime import datetime, timezone
from typing import Any, Sequence
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate_analyses import CandidateEntityAnalysis
from app.repositories.base import ConflictError


class CandidateAnalysisRepository:
    """Persistence operations for advisory AI analyses of candidate entities.

    Methods flush changes without committing so calling services control transaction boundaries.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_pending(
        self,
        *,
        candidate_entity_id: uuid.UUID,
        entity_type: str,
        content_hash: str,
        prompt_version: str,
        model_id: str,
        analyzed_at: datetime | None = None,
    ) -> CandidateEntityAnalysis:
        now = analyzed_at or datetime.now(timezone.utc)
        analysis = CandidateEntityAnalysis(
            analysis_id=uuid.uuid4(),
            candidate_entity_id=candidate_entity_id,
            entity_type=entity_type,
            content_hash=content_hash,
            prompt_version=prompt_version,
            model_id=model_id,
            analysis_status="PENDING",
            analyzed_at=now,
        )
        self.session.add(analysis)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("Analysis creation conflicts with an existing pending analysis or invalid candidate") from exc
        return analysis

    async def get_by_id(self, analysis_id: uuid.UUID) -> CandidateEntityAnalysis | None:
        stmt = (
            select(CandidateEntityAnalysis)
            .execution_options(populate_existing=True)
            .where(CandidateEntityAnalysis.analysis_id == analysis_id)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_history_for_candidate(
        self,
        candidate_entity_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[CandidateEntityAnalysis]:
        stmt = (
            select(CandidateEntityAnalysis)
            .where(CandidateEntityAnalysis.candidate_entity_id == candidate_entity_id)
            .order_by(CandidateEntityAnalysis.analyzed_at.desc(), CandidateEntityAnalysis.analysis_id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def count_for_candidate(self, candidate_entity_id: uuid.UUID) -> int:
        stmt = select(func.count(CandidateEntityAnalysis.analysis_id)).where(
            CandidateEntityAnalysis.candidate_entity_id == candidate_entity_id
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def get_latest_for_candidate(
        self,
        candidate_entity_id: uuid.UUID,
        *,
        completed_only: bool = False,
    ) -> CandidateEntityAnalysis | None:
        stmt = select(CandidateEntityAnalysis).where(
            CandidateEntityAnalysis.candidate_entity_id == candidate_entity_id
        )
        if completed_only:
            stmt = stmt.where(CandidateEntityAnalysis.analysis_status == "COMPLETED")
        stmt = stmt.order_by(
            CandidateEntityAnalysis.analyzed_at.desc(),
            CandidateEntityAnalysis.analysis_id.desc(),
        ).limit(1)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def find_reusable_completed(
        self,
        candidate_entity_id: uuid.UUID,
        content_hash: str,
        prompt_version: str,
    ) -> CandidateEntityAnalysis | None:
        stmt = (
            select(CandidateEntityAnalysis)
            .where(
                CandidateEntityAnalysis.candidate_entity_id == candidate_entity_id,
                CandidateEntityAnalysis.content_hash == content_hash,
                CandidateEntityAnalysis.prompt_version == prompt_version,
                CandidateEntityAnalysis.analysis_status == "COMPLETED",
            )
            .order_by(
                CandidateEntityAnalysis.completed_at.desc(),
                CandidateEntityAnalysis.analyzed_at.desc(),
                CandidateEntityAnalysis.analysis_id.desc(),
            )
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def mark_completed(
        self,
        analysis_id: uuid.UUID,
        *,
        recommended_outcome: str,
        suggested_canonical_id: str | None,
        confidence_score: float | None,
        explanation: str | None,
        supporting_evidence: list[str] | dict[str, Any] | None,
        retrieved_candidates: list[dict[str, Any]] | None,
        completed_at: datetime | None = None,
    ) -> CandidateEntityAnalysis:
        now = completed_at or datetime.now(timezone.utc)
        stmt = (
            update(CandidateEntityAnalysis)
            .where(
                CandidateEntityAnalysis.analysis_id == analysis_id,
                CandidateEntityAnalysis.analysis_status == "PENDING",
            )
            .values(
                analysis_status="COMPLETED",
                recommended_outcome=recommended_outcome,
                suggested_canonical_id=suggested_canonical_id,
                confidence_score=confidence_score,
                explanation=explanation,
                supporting_evidence=supporting_evidence,
                retrieved_candidates=retrieved_candidates,
                error_message=None,
                completed_at=now,
            )
        )
        try:
            result = await self.session.execute(stmt)
            if result.rowcount != 1:
                raise ConflictError("Analysis is not in PENDING state or does not exist")
            await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("Invalid completed analysis payload") from exc

        updated = await self.get_by_id(analysis_id)
        assert updated is not None
        return updated

    async def mark_failed(
        self,
        analysis_id: uuid.UUID,
        *,
        error_message: str,
        retrieved_candidates: list[dict[str, Any]] | None = None,
        completed_at: datetime | None = None,
    ) -> CandidateEntityAnalysis:
        now = completed_at or datetime.now(timezone.utc)
        # Conditional update on PENDING guarantees a failure cannot overwrite a completed record.
        stmt = (
            update(CandidateEntityAnalysis)
            .where(
                CandidateEntityAnalysis.analysis_id == analysis_id,
                CandidateEntityAnalysis.analysis_status == "PENDING",
            )
            .values(
                analysis_status="FAILED",
                recommended_outcome=None,
                suggested_canonical_id=None,
                confidence_score=None,
                explanation=None,
                supporting_evidence=None,
                retrieved_candidates=retrieved_candidates,
                error_message=error_message,
                completed_at=now,
            )
        )
        try:
            result = await self.session.execute(stmt)
            if result.rowcount != 1:
                raise ConflictError("Analysis is not in PENDING state or does not exist")
            await self.session.flush()
        except IntegrityError as exc:
            raise ConflictError("Invalid failed analysis payload") from exc

        updated = await self.get_by_id(analysis_id)
        assert updated is not None
        return updated

    async def list_by_status(
        self,
        analysis_status: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[CandidateEntityAnalysis]:
        stmt = (
            select(CandidateEntityAnalysis)
            .where(CandidateEntityAnalysis.analysis_status == analysis_status)
            .order_by(CandidateEntityAnalysis.analyzed_at.desc(), CandidateEntityAnalysis.analysis_id.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()
