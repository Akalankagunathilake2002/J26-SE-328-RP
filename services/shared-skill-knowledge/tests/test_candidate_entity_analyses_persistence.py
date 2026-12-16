from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.text import compute_candidate_analysis_content_hash, normalize_name
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidate_analyses import CandidateEntityAnalysis
from app.models.candidates import CandidateEntity
from app.models.core import Role, Skill
from app.models.relationships import SkillRelationship
from app.repositories.base import ConflictError
from app.repositories.candidate_analyses import CandidateAnalysisRepository
from app.schemas.candidate_analyses import (
    CandidateAnalysisOut,
    CandidateAnalysisRecommendation,
)
from tests.conftest import TestingSessionLocal


async def _create_sample_candidate(
    session,
    *,
    entity_type: str = "SKILL",
    submitted_name: str = "FastAPI Framework",
    description: str | None = "Modern Python async web framework",
    submission_context: str | None = "Job posting backend stack",
) -> CandidateEntity:
    cand = CandidateEntity(
        candidate_entity_id=uuid.uuid4(),
        entity_type=entity_type,
        submitted_name=submitted_name,
        normalized_name=normalize_name(submitted_name),
        description=description,
        submission_context=submission_context,
        source_component="C01",
        review_status="PENDING",
    )
    session.add(cand)
    await session.commit()
    await session.refresh(cand)
    return cand


def _sample_hash(cand: CandidateEntity) -> str:
    return compute_candidate_analysis_content_hash(
        entity_type=cand.entity_type,
        submitted_name=cand.submitted_name,
        description=cand.description,
        proposed_skill_type=cand.proposed_skill_type,
        proposed_skill_nature=cand.proposed_skill_nature,
        proposed_domain_ids=cand.proposed_domain_ids,
        submission_context=cand.submission_context,
    )


@pytest.mark.anyio
async def test_model_valid_completed_and_failed_analyses(setup_db):
    async with TestingSessionLocal() as session:
        cand = await _create_sample_candidate(session)
        now = datetime.now(timezone.utc)
        c_hash = _sample_hash(cand)

        completed = CandidateEntityAnalysis(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type="SKILL",
            content_hash=c_hash,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
            analysis_status="COMPLETED",
            recommended_outcome="MAP_EXISTING",
            suggested_canonical_id="SK-000123",
            confidence_score=0.92,
            explanation="Matches FastAPI canonical skill.",
            supporting_evidence=["Alias match"],
            retrieved_candidates=[{"canonical_id": "SK-000123", "preferred_name": "FastAPI", "score": 0.94}],
            analyzed_at=now,
            completed_at=now,
        )
        failed = CandidateEntityAnalysis(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type="SKILL",
            content_hash=c_hash,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
            analysis_status="FAILED",
            error_message="Quota exhausted (HTTP 429)",
            analyzed_at=now - timedelta(minutes=1),
            completed_at=now - timedelta(minutes=1),
        )
        session.add_all([completed, failed])
        await session.commit()

        assert completed.analysis_status == "COMPLETED"
        assert failed.analysis_status == "FAILED"
        assert failed.recommended_outcome is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    "overrides",
    [
        {"entity_type": "DOMAIN"},
        {"analysis_status": "RUNNING"},
        {"analysis_status": "COMPLETED", "recommended_outcome": "AUTO_APPROVE", "completed_at": datetime.now(timezone.utc)},
        {"analysis_status": "COMPLETED", "recommended_outcome": "NEW_ENTITY", "confidence_score": -0.01, "completed_at": datetime.now(timezone.utc)},
        {"analysis_status": "COMPLETED", "recommended_outcome": "NEW_ENTITY", "confidence_score": 1.01, "completed_at": datetime.now(timezone.utc)},
        {"analysis_status": "COMPLETED", "recommended_outcome": None, "completed_at": datetime.now(timezone.utc)},
        {"analysis_status": "FAILED", "recommended_outcome": "REJECT", "error_message": "err", "completed_at": datetime.now(timezone.utc)},
    ],
)
async def test_model_constraints_reject_invalid_states(setup_db, overrides):
    async with TestingSessionLocal() as session:
        cand = await _create_sample_candidate(session)
        base_kwargs = {
            "candidate_entity_id": cand.candidate_entity_id,
            "entity_type": "SKILL",
            "content_hash": _sample_hash(cand),
            "prompt_version": "v1",
            "model_id": "gemini-2.5-flash",
            "analysis_status": "PENDING",
        }
        base_kwargs.update(overrides)
        session.add(CandidateEntityAnalysis(**base_kwargs))
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()


