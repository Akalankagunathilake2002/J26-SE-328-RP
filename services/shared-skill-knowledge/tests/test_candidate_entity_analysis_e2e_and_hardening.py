from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_candidate_analysis_provider, get_embedding_model
from app.config.settings import Settings
from app.main import app
from app.models.candidate_analyses import CandidateEntityAnalysis
from app.models.candidates import CandidateEntity
from app.models.core import Domain, Role, Skill
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.candidate_analyses import CandidateAnalysisRepository
from app.repositories.candidates import CandidateRepository
from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
from app.repositories.embeddings import SkillEmbeddingRepository
from app.services.candidate_analyses import CandidateEntityAnalysisService
from app.services.candidate_context import CandidateContextRetriever
from app.services.normalization import NormalizationService
from tests.conftest import TestingSessionLocal


class _ScriptedProvider:
    def __init__(self, handler):
        self._handler = handler
        self.model_id = "gemini-2.5-flash"

    async def classify_candidate(self, *, system_prompt: str, user_prompt: str, timeout_seconds: float):
        return await self._handler(system_prompt=system_prompt, user_prompt=user_prompt, timeout_seconds=timeout_seconds)


async def _seed_e2e_catalog(session):
    session.add(Domain(domain_id="DOM-IT", name="Information Technology", code="IT", status="ACTIVE"))
    session.add(
        Skill(
            skill_id="SK-000001",
            preferred_name="Python",
            description="General-purpose programming language",
            skill_type="PROGRAMMING_LANGUAGE",
            skill_nature="TECHNICAL",
            status="ACTIVE",
        )
    )
    session.add(
        Skill(
            skill_id="SK-000002",
            preferred_name="FastAPI",
            description="Modern Python async web framework",
            skill_type="SOFTWARE_OR_TOOL",
            skill_nature="TECHNICAL",
            status="ACTIVE",
        )
    )
    session.add(
        Role(
            role_id="RL-000001",
            preferred_name="Backend Software Engineer",
            description="Builds server-side APIs",
            domain_id="DOM-IT",
            status="ACTIVE",
        )
    )
    await session.commit()


def _build_service(session, provider):
    cfg = Settings(gemini_api_key="test-key", gemini_max_retries=1)
    skill_repo = SkillRepository(session)
    role_repo = RoleRepository(session)
    skill_alias_repo = SkillAliasRepository(session)
    role_alias_repo = RoleAliasRepository(session)
    norm = NormalizationService(
        skill_repo=skill_repo,
        role_repo=role_repo,
        skill_alias_repo=skill_alias_repo,
        role_alias_repo=role_alias_repo,
    )
    retriever = CandidateContextRetriever(
        skill_repo=skill_repo,
        role_repo=role_repo,
        skill_alias_repo=skill_alias_repo,
        role_alias_repo=role_alias_repo,
        normalization_service=norm,
        embedding_repo=SkillEmbeddingRepository(session),
        domain_repo=DomainRepository(session),
        embedding_model=None,
        settings=cfg,
    )
    return CandidateEntityAnalysisService(
        candidate_repo=CandidateRepository(session),
        analysis_repo=CandidateAnalysisRepository(session),
        skill_repo=skill_repo,
        role_repo=role_repo,
        context_retriever=retriever,
        provider=provider,
        settings=cfg,
    )


