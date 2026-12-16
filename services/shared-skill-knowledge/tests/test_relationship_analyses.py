import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.api.dependencies import get_candidate_analysis_provider
from app.main import app
from app.models.aliases import SkillAlias
from app.models.core import Domain, Skill
from app.models.relationships import CandidateSkillRelationship, SkillDomain, SkillRelationship
from app.repositories.relationship_analyses import CandidateRelationshipAnalysisRepository
from app.services.gemini_provider import (
    ProviderQuotaError,
    ProviderResponseFormatError,
    ProviderTimeoutError,
)
from app.services.relationship_context import RelationshipContextRetriever
from app.services.relationship_prompts import build_relationship_analysis_prompts
from tests.conftest import TestingSessionLocal, make_jwt


class _StubRelationshipProvider:
    def __init__(self, responses: list[dict | Exception] | None = None):
        self.model_id = "gemini-3.5-flash-lite"
        self.responses = list(responses or [])
        self.calls: list[dict] = []

    async def classify_candidate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float,
        model_id: str | None = None,
    ) -> dict:
        idx = len(self.calls)
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "timeout_seconds": timeout_seconds,
                "model_id": model_id,
            }
        )
        if idx < len(self.responses):
            item = self.responses[idx]
            if isinstance(item, Exception):
                raise item
            return item
        return self.responses[-1]


async def _seed_skills_and_candidates(count: int = 2, *, target_status: str = "ACTIVE") -> list[str]:
    async with TestingSessionLocal() as session:
        if (await session.get(Domain, "DOM_ENG")) is None:
            session.add(Domain(domain_id="DOM_ENG", name="Engineering", code="ENG", status="ACTIVE"))

        skills = [
            ("SK-SRC", "Python", "SOFTWARE_OR_TOOL", "TECHNICAL", "ACTIVE"),
            ("SK-TGT", "FastAPI", "SOFTWARE_OR_TOOL", "TECHNICAL", target_status),
            ("SK-NBR1", "Pydantic", "SOFTWARE_OR_TOOL", "TECHNICAL", "ACTIVE"),
            ("SK-NBR2", "RetiredTool", "SOFTWARE_OR_TOOL", "TECHNICAL", "RETIRED"),
        ]
        for sid, name, stype, snat, status in skills:
            if (await session.get(Skill, sid)) is None:
                session.add(
                    Skill(
                        skill_id=sid,
                        preferred_name=name,
                        skill_type=stype,
                        skill_nature=snat,
                        description=f"Canonical description for {name}.",
                        status=status,
                    )
                )
        await session.flush()

        if (await session.get(SkillDomain, ("SK-SRC", "DOM_ENG"))) is None:
            session.add(SkillDomain(skill_id="SK-SRC", domain_id="DOM_ENG"))

        existing_alias = (
            await session.execute(
                select(SkillAlias).where(
                    SkillAlias.skill_id == "SK-SRC",
                    SkillAlias.normalized_alias == "python 3",
                )
            )
        ).scalar_one_or_none()
        if existing_alias is None:
            session.add(
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-SRC",
                    alias_text="Python 3",
                    normalized_alias="python 3",
                    verification_status="VERIFIED",
                )
            )

        existing_nbr1 = (
            await session.execute(
                select(SkillRelationship).where(
                    SkillRelationship.source_skill_id == "SK-TGT",
                    SkillRelationship.target_skill_id == "SK-NBR1",
                    SkillRelationship.relationship_type == "RELATED_TO",
                )
            )
        ).scalar_one_or_none()
        if existing_nbr1 is None:
            session.add(
                SkillRelationship(
                    relationship_id=uuid.uuid4(),
                    source_skill_id="SK-TGT",
                    target_skill_id="SK-NBR1",
                    relationship_type="RELATED_TO",
                    verification_status="VERIFIED",
                )
            )

        existing_nbr2 = (
            await session.execute(
                select(SkillRelationship).where(
                    SkillRelationship.source_skill_id == "SK-TGT",
                    SkillRelationship.target_skill_id == "SK-NBR2",
                    SkillRelationship.relationship_type == "RELATED_TO",
                )
            )
        ).scalar_one_or_none()
        if existing_nbr2 is None:
            session.add(
                SkillRelationship(
                    relationship_id=uuid.uuid4(),
                    source_skill_id="SK-TGT",
                    target_skill_id="SK-NBR2",
                    relationship_type="RELATED_TO",
                    verification_status="VERIFIED",
                )
            )
        await session.commit()

    ids: list[str] = []
    async with TestingSessionLocal() as session:
        for idx in range(count):
            cid = uuid.uuid4()
            # Alternate direction/type slightly only when needed; use unique proposed_relationship_type if same pair.
            rel_types = ["PREREQUISITE_OF", "RELATED_TO", "PART_OF", "BROADER_THAN", "NARROWER_THAN", "EQUIVALENT_TO"]
            session.add(
                CandidateSkillRelationship(
                    candidate_relationship_id=cid,
                    source_skill_id="SK-SRC",
                    target_skill_id="SK-TGT",
                    proposed_relationship_type=rel_types[idx % len(rel_types)],
                    confidence_score=0.81,
                    review_status="PENDING",
                    evidence_description=f"Observed together in backend service requirements #{idx}.",
                )
            )
            ids.append(str(cid))
        await session.commit()
    return ids