def test_pydantic_recommendation_and_output_schemas():
    with pytest.raises(ValidationError):
        CandidateAnalysisRecommendation(recommended_outcome="MAP_EXISTING", suggested_canonical_id=None)

    with pytest.raises(ValidationError):
        CandidateAnalysisRecommendation(recommended_outcome="REJECT", suggested_canonical_id="SK-000001")

    with pytest.raises(ValidationError):
        CandidateAnalysisRecommendation(recommended_outcome="NEW_ENTITY", confidence_score=1.5)

    rec = CandidateAnalysisRecommendation(
        recommended_outcome="MAP_EXISTING",
        suggested_canonical_id="SK-000042",
        confidence_score=0.88,
        explanation="Strong semantic equivalence.",
        supporting_evidence=["Matches existing skill"],
    )
    assert rec.recommended_outcome == "MAP_EXISTING"
    assert "error_message" not in CandidateAnalysisOut.model_fields


@pytest.mark.anyio
async def test_repository_history_latest_reusable_and_retries(setup_db):
    async with TestingSessionLocal() as session:
        repo = CandidateAnalysisRepository(session)
        cand = await _create_sample_candidate(session)
        c_hash_v1 = _sample_hash(cand)
        t0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)

        # 1. Failed attempt does not block subsequent retry or reusable lookup.
        a_fail = await repo.create_pending(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type=cand.entity_type,
            content_hash=c_hash_v1,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
            analyzed_at=t0,
        )
        await repo.mark_failed(
            a_fail.analysis_id,
            error_message="Timeout contacting provider",
            completed_at=t0 + timedelta(seconds=5),
        )
        await session.commit()

        assert await repo.find_reusable_completed(cand.candidate_entity_id, c_hash_v1, "v1") is None

        # 2. Retry succeeds and becomes reusable for same (candidate, content_hash, prompt_version).
        a_ok_1 = await repo.create_pending(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type=cand.entity_type,
            content_hash=c_hash_v1,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
            analyzed_at=t0 + timedelta(minutes=1),
        )
        await repo.mark_completed(
            a_ok_1.analysis_id,
            recommended_outcome="NEW_ENTITY",
            suggested_canonical_id=None,
            confidence_score=0.81,
            explanation="Distinct framework.",
            supporting_evidence=["No canonical match"],
            retrieved_candidates=[],
            completed_at=t0 + timedelta(minutes=1, seconds=2),
        )
        await session.commit()

        reusable = await repo.find_reusable_completed(cand.candidate_entity_id, c_hash_v1, "v1")
        assert reusable is not None
        assert reusable.analysis_id == a_ok_1.analysis_id

        # 3. Updating content_hash allows a new analysis while preserving earlier completed record.
        c_hash_v2 = compute_candidate_analysis_content_hash(
            entity_type=cand.entity_type,
            submitted_name=cand.submitted_name,
            description="Updated richer description",
            submission_context=cand.submission_context,
        )
        assert c_hash_v2 != c_hash_v1
        assert await repo.find_reusable_completed(cand.candidate_entity_id, c_hash_v2, "v1") is None

        a_ok_2 = await repo.create_pending(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type=cand.entity_type,
            content_hash=c_hash_v2,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
            analyzed_at=t0 + timedelta(minutes=2),
        )
        await repo.mark_completed(
            a_ok_2.analysis_id,
            recommended_outcome="MAP_EXISTING",
            suggested_canonical_id="SK-000999",
            confidence_score=0.95,
            explanation="Matches SK-000999 with updated description.",
            supporting_evidence=["Description match"],
            retrieved_candidates=[{"canonical_id": "SK-000999", "preferred_name": "FastAPI"}],
            completed_at=t0 + timedelta(minutes=2, seconds=2),
        )
        await session.commit()

        # 4. Prompt version change also triggers a new analysis without overwriting history.
        assert await repo.find_reusable_completed(cand.candidate_entity_id, c_hash_v2, "v2") is None
        a_ok_3 = await repo.create_pending(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type=cand.entity_type,
            content_hash=c_hash_v2,
            prompt_version="v2",
            model_id="gemini-2.5-flash",
            analyzed_at=t0 + timedelta(minutes=3),
        )
        await repo.mark_completed(
            a_ok_3.analysis_id,
            recommended_outcome="NEEDS_REVIEW",
            suggested_canonical_id=None,
            confidence_score=0.55,
            explanation="Ambiguous under v2 prompt.",
            supporting_evidence=["Needs human check"],
            retrieved_candidates=[],
            completed_at=t0 + timedelta(minutes=3, seconds=2),
        )
        await session.commit()

        history = await repo.get_history_for_candidate(cand.candidate_entity_id)
        assert [h.analysis_id for h in history] == [a_ok_3.analysis_id, a_ok_2.analysis_id, a_ok_1.analysis_id, a_fail.analysis_id]

        latest = await repo.get_latest_for_candidate(cand.candidate_entity_id)
        assert latest is not None and latest.analysis_id == a_ok_3.analysis_id

        # 5. Failure update cannot overwrite an already COMPLETED analysis.
        a_ok_1_id = a_ok_1.analysis_id
        a_ok_3_id = a_ok_3.analysis_id
        with pytest.raises(ConflictError):
            await repo.mark_failed(a_ok_3_id, error_message="Should fail")
        await session.rollback()

        # Earlier completed analyses remain intact.
        reloaded_1 = await repo.get_by_id(a_ok_1_id)
        assert reloaded_1 is not None and reloaded_1.analysis_status == "COMPLETED"


