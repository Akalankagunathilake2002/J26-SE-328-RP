"""Tests for saved_only RAG explanation retrieval, structured 404/400 codes, and skill lookup."""

from __future__ import annotations

import uuid

from tests.test_rag_grounded_explanations import (
    _StubLLMProvider,
    _seed_completed_role_analysis,
    make_sqlite_session_factory,
)
from tests.mock_db import run_coro
from app.api.dependencies import AuthenticatedUser, require_authenticated_user
import app.api.routers.analyses as analyses_router
from app.services.rag_explanation_service import RagExplanationService
from app.services.rag_retrieval import load_analysis_snapshot_for_rag, retrieve_grounded_context


def test_rag_saved_only_returns_structured_404_then_post_generates_and_distinguishes_errors(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        user_id, aid, async_session, test_app, client = _seed_completed_role_analysis(
            sync_session, monkeypatch
        )

        # Ensure Gemini key is unset to verify deterministic fallback on POST
        monkeypatch.setenv("GEMINI_API_KEY", "")

        # 1. GET with saved_only=true before generation returns structured EXPLANATION_NOT_FOUND (404)
        missing_saved = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert missing_saved.status_code == 404
        assert missing_saved.json()["detail"]["error_code"] == "EXPLANATION_NOT_FOUND"

        # 2. POST without Gemini key returns deterministic fallback (not cached permanently)
        fallback_resp = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert fallback_resp.status_code == 200
        assert fallback_resp.json()["is_fallback"] is True

        still_missing_saved = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert still_missing_saved.status_code == 404
        assert still_missing_saved.json()["detail"]["error_code"] == "EXPLANATION_NOT_FOUND"

        # 3. POST with a grounded LLM provider persists AnalysisReport; saved_only=true then returns 200 without re-calling LLM
        analysis = run_coro(load_analysis_snapshot_for_rag(async_session, aid))
        ctx = retrieve_grounded_context(analysis, explanation_type="OVERALL")
        valid_source = ctx.evidence_items[0]["source_id"]

        async def _valid_llm(_sys_p, _usr_p, _timeout):
            return {
                "summary": "Python is matched; remaining core requirements need evidence.",
                "explanation": "Grounded summary using persisted core snapshot records.",
                "supporting_evidence": [
                    {
                        "source_id": valid_source,
                        "source_type": "analysis_skill_result",
                        "provenance": "SELF_REPORTED",
                        "fact": "Python is recorded in the snapshot.",
                    }
                ],
                "evidence_limitations": ["Remaining core skills lack student evidence."],
                "practical_next_steps": ["Practice Docker deployment workflows."],
                "source_references": [valid_source],
                "facts_vs_recommendations_separated": True,
            }

        provider = _StubLLMProvider(_valid_llm)
        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(provider=provider),
        )

        post_resp = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert post_resp.status_code == 200
        body = post_resp.json()
        assert body["is_fallback"] is False
        assert provider.calls == 1

        found_saved = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert found_saved.status_code == 200
        assert found_saved.json()["summary"] == body["summary"]
        assert provider.calls == 1

        # Reset provider to fallback mode so downstream tests exercise fallback cleanly
        monkeypatch.setattr(analyses_router, "rag_explanation_service", RagExplanationService())

        # 4. Individual SKILL explanation resolves by skill name cleanly within snapshot
        skill_resp = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=SKILL&target_id=Python",
        )
        assert skill_resp.status_code == 200
        assert "Python" in skill_resp.json()["summary"]

        # 5. Missing target returns TARGET_NOT_FOUND (404)
        missing_target = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=SKILL&target_id=NonexistentSkillXYZ",
        )
        assert missing_target.status_code == 404
        assert missing_target.json()["detail"]["error_code"] == "TARGET_NOT_FOUND"

        # 6. Unsupported explanation_type returns UNSUPPORTED_EXPLANATION_TYPE (400)
        bad_type = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=INVALID_MODE",
        )
        assert bad_type.status_code == 400
        assert bad_type.json()["detail"]["error_code"] == "UNSUPPORTED_EXPLANATION_TYPE"

        # 7. Missing analysis ID returns ANALYSIS_NOT_FOUND (404)
        unknown_aid = uuid.uuid4()
        missing_ana = client.request(
            "GET",
            f"/analyses/{unknown_aid}/rag-explanation?explanation_type=OVERALL",
        )
        assert missing_ana.status_code == 404
        assert missing_ana.json()["detail"]["error_code"] == "ANALYSIS_NOT_FOUND"

        # 8. Cross-student access returns 403
        async def _other_user():
            return AuthenticatedUser(
                user_id=uuid.uuid4(),
                role="student",
                email="other@skillaro.test",
                full_name="Other Student",
            )

        test_app.dependency_overrides[require_authenticated_user] = _other_user
        forbidden = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL",
        )
        assert forbidden.status_code == 403
