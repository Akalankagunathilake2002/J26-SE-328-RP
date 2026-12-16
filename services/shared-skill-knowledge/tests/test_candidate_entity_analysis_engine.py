from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
import uuid

import pytest
from pydantic import ValidationError

from app.api.dependencies import get_candidate_analysis_provider, get_embedding_model
from app.config.settings import Settings
from app.core.text import compute_text_hash, normalize_name
from app.main import app
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidate_analyses import CandidateEntityAnalysis
from app.models.candidates import CandidateEntity
from app.models.core import Domain, Role, Skill
from app.models.embeddings import SkillEmbedding
from app.models.relationships import SkillRelationship
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.candidate_analyses import CandidateAnalysisRepository
from app.repositories.candidates import CandidateRepository
from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
from app.repositories.embeddings import SkillEmbeddingRepository
from app.services.candidate_analyses import CandidateEntityAnalysisService
from app.services.candidate_context import CandidateContextRetriever
from app.services.candidate_prompts import (
    GeminiStructuredOutput,
    build_candidate_analysis_prompts,
    sanitize_candidate_text,
)
from app.services.gemini_provider import (
    GeminiCandidateAnalysisProvider,
    ProviderConfigurationError,
    ProviderQuotaError,
    ProviderResponseFormatError,
    ProviderTimeoutError,
    ProviderTransientError,
)
from app.services.normalization import NormalizationService
from tests.conftest import TestingSessionLocal


class _FakeEmbeddingModel:
    def encode(self, sentences: list[str], *, normalize_embeddings: bool = True, show_progress_bar: bool = False):
        return [[1.0] + [0.0] * 383 for _ in sentences]


class _FakeProvider:
    def __init__(self, responses: list[dict | Exception], model_id: str = "gemini-2.5-flash"):
        self._responses = list(responses)
        self._model_id = model_id
        self.calls: list[tuple[str, str]] = []

    @property
    def model_id(self) -> str:
        return self._model_id

    async def classify_candidate(self, *, system_prompt: str, user_prompt: str, timeout_seconds: float) -> dict:
        self.calls.append((system_prompt, user_prompt))
        if not self._responses:
            raise AssertionError("Unexpected provider call")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


async def _seed_catalog(session) -> None:
    session.add_all(
        [
            Domain(domain_id="DOM-IT", name="Information Technology", code="IT", status="ACTIVE"),
            Domain(domain_id="DOM-DATA", name="Data & AI", code="DATA", status="ACTIVE"),
            Skill(
                skill_id="SK-000001",
                preferred_name="Python",
                description="General-purpose programming language",
                skill_type="PROGRAMMING_LANGUAGE",
                skill_nature="TECHNICAL",
                status="ACTIVE",
            ),
            Skill(
                skill_id="SK-000002",
                preferred_name="FastAPI",
                description="Modern Python async web framework",
                skill_type="SOFTWARE_OR_TOOL",
                skill_nature="TECHNICAL",
                status="ACTIVE",
            ),
            Skill(
                skill_id="SK-000099",
                preferred_name="Retired COBOL",
                description="Legacy mainframe language",
                skill_type="PROGRAMMING_LANGUAGE",
                skill_nature="TECHNICAL",
                status="RETIRED",
            ),
            Role(
                role_id="RL-000001",
                preferred_name="Backend Software Engineer",
                description="Builds APIs and server-side services",
                domain_id="DOM-IT",
                status="ACTIVE",
            ),
            Role(
                role_id="RL-000099",
                preferred_name="Retired Webmaster",
                description="Obsolete role",
                domain_id="DOM-IT",
                status="RETIRED",
            ),
        ]
    )
    await session.flush()
    session.add_all(
        [
            SkillAlias(
                skill_id="SK-000001",
                alias_text="Py3",
                normalized_alias="py3",
                verification_status="VERIFIED",
            ),
            RoleAlias(
                role_id="RL-000001",
                alias_text="Server Engineer",
                normalized_alias="server engineer",
                verification_status="VERIFIED",
            ),
            SkillEmbedding(
                skill_id="SK-000002",
                embedding_model="sentence-transformers/all-MiniLM-L6-v2",
                model_revision="1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                embedding_dimension=384,
                embedding_text_hash=compute_text_hash("FastAPI. Modern Python async web framework"),
                embedding=[1.0] + [0.0] * 383,
            ),
        ]
    )
    await session.commit()


