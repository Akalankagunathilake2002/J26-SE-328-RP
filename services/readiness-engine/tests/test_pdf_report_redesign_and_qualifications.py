"""Regression tests for the 4-page PDF report redesign, qualification consolidation, and RAG integration."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import app.api.routers.analyses as analyses_router
from app.algorithms.education import (
    EducationAssessmentStatus,
    EducationRequirementInput,
    StudentEducationInput,
    assess_education_requirements,
)
from app.models.analysis import (
    Analysis,
    AnalysisEducationResult,
    AnalysisExperienceEvidence,
    AnalysisExperienceResult,
    AnalysisPrioritySkill,
    AnalysisReport,
    AnalysisSkillResult,
)
from app.services.explanation_service import build_analysis_explanation_report
from app.services.pdf_report import (
    _build_pdf_input,
    _consolidate_education_assessments,
    generate_career_readiness_pdf,
)
from app.services.presentation import format_education_explanation
from app.services.rag_explanation_service import RagExplanationService
from app.services.rag_retrieval import load_analysis_snapshot_for_rag, retrieve_grounded_context
from tests.mock_db import run_coro
from tests.test_rag_grounded_explanations import (
    _StubLLMProvider,
    _seed_completed_role_analysis,
    make_sqlite_session_factory,
)


def _sample_report_and_detail(*, include_long_lists: bool = False):
    aid = uuid.uuid4()
    uid = uuid.uuid4()
    ind_id = uuid.uuid4()
    usp_id = uuid.uuid4()

    req_met_id, req_part_id, req_miss_id, req_unass_id = (
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
    )
    stu_py_id, stu_sql_id = uuid.uuid4(), uuid.uuid4()

    reqs = {
        str(req_met_id): SimpleNamespace(
            skill_id="SK-1", standard_name="Python", required_proficiency_level="INTERMEDIATE"
        ),
        str(req_part_id): SimpleNamespace(
            skill_id="SK-2", standard_name="Relational Databases", required_proficiency_level="ADVANCED"
        ),
        str(req_miss_id): SimpleNamespace(
            skill_id="SK-3", standard_name="Docker", required_proficiency_level="BEGINNER"
        ),
        str(req_unass_id): SimpleNamespace(
            skill_id=None, standard_name="Legacy Hardware Debugging", required_proficiency_level=None
        ),
    }
    stu_skills = {
        str(stu_py_id): SimpleNamespace(
            skill_id="SK-1",
            standard_name="Python",
            proficiency_level="ADVANCED",
            proficiency_source="VERIFIED_PROJECT",
        ),
        str(stu_sql_id): SimpleNamespace(
            skill_id="SK-99",
            standard_name="SQLite",
            proficiency_level="INTERMEDIATE",
            proficiency_source="SELF_REPORTED",
        ),
    }

    srs = [
        AnalysisSkillResult(
            id=uuid.uuid4(),
            analysis_id=aid,
            user_skill_profile_id=usp_id,
            industry_profile_id=ind_id,
            industry_requirement_id=req_met_id,
            user_skill_profile_skill_id=stu_py_id,
            match_type="EXACT",
            coverage_coefficient=1.0,
            evidence_confidence=1.0,
            industry_weight=0.45,
            readiness_satisfaction=1.0,
            gap=0.0,
            result_status="MATCHED",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(),
            analysis_id=aid,
            user_skill_profile_id=usp_id,
            industry_profile_id=ind_id,
            industry_requirement_id=req_part_id,
            user_skill_profile_skill_id=stu_sql_id,
            match_type="PARTIAL_RELATIONSHIP",
            coverage_coefficient=0.5,
            evidence_confidence=0.8,
            industry_weight=0.35,
            readiness_satisfaction=0.4,
            gap=0.6,
            result_status="PARTIALLY_COVERED",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(),
            analysis_id=aid,
            user_skill_profile_id=usp_id,
            industry_profile_id=ind_id,
            industry_requirement_id=req_miss_id,
            match_type="NONE",
            coverage_coefficient=0.0,
            industry_weight=0.2,
            readiness_satisfaction=0.0,
            gap=1.0,
            result_status="MISSING",
        ),
        AnalysisSkillResult(
            id=uuid.uuid4(),
            analysis_id=aid,
            user_skill_profile_id=usp_id,
            industry_profile_id=ind_id,
            industry_requirement_id=req_unass_id,
            match_type="NONE",
            industry_weight=0.2,
            result_status="UNASSESSED",
        ),
    ]

    decisions = [
        SimpleNamespace(
            requirement_id=str(req_met_id), skill_id="SK-1", standard_name="Python",
            demand_weight=0.45, demand_frequency=10, skill_type="TECHNICAL",
            mapping_status="VERIFIED", required_proficiency_level="INTERMEDIATE",
            scope="CORE", reason="selected", rank=1,
        ),
        SimpleNamespace(
            requirement_id=str(req_part_id), skill_id="SK-2", standard_name="Relational Databases",
            demand_weight=0.35, demand_frequency=9, skill_type="TECHNICAL",
            mapping_status="VERIFIED", required_proficiency_level="ADVANCED",
            scope="CORE", reason="selected", rank=2,
        ),
        SimpleNamespace(
            requirement_id=str(req_miss_id), skill_id="SK-3", standard_name="Docker",
            demand_weight=0.2, demand_frequency=7, skill_type="TECHNICAL",
            mapping_status="VERIFIED", required_proficiency_level="BEGINNER",
            scope="CORE", reason="selected", rank=3,
        ),
        SimpleNamespace(
            requirement_id=str(req_unass_id), skill_id=None, standard_name="Legacy Hardware Debugging",
            demand_weight=0.2, demand_frequency=4, skill_type="TECHNICAL",
            mapping_status="UNMAPPED", required_proficiency_level=None,
            scope="EXCLUDED", reason="unmapped", rank=None,
        ),
    ]

    if include_long_lists:
        for i in range(44):
            extra_unass_id = uuid.uuid4()
            reqs[str(extra_unass_id)] = SimpleNamespace(
                skill_id=None, standard_name=f"Unmapped Niche Tool {i + 1}", required_proficiency_level=None
            )
            srs.append(
                AnalysisSkillResult(
                    id=uuid.uuid4(),
                    analysis_id=aid,
                    user_skill_profile_id=usp_id,
                    industry_profile_id=ind_id,
                    industry_requirement_id=extra_unass_id,
                    match_type="NONE",
                    industry_weight=0.1,
                    result_status="UNASSESSED",
                )
            )
            decisions.append(
                SimpleNamespace(
                    requirement_id=str(extra_unass_id), skill_id=None,
                    standard_name=f"Unmapped Niche Tool {i + 1}",
                    demand_weight=0.1, demand_frequency=2, skill_type="TECHNICAL",
                    mapping_status="UNMAPPED", required_proficiency_level=None,
                    scope="EXCLUDED", reason="unmapped", rank=None,
                )
            )

    ext_count = 36 if include_long_lists else 2
    for i in range(ext_count):
        ext_req_id = uuid.uuid4()
        ext_name = f"Extended Skill {i + 1}"
        reqs[str(ext_req_id)] = SimpleNamespace(
            skill_id=f"SK-EXT-{i}", standard_name=ext_name, required_proficiency_level=None
        )
        srs.append(
            AnalysisSkillResult(
                id=uuid.uuid4(),
                analysis_id=aid,
                user_skill_profile_id=usp_id,
                industry_profile_id=ind_id,
                industry_requirement_id=ext_req_id,
                match_type="UNASSESSED",
                industry_weight=0.04,
                result_status="UNASSESSED",
            )
        )
        decisions.append(
            SimpleNamespace(
                requirement_id=str(ext_req_id), skill_id=f"SK-EXT-{i}", standard_name=ext_name,
                demand_weight=0.04, demand_frequency=1, skill_type="TECHNICAL",
                mapping_status="VERIFIED", required_proficiency_level=None,
                scope="EXTENDED", reason="below_threshold", rank=None,
            )
        )

    # Seed realistic education entries including exact duplicate and two conditions for Bachelor's degree
    stu_edu_id = uuid.uuid4()
    stu_edu = SimpleNamespace(
        id=stu_edu_id,
        qualification_level="SLQF_6",
        field_of_study="Software Engineering",
        completion_status="IN_PROGRESS",
    )
    er1_id, er2_id, er3_id, er4_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    edu_reqs_by_id = {
        str(er1_id): SimpleNamespace(
            id=er1_id, qualification_level="SLQF_2", accepted_fields=[], completion_requirement="COMPLETED", is_mandatory=None
        ),
        str(er2_id): SimpleNamespace(
            id=er2_id, qualification_level="SLQF_5", accepted_fields=["Software Engineering"], completion_requirement="EITHER", is_mandatory=True
        ),
        str(er3_id): SimpleNamespace(
            id=er3_id, qualification_level="SLQF_5", accepted_fields=["Software Engineering"], completion_requirement="COMPLETED", is_mandatory=True
        ),
        str(er4_id): SimpleNamespace(
            id=er4_id, qualification_level="SLQF_5", accepted_fields=["Software Engineering"], completion_requirement="COMPLETED", is_mandatory=True
        ),
    }
    edu_results = [
        AnalysisEducationResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            education_requirement_id=er1_id, matched_user_education_id=stu_edu_id,
            assessment_status="PARTIAL_OR_IN_PROGRESS", qualification_match=True, field_match=None, completion_match=False,
        ),
        AnalysisEducationResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            education_requirement_id=er2_id, matched_user_education_id=stu_edu_id,
            assessment_status="MET", qualification_match=True, field_match=True, completion_match=True,
        ),
        AnalysisEducationResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            education_requirement_id=er3_id, matched_user_education_id=stu_edu_id,
            assessment_status="PARTIAL_OR_IN_PROGRESS", qualification_match=True, field_match=True, completion_match=False,
        ),
        AnalysisEducationResult(
            id=uuid.uuid4(), analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            education_requirement_id=er4_id, matched_user_education_id=stu_edu_id,
            assessment_status="PARTIAL_OR_IN_PROGRESS", qualification_match=True, field_match=True, completion_match=False,
        ),
    ]

    # Seed realistic experience comparison
    exp_req_id, stu_exp_id, exp_res_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    exp_reqs_by_id = {
        str(exp_req_id): SimpleNamespace(
            id=exp_req_id, minimum_years=3.0, required_months=36, relevant_experience_required=True, accepted_experience_types=["FULL_TIME_EMPLOYMENT", "INTERNSHIP"]
        )
    }
    user_exps_by_id = {
        str(stu_exp_id): SimpleNamespace(id=stu_exp_id, position="Software Intern", experience_type="INTERNSHIP")
    }
    exp_results = [
        AnalysisExperienceResult(
            id=exp_res_id, analysis_id=aid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
            experience_requirement_id=exp_req_id, assessment_status="PARTIAL",
            required_months=36, qualifying_months=15,
        )
    ]
    exp_ev_map = {
        str(exp_res_id): [
            AnalysisExperienceEvidence(
                id=uuid.uuid4(), analysis_experience_result_id=exp_res_id, user_experience_id=stu_exp_id,
                counted_months=15, is_excluded=False, exclusion_reason=None,
            )
        ]
    }

    ana = Analysis(
        analysis_id=aid, user_id=uid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12", matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2", readiness_percentage=54.0, status="COMPLETED",
        started_at=datetime.now(UTC), completed_at=datetime.now(UTC),
    )
    ind_prof = SimpleNamespace(
        id=ind_id, role_id="RL-SWE", candidate_role_id=None, vacancy_id=None,
        primary_observed_title="Software Engineer", profile_type="ROLE", career_level="MID_LEVEL",
    )
    ps = [
        AnalysisPrioritySkill(
            id=uuid.uuid4(), analysis_id=aid, skill_id="SK-3", skill_name="Docker",
            priority_rank=1, learning_priority=0.5, gap=1.0, required_proficiency_level="BEGINNER",
        )
    ]
    sel_res = SimpleNamespace(
        policy_version="role-core-v1", profile_type="ROLE", demand_threshold=0.1,
        max_core_count=25, min_fallback_count=5, original_requirement_count=len(decisions),
        eligible_requirement_count=len(decisions) - (45 if include_long_lists else 1),
        selected_core_count=3, extended_requirement_count=ext_count,
        excluded_invalid_count=45 if include_long_lists else 1,
        decisions=decisions,
    )
    report = build_analysis_explanation_report(
        ana,
        industry_profile_override=ind_prof,
        skill_results_override=srs,
        priority_skills_override=ps,
        requirements_by_id=reqs,
        student_skills_by_id=stu_skills,
        education_results_override=edu_results,
        edu_reqs_by_id=edu_reqs_by_id,
        user_edus_by_id={str(stu_edu_id): stu_edu},
        experience_results_override=exp_results,
        exp_reqs_by_id=exp_reqs_by_id,
        user_exps_by_id=user_exps_by_id,
        evidence_by_result_id=exp_ev_map,
        selection_result=sel_res,
    )
    detail = SimpleNamespace(
        analysis_id=aid, user_id=uid, user_skill_profile_id=usp_id, industry_profile_id=ind_id,
        ssks_knowledge_version="2026.12", role_id="RL-SWE", role_name="Software Engineer",
        profile_type="ROLE", career_level="MID_LEVEL", matching_method="RELATIONSHIP_AWARE",
        scoring_config_version="v1.2", readiness_percentage=54.0, total_demand_weight=1.0,
        status="COMPLETED", started_at=datetime.now(UTC), completed_at=datetime.now(UTC),
        skill_results=[], priority_skills=[], education_results=[], experience_results=[],
        extended_requirements=report.extendedRequirements,
    )
    return detail, report


def test_qualification_level_completion_and_consolidations():
    # Higher qualification that is IN_PROGRESS must NOT automatically satisfy COMPLETED lower qualification
    results = assess_education_requirements(
        [
            EducationRequirementInput("r-al", "SLQF_2", completion_requirement="COMPLETED"),
            EducationRequirementInput("r-dip", "SLQF_3", completion_requirement="COMPLETED"),
            EducationRequirementInput("r-bsc-either", "SLQF_5", ("Software Engineering",), completion_requirement="EITHER"),
            EducationRequirementInput("r-bsc-comp", "SLQF_5", ("Software Engineering",), completion_requirement="COMPLETED"),
            EducationRequirementInput("r-bsc-dup", "SLQF_5", ("Software Engineering",), completion_requirement="COMPLETED"),
            EducationRequirementInput("r-msc", "SLQF_9", completion_requirement="COMPLETED"),
        ],
        [
            StudentEducationInput("stu-1", "SLQF_6", "Software Engineering", "IN_PROGRESS"),
        ],
    )
    by_id = {r.education_requirement_id: r for r in results}
    assert by_id["r-al"].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert by_id["r-dip"].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert by_id["r-bsc-either"].assessment_status == EducationAssessmentStatus.MET
    assert by_id["r-bsc-comp"].assessment_status == EducationAssessmentStatus.PARTIAL_OR_IN_PROGRESS
    assert by_id["r-msc"].assessment_status == EducationAssessmentStatus.NOT_MET

    # Natural non-verbose phrasing for in-progress vs completed condition
    concise_text = format_education_explanation(
        assessment_status="PARTIAL_OR_IN_PROGRESS",
        required_qualification_level="SLQF_5",
        accepted_fields=["Software Engineering"],
        completion_requirement="COMPLETED",
        student_qualification_level="SLQF_6",
        student_field_of_study="Software Engineering",
        student_completion_status="IN_PROGRESS",
        qualification_match=True,
        field_match=True,
        completion_match=False,
    )
    assert "is at the required level, but it is still in progress. This requirement asks for a completed qualification." in concise_text

    # Consolidation merges duplicates AND multi-condition rows while preserving source IDs
    raw_items = [
        {
            "educationRequirementId": "r-al",
            "requiredQualificationLevel": "SLQF_2",
            "acceptedFields": [],
            "completionRequirement": "COMPLETED",
            "assessmentStatus": "PARTIAL_OR_IN_PROGRESS",
            "qualificationMatch": True,
            "explanation": concise_text,
        },
        {
            "educationRequirementId": "r-bsc-either",
            "requiredQualificationLevel": "SLQF_5",
            "acceptedFields": ["Software Engineering"],
            "completionRequirement": "EITHER",
            "assessmentStatus": "MET",
            "qualificationMatch": True,
            "explanation": "Meets level.",
        },
        {
            "educationRequirementId": "r-bsc-comp",
            "requiredQualificationLevel": "SLQF_5",
            "acceptedFields": ["Software Engineering"],
            "completionRequirement": "COMPLETED",
            "assessmentStatus": "PARTIAL_OR_IN_PROGRESS",
            "qualificationMatch": True,
            "explanation": concise_text,
        },
        {
            "educationRequirementId": "r-bsc-dup",
            "requiredQualificationLevel": "SLQF_5",
            "acceptedFields": ["Software Engineering"],
            "completionRequirement": "COMPLETED",
            "assessmentStatus": "PARTIAL_OR_IN_PROGRESS",
            "qualificationMatch": True,
            "explanation": concise_text,
        },
    ]
    consolidated = _consolidate_education_assessments(raw_items)
    assert len(consolidated) == 2
    assert consolidated[0]["displayTitle"] == "G.C.E. A/L"
    assert consolidated[1]["displayTitle"] == "Bachelor's degree"
    assert consolidated[1]["sourceRequirementIds"] == ["r-bsc-either", "r-bsc-comp", "r-bsc-dup"]
    assert len(consolidated[1]["conditionNotes"]) == 2


def test_four_page_structured_pdf_layout_counts_and_ai_vs_deterministic_handling():
    detail, report = _sample_report_and_detail(include_long_lists=False)

    # 1. Deterministic fallback summary (no saved AI insight): never labelled AI-Grounded
    det_input = _build_pdf_input(detail, report, student_name="Salma Perera")
    assert det_input.overall_is_ai is False
    assert det_input.assessable_requirements == 3
    assert det_input.satisfied_count == 1
    assert det_input.partial_count == 1
    assert det_input.missing_count == 1
    assert det_input.unassessed_count == 1
    assert len(det_input.extended_requirements) == 2
    assert len(det_input.education_assessments) == 2  # A/L + consolidated Bachelor's

    det_pdf = generate_career_readiness_pdf(detail, report, student_name="Salma Perera")
    det_text = det_pdf.decode("latin-1", errors="replace")
    det_streams = re.findall(r"stream\n(.*?)\nendstream", det_text, flags=re.S)
    assert len(det_streams) == 4
    assert "AI-Grounded Summary" not in det_text
    assert "Assessment Summary" in det_text

    # Page 1..4 hierarchy checks
    assert "Career Role Analysis" in det_streams[0]
    assert "KEY STRENGTHS" in det_streams[0]
    assert "MOST IMPORTANT DEVELOPMENT AREAS" in det_streams[0]
    assert "DEMONSTRATED SKILLS" in det_streams[1]
    assert "PARTIALLY DEMONSTRATED SKILLS" in det_streams[1]
    assert "SKILLS NOT YET DEMONSTRATED" in det_streams[1]
    assert "does not yet provide evidence of this skill" in det_streams[1]
    assert "EDUCATION & QUALIFICATIONS" in det_streams[2]
    assert "EXPERIENCE" in det_streams[2]
    assert "Software Intern" in det_streams[2]
    assert "REQUIREMENT SCOPE SUMMARY" in det_streams[3]
    assert "REQUIREMENTS NOT INCLUDED IN SCORE" in det_streams[3]
    assert r"ADDITIONAL INDUSTRY SKILLS \(NOT INCLUDED IN READINESS SCORE\)" in det_streams[3]
    assert "Legacy Hardware Debugging" in det_streams[3]
    assert "Extended Skill 1" in det_streams[3]

    # Zero internal jargon or boilerplate anywhere
    for forbidden in (
        "UNASSESSED",
        "UNSPECIFIED",
        "DETERMINISTIC_SNAPSHOT",
        "selectionDiagnostics",
        "Evaluated ",
        "Mandatory flag",
    ):
        assert forbidden not in det_text

    # Bounds check across all pages
    for st in det_streams:
        ys = [float(m.group(1)) for m in re.finditer(r"1 0 0 1 [\d.]+ ([\d.]+) Tm", st)]
        assert all(20.0 <= y <= 820.0 for y in ys)

    # 2. Saved non-fallback OVERALL AI explanation appears on Page 1 clearly tagged AI-Grounded
    ai_pdf = generate_career_readiness_pdf(
        detail,
        report,
        student_name="Salma Perera",
        saved_rag_insights=[
            {
                "label": "Overall Assessment",
                "is_fallback": False,
                "summary": "Saved AI synthesis: Python is demonstrated while Docker remains a priority.",
                "explanation": "Grounded strictly in the saved snapshot without altering scores.",
                "practical_next_steps": ["Containerize a Python service with Docker."],
            }
        ],
    )
    ai_text = ai_pdf.decode("latin-1", errors="replace")
    ai_streams = re.findall(r"stream\n(.*?)\nendstream", ai_text, flags=re.S)
    assert "AI-Grounded Summary" in ai_streams[0]
    assert "Saved AI synthesis: Python is demonstrated" in ai_streams[0]

    # 3. Long excluded & extended lists paginate cleanly into continuation pages instead of overflowing Page 4
    long_detail, long_report = _sample_report_and_detail(include_long_lists=True)
    long_pdf = generate_career_readiness_pdf(long_detail, long_report, student_name="Salma Perera")
    long_text = long_pdf.decode("latin-1", errors="replace")
    long_streams = re.findall(r"stream\n(.*?)\nendstream", long_text, flags=re.S)
    assert len(long_streams) > 4
    assert "Unmapped Niche Tool 44" in long_text
    assert "Extended Skill 36" in long_text
    for st in long_streams:
        ys = [float(m.group(1)) for m in re.finditer(r"1 0 0 1 [\d.]+ ([\d.]+) Tm", st)]
        assert all(20.0 <= y <= 820.0 for y in ys)


def test_saved_rag_extraction_ignores_fallbacks_and_pdf_endpoint_never_invokes_gemini(monkeypatch):
    SessionMaker = make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        _uid, aid, async_session, _app, client = _seed_completed_role_analysis(sync_session, monkeypatch)

        # Fallback rag report rows must never be surfaced as AI-grounded in PDF reports
        fallback_row = AnalysisReport(
            id=uuid.uuid4(),
            analysis_id=aid,
            report_type="EXPLANATION",
            generation_method="SERIALIZED_PAYLOAD",
            status="GENERATED",
            report_version="rag:ovr:v99",
            report_payload={
                "summary": "Fallback text must not show as AI.",
                "explanation": "Fallback detail.",
                "is_fallback": True,
            },
        )
        sync_session.add(fallback_row)
        sync_session.commit()

        loaded = run_coro(load_analysis_snapshot_for_rag(async_session, aid))
        assert analyses_router._extract_saved_rag_sections(loaded) == []

        # Fetching /report/pdf must NEVER invoke Gemini even if an LLM provider is wired up
        async def _should_not_run(*_a, **_kw):
            raise AssertionError("Gemini provider must not be called during PDF generation")

        stub = _StubLLMProvider(_should_not_run)
        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(provider=stub),
        )
        pdf_resp = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=inline")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"].startswith("application/pdf")
        assert stub.calls == 0

        # Persist a real validated AI explanation -> PDF includes it automatically without calling Gemini
        ctx = retrieve_grounded_context(loaded, explanation_type="OVERALL")
        valid_src = ctx.evidence_items[0]["source_id"]

        async def _valid_llm(*_a, **_kw):
            return {
                "summary": "Persisted AI readiness overview for PDF.",
                "explanation": "All facts match the immutable snapshot.",
                "supporting_evidence": [
                    {
                        "source_id": valid_src,
                        "source_type": "analysis_skill_result",
                        "provenance": "Based on your self-reported experience",
                        "fact": "Python is recorded in your profile.",
                    }
                ],
                "evidence_limitations": [],
                "practical_next_steps": ["Add Docker coursework."],
                "source_references": [valid_src],
                "facts_vs_recommendations_separated": True,
            }

        gen_stub = _StubLLMProvider(_valid_llm)
        monkeypatch.setattr(
            analyses_router,
            "rag_explanation_service",
            RagExplanationService(provider=gen_stub),
        )
        post_res = client.request(
            "POST",
            f"/analyses/{aid}/rag-explanation",
            json={"explanation_type": "OVERALL", "regenerate": False},
        )
        assert post_res.status_code == 200
        assert gen_stub.calls == 1

        pdf_after = client.request("GET", f"/analyses/{aid}/report/pdf?disposition=attachment")
        assert pdf_after.status_code == 200
        assert pdf_after.headers["content-disposition"].startswith("attachment; filename=")
        assert gen_stub.calls == 1
        assert b"Persisted AI readiness overview for PDF." in pdf_after.content
