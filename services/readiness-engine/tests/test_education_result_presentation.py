"""Tests for student-friendly education assessment presentation and RAG grounding."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from app.services.explanation_service import build_education_assessments
from app.services.presentation import (
    UNSPECIFIED_QUALIFICATION_LABEL,
    format_completion_status,
    format_education_explanation,
    resolve_qualification_name,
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


def test_resolve_qualification_name_maps_authoritative_slqf_and_safely_handles_unmapped():
    assert resolve_qualification_name("SLQF_1") == "G.C.E. O/L"
    assert resolve_qualification_name("SLQF_2") == "G.C.E. A/L"
    assert resolve_qualification_name("SLQF_3") == "Diploma"
    assert resolve_qualification_name("SLQF_4") == "Higher Diploma / HND"
    assert resolve_qualification_name("SLQF_5") == "Bachelor's degree"
    assert resolve_qualification_name("SLQF_6") == "Bachelor's degree (Honours)"
    assert resolve_qualification_name("SLFQ-5") == "Bachelor's degree"
    assert resolve_qualification_name("SLQF_9") == "Master's degree"
    assert resolve_qualification_name("SLQF_12") == "PhD / Doctorate"

    assert resolve_qualification_name(None) == UNSPECIFIED_QUALIFICATION_LABEL
    assert resolve_qualification_name("") == UNSPECIFIED_QUALIFICATION_LABEL
    assert resolve_qualification_name("CUSTOM_CERT_X") == UNSPECIFIED_QUALIFICATION_LABEL
    assert resolve_qualification_name("SLQF_99") == UNSPECIFIED_QUALIFICATION_LABEL


def test_format_education_explanation_hides_raw_slqf_codes_and_db_enums():
    in_progress_text = format_education_explanation(
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        required_qualification_level="SLQF_5",
        accepted_fields=["Computer Science"],
        completion_requirement="COMPLETED",
        student_qualification_level="SLQF_6",
        student_field_of_study="Computer Science",
        student_completion_status="IN_PROGRESS",
        qualification_match=True,
        field_match=True,
        completion_match=False,
    )
    assert "Bachelor's degree (Honours) in Computer Science" in in_progress_text
    assert "still in progress" in in_progress_text
    assert "SLQF" not in in_progress_text
    assert "PARTIAL_OR_IN_PROGRESS" not in in_progress_text

    missing_text = format_education_explanation(
        assessment_status="STUDENT_DATA_UNAVAILABLE",
        required_qualification_level="SLQF_5",
        accepted_fields=[],
        completion_requirement="COMPLETED",
        student_qualification_level=None,
        student_field_of_study=None,
        student_completion_status=None,
        qualification_match=None,
        field_match=None,
        completion_match=None,
    )
    assert "Bachelor's degree" in missing_text
    assert "No academic qualification was found" in missing_text
    assert "STUDENT_DATA_UNAVAILABLE" not in missing_text
    assert "SLQF_5" not in missing_text

    unmapped_text = format_education_explanation(
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        required_qualification_level="SLQF_5",
        accepted_fields=[],
        completion_requirement="COMPLETED",
        student_qualification_level="FOREIGN_EQUIV_X",
        student_field_of_study=None,
        student_completion_status="COMPLETED",
        qualification_match=None,
        field_match=None,
        completion_match=True,
    )
    assert "no verified equivalence mapping applies" in unmapped_text
    assert "FOREIGN_EQUIV_X" not in unmapped_text


def test_build_education_assessments_and_rag_context_preserve_distinct_requirements():
    req1_id = uuid.uuid4()
    req2_id = uuid.uuid4()
    stu_id = uuid.uuid4()
    er1_id = uuid.uuid4()
    er2_id = uuid.uuid4()

    req1 = SimpleNamespace(
        id=req1_id,
        qualification_level="SLQF_3",
        accepted_fields=["Information Technology"],
        completion_requirement="COMPLETED",
        is_mandatory=True,
    )
    req2 = SimpleNamespace(
        id=req2_id,
        qualification_level="SLQF_5",
        accepted_fields=["Software Engineering"],
        completion_requirement="COMPLETED",
        is_mandatory=False,
    )
    stu = SimpleNamespace(
        id=stu_id,
        qualification_level="SLQF_6",
        field_of_study="Software Engineering",
        completion_status="IN_PROGRESS",
    )
    er1 = SimpleNamespace(
        id=er1_id,
        education_requirement_id=req1_id,
        matched_user_education_id=stu_id,
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        qualification_match=True,
        field_match=False,
        completion_match=False,
        assessment_notes="SLQF_6 vs SLQF_3 raw note",
        education_requirement=req1,
        matched_user_education=stu,
    )
    er2 = SimpleNamespace(
        id=er2_id,
        education_requirement_id=req2_id,
        matched_user_education_id=stu_id,
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        qualification_match=True,
        field_match=True,
        completion_match=False,
        assessment_notes="SLQF_6 vs SLQF_5 raw note",
        education_requirement=req2,
        matched_user_education=stu,
    )

    built = build_education_assessments(
        [er1, er2],
        edu_reqs_by_id={str(req1_id): req1, str(req2_id): req2},
        user_edus_by_id={str(stu_id): stu},
    )
    assert len(built) == 2
    assert "SLQF" not in built[0].explanation
    assert "SLQF" not in built[1].explanation
    assert "Information Technology" in built[0].explanation

    analysis = SimpleNamespace(
        analysis_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        status="COMPLETED",
        readiness_percentage=70.0,
        role_id="RL-1",
        role_name="Software Engineer",
        career_level="JUNIOR",
        matching_method="RELATIONSHIP_AWARE",
        c04_payload={"selectionDiagnostics": {}},
        industry_profile=SimpleNamespace(
            profile_type="ROLE",
            primary_observed_title="Software Engineer",
            role_id="RL-1",
            career_level="JUNIOR",
            requirements=[],
            education_requirements=[req1, req2],
            experience_requirements=[],
        ),
        user_skill_profile=SimpleNamespace(skills=[], education_records=[stu], experience_records=[]),
        skill_results=[],
        priority_skills=[],
        education_results=[er1, er2],
        experience_results=[],
    )

    ctx = retrieve_grounded_context(analysis, explanation_type="EDUCATION")
    assert len(ctx.evidence_items) == 2
    assert ctx.evidence_items[0]["required_qualification"] == "Diploma"
    assert ctx.evidence_items[1]["required_qualification"] == "Bachelor's degree"
    assert ctx.evidence_items[0]["student_qualification"] == "Bachelor's degree (Honours)"
    assert "SLQF_" not in ctx.fallback_explanation
    assert "PARTIAL_OR_IN_PROGRESS" not in ctx.fallback_explanation
    assert format_completion_status("IN_PROGRESS") == "Still in progress"


def test_rag_education_fallback_when_gemini_unavailable(monkeypatch):
    analysis_id = uuid.uuid4()
    user_id = uuid.uuid4()
    req_id = uuid.uuid4()
    stu_id = uuid.uuid4()
    er_id = uuid.uuid4()

    req = SimpleNamespace(
        id=req_id,
        qualification_level="SLQF_5",
        accepted_fields=["Computer Science"],
        completion_requirement="COMPLETED",
        is_mandatory=True,
    )
    stu = SimpleNamespace(
        id=stu_id,
        qualification_level="SLQF_6",
        field_of_study="Computer Science",
        completion_status="IN_PROGRESS",
    )
    er = SimpleNamespace(
        id=er_id,
        education_requirement_id=req_id,
        matched_user_education_id=stu_id,
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        qualification_match=True,
        field_match=True,
        completion_match=False,
        assessment_notes="Qualification SLQF_6 meets SLQF_5; IN_PROGRESS.",
    )
    analysis = SimpleNamespace(
        analysis_id=analysis_id,
        user_id=user_id,
        status="COMPLETED",
        readiness_percentage=80.0,
        role_id="RL-1",
        role_name="Software Engineer",
        career_level="JUNIOR",
        matching_method="RELATIONSHIP_AWARE",
        c04_payload={"selectionDiagnostics": {}},
        industry_profile=SimpleNamespace(
            profile_type="ROLE",
            primary_observed_title="Software Engineer",
            role_id="RL-1",
            career_level="JUNIOR",
            requirements=[],
            education_requirements=[req],
            experience_requirements=[],
        ),
        user_skill_profile=SimpleNamespace(skills=[], education_records=[stu], experience_records=[]),
        skill_results=[],
        priority_skills=[],
        education_results=[er],
        experience_results=[],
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
    owner_id, resp = asyncio.run(
        service.get_or_generate_explanation(
            session,
            analysis_id=analysis_id,
            explanation_type="EDUCATION",
        )
    )
    assert owner_id == user_id
    assert resp.is_fallback is True
    assert "Bachelor's degree (Honours)" in resp.explanation
    assert "SLQF_6" not in resp.explanation
    assert "PARTIAL_OR_IN_PROGRESS" not in resp.explanation