async def _add_candidate(
    session,
    *,
    entity_type: str = "SKILL",
    submitted_name: str = "Fast API",
    description: str | None = "Async Python framework",
    submission_context: str | None = "Job posting",
    review_status: str = "PENDING",
    is_quarantined: bool = False,
) -> CandidateEntity:
    cand = CandidateEntity(
        candidate_entity_id=uuid.uuid4(),
        entity_type=entity_type,
        submitted_name=submitted_name,
        normalized_name=normalize_name(submitted_name),
        description=description,
        submission_context=submission_context,
        source_component="C01",
        review_status=review_status,
        resolution_outcome="REJECTED" if review_status == "REJECTED" else None,
        is_quarantined=is_quarantined,
    )
    session.add(cand)
    await session.commit()
    await session.refresh(cand)
    return cand


def _make_service(session, provider, *, embedding_model=None, settings: Settings | None = None):
    cfg = settings or Settings(gemini_api_key="test-key", gemini_max_retries=1)
    skill_repo = SkillRepository(session)
    role_repo = RoleRepository(session)
    skill_alias_repo = SkillAliasRepository(session)
    role_alias_repo = RoleAliasRepository(session)
    norm_service = NormalizationService(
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
        normalization_service=norm_service,
        embedding_repo=SkillEmbeddingRepository(session),
        domain_repo=DomainRepository(session),
        embedding_model=embedding_model,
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


# --- Provider tests ---


@pytest.mark.anyio
async def test_gemini_model_default_env_override_and_sdk_forwarding(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    default_settings = Settings(_env_file=None)
    assert default_settings.gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom-override")
    overridden_settings = Settings(_env_file=None)
    assert overridden_settings.gemini_model == "gemini-custom-override"

    captured_calls = []

    def _fake_generate_content(**kwargs):
        captured_calls.append(kwargs)
        return SimpleNamespace(
            text=json.dumps(
                {
                    "outcome": "NEEDS_REVIEW",
                    "suggested_canonical_id": None,
                    "confidence_score": 0.5,
                    "explanation": "Model forwarding check.",
                    "supporting_evidence": [],
                    "suggested_domains": [],
                    "uncertainty_notes": None,
                }
            )
        )

    provider = GeminiCandidateAnalysisProvider(
        api_key="dummy-test-key",
        model_id=overridden_settings.gemini_model,
        client_factory=lambda _k: SimpleNamespace(models=SimpleNamespace(generate_content=_fake_generate_content)),
    )
    await provider.classify_candidate(system_prompt="sys", user_prompt="usr", timeout_seconds=5.0)
    assert len(captured_calls) == 1
    assert captured_calls[0]["model"] == "gemini-custom-override"


@pytest.mark.anyio
async def test_gemini_provider_valid_malformed_timeout_quota_transient_and_missing_key():
    # Missing API key
    no_key = GeminiCandidateAnalysisProvider(api_key="", model_id="gemini-2.5-flash")
    with pytest.raises(ProviderConfigurationError):
        await no_key.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=2.0)

    # Valid structured JSON (including fenced JSON)
    valid_json = json.dumps(
        {
            "outcome": "MAP_EXISTING",
            "suggested_canonical_id": "SK-000002",
            "confidence_score": 0.91,
            "explanation": "Matches FastAPI.",
            "supporting_evidence": ["Exact semantic match"],
            "suggested_domains": ["DOM-IT"],
            "uncertainty_notes": None,
        }
    )
    ok_client = SimpleNamespace(
        models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text=f"```json\n{valid_json}\n```"))
    )
    ok_provider = GeminiCandidateAnalysisProvider(
        api_key="secret-key", model_id="gemini-2.5-flash", client_factory=lambda _k: ok_client
    )
    parsed = await ok_provider.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=5.0)
    assert parsed["outcome"] == "MAP_EXISTING"

    # Malformed JSON
    bad_json_client = SimpleNamespace(
        models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text="{not-valid-json"))
    )
    bad_provider = GeminiCandidateAnalysisProvider(
        api_key="secret-key", model_id="gemini-2.5-flash", client_factory=lambda _k: bad_json_client
    )
    with pytest.raises(ProviderResponseFormatError):
        await bad_provider.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=5.0)

    # Invalid enum caught by Pydantic
    with pytest.raises(ValidationError):
        GeminiStructuredOutput.model_validate(
            {
                "outcome": "AUTO_APPROVE",
                "confidence_score": 0.9,
                "explanation": "Invalid",
            }
        )

    # Timeout
    def _slow(**_):
        import time
        time.sleep(0.2)
        return SimpleNamespace(text="{}")

    slow_provider = GeminiCandidateAnalysisProvider(
        api_key="secret-key",
        model_id="gemini-2.5-flash",
        client_factory=lambda _k: SimpleNamespace(models=SimpleNamespace(generate_content=_slow)),
    )
    with pytest.raises(ProviderTimeoutError):
        await slow_provider.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=0.05)

    # Quota exhaustion (429 + Retry-After)
    class _QuotaErr(Exception):
        code = 429

    quota_provider = GeminiCandidateAnalysisProvider(
        api_key="secret-key",
        model_id="gemini-2.5-flash",
        client_factory=lambda _k: SimpleNamespace(
            models=SimpleNamespace(
                generate_content=lambda **_: (_ for _ in ()).throw(
                    _QuotaErr("RESOURCE_EXHAUSTED retry-after: 12 https://secret.url/key=abc")
                )
            )
        ),
    )
    with pytest.raises(ProviderQuotaError) as exc_info:
        await quota_provider.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=5.0)
    assert exc_info.value.retry_after_seconds == 12.0
    assert "secret.url" not in exc_info.value.sanitized_message

    # Transient 503 error
    class _TransientErr(Exception):
        code = 503

    transient_provider = GeminiCandidateAnalysisProvider(
        api_key="secret-key",
        model_id="gemini-2.5-flash",
        client_factory=lambda _k: SimpleNamespace(
            models=SimpleNamespace(generate_content=lambda **_: (_ for _ in ()).throw(_TransientErr("503 unavailable")))
        ),
    )
    with pytest.raises(ProviderTransientError):
        await transient_provider.classify_candidate(system_prompt="s", user_prompt="u", timeout_seconds=5.0)


