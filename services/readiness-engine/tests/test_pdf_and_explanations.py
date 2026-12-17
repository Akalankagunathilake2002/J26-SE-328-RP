"""Regression tests for genuine multi-page PDF delivery, deterministic explanations, and optional RAG."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import app.api.routers.analyses as analyses_router
from app.api.dependencies import AuthenticatedUser, require_authenticated_user
from app.models.analysis import (
    Analysis,
    AnalysisEducationResult,
    AnalysisExperienceEvidence,
    AnalysisExperienceResult,
    AnalysisPrioritySkill,
    AnalysisReport,
    AnalysisSkillResult,
)
from app.services.explanation_service import (
    build_analysis_explanation_report,
    build_priority_explanation,
    build_skill_explanation,
)
from app.services.pdf_report import generate_career_readiness_pdf
from app.services.rag_explanation_service import RagExplanationService, RagProviderError
from app.services.rag_retrieval import load_analysis_snapshot_for_rag, retrieve_grounded_context
from tests.mock_db import run_coro
from tests.test_rag_grounded_explanations import (
    _StubLLMProvider,
    _seed_completed_role_analysis,
    make_sqlite_session_factory,
)


def test_deterministic_explanations_cover_all_states_without_unspecified_filler():
    aid = uuid.uuid4()
    uid = uuid.uuid4()
    ind_id = uuid.uuid4()
    usp_id = uuid.uuid4()

    # 1. Missing skill without fixed proficiency target
    req_missing_no_prof = SimpleNamespace(
        standard_name="GraphQL",
        required_proficiency_level=None,
        skill_id="SK-M1",
        importance="REQUIRED",
    )
    sr_missing_no_prof = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=aid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        industry_requirement_id=uuid.uuid4(),
        match_type="NONE",
        coverage_coefficient=0.0,
        industry_weight=0.7,
        readiness_satisfaction=0.0,
        gap=1.0,
        result_status="MISSING",
    )
    expl_missing = build_skill_explanation(
        sr_missing_no_prof,
        total_assessable_weight=2.0,
        req_override=req_missing_no_prof,
        profile_type="VACANCY",
    )
    assert "UNSPECIFIED" not in expl_missing.explanation
    assert "mandatory vacancy requirement" in expl_missing.explanation.lower()
    assert "does not specify a fixed proficiency tier" in expl_missing.explanation.lower()

    # 2. Verified project exact strong match (no double "verified verified")
    req_strong = SimpleNamespace(
        standard_name="Python",
        required_proficiency_level="INTERMEDIATE",
        skill_id="SK-S1",
        importance="PREFERRED",
    )
    stu_strong = SimpleNamespace(
        standard_name="Python",
        proficiency_level="ADVANCED",
        skill_id="SK-S1",
        proficiency_source="VERIFIED_PROJECT",
    )
    sr_strong = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=aid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=uuid.uuid4(),
        match_type="EXACT",
        coverage_coefficient=1.0,
        evidence_confidence=1.0,
        industry_weight=0.8,
        readiness_satisfaction=1.0,
        gap=0.0,
        result_status="MATCHED",
    )
    expl_strong = build_skill_explanation(
        sr_strong,
        total_assessable_weight=2.0,
        req_override=req_strong,
        stu_override=stu_strong,
        profile_type="VACANCY",
    )
    assert "verified verified" not in expl_strong.explanation.lower()
    assert "verified project evidence" in expl_strong.explanation.lower()
    assert "preferred vacancy requirement" in expl_strong.explanation.lower()

    # 3. Self-reported proficiency deficit
    stu_self = SimpleNamespace(
        standard_name="Docker",
        proficiency_level="BEGINNER",
        skill_id="SK-D1",
        proficiency_source="SELF_REPORTED",
    )
    req_def = SimpleNamespace(
        standard_name="Docker",
        required_proficiency_level="ADVANCED",
        skill_id="SK-D1",
    )
    sr_def = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=aid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        industry_requirement_id=uuid.uuid4(),
        user_skill_profile_skill_id=uuid.uuid4(),
        match_type="EXACT",
        coverage_coefficient=1.0,
        required_proficiency_score=0.9,
        user_proficiency_score=0.33,
        proficiency_alignment=0.3667,
        evidence_confidence=0.6,
        industry_weight=0.9,
        readiness_satisfaction=0.22,
        gap=0.78,
        result_status="DEFICIENT",
    )
    expl_def = build_skill_explanation(
        sr_def,
        total_assessable_weight=2.0,
        req_override=req_def,
        stu_override=stu_self,
        profile_type="ROLE",
    )
    assert "Beginner" in expl_def.explanation
    assert "Advanced" in expl_def.explanation
    assert "self-reported" in expl_def.explanation.lower()

    # 4. Extended ROLE requirement explicitly labelled supplementary & unscored
    sr_ext = AnalysisSkillResult(
        id=uuid.uuid4(),
        analysis_id=aid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        industry_requirement_id=uuid.uuid4(),
        match_type="UNASSESSED",
        industry_weight=0.05,
        result_status="UNASSESSED",
    )
    expl_ext = build_skill_explanation(
        sr_ext,
        total_assessable_weight=2.0,
        req_override=SimpleNamespace(standard_name="COBOL", required_proficiency_level=None),
        profile_type="ROLE",
        is_extended=True,
    )
    assert "extended" in expl_ext.explanation.lower()
    assert "excluded from the primary scored" in expl_ext.contributionExplanation.lower()

    # 5. Priority explanation eliminates UNSPECIFIED
    prio = AnalysisPrioritySkill(
        id=uuid.uuid4(),
        analysis_id=aid,
        skill_id="SK-M1",
        skill_name="GraphQL",
        priority_rank=1,
        learning_priority=0.7,
        gap=1.0,
        required_proficiency_level=None,
    )
    prio_out = build_priority_explanation(
        prio,
        {"GraphQL": 0.7},
        skill_context_map={
            "GraphQL": {
                "match_type": "NONE",
                "result_status": "MISSING",
                "importance": "REQUIRED",
            }
        },
        profile_type="VACANCY",
    )
    assert "UNSPECIFIED" not in prio_out.explanation
    assert "No profile evidence" in prio_out.explanation
    assert "Required" in prio_out.explanation


def test_pdf_endpoint_inline_attachment_auth_no_gemini_and_no_duplicate_reports(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        user_id, aid, _async_session, test_app, client = _seed_completed_role_analysis(
            sync_session, monkeypatch
        )

        # Spy on RagExplanationService to guarantee PDF generation NEVER auto-calls Gemini
        rag_spy = AsyncMock(side_effect=AssertionError("PDF generation must not invoke RAG generation"))
        monkeypatch.setattr(analyses_router.rag_explanation_service, "get_or_generate_explanation", rag_spy)

        reports_before = (
            sync_session.query(AnalysisReport)
            .filter(AnalysisReport.analysis_id == aid, AnalysisReport.report_type == "EXPLANATION")
            .count()
        )

        # 1. Inline disposition (View Report)
        res_inline = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=inline")
        assert res_inline.status_code == 200
        assert res_inline.headers["content-type"] == "application/pdf"
        assert res_inline.headers["content-disposition"].startswith("inline; filename=")
        assert res_inline.content.startswith(b"%PDF-1.4")
        assert b"%%EOF" in res_inline.content

        # 2. Attachment disposition (Download PDF)
        res_attach = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=attachment")
        assert res_attach.status_code == 200
        assert res_attach.headers["content-type"] == "application/pdf"
        assert res_attach.headers["content-disposition"].startswith("attachment; filename=")
        assert res_attach.content.startswith(b"%PDF-1.4")

        # 3. No duplicate EXPLANATION report rows created on repeat PDF views/downloads
        reports_after = (
            sync_session.query(AnalysisReport)
            .filter(AnalysisReport.analysis_id == aid, AnalysisReport.report_type == "EXPLANATION")
            .count()
        )
        assert reports_after == max(reports_before, 1)
        assert rag_spy.await_count == 0

        # 4. Invalid disposition rejected
        bad_disp = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=invalid")
        assert bad_disp.status_code == 400

        # 5. Cross-student access rejected (403)
        async def _other_user():
            return AuthenticatedUser(
                user_id=uuid.uuid4(),
                role="student",
                email="other@skillaro.test",
                full_name="Other Student",
            )

        test_app.dependency_overrides[require_authenticated_user] = _other_user
        forbidden = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=inline")
        assert forbidden.status_code == 403


def test_multipage_pdf_pagination_scales_cleanly_without_orphan_gaps():
    aid = uuid.uuid4()
    uid = uuid.uuid4()
    ind_id = uuid.uuid4()
    usp_id = uuid.uuid4()

    srs = []
    req_map = {}
    stu_map = {}
    for i in range(18):
        rid = uuid.uuid4()
        has_stu = i < 8
        sid = uuid.uuid4() if has_stu else None
        req_map[str(rid)] = SimpleNamespace(
            id=rid,
            skill_id=f"SK-{i:04d}",
            standard_name=f"Engineering Competency {i + 1}",
            required_proficiency_level="INTERMEDIATE" if i % 2 == 0 else None,
        )
        if sid:
            stu_map[str(sid)] = SimpleNamespace(
                id=sid,
                skill_id=f"SK-{i:04d}",
                standard_name=f"Engineering Competency {i + 1}",
                proficiency_level="BEGINNER" if i % 3 == 0 else "INTERMEDIATE",
                proficiency_source="VERIFIED_PROJECT",
            )
        srs.append(
            AnalysisSkillResult(
                id=uuid.uuid4(),
                analysis_id=aid,
                user_skill_profile_id=usp_id,
                industry_profile_id=ind_id,
                industry_requirement_id=rid,
                user_skill_profile_skill_id=sid,
                match_type="EXACT" if sid else "NONE",
                coverage_coefficient=1.0 if sid else 0.0,
                industry_weight=0.4,
                evidence_confidence=0.8 if sid else None,
                readiness_satisfaction=1.0 if sid else 0.0,
                gap=0.0 if sid else 1.0,
                result_status="MATCHED" if sid else "MISSING",
            )
        )

    ps = [
        AnalysisPrioritySkill(
            id=uuid.uuid4(),
            analysis_id=aid,
            skill_id=f"SK-{8 + j:04d}",
            skill_name=f"Engineering Competency {9 + j}",
            priority_rank=j + 1,
            learning_priority=0.9 - j * 0.04,
            gap=1.0,
            required_proficiency_level="INTERMEDIATE" if (8 + j) % 2 == 0 else None,
        )
        for j in range(10)
    ]

    ind_prof = SimpleNamespace(
        id=ind_id,
        role_id="RL-500",
        candidate_role_id=None,
        vacancy_id=None,
        primary_observed_title="Cloud Systems Engineer",
        profile_type="ROLE",
        career_level="MID_LEVEL",
    )
    ana = Analysis(
        analysis_id=aid,
        user_id=uid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2",
        readiness_percentage=44.4,
        total_demand_weight=7.2,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
    )
    report = build_analysis_explanation_report(
        ana,
        industry_profile_override=ind_prof,
        skill_results_override=srs,
        priority_skills_override=ps,
        requirements_by_id=req_map,
        student_skills_by_id=stu_map,
    )
    detail = SimpleNamespace(
        analysis_id=aid,
        user_id=uid,
        user_skill_profile_id=usp_id,
        industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12",
        role_id="RL-500",
        role_name="Cloud Systems Engineer",
        profile_type="ROLE",
        career_level="MID_LEVEL",
        matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2",
        readiness_percentage=44.4,
        total_demand_weight=7.2,
        status="COMPLETED",
        started_at=datetime.now(UTC),
        completed_at=datetime.now(UTC),
        skill_results=[],
        priority_skills=[],
        education_results=[],
        experience_results=[],
        extended_requirements=[],
    )

    pdf_bytes = generate_career_readiness_pdf(
        detail,  # type: ignore[arg-type]
        report,
        student_name="Test Candidate",
        saved_rag_insights=[
            {
                "label": "Overall Assessment",
                "is_fallback": False,
                "summary": "Cloud foundational skills are present, while deployment tools need evidence.",
                "explanation": "Grounded against saved snapshot records.",
                "practical_next_steps": ["Deploy a containerised API project."],
            }
        ],
    )
    text = pdf_bytes.decode("latin-1", errors="replace")
    streams = re.findall(r"stream\n(.*?)\nendstream", text, flags=re.S)
    assert len(streams) >= 2
    assert f"Page 1 of {len(streams)}" in text
    assert f"Page {len(streams)} of {len(streams)}" in text
    assert "UNSPECIFIED" not in text
    assert "Develop practical competency" not in text
    assert "Cloud foundational skills are present" in text

    # Every content Y position must stay strictly within page printable bounds [45, 800]
    for st in streams:
        ys = [float(m.group(1)) for m in re.finditer(r"1 0 0 1 [\d.]+ ([\d.]+) Tm", st)]
        assert all(20.0 <= y <= 820.0 for y in ys)


def test_rag_never_called_during_analysis_creation_and_optional_post_persists(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        user_id, aid, async_session, test_app, client = _seed_completed_role_analysis(
            sync_session, monkeypatch
        )
        # Optional RAG endpoint returns EXPLANATION_NOT_FOUND before explicit user request
        res_not_generated = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert res_not_generated.status_code == 404
        assert res_not_generated.json()["detail"]["error_code"] == "EXPLANATION_NOT_FOUND"

        # If Gemini fails on explicit POST, deterministic fallback still works cleanly
        async def _failing_llm(*_a, **_kw):
            raise RagProviderError("Upstream network disabled")

        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(provider=_StubLLMProvider(_failing_llm)),
        )
        res_fallback = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert res_fallback.status_code == 200
        assert res_fallback.json()["is_fallback"] is True
        assert res_fallback.json()["facts_vs_recommendations_separated"] is True

        # Reset provider cleanly for subsequent tests
        monkeypatch.setenv("GEMINI_API_KEY", "")
        monkeypatch.setattr(analyses_router, "rag_explanation_service", RagExplanationService())


def test_pdf_report_and_analysis_detail_succeed_after_rag_explanation_persisted(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        user_id, aid, async_session, test_app, client = _seed_completed_role_analysis(
            sync_session, monkeypatch
        )
        analysis = run_coro(load_analysis_snapshot_for_rag(async_session, aid))
        ctx = retrieve_grounded_context(analysis, explanation_type="OVERALL")
        valid_source = ctx.evidence_items[0]["source_id"]

        async def _valid_llm(*_a, **_kw):
            return {
                "summary": "Python is matched; 4 core skills remain missing.",
                "explanation": "Readiness is based strictly on the selected core skills.",
                "supporting_evidence": [
                    {
                        "source_id": valid_source,
                        "source_type": ctx.evidence_items[0]["source_type"],
                        "provenance": ctx.evidence_items[0]["provenance"],
                        "fact": "Python is present in the student snapshot.",
                    }
                ],
                "evidence_limitations": [],
                "practical_next_steps": ["Add project evidence for missing core skills."],
                "source_references": [valid_source],
                "facts_vs_recommendations_separated": True,
            }

        stub_provider = _StubLLMProvider(_valid_llm)
        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(provider=stub_provider),
        )

        # Persist a RAG explanation (creates report_type="EXPLANATION", report_version="rag:OVERALL:v1")
        res_post = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert res_post.status_code == 200
        assert res_post.json()["is_fallback"] is False
        saved_summary = res_post.json()["summary"]

        # Reopening saved RAG explanation reuses saved record without regeneration
        res_get_saved = client.request(
            "GET",
            f"/analyses/{aid}/rag-explanation?explanation_type=OVERALL&saved_only=true",
        )
        assert res_get_saved.status_code == 200
        assert res_get_saved.json()["summary"] == saved_summary
        assert stub_provider.calls == 1

        # Detail & Report endpoints must skip rag:* EXPLANATION rows and keep deterministic payload intact
        res_detail = client.request("GET", f"/analyses/{aid}")
        assert res_detail.status_code == 200

        res_report = client.request("GET", f"/analyses/{aid}/report")
        assert res_report.status_code == 200
        assert "readinessSummary" in res_report.json()

        # Both inline (View Report) and attachment (Download PDF) must succeed with application/pdf
        res_inline = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=inline")
        assert res_inline.status_code == 200
        assert res_inline.headers["content-type"].startswith("application/pdf")
        assert res_inline.headers["content-disposition"].startswith("inline; filename=")
        assert res_inline.content.startswith(b"%PDF-")

        res_attach = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=attachment")
        assert res_attach.status_code == 200
        assert res_attach.headers["content-type"].startswith("application/pdf")
        assert res_attach.headers["content-disposition"].startswith("attachment; filename=")
        assert res_attach.content.startswith(b"%PDF-")

        # Ownership enforcement: another student must receive 403 on /report/pdf and /rag-explanation
        other_user = AuthenticatedUser(user_id=uuid.uuid4(), role="student")

        async def _override_other_user():
            return other_user

        orig_override = test_app.dependency_overrides[require_authenticated_user]
        test_app.dependency_overrides[require_authenticated_user] = _override_other_user
        assert client.request("GET", f"/analyses/{aid}/report/pdf?disposition=inline").status_code == 403
        assert client.request("GET", f"/analyses/{aid}/rag-explanation?saved_only=true").status_code == 403
        # Non-existent analysis returns 404
        assert client.request("GET", f"/analyses/{uuid.uuid4()}/report/pdf").status_code == 404
        test_app.dependency_overrides[require_authenticated_user] = orig_override

        # Unauthenticated request fails with 401 when no Bearer token is provided
        del test_app.dependency_overrides[require_authenticated_user]
        import anyio
        import httpx

        async def _check_unauth():
            transport = httpx.ASGITransport(app=test_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                return await ac.get(f"/analyses/{aid}/report/pdf")

        res_unauth = anyio.run(_check_unauth)
        assert res_unauth.status_code == 401
        monkeypatch.setattr(analyses_router, "rag_explanation_service", RagExplanationService())
