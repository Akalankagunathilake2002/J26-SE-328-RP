"""Regression tests for student-friendly explanations, RAG reliability, and PDF separation."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import Settings
from app.models.analysis import Analysis, AnalysisPrioritySkill, AnalysisSkillResult
from app.services.explanation_service import (
    build_analysis_explanation_report,
    build_priority_explanation,
    build_skill_explanation,
)
from app.services.pdf_report import generate_career_readiness_pdf
from app.services.presentation import (
    format_student_priority_explanation,
    format_student_skill_explanation,
    humanize_legacy_student_text,
)
from app.services.rag_explanation_service import (
    GeminiRestProvider,
    RagErrorCategory,
    RagExplanationService,
    RagProviderError,
)
from app.services.rag_retrieval import load_analysis_snapshot_for_rag, retrieve_grounded_context
from tests.mock_db import make_sqlite_session_factory, run_coro
from tests.test_rag_grounded_explanations import _StubLLMProvider, _seed_completed_role_analysis

_FORBIDDEN_STUDENT_TERMS = (
    "DETERMINISTIC_SNAPSHOT",
    "SELF_REPORTED",
    "UNASSESSED",
    "UNSPECIFIED",
    "canonical taxonomy mapping",
    "capability gap of",
    "Required: UNSPECIFIED",
)


def _assert_student_friendly(text: str) -> None:
    lower = text.lower()
    for term in _FORBIDDEN_STUDENT_TERMS:
        assert term.lower() not in lower, f"Found internal term '{term}' in: {text}"
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", lower)


def test_student_friendly_skill_and_priority_explanations_avoid_internal_jargon():
    missing_expl, missing_contrib = format_student_skill_explanation(
        skill_name="Git",
        result_status="MISSING",
        match_type="NONE",
        required_proficiency="INTERMEDIATE",
        profile_type="ROLE",
    )
    _assert_student_friendly(missing_expl)
    _assert_student_friendly(missing_contrib)
    assert "does not currently show evidence of experience with git" in missing_expl.lower()

    unassessed_expl, unassessed_contrib = format_student_skill_explanation(
        skill_name="Coaching & mentoring",
        result_status="UNASSESSED",
        match_type="NONE",
        profile_type="ROLE",
    )
    _assert_student_friendly(unassessed_expl)
    _assert_student_friendly(unassessed_contrib)
    assert "excluded from your readiness score" in unassessed_expl.lower()

    rel_expl, rel_contrib = format_student_skill_explanation(
        skill_name="Relational Databases",
        result_status="PARTIALLY_COVERED",
        match_type="PARTIAL_RELATIONSHIP",
        matched_skill_name="PostgreSQL",
        required_proficiency="INTERMEDIATE",
        user_proficiency="INTERMEDIATE",
        proficiency_source="SELF_REPORTED",
        evidence_confidence=0.6,
        profile_type="ROLE",
    )
    _assert_student_friendly(rel_expl)
    _assert_student_friendly(rel_contrib)
    assert "based on your self-reported experience" in rel_expl.lower()

    prio_expl = format_student_priority_explanation(
        rank=1,
        skill_name="Git",
        result_status="MISSING",
        match_type="NONE",
        required_proficiency="INTERMEDIATE",
        profile_type="ROLE",
        demand_weight=0.8,
    )
    _assert_student_friendly(prio_expl)
    assert "frequently requested" in prio_expl.lower()

    # Legacy snapshot sanitizer removes pre-overhaul jargon safely
    legacy = humanize_legacy_student_text(
        "Skill requirement 'X' is UNASSESSED because canonical taxonomy mapping failed (Required: UNSPECIFIED); SLQF_6 IN_PROGRESS; leaving a full capability gap of 1.00."
    )
    _assert_student_friendly(legacy)
    assert "SLQF_6" not in legacy
    assert "Bachelor's degree (Honours)" in legacy


def test_deterministic_overall_fallback_names_strengths_gaps_and_varied_steps(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        _uid, aid, async_session, _app, _client = _seed_completed_role_analysis(sync_session, monkeypatch)
        monkeypatch.setenv("GEMINI_API_KEY", "")
        service = RagExplanationService()
        _, fallback = run_coro(
            service.get_or_generate_explanation(async_session, analysis_id=aid, explanation_type="OVERALL")
        )
        assert fallback.is_fallback is True
        combined = " ".join(
            [fallback.summary, fallback.explanation, *fallback.practical_next_steps]
        )
        _assert_student_friendly(combined)
        assert "Focus first on top priority skill" not in combined
        assert "Python" in fallback.explanation
        # Unassessed/extended requirements never appear inside recommended next steps
        assert all("Legacy Perl" not in step for step in fallback.practical_next_steps)
        # Practical next steps are distinct rather than repeated identical templates
        assert len(fallback.practical_next_steps) == len(set(fallback.practical_next_steps))
        # Provenance in supporting_evidence is human-readable
        for ev in fallback.supporting_evidence:
            _assert_student_friendly(ev.provenance)
            _assert_student_friendly(ev.fact)


def test_pdf_separates_assessed_unassessed_and_extended_without_leaking_technical_jargon():
    aid = uuid.uuid4()
    uid = uuid.uuid4()
    ind_id = uuid.uuid4()
    usp_id = uuid.uuid4()

    req_met = SimpleNamespace(skill_id="SK-1", standard_name="Python", required_proficiency_level="INTERMEDIATE")
    req_miss = SimpleNamespace(skill_id="SK-2", standard_name="Docker", required_proficiency_level="BEGINNER")
    req_unass = SimpleNamespace(skill_id=None, standard_name="Coaching & mentoring", required_proficiency_level=None)
    req_ext = SimpleNamespace(skill_id="SK-EXT", standard_name="GraphQL", required_proficiency_level=None)

    r_met, r_miss, r_unass, r_ext = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    stu_py = SimpleNamespace(skill_id="SK-1", standard_name="Python", proficiency_level="ADVANCED", proficiency_source="VERIFIED_PROJECT")

    ana = Analysis(
        analysis_id=aid,
        user_id=uid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2",
        readiness_percentage=50.0,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    ind_prof = SimpleNamespace(
        id=ind_id,
        role_id="RL-1",
        candidate_role_id=None,
        vacancy_id=None,
        primary_observed_title="Backend Engineer",
        profile_type="ROLE",
        career_level="JUNIOR",
    )
    srs = [
        AnalysisSkillResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            industry_requirement_id=r_met, user_skill_profile_skill_id=uuid.uuid4(),
            match_type="EXACT", coverage_coefficient=1.0, evidence_confidence=1.0,
            industry_weight=0.5, readiness_satisfaction=1.0, gap=0.0, result_status="MATCHED",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            industry_requirement_id=r_miss, match_type="NONE", coverage_coefficient=0.0,
            industry_weight=0.5, readiness_satisfaction=0.0, gap=1.0, result_status="MISSING",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            industry_requirement_id=r_unass, match_type="NONE", industry_weight=0.3, result_status="UNASSESSED",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            industry_requirement_id=r_ext, match_type="UNASSESSED", industry_weight=0.05, result_status="UNASSESSED",
        ),
    ]
    ps = [
        AnalysisPrioritySkill(
            id=uuid.uuid4(), analysis_id=aid, skill_id="SK-2", skill_name="Docker",
            priority_rank=1, learning_priority=0.5, gap=1.0, required_proficiency_level="BEGINNER",
        )
    ]
    sel_res = SimpleNamespace(
        policy_version="role-core-v1", profile_type="ROLE", demand_threshold=0.1,
        max_core_count=25, min_fallback_count=5, original_requirement_count=4,
        eligible_requirement_count=3, selected_core_count=2, extended_requirement_count=1,
        excluded_invalid_count=1,
        decisions=[
            SimpleNamespace(requirement_id=str(r_met), skill_id="SK-1", standard_name="Python", demand_weight=0.5, demand_frequency=10, skill_type="TECHNICAL", mapping_status="VERIFIED", required_proficiency_level="INTERMEDIATE", scope="CORE", reason="selected", rank=1),
            SimpleNamespace(requirement_id=str(r_miss), skill_id="SK-2", standard_name="Docker", demand_weight=0.5, demand_frequency=10, skill_type="TECHNICAL", mapping_status="VERIFIED", required_proficiency_level="BEGINNER", scope="CORE", reason="selected", rank=2),
            SimpleNamespace(requirement_id=str(r_unass), skill_id=None, standard_name="Coaching & mentoring", demand_weight=0.3, demand_frequency=5, skill_type="SOFT", mapping_status="UNMAPPED", required_proficiency_level=None, scope="EXCLUDED", reason="unmapped", rank=None),
            SimpleNamespace(requirement_id=str(r_ext), skill_id="SK-EXT", standard_name="GraphQL", demand_weight=0.05, demand_frequency=2, skill_type="TECHNICAL", mapping_status="VERIFIED", required_proficiency_level=None, scope="EXTENDED", reason="below_threshold", rank=None),
        ],
    )
    report = build_analysis_explanation_report(
        ana,
        industry_profile_override=ind_prof,
        skill_results_override=srs,
        priority_skills_override=ps,
        requirements_by_id={str(r_met): req_met, str(r_miss): req_miss, str(r_unass): req_unass, str(r_ext): req_ext},
        student_skills_by_id={str(srs[0].user_skill_profile_skill_id): stu_py},
        selection_result=sel_res,
    )
    detail = SimpleNamespace(
        analysis_id=aid, user_id=uid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12", role_id="RL-1", role_name="Backend Engineer",
        profile_type="ROLE", career_level="JUNIOR", matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2", readiness_percentage=50.0, total_demand_weight=1.0,
        status="COMPLETED", started_at=datetime.now(UTC), completed_at=datetime.now(UTC),
        skill_results=[], priority_skills=[], education_results=[], experience_results=[],
        extended_requirements=report.extendedRequirements,
    )
    pdf_bytes = generate_career_readiness_pdf(detail, report, student_name="Salma Perera")  # type: ignore[arg-type]
    pdf_text = pdf_bytes.decode("latin-1", errors="replace")

    assert "REQUIREMENTS NOT INCLUDED IN SCORE" in pdf_text
    assert "Coaching & mentoring" in pdf_text
    assert "ADDITIONAL INDUSTRY SKILLS" in pdf_text
    assert "GraphQL" in pdf_text
    assert "UNASSESSED" not in pdf_text
    assert "UNSPECIFIED" not in pdf_text
    assert "canonical taxonomy mapping" not in pdf_text.lower()
    assert "capability gap of" not in pdf_text.lower()


def test_gemini_provider_classification_markdown_fences_and_safe_logging(monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    secret_marker = "SECRET-DO-NOT-LOG-999"

    # 1. Markdown-fenced JSON from Gemini parses cleanly
    class _FencedClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": '```json\n{"summary":"ok","explanation":"good"}\n```'}
                                ]
                            }
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _FencedClient())
    provider = GeminiRestProvider(api_key=secret_marker, model_id="gemini-2.5-flash")
    parsed = run_coro(
        provider.generate_explanation(system_instruction="sys", user_content="usr", timeout_seconds=5.0)
    )
    assert parsed["summary"] == "ok"

    # 2. HTTP 401 -> PROVIDER_AUTH_ERROR, HTTP 404 -> MODEL_UNAVAILABLE, HTTP 429 -> PROVIDER_RATE_LIMITED
    for status_code, expected_cat in [
        (401, RagErrorCategory.PROVIDER_AUTH_ERROR),
        (404, RagErrorCategory.MODEL_UNAVAILABLE),
        (429, RagErrorCategory.PROVIDER_RATE_LIMITED),
        (500, RagErrorCategory.INVALID_PROVIDER_RESPONSE),
    ]:
        class _ErrClient:
            def __init__(self, sc):
                self.sc = sc

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, *args, **kwargs):
                return httpx.Response(self.sc, json={"error": {"status": "ERR", "message": "failed"}})

        monkeypatch.setattr(httpx, "AsyncClient", lambda sc=status_code, **kw: _ErrClient(sc))
        with pytest.raises(RagProviderError) as exc_info:
            run_coro(
                provider.generate_explanation(system_instruction="sys", user_content="usr", timeout_seconds=5.0)
            )
        assert exc_info.value.category == expected_cat

    # 3. Grounding validation rejection and persistence failure log safely without leaking secrets
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        _uid, aid, async_session, _app, _client = _seed_completed_role_analysis(sync_session, monkeypatch)

        async def _bad_grounding(*_a, **_kw):
            return {
                "summary": "Hallucinated summary",
                "explanation": "Claims fake source",
                "supporting_evidence": [
                    {
                        "source_id": "nonexistent-source-999",
                        "source_type": "analysis_skill_result",
                        "provenance": "VERIFIED",
                        "fact": "Fabricated",
                    }
                ],
                "facts_vs_recommendations_separated": True,
            }

        caplog.clear()
        bad_svc = RagExplanationService(
            provider=_StubLLMProvider(_bad_grounding),
            settings=Settings(gemini_api_key=secret_marker, gemini_model="gemini-3.5-flash-lite"),
        )
        _u, fb = run_coro(bad_svc.get_or_generate_explanation(async_session, analysis_id=aid))
        assert fb.is_fallback is True
        assert any("GROUNDING_VALIDATION_FAILED" in rec.message for rec in caplog.records)
        assert all(secret_marker not in rec.message for rec in caplog.records)

        # Persistence failure still falls back safely without crashing
        ctx = retrieve_grounded_context(run_coro(load_analysis_snapshot_for_rag(async_session, aid)), explanation_type="OVERALL")
        valid_src = ctx.evidence_items[0]["source_id"]

        async def _valid_llm(*_a, **_kw):
            return {
                "summary": "Good summary.",
                "explanation": "Python is matched.",
                "supporting_evidence": [
                    {
                        "source_id": valid_src,
                        "source_type": "analysis_skill_result",
                        "provenance": "SELF_REPORTED",
                        "fact": "Python is present.",
                    }
                ],
                "facts_vs_recommendations_separated": True,
            }

        async def _boom_commit():
            raise SQLAlchemyError("Simulated commit failure")

        monkeypatch.setattr(async_session, "commit", _boom_commit)
        persist_fail_svc = RagExplanationService(provider=_StubLLMProvider(_valid_llm))
        _u2, fb_persist = run_coro(
            persist_fail_svc.get_or_generate_explanation(async_session, analysis_id=aid)
        )
        assert fb_persist.is_fallback is True
        assert any("PERSISTENCE_FAILED" in rec.message for rec in caplog.records)


def test_overall_rag_succeeds_with_unverified_natural_provenance_schema_and_regeneration(monkeypatch, caplog):
    from app.services.rag_validator import RagValidationError, validate_grounded_llm_output

    caplog.set_level(logging.INFO)
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        _uid, aid, async_session, _app, client = _seed_completed_role_analysis(sync_session, monkeypatch)
        snapshot = run_coro(load_analysis_snapshot_for_rag(async_session, aid))
        ctx = retrieve_grounded_context(snapshot, explanation_type="OVERALL")

        # Internal role_id must not be placed in authoritative_facts where an LLM may mistake it for a citable ID
        assert "role_id" not in ctx.authoritative_facts
        valid_src = ctx.evidence_items[0]["source_id"]

        # Natural negated provenance wording ("Self-reported (unverified)") must pass without triggering false-positive VERIFIED rejection
        valid_overall = validate_grounded_llm_output(
            {
                "summary": "You demonstrate Python experience and need recorded proof for Docker.",
                "explanation": "Overall summary grounded cleanly in your saved snapshot.",
                "supporting_evidence": [
                    {
                        "source_id": valid_src,
                        "source_type": "analysis_skill_result",
                        "provenance": "Self-reported (not independently verified)",
                        "fact": "Python is recorded in your profile.",
                    }
                ],
                "evidence_limitations": [],
                "practical_next_steps": ["Add hands-on Docker coursework."],
                "source_references": [valid_src],
                "facts_vs_recommendations_separated": True,
            },
            ctx,
            model_version="gemini-3.5-flash-lite",
            prompt_version="rag-explain-v1.1",
        )
        assert valid_overall.is_fallback is False

        # Affirmative verification claims on a SELF_REPORTED source must still fail strictly
        with pytest.raises(RagValidationError, match="reclassify self-reported"):
            validate_grounded_llm_output(
                {
                    "summary": "Claimed verified.",
                    "explanation": "Reclassified incorrectly.",
                    "supporting_evidence": [
                        {
                            "source_id": valid_src,
                            "source_type": "analysis_skill_result",
                            "provenance": "Independently verified project",
                            "fact": "Python is recorded.",
                        }
                    ],
                    "facts_vs_recommendations_separated": True,
                },
                ctx,
                model_version="gemini-3.5-flash-lite",
                prompt_version="rag-explain-v1.1",
            )

        # GeminiRestProvider sends bounded maxOutputTokens and responseSchema to prevent OVERALL JSON drift
        captured_bodies = []

        class _SchemaCaptureClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def post(self, *args, **kwargs):
                captured_bodies.append(kwargs.get("json"))
                payload_out = {
                    "summary": f"Overall AI summary #{len(captured_bodies)}.",
                    "explanation": "Demonstrated Python strength; add Docker practice next.",
                    "supporting_evidence": [
                        {
                            "source_id": valid_src,
                            "source_type": "analysis_skill_result",
                            "provenance": "Based on your self-reported experience (unverified)",
                            "fact": "Python is recorded in your profile.",
                        }
                    ],
                    "evidence_limitations": [],
                    "practical_next_steps": ["Build a containerized sample app using Docker."],
                    "source_references": [valid_src],
                    "facts_vs_recommendations_separated": True,
                }
                return httpx.Response(
                    200,
                    json={"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": __import__("json").dumps(payload_out)}]}}]},
                )

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: _SchemaCaptureClient())
        import app.api.routers.analyses as analyses_router

        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(settings=Settings(gemini_api_key="test-key-xyz", gemini_model="gemini-3.5-flash-lite")),
        )

        gen_1 = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert gen_1.status_code == 200
        assert gen_1.json()["is_fallback"] is False
        assert "responseSchema" in captured_bodies[0]["generationConfig"]
        assert captured_bodies[0]["generationConfig"]["maxOutputTokens"] == 2048

        # Saved retrieval serves cached v1 without contacting Gemini again
        saved_resp = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert saved_resp.status_code == 200
        assert saved_resp.json()["summary"] == "Overall AI summary #1."
        assert len(captured_bodies) == 1

        # Explicit regenerate=true creates a fresh v2 AI explanation
        regen_resp = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": True},
        )
        assert regen_resp.status_code == 200
        assert regen_resp.json()["summary"] == "Overall AI summary #2."
        assert len(captured_bodies) == 2
        assert any("rag_explanation_persisted" in rec.message for rec in caplog.records)