@pytest.mark.anyio
async def test_relationship_context_retriever_is_read_only_and_active_only(client: AsyncClient):
    ids = await _seed_skills_and_candidates(1)
    async with TestingSessionLocal() as session:
        cand = await session.get(CandidateSkillRelationship, uuid.UUID(ids[0]))
        assert cand is not None
        ctx = await RelationshipContextRetriever(session).retrieve_context(cand, top_k=1)

        assert ctx["source_skill"]["skill_id"] == "SK-SRC"
        assert ctx["target_skill"]["skill_id"] == "SK-TGT"
        assert "Python 3" in ctx["source_skill"]["verified_aliases"]
        # Retired neighbour SK-NBR2 must be excluded; top_k=1 caps active neighbours.
        assert len(ctx["neighbour_relationships"]) == 1
        assert ctx["neighbour_relationships"][0]["neighbour_skill_name"] == "Pydantic"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "rel_type",
    [
        "EQUIVALENT_TO",
        "BROADER_THAN",
        "NARROWER_THAN",
        "PART_OF",
        "PREREQUISITE_OF",
        "RELATED_TO",
    ],
)
async def test_all_six_relationship_types_and_no_mutation_of_candidate_or_graph(
    client: AsyncClient, rel_type: str
):
    ids = await _seed_skills_and_candidates(1)
    provider = _StubRelationshipProvider(
        [
            {
                "assessment_outcome": "PROPOSE_RELATIONSHIP",
                "suggested_relationship_type": rel_type,
                "source_skill_id": "SK-SRC",
                "target_skill_id": "SK-TGT",
                "confidence_score": 0.88,
                "explanation": f"Verified {rel_type} direction from SK-SRC to SK-TGT.",
                "supporting_evidence": ["Canonical descriptions align"],
                "uncertainty_notes": None,
            }
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": ids},
            headers=admin_headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["completed_count"] == 1
        analysis = body["results"][0]["analysis"]
        assert analysis["assessment_outcome"] == "PROPOSE_RELATIONSHIP"
        assert analysis["suggested_relationship_type"] == rel_type

        # Verify candidate review_status and canonical graph count remain untouched.
        async with TestingSessionLocal() as session:
            cand = await session.get(CandidateSkillRelationship, uuid.UUID(ids[0]))
            assert cand is not None
            assert cand.review_status == "PENDING"
            assert cand.canonical_relationship_id is None
            canonical_count = (
                await session.execute(select(func.count()).select_from(SkillRelationship))
            ).scalar_one()
            assert canonical_count == 2
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)


@pytest.mark.anyio
@pytest.mark.parametrize("outcome", ["NO_RELATION", "INSUFFICIENT_EVIDENCE"])
async def test_non_relationship_outcomes_clear_type_and_allow_human_assess(
    client: AsyncClient, outcome: str
):
    ids = await _seed_skills_and_candidates(1)
    provider = _StubRelationshipProvider(
        [
            {
                "assessment_outcome": outcome,
                "suggested_relationship_type": None,
                "source_skill_id": "SK-SRC",
                "target_skill_id": "SK-TGT",
                "confidence_score": 0.77,
                "explanation": f"Assessed as {outcome}.",
                "supporting_evidence": ["No direct dependency"],
                "uncertainty_notes": None,
            }
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": ids},
            headers=admin_headers,
        )
        assert res.status_code == 200
        analysis = res.json()["results"][0]["analysis"]
        assert analysis["assessment_outcome"] == outcome
        assert analysis["suggested_relationship_type"] is None

        # Human admin performs final ASSESS review.
        rev_res = await client.patch(
            f"/ssks/candidates/relationships/{ids[0]}/review",
            json={"action": "ASSESS", "assessment_outcome": outcome, "review_note": "Confirmed by admin"},
            headers=admin_headers,
        )
        assert rev_res.status_code == 200
        assert rev_res.json()["review_status"] == "ASSESSED"
        assert rev_res.json()["assessment_outcome"] == outcome
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)


@pytest.mark.anyio
async def test_direction_reversal_and_inactive_skills_downgrade_to_needs_review(client: AsyncClient):
    ids_active = await _seed_skills_and_candidates(1, target_status="ACTIVE")
    provider_reversed = _StubRelationshipProvider(
        [
            {
                "assessment_outcome": "PROPOSE_RELATIONSHIP",
                "suggested_relationship_type": "PREREQUISITE_OF",
                "source_skill_id": "SK-TGT",
                "target_skill_id": "SK-SRC",
                "confidence_score": 0.95,
                "explanation": "Reversed direction.",
                "supporting_evidence": [],
                "uncertainty_notes": None,
            }
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider_reversed
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": ids_active},
            headers=admin_headers,
        )
        assert res.status_code == 200
        a = res.json()["results"][0]["analysis"]
        assert a["assessment_outcome"] == "NEEDS_REVIEW"
        assert a["suggested_relationship_type"] is None
        assert a["confidence_score"] <= 0.4
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)

    # Inactive target skill must also downgrade to NEEDS_REVIEW.
    async with TestingSessionLocal() as session:
        tgt = await session.get(Skill, "SK-TGT")
        assert tgt is not None
        tgt.status = "RETIRED"
        await session.commit()

    ids_inactive = await _seed_skills_and_candidates(2, target_status="RETIRED")
    provider_valid = _StubRelationshipProvider(
        [
            {
                "assessment_outcome": "PROPOSE_RELATIONSHIP",
                "suggested_relationship_type": "RELATED_TO",
                "source_skill_id": "SK-SRC",
                "target_skill_id": "SK-TGT",
                "confidence_score": 0.9,
                "explanation": "Target is retired.",
                "supporting_evidence": [],
                "uncertainty_notes": None,
            }
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: provider_valid
    try:
        admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
        res2 = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": [ids_inactive[1]]},
            headers=admin_headers,
        )
        assert res2.status_code == 200
        a2 = res2.json()["results"][0]["analysis"]
        assert a2["assessment_outcome"] == "NEEDS_REVIEW"
        assert a2["suggested_relationship_type"] is None
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)


@pytest.mark.anyio
async def test_dynamic_settings_retries_quota_idempotency_history_and_rbac(client: AsyncClient):
    ids = await _seed_skills_and_candidates(3)
    admin_headers = {"Authorization": f"Bearer {make_jwt(role='admin')}"}
    hr_headers = {"Authorization": f"Bearer {make_jwt(role='hr')}"}

    # RBAC: unauthenticated -> 401, HR -> 403.
    assert (await client.post("/ssks/candidates/relationships/analyze-batch", json={"candidate_relationship_ids": ids[:1]})).status_code == 401
    assert (
        await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": ids[:1]},
            headers=hr_headers,
        )
    ).status_code == 403

    # Absolute ceiling 20 rejects 21 IDs.
    assert (
        await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": [str(uuid.uuid4()) for _ in range(21)]},
            headers=admin_headers,
        )
    ).status_code == 422

    # Dynamic batch limit = 2 rejects 3 IDs.
    assert (
        await client.put(
            "/ssks/settings/RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE",
            json={"value": 2},
            headers=admin_headers,
        )
    ).status_code == 200
    assert (
        await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": ids},
            headers=admin_headers,
        )
    ).status_code == 422

    # Configure dynamic model, timeout, retries.
    await client.put("/ssks/settings/AI_PROVIDER_MODEL", json={"value": "gemini-2.5-flash"}, headers=admin_headers)
    await client.put("/ssks/settings/AI_PROVIDER_TIMEOUT_SECONDS", json={"value": 35}, headers=admin_headers)
    await client.put("/ssks/settings/AI_PROVIDER_MAX_RETRIES", json={"value": 1}, headers=admin_headers)

    # First call fails with invalid format -> FAILED, then retry succeeds.
    bad_provider = _StubRelationshipProvider([ProviderResponseFormatError("Bad JSON")])
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: bad_provider
    try:
        res_fail = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": [ids[0]]},
            headers=admin_headers,
        )
        assert res_fail.status_code == 200
        assert res_fail.json()["failed_count"] == 1
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)

    good_provider = _StubRelationshipProvider(
        [
            ProviderTimeoutError("Transient timeout"),
            {
                "assessment_outcome": "PROPOSE_RELATIONSHIP",
                "suggested_relationship_type": "PREREQUISITE_OF",
                "source_skill_id": "SK-SRC",
                "target_skill_id": "SK-TGT",
                "confidence_score": 0.9,
                "explanation": "Retry succeeded.",
                "supporting_evidence": ["Sequential execution"],
                "uncertainty_notes": None,
            },
            ProviderQuotaError("Quota exceeded", retry_after_seconds=60),
        ]
    )
    app.dependency_overrides[get_candidate_analysis_provider] = lambda: good_provider
    try:
        # Retry ids[0] (succeeds after 1 timeout retry) + ids[1] (quota error).
        res_ok = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": [ids[0], ids[1]]},
            headers=admin_headers,
        )
        assert res_ok.status_code == 200
        data = res_ok.json()
        assert data["completed_count"] == 1
        assert data["failed_count"] == 1
        assert data["quota_exhausted"] is True
        assert data["results"][0]["analysis"]["model_id"] == "gemini-2.5-flash"
        assert good_provider.calls[0]["timeout_seconds"] == 35.0

        # Idempotency: re-running ids[0] reuses COMPLETED row.
        res_reuse = await client.post(
            "/ssks/candidates/relationships/analyze-batch",
            json={"candidate_relationship_ids": [ids[0]]},
            headers=admin_headers,
        )
        assert res_reuse.status_code == 200
        assert res_reuse.json()["reused_count"] == 1

        # History and latest endpoints.
        hist_res = await client.get(
            f"/ssks/candidates/relationships/{ids[0]}/analyses",
            headers=admin_headers,
        )
        assert hist_res.status_code == 200
        assert hist_res.json()["total"] == 2
        latest_res = await client.get(
            f"/ssks/candidates/relationships/{ids[0]}/analyses/latest",
            headers=admin_headers,
        )
        assert latest_res.status_code == 200
        assert latest_res.json()["analysis_status"] == "COMPLETED"
    finally:
        app.dependency_overrides.pop(get_candidate_analysis_provider, None)

    # Duplicate PENDING prevention & prompt max_input_characters enforcement.
    async with TestingSessionLocal() as session:
        repo = CandidateRelationshipAnalysisRepository(session)
        await repo.create_pending(
            candidate_relationship_id=uuid.UUID(ids[2]),
            content_hash="a" * 64,
            prompt_version="v1",
            model_id="gemini-3.5-flash-lite",
        )
        await session.commit()

        from app.repositories.base import ConflictError

        with pytest.raises(ConflictError):
            await repo.create_pending(
                candidate_relationship_id=uuid.UUID(ids[2]),
                content_hash="a" * 64,
                prompt_version="v1",
                model_id="gemini-3.5-flash-lite",
            )
        await session.rollback()

        cand = await session.get(CandidateSkillRelationship, uuid.UUID(ids[2]))
        assert cand is not None
        with pytest.raises(ValueError, match="RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS"):
            build_relationship_analysis_prompts(
                cand,
                {"source_skill": None, "target_skill": None},
                prompt_version="v1",
                max_input_characters=50,
            )
