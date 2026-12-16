import uuid

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_candidate_analysis_provider
from app.main import app
from app.models.core import Domain, Skill
from app.repositories.candidate_analyses import CandidateAnalysisRepository
from app.services.candidate_prompts import build_candidate_analysis_prompts
from app.services.gemini_provider import ProviderQuotaError, ProviderTimeoutError
from tests.conftest import TestingSessionLocal, make_jwt


class _RecordingProvider:
    def __init__(self, *, fail_timeouts: int = 0, fail_quota_after: int | None = None):
        self.model_id = "gemini-3.5-flash-lite"
        self.calls: list[dict] = []
        self.fail_timeouts = fail_timeouts
        self.fail_quota_after = fail_quota_after

    async def classify_candidate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
        model_id: str | None = None,
    ) -> dict:
        call_index = len(self.calls)
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "timeout_seconds": timeout_seconds,
                "model_id": model_id,
            }
        )
        if self.fail_quota_after is not None and call_index >= self.fail_quota_after:
            raise ProviderQuotaError("Quota exceeded", retry_after_seconds=30)
        if call_index < self.fail_timeouts:
            raise ProviderTimeoutError("Timed out")
        return {
            "outcome": "NEW_ENTITY",
            "suggested_canonical_id": None,
            "confidence_score": 0.91,
            "explanation": "Distinct skill verified by recording provider.",
            "supporting_evidence": ["Distinct concept"],
            "suggested_domains": ["DOM_TECH"],
            "uncertainty_notes": None,
        }


async def _seed_pending_candidates(count: int) -> list[str]:
    ids: list[str] = []
    async with TestingSessionLocal() as session:
        if (await session.get(Domain, "DOM_TECH")) is None:
            session.add(Domain(domain_id="DOM_TECH", name="Technology", code="TECH", status="ACTIVE"))
        for idx in range(5):
            sid = f"SKL_SEED_{idx}"
            if (await session.get(Skill, sid)) is None:
                session.add(
                    Skill(
                        skill_id=sid,
                        preferred_name=f"Dynamic Skill {idx}",
                        skill_type="SOFTWARE_OR_TOOL",
                        skill_nature="TECHNICAL",
                        description="Canonical seed skill for context retrieval.",
                        status="ACTIVE",
                    )
                )
        await session.commit()

    from app.models.candidates import CandidateEntity

    async with TestingSessionLocal() as session:
        for idx in range(count):
            cid = uuid.uuid4()
            session.add(
                CandidateEntity(
                    candidate_entity_id=cid,
                    entity_type="SKILL",
                    submitted_name=f"Dynamic Skill Candidate {idx}",
                    normalized_name=f"dynamic skill candidate {idx}",
                    description="A detailed candidate description for dynamic settings testing.",
                    proposed_skill_type="SOFTWARE_OR_TOOL",
                    proposed_skill_nature="TECHNICAL",
                    proposed_domain_ids=["DOM_TECH"],
                    submission_context="Posted in job market intelligence feed.",
                    review_status="PENDING",
                )
            )
            ids.append(str(cid))
        await session.commit()
    return ids


@pytest.mark.anyio
async def test_dynamic_batch_limit_and_absolute_ceiling_without_restart(client: AsyncClient):
    provider = _RecordingProvider()
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        candidate_ids = await _seed_pending_candidates(8)

        # Default limit is 5: 6 candidates must fail with 422.
        res_over_default = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": candidate_ids[:6]},
            headers=admin_headers,
        )
        assert res_over_default.status_code == 422

        # Raise setting to 8 without restart: 8 candidates succeed.
        res_set_8 = await client.put(
            "/ssks/settings/ENTITY_ANALYSIS_MAX_BATCH_SIZE",
            json={"value": 8},
            headers=admin_headers,
        )
        assert res_set_8.status_code == 200

        res_batch_8 = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": candidate_ids},
            headers=admin_headers,
        )
        assert res_batch_8.status_code == 200
        assert res_batch_8.json()["completed_count"] == 8

        # Lower setting to 2 without restart: 3 candidates must fail with 422.
        res_set_2 = await client.put(
            "/ssks/settings/ENTITY_ANALYSIS_MAX_BATCH_SIZE",
            json={"value": 2},
            headers=admin_headers,
        )
        assert res_set_2.status_code == 200
        res_over_2 = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": candidate_ids[:3]},
            headers=admin_headers,
        )
        assert res_over_2.status_code == 422

        # Absolute server ceiling (20) rejects 21 IDs at schema validation.
        res_over_ceiling = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [str(uuid.uuid4()) for _ in range(21)]},
            headers=admin_headers,
        )
        assert res_over_ceiling.status_code == 422
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)