@pytest.mark.anyio
async def test_governance_isolation_no_canonical_or_review_mutations(setup_db):
    async with TestingSessionLocal() as session:
        repo = CandidateAnalysisRepository(session)
        cand = await _create_sample_candidate(session, entity_type="ROLE", submitted_name="MLOps Platform Lead")
        c_hash = _sample_hash(cand)

        pending = await repo.create_pending(
            candidate_entity_id=cand.candidate_entity_id,
            entity_type=cand.entity_type,
            content_hash=c_hash,
            prompt_version="v1",
            model_id="gemini-2.5-flash",
        )
        await repo.mark_completed(
            pending.analysis_id,
            recommended_outcome="NEW_ENTITY",
            suggested_canonical_id=None,
            confidence_score=0.9,
            explanation="New role.",
            supporting_evidence=["No match"],
            retrieved_candidates=[],
        )
        await session.commit()

        await session.refresh(cand)
        assert cand.review_status == "PENDING"
        assert cand.resolution_outcome is None
        assert cand.matched_entity_id is None

        for model in (Skill, Role, SkillAlias, RoleAlias, SkillRelationship):
            count = int((await session.execute(select(func.count()).select_from(model))).scalar_one())
            assert count == 0


def test_migration_011_files_consistent():
    migrations_dir = Path(__file__).resolve().parents[1] / "migrations"
    up_sql = (migrations_dir / "011_candidate_entity_analyses.sql").read_text(encoding="utf-8")
    down_sql = (migrations_dir / "011_candidate_entity_analyses_down.sql").read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS candidate_entity_analyses" in up_sql
    assert "ON DELETE RESTRICT" in up_sql
    assert "check_candidate_analysis_status_consistency" in up_sql
    assert "uq_candidate_entity_analyses_pending" in up_sql
    assert "DROP TABLE IF EXISTS candidate_entity_analyses" in down_sql