@pytest.mark.anyio
async def test_e2e_lifecycle_ai_advisory_then_manual_review_for_all_outcomes(
    client, admin_headers, service_headers
):
    async with TestingSessionLocal() as session:
        await _seed_e2e_catalog(session)

    # 1. Submit 4 pending candidates via service API
    c_map = (
        await client.post(
            "/ssks/candidates/entities",
            json={"entity_type": "SKILL", "submitted_name": "Fast API", "source_component": "C01"},
            headers=service_headers,
        )
    ).json()["candidate_entity_id"]
    c_new = (
        await client.post(
            "/ssks/candidates/entities",
            json={
                "entity_type": "SKILL",
                "submitted_name": "QuantumDB",
                "proposed_skill_type": "SOFTWARE_OR_TOOL",
                "proposed_domain_ids": ["DOM-IT"],
                "source_component": "C01",
            },
            headers=service_headers,
        )
    ).json()["candidate_entity_id"]
    c_rej = (
        await client.post(
            "/ssks/candidates/entities",
            json={"entity_type": "SKILL", "submitted_name": "asdfnoise", "source_component": "C02"},
            headers=service_headers,
        )
    ).json()["candidate_entity_id"]
    c_role = (
        await client.post(
            "/ssks/candidates/entities",
            json={"entity_type": "ROLE", "submitted_name": "Frontend Software Engineer", "source_component": "C01"},
            headers=service_headers,
        )
    ).json()["candidate_entity_id"]

    outcomes = {
        "Fast API": {
            "outcome": "MAP_EXISTING",
            "suggested_canonical_id": "SK-000002",
            "confidence_score": 0.94,
            "explanation": "Matches FastAPI.",
            "supporting_evidence": ["Fuzzy match"],
            "suggested_domains": ["DOM-IT"],
            "uncertainty_notes": None,
        },
        "QuantumDB": {
            "outcome": "NEW_ENTITY",
            "suggested_canonical_id": None,
            "confidence_score": 0.87,
            "explanation": "Distinct new database.",
            "supporting_evidence": ["No canonical match"],
            "suggested_domains": ["DOM-IT"],
            "uncertainty_notes": None,
        },
        "asdfnoise": {
            "outcome": "REJECT",
            "suggested_canonical_id": None,
            "confidence_score": 0.98,
            "explanation": "Noisy extraction.",
            "supporting_evidence": ["Non-skill token"],
            "suggested_domains": [],
            "uncertainty_notes": None,
        },
        "Frontend Software Engineer": {
            "outcome": "NEEDS_REVIEW",
            "suggested_canonical_id": None,
            "confidence_score": 0.52,
            "explanation": "Distinct from Backend Software Engineer; needs human check.",
            "supporting_evidence": ["Similar role title"],
            "suggested_domains": ["DOM-IT"],
            "uncertainty_notes": "Verify role taxonomy scope",
        },
    }

    async def _handler(*, system_prompt, user_prompt, timeout_seconds):
        for name, payload in outcomes.items():
            if f'"{name}"' in user_prompt:
                return payload
        raise AssertionError(f"Unexpected prompt: {user_prompt}")

    app.dependency_overrides[get_candidate_analysis_provider] = lambda: _ScriptedProvider(_handler)
    app.dependency_overrides[get_embedding_model] = lambda: None
    try:
        # 2. Trigger batch analysis as admin
        r_batch = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [c_map, c_new, c_rej, c_role]},
            headers=admin_headers,
        )
        assert r_batch.status_code == 200
        assert r_batch.json()["completed_count"] == 4

        # 3. Verify all 4 candidates remain PENDING after AI analysis
        for cid in (c_map, c_new, c_rej, c_role):
            detail = (await client.get(f"/ssks/candidates/entities/{cid}", headers=admin_headers)).json()
            assert detail["review_status"] == "PENDING"
            assert detail["resolution_outcome"] is None

        # 4. Submit explicit manual reviews (editing/confirming) via PATCH /review
        r_m = await client.patch(
            f"/ssks/candidates/entities/{c_map}/review",
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000002", "create_alias": True, "alias_name": "Fast API"},
            headers=admin_headers,
        )
        assert r_m.status_code == 200
        assert r_m.json()["resolution_outcome"] == "MAPPED_EXISTING"

        r_n = await client.patch(
            f"/ssks/candidates/entities/{c_new}/review",
            json={"action": "APPROVE_NEW", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
            headers=admin_headers,
        )
        assert r_n.status_code == 200
        assert r_n.json()["resolution_outcome"] == "NEW_CANONICAL"

        r_r = await client.patch(
            f"/ssks/candidates/entities/{c_rej}/review",
            json={"action": "REJECT", "review_note": "Confirmed noise"},
            headers=admin_headers,
        )
        assert r_r.status_code == 200
        assert r_r.json()["resolution_outcome"] == "REJECTED"

        # NEEDS_REVIEW candidate remains PENDING until human decides
        r_role_detail = await client.get(f"/ssks/candidates/entities/{c_role}", headers=admin_headers)
        assert r_role_detail.json()["review_status"] == "PENDING"
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)
        app.dependency_overrides.pop(get_embedding_model, None)


@pytest.mark.anyio
async def test_cancellation_cleanup_and_candidate_delete_restriction(setup_db):
    async with TestingSessionLocal() as session:
        await _seed_e2e_catalog(session)
        cand = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="Fast API",
            normalized_name="fast api",
            source_component="C01",
            review_status="PENDING",
        )
        session.add(cand)
        await session.commit()
        cid = cand.candidate_entity_id

        async def _cancelled_handler(**_):
            raise asyncio.CancelledError()

        svc = _build_service(session, _ScriptedProvider(_cancelled_handler))
        with pytest.raises(asyncio.CancelledError):
            await svc.analyze_batch([cid])

        # Verify no permanent PENDING record was left behind
        repo = CandidateAnalysisRepository(session)
        latest = await repo.get_latest_for_candidate(cid)
        assert latest is not None
        assert latest.analysis_status == "FAILED"

        # Verify ON DELETE RESTRICT prevents deleting a candidate with analysis history
        loaded_cand = await session.get(CandidateEntity, cid)
        await session.delete(loaded_cand)
        with pytest.raises(IntegrityError):
            await session.commit()
        await session.rollback()


@pytest.mark.anyio
async def test_concurrent_batch_requests_prevent_duplicate_pending(setup_db):
    async with TestingSessionLocal() as session:
        await _seed_e2e_catalog(session)
        cand = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="Fast API",
            normalized_name="fast api",
            source_component="C01",
            review_status="PENDING",
        )
        session.add(cand)
        await session.commit()
        cid = cand.candidate_entity_id

    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow_handler(**_):
        started.set()
        await release.wait()
        return {
            "outcome": "MAP_EXISTING",
            "suggested_canonical_id": "SK-000002",
            "confidence_score": 0.9,
            "explanation": "Matched.",
            "supporting_evidence": [],
            "suggested_domains": [],
            "uncertainty_notes": None,
        }

    async def _run_one():
        async with TestingSessionLocal() as s:
            svc = _build_service(s, _ScriptedProvider(_slow_handler))
            return await svc.analyze_batch([cid])

    t1 = asyncio.create_task(_run_one())
    await started.wait()
    t2 = asyncio.create_task(_run_one())
    await asyncio.sleep(0.05)
    release.set()

    r1, r2 = await asyncio.gather(t1, t2)
    statuses = sorted([r1.results[0].status, r2.results[0].status])
    assert statuses == ["COMPLETED", "SKIPPED_IN_PROGRESS"]