@pytest.mark.anyio
async def test_dynamic_model_timeout_retries_top_k_and_input_budget(client: AsyncClient):
    provider = _RecordingProvider(fail_timeouts=1)
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        candidate_ids = await _seed_pending_candidates(2)

        assert (
            await client.put(
                "/ssks/settings/AI_PROVIDER_MODEL",
                json={"value": "gemini-2.5-flash"},
                headers=admin_headers,
            )
        ).status_code == 200
        assert (
            await client.put(
                "/ssks/settings/AI_PROVIDER_TIMEOUT_SECONDS",
                json={"value": 45},
                headers=admin_headers,
            )
        ).status_code == 200
        assert (
            await client.put(
                "/ssks/settings/AI_PROVIDER_MAX_RETRIES",
                json={"value": 1},
                headers=admin_headers,
            )
        ).status_code == 200
        assert (
            await client.put(
                "/ssks/settings/ENTITY_ANALYSIS_TOP_K_CONTEXT",
                json={"value": 2},
                headers=admin_headers,
            )
        ).status_code == 200
        assert (
            await client.put(
                "/ssks/settings/ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS",
                json={"value": 350},
                headers=admin_headers,
            )
        ).status_code == 200

        res = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [candidate_ids[0]]},
            headers=admin_headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["completed_count"] == 1
        analysis = body["results"][0]["analysis"]
        assert analysis["model_id"] == "gemini-2.5-flash"
        assert len(analysis["retrieved_candidates"]) <= 2

        # 1 timeout + 1 retry = 2 provider calls with dynamic model and timeout.
        assert len(provider.calls) == 2
        assert provider.calls[0]["model_id"] == "gemini-2.5-flash"
        assert provider.calls[0]["timeout_seconds"] == 45.0
        assert len(provider.calls[0]["user_prompt"]) <= 350
        assert "Dynamic Skill Candidate 0" in provider.calls[0]["user_prompt"]

        # Re-running same candidate reuses COMPLETED row (idempotency).
        res_reuse = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": [candidate_ids[0]]},
            headers=admin_headers,
        )
        assert res_reuse.status_code == 200
        assert res_reuse.json()["reused_count"] == 1
        assert len(provider.calls) == 2
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)


@pytest.mark.anyio
async def test_prompt_budget_error_and_quota_abort_and_manual_trigger_only(client: AsyncClient):
    # Direct prompt budget overflow raises clear ValueError while preserving submitted_name.
    from app.models.candidates import CandidateEntity

    cand = CandidateEntity(
        candidate_entity_id=uuid.uuid4(),
        entity_type="SKILL",
        submitted_name="X" * 140,
        description="Desc",
        review_status="PENDING",
    )
    with pytest.raises(ValueError, match="ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS"):
        build_candidate_analysis_prompts(
            cand,
            [],
            [],
            prompt_version="v1",
            max_input_characters=100,
        )

    # Submitting a candidate never triggers Gemini analysis automatically.
    service_headers = {"X-Internal-Service-Key": "test-internal-service-key-at-least-32-chars-long"}
    sub_res = await client.post(
        "/ssks/candidates/entities",
        json={
            "entity_type": "SKILL",
            "submitted_name": "Manual Trigger Only Skill",
            "source_component": "C01",
            "proposed_skill_type": "SOFTWARE_OR_TOOL",
            "proposed_skill_nature": "TECHNICAL",
        },
        headers=service_headers,
    )
    assert sub_res.status_code == 201
    created_id = uuid.UUID(sub_res.json()["candidate_entity_id"])
    async with TestingSessionLocal() as session:
        repo = CandidateAnalysisRepository(session)
        assert await repo.count_for_candidate(created_id) == 0

    # Quota exhaustion aborts remaining batch items.
    provider = _RecordingProvider(fail_quota_after=0)
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        ids = await _seed_pending_candidates(2)
        res = await client.post(
            "/ssks/candidates/entities/analyze-batch",
            json={"candidate_entity_ids": ids},
            headers=admin_headers,
        )
        assert res.status_code == 200
        data = res.json()
        assert data["quota_exhausted"] is True
        assert data["failed_count"] == 1
        assert data["skipped_count"] == 1
        assert data["results"][1]["status"] == "SKIPPED_QUOTA_EXHAUSTED"
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)