# --- Context retrieval tests ---


@pytest.mark.anyio
async def test_context_retrieval_skills_roles_embeddings_and_exclusions(setup_db):
    async with TestingSessionLocal() as session:
        await _seed_catalog(session)
        retriever = _make_service(session, _FakeProvider([]), embedding_model=_FakeEmbeddingModel()).context_retriever

        # Skill exact match
        c_exact = await _add_candidate(session, entity_type="SKILL", submitted_name="Python")
        res_exact = await retriever.retrieve_context(c_exact)
        assert any(r["canonical_id"] == "SK-000001" for r in res_exact)

        # Verified alias
        c_alias = await _add_candidate(session, entity_type="SKILL", submitted_name="Py3")
        res_alias = await retriever.retrieve_context(c_alias)
        assert res_alias[0]["canonical_id"] == "SK-000001"

        # Semantic retrieval via pre-existing SkillEmbedding
        c_sem = await _add_candidate(
            session, entity_type="SKILL", submitted_name="ASGI Web Toolkit", description="Python web"
        )
        res_sem = await retriever.retrieve_context(c_sem)
        assert any(r["canonical_id"] == "SK-000002" and r["match_source"] == "SEMANTIC_EMBEDDING" for r in res_sem)

        # No embedding model available still works via lexical/normalization
        retriever_no_emb = _make_service(session, _FakeProvider([]), embedding_model=None).context_retriever
        res_no_emb = await retriever_no_emb.retrieve_context(c_exact)
        assert any(r["canonical_id"] == "SK-000001" for r in res_no_emb)

        # Role lexical retrieval & inactive exclusion
        c_role = await _add_candidate(session, entity_type="ROLE", submitted_name="Backend Engineer")
        res_role = await retriever.retrieve_context(c_role)
        assert any(r["canonical_id"] == "RL-000001" for r in res_role)
        assert all(r["canonical_id"] != "RL-000099" for r in res_role)

        # Inactive skill excluded & cross-entity-type excluded
        c_retired = await _add_candidate(session, entity_type="SKILL", submitted_name="Retired COBOL")
        res_retired = await retriever.retrieve_context(c_retired)
        assert all(r["canonical_id"] != "SK-000099" for r in res_retired)
        assert all(r["canonical_id"].startswith("SK-") for r in res_retired)

        # Empty retrieval result
        c_empty = await _add_candidate(session, entity_type="SKILL", submitted_name="Zyxwvut999")
        res_empty = await retriever_no_emb.retrieve_context(c_empty)
        assert res_empty == []


