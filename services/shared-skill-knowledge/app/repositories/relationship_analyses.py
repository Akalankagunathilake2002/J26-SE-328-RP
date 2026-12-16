from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.relationship_analyses import CandidateRelationshipAnalysis
from app.repositories.base import ConflictError


class CandidateRelationshipAnalysisRepository:
    """Data-access layer for advisory AI analyses of candidate skill relationships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_reusable_completed(
        self,
        candidate_relationship_id: uuid.UUID,
        content_hash: str,
        prompt_version: str,
    ) -> CandidateRelationshipAnalysis | None:
        stmt = (
            select(CandidateRelationshipAnalysis)
            .where(
                CandidateRelationshipAnalysis.candidate_relationship_id == candidate_relationship_id,
                CandidateRelationshipAnalysis.content_hash == content_hash,
                CandidateRelationshipAnalysis.prompt_version == prompt_version,
                CandidateRelationshipAnalysis.analysis_status == "COMPLETED",
            )
            .order_by(
                CandidateRelationshipAnalysis.analyzed_at.desc(),
                CandidateRelationshipAnalysis.analysis_id.desc(),
            )
            .limit(1)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_latest_for_candidate(
        self, candidate_relationship_id: uuid.UUID
    ) -> CandidateRelationshipAnalysis | None:
        stmt = (
            select(CandidateRelationshipAnalysis)
            .where(
                CandidateRelationshipAnalysis.candidate_relationship_id == candidate_relationship_id
            )
            .order_by(
                CandidateRelationshipAnalysis.analyzed_at.desc(),
                CandidateRelationshipAnalysis.analysis_id.desc(),
            )
            .limit(1)
        )
        res = await self.session.execute(stmt)
        return res.scalar_one_or_none()

    async def get_history_for_candidate(
        self,
        candidate_relationship_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[CandidateRelationshipAnalysis]:
        stmt = (
            select(CandidateRelationshipAnalysis)
            .where(
                CandidateRelationshipAnalysis.candidate_relationship_id == candidate_relationship_id
            )
            .order_by(
                CandidateRelationshipAnalysis.analyzed_at.desc(),
                CandidateRelationshipAnalysis.analysis_id.desc(),
            )
            .offset(offset)
            .limit(limit)
        )
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def count_for_candidate(self, candidate_relationship_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(CandidateRelationshipAnalysis)
            .where(
                CandidateRelationshipAnalysis.candidate_relationship_id == candidate_relationship_id
            )
        )
        res = await self.session.execute(stmt)
        return int(res.scalar_one())

    async def create_pending(
        self,
        *,
        candidate_relationship_id: uuid.UUID,
        content_hash: str,
        prompt_version: str,
        model_id: str,
    ) -> CandidateRelationshipAnalysis:
        row = CandidateRelationshipAnalysis(
            analysis_id=uuid.uuid4(),
            candidate_relationship_id=candidate_relationship_id,
            content_hash=content_hash,
            prompt_version=prompt_version,
            model_id=model_id,
            analysis_status="PENDING",
        )
        self.session.add(row)
        try:
            await self.session.flush()
            return row
        except IntegrityError as exc:
            raise ConflictError("A PENDING analysis already exists for this candidate relationship") from exc

    async def mark_completed(
        self,
        analysis_id: uuid.UUID,
        *,
        assessment_outcome: str,
        suggested_relationship_type: str | None,
        confidence_score: float,
        explanation: str,
        supporting_evidence: dict[str, Any] | list[str] | None,
        retrieved_context: dict[str, Any] | list[Any] | None,
    ) -> CandidateRelationshipAnalysis:
        row = await self.session.get(CandidateRelationshipAnalysis, analysis_id)
        if row is None:
            raise LookupError(f"CandidateRelationshipAnalysis '{analysis_id}' not found")
        now = datetime.now(timezone.utc)
        row.analysis_status = "COMPLETED"
        row.assessment_outcome = assessment_outcome
        row.suggested_relationship_type = (
            suggested_relationship_type if assessment_outcome == "PROPOSE_RELATIONSHIP" else None
        )
        row.confidence_score = confidence_score
        row.explanation = explanation
        row.supporting_evidence = supporting_evidence
        row.retrieved_context = retrieved_context
        row.error_message = None
        row.updated_at = now
        row.completed_at = now
        await self.session.flush()
        return row

    async def mark_failed(
        self,
        analysis_id: uuid.UUID,
        *,
        error_message: str,
        retrieved_context: dict[str, Any] | list[Any] | None = None,
    ) -> CandidateRelationshipAnalysis:
        row = await self.session.get(CandidateRelationshipAnalysis, analysis_id)
        if row is None:
            raise LookupError(f"CandidateRelationshipAnalysis '{analysis_id}' not found")
        now = datetime.now(timezone.utc)
        row.analysis_status = "FAILED"
        row.assessment_outcome = None
        row.suggested_relationship_type = None
        row.confidence_score = None
        row.explanation = None
        row.supporting_evidence = None
        if retrieved_context is not None:
            row.retrieved_context = retrieved_context
        row.error_message = error_message[:2000]
        row.updated_at = now
        row.completed_at = now
        await self.session.flush()
        return row
