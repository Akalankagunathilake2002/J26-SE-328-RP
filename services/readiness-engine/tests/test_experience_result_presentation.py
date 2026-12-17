"""Tests for natural-language experience duration formatting and RAG grounding."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from app.services.explanation_service import build_experience_assessments
from app.services.presentation import (
    format_duration_months,
    format_duration_years,
    format_experience_explanation,
    format_experience_type,
)
from app.services.rag_explanation_service import RagExplanationService
from app.services.rag_retrieval import retrieve_grounded_context


class _EmptyScalarResult:
    def scalars(self):
        return self

    def all(self):
        return []


class _DummyAsyncSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    async def execute(self, *_args, **_kwargs):
        return _EmptyScalarResult()

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        pass

    async def commit(self) -> None:
        pass


def test_experience_duration_formatting_handles_all_cases():
    assert format_duration_months(15) == "1 year and 3 months"
    assert format_duration_months(36) == "3 years"
    assert format_duration_months(6) == "6 months"
    assert format_duration_months(30) == "2 years and 6 months"
    assert format_duration_months(12) == "1 year"
    assert format_duration_months(1) == "1 month"
    assert format_duration_months(0) == "0 months"
    assert format_duration_months(None) is None
    assert format_duration_months(-1) is None

    assert format_duration_years(1.5) == "1 year and 6 months"
    assert format_duration_years(3) == "3 years"
    assert format_duration_years(None) is None

    assert format_experience_type("FULL_TIME_EMPLOYMENT") == "Full-time employment"
    assert format_experience_type("INTERNSHIP") == "Internship"


def test_format_experience_explanation_covers_partial_unclear_missing_and_met():
    partial_msg = format_experience_explanation(
        assessment_status="PARTIAL",
        required_months=36,
        minimum_years=3.0,
        qualifying_months=15,
        relevant_experience_required=True,
    )
    assert "1 year and 3 months" in partial_msg
    assert "3 years" in partial_msg
    assert "month(s)" not in partial_msg

    met_msg = format_experience_explanation(
        assessment_status="MET",
        required_months=24,
        minimum_years=2.0,
        qualifying_months=30,
        relevant_experience_required=True,
    )
    assert "2 years and 6 months" in met_msg
    assert "2 years" in met_msg

    unclear_msg = format_experience_explanation(
        assessment_status="STUDENT_DATA_UNAVAILABLE",
        required_months=36,
        minimum_years=3.0,
        qualifying_months=None,
        outcome_detail="RELEVANCE_UNCLEAR",
        has_evidence=True,
    )
    assert "not sufficient to confirm" in unclear_msg
    assert "RELEVANCE_UNCLEAR" not in unclear_msg
    assert "STUDENT_DATA_UNAVAILABLE" not in unclear_msg

    no_exp_msg = format_experience_explanation(
        assessment_status="STUDENT_DATA_UNAVAILABLE",
        required_months=12,
        minimum_years=1.0,
        qualifying_months=None,
        has_evidence=False,
    )
    assert "No professional experience has been recorded" in no_exp_msg
    assert "1 year" in no_exp_msg
    assert "STUDENT_DATA_UNAVAILABLE" not in no_exp_msg


def test_build_experience_assessments_and_rag_retrieval_produce_readable_durations():
    req_id = uuid.uuid4()
    xr_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    stu_exp_id = uuid.uuid4()

    req = SimpleNamespace(
        id=req_id,
        minimum_years=3.0,
        relevant_experience_required=True,
        accepted_experience_types=["FULL_TIME_EMPLOYMENT", "INTERNSHIP"],
    )
    stu_exp = SimpleNamespace(
        id=stu_exp_id,
        position="Software Engineering Intern",
        experience_type="INTERNSHIP",
    )
    ev = SimpleNamespace(
        id=ev_id,
        user_experience_id=stu_exp_id,
        counted_months=15,
        is_excluded=False,
        exclusion_reason=None,
        relevance_notes="Relevant internship",
        user_experience=stu_exp,
    )
    xr = SimpleNamespace(
        id=xr_id,
        experience_requirement_id=req_id,
        assessment_status="PARTIAL",
        required_months=36,
        qualifying_months=15,
        experience_type_match=True,
        relevance_match=True,
        assessment_notes="Partially meets minimum 36 month(s) requirement with 15 qualifying month(s).",
        experience_requirement=req,
        evidence=[ev],
    )

    built = build_experience_assessments(
        [xr],
        exp_reqs_by_id={str(req_id): req},
        user_exps_by_id={str(stu_exp_id): stu_exp},
        evidence_by_result_id={str(xr_id): [ev]},
    )
    assert len(built) == 1
    assert "1 year and 3 months" in built[0].explanation
    assert "3 years" in built[0].explanation
    assert "month(s)" not in built[0].explanation

    analysis = SimpleNamespace(
        analysis_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        status="COMPLETED",
        readiness_percentage=75.0,
        role_id="RL-2",
        role_name="Backend Engineer",
        career_level="MID_LEVEL",
        matching_method="RELATIONSHIP_AWARE",
        c04_payload={"selectionDiagnostics": {}},
        industry_profile=SimpleNamespace(
            profile_type="ROLE",
            primary_observed_title="Backend Engineer",
            role_id="RL-2",
            career_level="MID_LEVEL",
            requirements=[],
            education_requirements=[],
            experience_requirements=[req],
        ),
        user_skill_profile=SimpleNamespace(skills=[], education_records=[], experience_records=[stu_exp]),
        skill_results=[],
        priority_skills=[],
        education_results=[],
        experience_results=[xr],
    )
    ctx = retrieve_grounded_context(analysis, explanation_type="EXPERIENCE")
    assert ctx.evidence_items[0]["required_duration"] == "3 years"
    assert ctx.evidence_items[0]["qualifying_duration"] == "1 year and 3 months"
    assert ctx.evidence_items[1]["experience_type"] == "Internship"
    assert ctx.evidence_items[1]["counted_duration"] == "1 year and 3 months"
    assert "1 year and 3 months" in ctx.fallback_explanation
    assert "month(s)" not in ctx.fallback_explanation


def test_rag_experience_fallback_preserves_uncertainty_without_raw_enums(monkeypatch):
    analysis_id = uuid.uuid4()
    user_id = uuid.uuid4()
    req_id = uuid.uuid4()
    xr_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    stu_exp_id = uuid.uuid4()

    req = SimpleNamespace(
        id=req_id,
        minimum_years=2.0,
        relevant_experience_required=True,
        accepted_experience_types=["FULL_TIME_EMPLOYMENT"],
    )
    stu_exp = SimpleNamespace(
        id=stu_exp_id,
        position="Campus Volunteer",
        experience_type="VOLUNTEERING",
    )
    ev = SimpleNamespace(
        id=ev_id,
        user_experience_id=stu_exp_id,
        counted_months=0,
        is_excluded=True,
        exclusion_reason="Relevance unclear for target engineering role",
    )
    xr = SimpleNamespace(
        id=xr_id,
        experience_requirement_id=req_id,
        assessment_status="STUDENT_DATA_UNAVAILABLE",
        required_months=24,
        qualifying_months=None,
        assessment_notes="RELEVANCE_UNCLEAR",
        evidence=[ev],
    )
    analysis = SimpleNamespace(
        analysis_id=analysis_id,
        user_id=user_id,
        status="COMPLETED",
        readiness_percentage=70.0,
        role_id="RL-2",
        role_name="Backend Engineer",
        career_level="JUNIOR",
        matching_method="RELATIONSHIP_AWARE",
        c04_payload={"selectionDiagnostics": {}},
        industry_profile=SimpleNamespace(
            profile_type="ROLE",
            primary_observed_title="Backend Engineer",
            role_id="RL-2",
            career_level="JUNIOR",
            requirements=[],
            education_requirements=[],
            experience_requirements=[req],
        ),
        user_skill_profile=SimpleNamespace(skills=[], education_records=[], experience_records=[stu_exp]),
        skill_results=[],
        priority_skills=[],
        education_results=[],
        experience_results=[xr],
        completed_at=datetime.now(UTC),
    )

    async def fake_load(_session, _id):
        return analysis

    monkeypatch.setattr("app.services.rag_explanation_service.load_analysis_snapshot_for_rag", fake_load)

    service = RagExplanationService(
        provider=None,
        settings=SimpleNamespace(gemini_api_key="", gemini_model="gemini-3.5-flash-lite"),
    )
    session = _DummyAsyncSession()
    _, resp = asyncio.run(
        service.get_or_generate_explanation(
            session,
            analysis_id=analysis_id,
            explanation_type="EXPERIENCE",
        )
    )
    assert resp.is_fallback is True
    assert "not sufficient to confirm" in resp.explanation
    assert "STUDENT_DATA_UNAVAILABLE" not in resp.explanation
    assert "RELEVANCE_UNCLEAR" not in resp.explanation