# --- Service & governance tests ---


@pytest.mark.anyio
async def test_service_outcomes_idempotency_batch_limits_and_governance_isolation(setup_db):
    async with TestingSessionLocal() as session:
        await _seed_catalog(session)

        c1 = await _add_candidate(session, entity_type="SKILL", submitted_name="Fast API")
        c2 = await _add_candidate(session, entity_type="SKILL", submitted_name="QuantumDB")
        c3 = await _add_candidate(session, entity_type="SKILL", submitted_name="asdfghjkl")
        c4 = await _add_candidate(session, entity_type="ROLE", submitted_name="Platform Lead")
        c_non_pending = await _add_candidate(session, entity_type="SKILL", submitted_name="OldItem", review_status="REJECTED")
        c_quar = await _add_candidate(session, entity_type="SKILL", submitted_name="TestItem", is_quarantined=True)

        provider = _FakeProvider(
            [
                {
                    "outcome": "MAP_EXISTING",
                    "suggested_canonical_id": "SK-000002",
                    "confidence_score": 0.93,
                    "explanation": "Spacing variation of FastAPI.",
                    "supporting_evidence": ["Matches SK-000002"],
                    "suggested_domains": ["DOM-IT"],
                    "uncertainty_notes": None,
                },
                {
                    "outcome": "NEW_ENTITY",
                    "suggested_canonical_id": None,
                    "confidence_score": 0.85,
                    "explanation": "Distinct technology.",
                    "supporting_evidence": ["No canonical match"],
                    "suggested_domains": ["DOM-DATA"],
                    "uncertainty_notes": None,
                },
                {
                    "outcome": "REJECT",
                    "suggested_canonical_id": None,
                    "confidence_score": 0.96,
                    "explanation": "Gibberish input.",
                    "supporting_evidence": ["Random characters"],
                    "suggested_domains": [],
                    "uncertainty_notes": None,
                },
                {
                    "outcome": "NEEDS_REVIEW",
                    "suggested_canonical_id": None,
                    "confidence_score": 0.5,
                    "explanation": "Insufficient context.",
                    "supporting_evidence": ["Ambiguous role"],
                    "suggested_domains": [],
                    "uncertainty_notes": "Check domain",
                },
            ]
        )
        svc = _make_service(session, provider, embedding_model=_FakeEmbeddingModel())

        # >5 rejected before provider calls
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_5:
            await svc.analyze_batch([c1.candidate_entity_id, c2.candidate_entity_id, c3.candidate_entity_id, c4.candidate_entity_id, c_non_pending.candidate_entity_id, c_quar.candidate_entity_id])
        assert exc_5.value.status_code == 422
        assert len(provider.calls) == 0

        # Run batch of 5 (4 pending + 1 non-pending)
        resp = await svc.analyze_batch([c1.candidate_entity_id, c2.candidate_entity_id, c3.candidate_entity_id, c4.candidate_entity_id, c_non_pending.candidate_entity_id])
        assert resp.completed_count == 4
        assert resp.skipped_count == 1
        assert [r.analysis.recommended_outcome for r in resp.results[:4]] == [
            "MAP_EXISTING",
            "NEW_ENTITY",
            "REJECT",
            "NEEDS_REVIEW",
        ]

        # Quarantined skipped & unchanged c1 reused without calling provider
        resp2 = await svc.analyze_batch([c1.candidate_entity_id, c_quar.candidate_entity_id])
        assert resp2.reused_count == 1
        assert resp2.skipped_count == 1
        assert len(provider.calls) == 4  # unchanged!

        # Content change triggers new analysis
        c1.description = "Updated description for Fast API"
        await session.commit()
        provider._responses.append(
            {
                "outcome": "MAP_EXISTING",
                "suggested_canonical_id": "SK-000002",
                "confidence_score": 0.97,
                "explanation": "Updated analysis.",
                "supporting_evidence": [],
                "suggested_domains": [],
                "uncertainty_notes": None,
            }
        )
        resp3 = await svc.analyze_batch([c1.candidate_entity_id])
        assert resp3.completed_count == 1

        # Prompt version change triggers new analysis
        svc.settings = Settings(gemini_api_key="test-key", candidate_analysis_prompt_version="v2")
        provider._responses.append(
            {
                "outcome": "MAP_EXISTING",
                "suggested_canonical_id": "SK-000002",
                "confidence_score": 0.98,
                "explanation": "v2 prompt analysis.",
                "supporting_evidence": [],
                "suggested_domains": [],
                "uncertainty_notes": None,
            }
        )
        resp4 = await svc.analyze_batch([c1.candidate_entity_id])
        assert resp4.completed_count == 1

        # Governance isolation: candidates still PENDING, canonical tables untouched
        for cid in (c1.candidate_entity_id, c2.candidate_entity_id, c3.candidate_entity_id, c4.candidate_entity_id):
            refreshed = await session.get(CandidateEntity, cid)
            assert refreshed.review_status == "PENDING"
            assert refreshed.resolution_outcome is None
            assert refreshed.matched_entity_id is None


