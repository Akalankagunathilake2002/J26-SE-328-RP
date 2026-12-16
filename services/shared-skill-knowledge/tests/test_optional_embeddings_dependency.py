from __future__ import annotations

import importlib
import uuid

import pytest

from app.api.dependencies import get_candidate_analysis_provider, get_embedding_model
from app.core.text import compute_text_hash, normalize_name
from app.main import app
from app.models.candidates import CandidateEntity
from app.models.core import Skill
from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus
from app.services.embedding_generation import (
    MissingEmbeddingDependencyError,
    load_sentence_transformer,
)
from tests.conftest import TestingSessionLocal


class _FakeProvider:
    model_id = "gemini-3.5-flash-lite"

    async def classify_candidate(self, *, system_prompt: str, user_prompt: str, timeout_seconds: float):
        return {
            "outcome": "NEW_ENTITY",
            "suggested_canonical_id": None,
            "confidence_score": 0.85,
            "explanation": "No match found.",
            "supporting_evidence": [],
            "suggested_domains": [],
            "uncertainty_notes": None,
        }


@pytest.mark.anyio
async def test_api_startup_retrieval_and_candidate_analysis_work_without_sentence_transformers(
    client, admin_headers
):
    # 1. API healthcheck works without sentence-transformers installed.
    health = await client.get("/ssks/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"

    # 2. Stored skill embeddings can be retrieved without sentence-transformers.
    async with TestingSessionLocal() as session:
        session.add(
            Skill(
                skill_id="SK-000001",
                preferred_name="Python",
                description="Programming language",
                skill_type="PROGRAMMING_LANGUAGE",
                skill_nature="TECHNICAL",
                status="ACTIVE",
            )
        )
        await session.flush()
        session.add(
            SkillEmbedding(
                skill_id="SK-000001",
                embedding_model="sentence-transformers/all-MiniLM-L6-v2",
                model_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                embedding_dimension=384,
                embedding_text_hash=compute_text_hash("Python. Programming language"),
                embedding=[0.1] * 384,
            )
        )
        cand = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="QuantumDB",
            normalized_name=normalize_name("QuantumDB"),
            source_component="C01",
            review_status="PENDING",
        )
        session.add(cand)
        await session.commit()
        cid = str(cand.candidate_entity_id)

    emb_resp = await client.get("/ssks/embeddings/skills/SK-000001", headers=admin_headers)
    assert emb_resp.status_code == 200
    assert len(emb_resp.json()) == 1

    # 3. Candidate analysis works without sentence-transformers.
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: _FakeProvider()
    app.dependency_overrides[get_embedding_model] = lambda: None
    try:
        analyze_resp = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [cid]},
            headers=admin_headers,
        )
        assert analyze_resp.status_code == 200
        assert analyze_resp.json()["completed_count"] == 1
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)
        app.dependency_overrides.pop(get_embedding_model, None)


@pytest.mark.anyio
async def test_embedding_generation_fails_clearly_when_sentence_transformers_missing(
    client, admin_headers, monkeypatch
):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "sentence_transformers" else object())

    def _raise_missing(name):
        if name == "sentence_transformers":
            raise ModuleNotFoundError("No module named 'sentence_transformers'")
        return importlib.__import__(name)

    monkeypatch.setattr(importlib, "import_module", _raise_missing)

    with pytest.raises(MissingEmbeddingDependencyError) as exc_info:
        load_sentence_transformer("sentence-transformers/all-MiniLM-L6-v2", "rev-1")
    assert "requirements-embeddings.txt" in str(exc_info.value)

    async with TestingSessionLocal() as session:
        session.add(
            Skill(
                skill_id="SK-000002",
                preferred_name="FastAPI",
                description="Web framework",
                skill_type="SOFTWARE_OR_TOOL",
                skill_nature="TECHNICAL",
                status="ACTIVE",
            )
        )
        await session.flush()
        session.add(
            SkillEmbeddingStatus(
                skill_id="SK-000002",
                embedding_model="sentence-transformers/all-MiniLM-L6-v2",
                model_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                sync_status="PENDING",
                expected_text_hash=compute_text_hash("FastAPI. Web framework"),
            )
        )
        await session.commit()

    app.dependency_overrides[get_embedding_model] = lambda: None
    try:
        resp = await client.post("/ssks/embeddings/jobs/generate", headers=admin_headers)
        assert resp.status_code == 503
        assert "sentence-transformers" in resp.json()["detail"]
        assert "requirements-embeddings.txt" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_embedding_model, None)