@pytest.mark.anyio
async def test_service_hallucinated_id_partial_failure_quota_stop_and_pii_redaction(setup_db):
    async with TestingSessionLocal() as session:
        await _seed_catalog(session)
        c1 = await _add_candidate(
            session,
            entity_type="SKILL",
            submitted_name="Custom Skill",
            description="Contact alice@example.com or +1 555-123-4567 at https://secret.example.com/cv",
            submission_context="Email bob@test.org",
        )
        c2 = await _add_candidate(session, entity_type="SKILL", submitted_name="Second Skill")
        c3 = await _add_candidate(session, entity_type="SKILL", submitted_name="Third Skill")

        # PII redaction check
        assert "[redacted-email]" in (sanitize_candidate_text(c1.description) or "")
        assert "[redacted-url]" in (sanitize_candidate_text(c1.description) or "")
        assert "[redacted-phone]" in (sanitize_candidate_text(c1.description) or "")
        _, user_prompt = build_candidate_analysis_prompts(c1, [], [], prompt_version="v1")
        assert "alice@example.com" not in user_prompt
        assert "bob@test.org" not in user_prompt

        # c1 returns hallucinated SK-999999 -> downgraded to NEEDS_REVIEW
        # c2 hits quota exhaustion -> FAILED, c3 -> SKIPPED_QUOTA_EXHAUSTED
        provider = _FakeProvider(
            [
                {
                    "outcome": "MAP_EXISTING",
                    "suggested_canonical_id": "SK-999999",
                    "confidence_score": 0.9,
                    "explanation": "Hallucinated.",
                    "supporting_evidence": [],
                    "suggested_domains": [],
                    "uncertainty_notes": None,
                },
                ProviderQuotaError("429 quota exhausted", retry_after_seconds=30),
            ]
        )
        c1_id = c1.candidate_entity_id
        c2_id = c2.candidate_entity_id
        c3_id = c3.candidate_entity_id
        svc = _make_service(session, provider)
        resp = await svc.analyze_batch([c1_id, c2_id, c3_id])
        assert resp.completed_count == 1
        assert resp.failed_count == 1
        assert resp.skipped_count == 1
        assert resp.quota_exhausted is True
        assert resp.results[0].analysis.recommended_outcome == "NEEDS_REVIEW"
        assert resp.results[0].analysis.suggested_canonical_id is None
        assert resp.results[1].status == "FAILED"
        assert resp.results[2].status == "SKIPPED_QUOTA_EXHAUSTED"

        # Failed c2 can be retried successfully
        provider._responses.append(
            {
                "outcome": "NEW_ENTITY",
                "suggested_canonical_id": None,
                "confidence_score": 0.8,
                "explanation": "Retry worked.",
                "supporting_evidence": [],
                "suggested_domains": [],
                "uncertainty_notes": None,
            }
        )
        retry_resp = await svc.analyze_batch([c2_id])
        assert retry_resp.completed_count == 1


# --- API endpoint tests ---


@pytest.mark.anyio
async def test_api_endpoints_rbac_batch_size_history_and_safe_errors(
    client, admin_headers, hr_headers, user_headers, service_headers
):
    async with TestingSessionLocal() as session:
        await _seed_catalog(session)
        c1 = await _add_candidate(session, entity_type="SKILL", submitted_name="Fast API")
        cid = str(c1.candidate_entity_id)

    fake_provider = _FakeProvider(
        [
            {
                "outcome": "MAP_EXISTING",
                "suggested_canonical_id": "SK-000002",
                "confidence_score": 0.91,
                "explanation": "Matches FastAPI.",
                "supporting_evidence": ["Normalized match"],
                "suggested_domains": ["DOM-IT"],
                "uncertainty_notes": None,
            }
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: fake_provider
    app.dependency_overrides[get_embedding_model] = lambda: None
    try:
        # Non-admin callers blocked
        for hdrs in (user_headers, hr_headers, service_headers):
            r = await client.post("/ssks/candidates/entities/analyze-batch", json={"candidate_entity_ids": [cid]}, headers=hdrs)
            assert r.status_code in (401, 403)

        # Batch > 5 rejected with 422
        six_ids = [str(uuid.uuid4()) for _ in range(6)]
        r_422 = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": six_ids},
            headers=admin_headers,
        )
        assert r_422.status_code == 422

        # Admin batch analyze succeeds
        r_ok = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [cid]},
            headers=admin_headers,
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["completed_count"] == 1
        assert body["results"][0]["analysis"]["recommended_outcome"] == "MAP_EXISTING"
        assert "error_message" not in body["results"][0]["analysis"]

        # History & latest endpoints
        r_hist = await client.get(f"/ssks/candidates/entities/{cid}/analyses", headers=admin_headers)
        assert r_hist.status_code == 200
        assert r_hist.json()["total"] == 1

        r_latest = await client.get(f"/ssks/candidates/entities/{cid}/analyses/latest", headers=admin_headers)
        assert r_latest.status_code == 200
        assert r_latest.json()["recommended_outcome"] == "MAP_EXISTING"

        # Invalid / missing candidate ID
        r_missing = await client.get(
            f"/ssks/candidates/entities/{uuid.uuid4()}/analyses/latest",
            headers=admin_headers,
        )
        assert r_missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)
        app.dependency_overrides.pop(get_embedding_model, None)
