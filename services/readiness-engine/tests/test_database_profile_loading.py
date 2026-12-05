"""Database profile loading and validation isolation tests aligned with C03 v1.2."""

import random
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.algorithms import match_skills
from app.models.analysis import Analysis, AnalysisPrioritySkill, AnalysisSkillResult
from app.models.profiles import IndustryProfile, UserSkillProfile
from app.repositories.upstream_c01_repo import (
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (
    profile_skills_table,
    student_profiles_table,
)
from app.repositories.ssks_repo import (
    skill_aliases_table,
    skill_relationships_table,
    skills_table,
)
import app.services as app_services
import app.services.profile_loader as profile_loader_mod
from app.schemas.analysis import AnalysisCreateRequest
from app.schemas.profile_validation import ProfileValidationError
from app.services.analysis_service import AnalysisService
from app.services.profile_loader import (
    ProfileNotFoundError,
    get_industry_profile_by_id,
    list_industry_profiles,
    resolve_industry_profile,
    resolve_user_profile,
)
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)


def _gen_role_id() -> str:
    return f"RL-{random.randint(100000, 999999)}"


def test_01_analysis_uses_selected_database_industry_profile(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    role_1 = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Backend Microservices Specialist",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 0.9,
            }
        ],
    )
    role_2 = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Data Platform Engineer",
        requirements=[
            {
                "skill_id": "SK-000200",
                "standard_name": "SQL",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 0.85,
            }
        ],
    )

    req1 = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=role_1.id,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis1, c04_1 = run_coro(
        service.run_analysis(async_session, req1, enable_candidate_discovery=False)
    )
    assert analysis1.industry_profile_id == role_1.id
    assert c04_1["roleName"] == "Backend Microservices Specialist"

    req2 = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=role_2.id,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis2, c04_2 = run_coro(
        service.run_analysis(async_session, req2, enable_candidate_discovery=False)
    )
    assert analysis2.industry_profile_id == role_2.id
    assert c04_2["roleName"] == "Data Platform Engineer"


def test_02_analysis_uses_selected_database_user_profile(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    user_a = uuid.uuid4()
    user_b = uuid.uuid4()

    stu_a = create_v1_2_user_profile(
        sync_session,
        user_id=user_a,
        skills=[
            {
                "skill_id": "SK-000263",
                "standard_name": "Test Planning",
                "proficiency_level": "ADVANCED",
                "proficiency_score": 0.9,
                "evidence_confidence": 0.95,
            }
        ],
    )
    stu_b = create_v1_2_user_profile(
        sync_session,
        user_id=user_b,
        skills=[
            {
                "skill_id": "SK-000263",
                "standard_name": "Test Planning",
                "proficiency_level": "BEGINNER",
                "proficiency_score": 0.3,
                "evidence_confidence": 0.5,
            }
        ],
    )

    req_a = AnalysisCreateRequest(
        role_id="RL-000003",
        user_id=user_a,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis_a, c04_a = run_coro(
        service.run_analysis(async_session, req_a, enable_candidate_discovery=False)
    )
    assert analysis_a.user_skill_profile_id == stu_a.id
    assert c04_a["user_id"] == str(user_a)

    req_b = AnalysisCreateRequest(
        role_id="RL-000003",
        user_id=user_b,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis_b, c04_b = run_coro(
        service.run_analysis(async_session, req_b, enable_candidate_discovery=False)
    )
    assert analysis_b.user_skill_profile_id == stu_b.id
    assert c04_b["user_id"] == str(user_b)
    assert c04_a["readinessScore"] > c04_b["readinessScore"]


def test_03_missing_industry_profile_fails_clearly_without_fallback(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    initial_count = sync_session.scalar(select(func.count(IndustryProfile.id)))
    missing_role_id = _gen_role_id()

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id=missing_role_id,
        matching_method="RELATIONSHIP_AWARE",
    )

    with pytest.raises(ProfileNotFoundError, match="No published C01 industry profile"):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    current_count = sync_session.scalar(select(func.count(IndustryProfile.id)))
    assert current_count == initial_count


def test_04_missing_user_profile_fails_clearly_without_fallback(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    initial_count = sync_session.scalar(select(func.count(UserSkillProfile.id)))
    missing_user = uuid.uuid4()

    req = AnalysisCreateRequest(
        role_id="RL-000003",
        user_id=missing_user,
        matching_method="RELATIONSHIP_AWARE",
    )

    with pytest.raises(ProfileNotFoundError, match="No structured student profile"):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    current_count = sync_session.scalar(select(func.count(UserSkillProfile.id)))
    assert current_count == initial_count


def test_05_legacy_snapshot_helpers_and_exports_retired(sync_session):
    for retired_attr in (
        "SnapshotNotFoundError",
        "resolve_snapshot",
        "load_snapshot_knowledge",
        "import_user_skill_profile_from_fixture",
        "import_industry_profile_from_fixture",
    ):
        assert not hasattr(profile_loader_mod, retired_attr)
    assert not hasattr(app_services, "SnapshotNotFoundError")


def test_06_silent_fixture_fallback_is_prevented_in_loader(sync_session):
    async_session = SyncSqliteAsyncSession(sync_session)

    with pytest.raises(
        ProfileNotFoundError, match="could not be resolved from database"
    ):
        run_coro(resolve_industry_profile(async_session, role_id="RL-999999"))

    with pytest.raises(
        ProfileNotFoundError, match="could not be resolved from database"
    ):
        run_coro(resolve_user_profile(async_session, user_id=uuid.uuid4()))


def test_07_validation_occurs_on_database_records_before_matching(
    monkeypatch, sync_session
):
    service = AnalysisService()
    match_called = False

    def tracked_match(*args, **kwargs):
        nonlocal match_called
        match_called = True
        return match_skills(*args, **kwargs)

    monkeypatch.setattr("app.services.analysis_service.match_skills", tracked_match)

    # required_proficiency_score = 0.0 is valid in CHECK (>=0) but fails domain validator (> 0.0)
    invalid_role = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Invalid Zero Score Role",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "required_proficiency_level": "BEGINNER",
                "required_proficiency_score": 0.0,
                "demand_weight": 0.8,
            }
        ],
    )

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=invalid_role.id,
        matching_method="RELATIONSHIP_AWARE",
    )

    with pytest.raises(
        ProfileValidationError, match="required_proficiency_score 0.0 must be strictly > 0.0"
    ):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    assert match_called is False

    failed_analysis = sync_session.execute(
        select(Analysis).where(Analysis.industry_profile_id == invalid_role.id)
    ).scalars().first()
    assert failed_analysis is not None
    assert failed_analysis.status == "FAILED"
    assert "strictly > 0.0" in (failed_analysis.failure_message or "")

    assert (
        sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )
    assert (
        sync_session.execute(
            select(AnalysisPrioritySkill).where(
                AnalysisPrioritySkill.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )


def test_08_api_returns_400_for_missing_database_profiles(client):
    missing_role = _gen_role_id()
    resp_role = client.post(
        "/analyses",
        json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": missing_role},
    )
    assert resp_role.status_code == 400
    assert "No published C01 industry profile" in resp_role.json()["detail"]

    missing_user = str(uuid.uuid4())
    resp_user = client.post(
        "/analyses", json={"role_id": "RL-000003", "user_id": missing_user}
    )
    assert resp_user.status_code == 400
    assert "No structured student profile" in resp_user.json()["detail"]


def test_09_assessable_vs_unassessed_requirements_in_database_profile(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    mixed_role = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Mixed Assessment Role",
        requirements=[
            {
                "skill_id": "SK-000263",
                "standard_name": "Test Planning",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 1.0,
            },
            {
                "skill_id": None,
                "candidate_skill_id": uuid.uuid4(),
                "standard_name": "Emerging Quantum Framework",
                "mapping_status": "CANDIDATE",
                "required_proficiency_level": None,
                "required_proficiency_score": None,
                "demand_weight": 0.6,
            },
        ],
    )

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=mixed_role.id,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis, c04_payload = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    assert analysis.status == "COMPLETED"
    assert c04_payload["roleName"] == "Mixed Assessment Role"


def test_10_database_verified_candidate_and_unmapped_statuses(sync_session):
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    role = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Taxonomy Mapped Role",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "mapping_status": "VERIFIED",
                "required_proficiency_level": "ADVANCED",
                "required_proficiency_score": 0.8,
                "demand_weight": 1.0,
            },
            {
                "skill_id": None,
                "candidate_skill_id": None,
                "standard_name": "Unmapped Emerging Framework",
                "mapping_status": "UNMAPPED",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.5,
                "demand_weight": 0.6,
            },
            {
                "skill_id": None,
                "candidate_skill_id": uuid.uuid4(),
                "standard_name": "Candidate AI Library",
                "mapping_status": "CANDIDATE",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.5,
                "demand_weight": 0.4,
            },
        ],
    )

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=role.id,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis, c04_payload = run_coro(
        service.run_analysis(async_session, req, enable_candidate_discovery=False)
    )

    assert analysis.status == "COMPLETED"

    skill_results = sync_session.execute(
        select(AnalysisSkillResult).where(
            AnalysisSkillResult.analysis_id == analysis.analysis_id
        )
    ).scalars().all()
    assert len(skill_results) == 3

    unassessed_items = [sr for sr in skill_results if sr.result_status == "UNASSESSED"]
    assert len(unassessed_items) == 2
    for item in unassessed_items:
        assert item.match_type == "NONE"

    assessed_items = [sr for sr in skill_results if sr.result_status != "UNASSESSED"]
    assert len(assessed_items) == 1

    priority_names = [p["skillName"] for p in c04_payload["prioritySkills"]]
    assert "Unmapped Emerging Framework" not in priority_names
    assert "Candidate AI Library" not in priority_names


@pytest.mark.parametrize(
    "patch_target,exception_cls",
    [
        ("app.services.analysis_service.match_skills", RuntimeError),
        ("app.services.analysis_service.score_readiness", RuntimeError),
        ("app.services.analysis_service.calculate_skill_gaps", RuntimeError),
        ("app.services.analysis_service.calculate_learning_priorities", RuntimeError),
    ],
)
def test_11_failures_across_multiple_stages_leave_zero_partial_rows_and_failed_status(
    monkeypatch, sync_session, patch_target, exception_cls
):
    def mock_fail(*args, **kwargs):
        raise exception_cls(f"Forced failure in {patch_target}")

    monkeypatch.setattr(patch_target, mock_fail)

    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    role = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title=f"Stage Fail Role - {patch_target.split('.')[-1]}",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.5,
                "demand_weight": 0.8,
            }
        ],
    )

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        industry_profile_id=role.id,
        matching_method="RELATIONSHIP_AWARE",
    )

    with pytest.raises(exception_cls, match=f"Forced failure in {patch_target}"):
        run_coro(service.run_analysis(async_session, req, enable_candidate_discovery=False))

    failed_analysis = sync_session.execute(
        select(Analysis).where(Analysis.industry_profile_id == role.id)
    ).scalars().first()
    assert failed_analysis is not None
    assert failed_analysis.status == "FAILED"
    assert f"Forced failure in {patch_target}" in (
        failed_analysis.failure_message or ""
    )

    assert (
        sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )
    assert (
        sync_session.execute(
            select(AnalysisPrioritySkill).where(
                AnalysisPrioritySkill.analysis_id == failed_analysis.analysis_id
            )
        ).scalars().all()
        == []
    )



def test_12_resolve_industry_profile_ingests_published_c01_and_reuses_snapshot(sync_session):
    async_session = SyncSqliteAsyncSession(sync_session)
    now = datetime.now(UTC)
    c01_pub_id = uuid.uuid4()
    c01_draft_id = uuid.uuid4()
    pub_role_id = _gen_role_id()
    draft_role_id = _gen_role_id()

    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_pub_id,
            profile_type="ROLE",
            role_id=pub_role_id,
            primary_observed_title="Cloud Reliability Engineer",
            observed_titles=["Cloud Reliability Engineer"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="1.0",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=12,
            ads_with_text=12,
            published_at=now,
            created_at=now,
        )
    )
    sync_session.execute(
        role_profile_requirements_table.insert().values(
            requirement_id=uuid.uuid4(),
            profile_id=c01_pub_id,
            skill_id="SK-000100",
            standard_name="Python",
            primary_observed_term="Python",
            observed_terms=["Python"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            importance=None,
            demand_weight=Decimal("0.8500"),
            demand_frequency=Decimal("0.8500"),
            job_ads_containing_skill=10,
            required_proficiency_level=None,
            required_proficiency_score=None,
        )
    )
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_draft_id,
            profile_type="ROLE",
            role_id=draft_role_id,
            primary_observed_title="Draft Hidden Role",
            observed_titles=["Draft Hidden Role"],
            mapping_status="VERIFIED",
            profile_status="DRAFT",
            profile_version="1.0",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=5,
            ads_with_text=5,
            published_at=None,
            created_at=now,
        )
    )
    sync_session.commit()

    first_snap = run_coro(resolve_industry_profile(async_session, role_id=pub_role_id))
    assert first_snap.source_profile_id == c01_pub_id
    assert first_snap.primary_observed_title == "Cloud Reliability Engineer"
    assert len(first_snap.requirements) == 1
    assert first_snap.requirements[0].required_proficiency_score is None

    count_after_first = sync_session.scalar(select(func.count(IndustryProfile.id)))
    second_snap = run_coro(resolve_industry_profile(async_session, role_id=pub_role_id))
    assert second_snap.id == first_snap.id
    assert sync_session.scalar(select(func.count(IndustryProfile.id))) == count_after_first

    with pytest.raises(ProfileNotFoundError, match="could not be resolved from database"):
        run_coro(resolve_industry_profile(async_session, role_id=draft_role_id))


def test_13_resolve_user_profile_ingests_structured_c02_without_jsonb_fallback(sync_session):
    async_session = SyncSqliteAsyncSession(sync_session)
    now = datetime.now(UTC)
    target_user_id = uuid.uuid4()
    c02_id = uuid.uuid4()

    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=c02_id,
            user_id=target_user_id,
            profile_version="2026-12-01T10:00:00Z",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.8800"),
            created_at=now,
        )
    )
    sync_session.execute(
        profile_skills_table.insert().values(
            profile_skill_id=uuid.uuid4(),
            student_profile_id=c02_id,
            skill_id="SK-000100",
            candidate_skill_id=None,
            standard_name="Python",
            primary_observed_term="Python",
            observed_terms=["Python 3"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            evidence_confidence=Decimal("0.9200"),
            proficiency_score=Decimal("0.8000"),
            proficiency_level="ADVANCED",
            proficiency_source="ASSESSMENT",
            created_at=now,
        )
    )
    sync_session.commit()

    first_snap = run_coro(resolve_user_profile(async_session, user_id=target_user_id))
    assert first_snap.source_profile_id == c02_id
    assert len(first_snap.skills) == 1

    count_after_first = sync_session.scalar(select(func.count(UserSkillProfile.id)))
    second_snap = run_coro(resolve_user_profile(async_session, user_id=target_user_id))
    assert second_snap.id == first_snap.id
    assert sync_session.scalar(select(func.count(UserSkillProfile.id))) == count_after_first

    with pytest.raises(ProfileNotFoundError, match="could not be resolved from database"):
        run_coro(resolve_user_profile(async_session, user_id=uuid.uuid4()))


def test_14_list_and_get_industry_profiles_use_v1_2_columns(sync_session):
    async_session = SyncSqliteAsyncSession(sync_session)
    pub = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Published Systems Analyst",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.6,
                "demand_weight": 0.8,
            }
        ],
    )
    draft = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Draft Systems Analyst",
        profile_status="DRAFT",
        requirements=[
            {
                "skill_id": "SK-000200",
                "standard_name": "SQL",
                "required_proficiency_level": "BEGINNER",
                "required_proficiency_score": 0.4,
                "demand_weight": 0.7,
            }
        ],
    )

    published_list = run_coro(list_industry_profiles(async_session, latest_only=False))
    published_ids = {item.id for item in published_list}
    assert pub.id in published_ids
    assert draft.id not in published_ids

    fetched = run_coro(get_industry_profile_by_id(async_session, pub.id))
    assert fetched is not None
    assert fetched.primary_observed_title == "Published Systems Analyst"
    assert len(fetched.requirements) == 1


def test_15_direct_ssks_alias_and_relationship_resolution_without_cache(sync_session):
    now = datetime.now(UTC)
    service = AnalysisService()
    async_session = SyncSqliteAsyncSession(sync_session)

    # Seed custom live SSKS skill, verified alias, and verified relationship with zero cache tables.
    custom_target_id = "SK-009901"
    custom_source_id = "SK-009902"
    for sid, name in ((custom_target_id, "Container Orchestration"), (custom_source_id, "Kubernetes")):
        sync_session.execute(
            skills_table.insert().values(
                skill_id=sid,
                preferred_name=name,
                description=None,
                skill_type="TECHNICAL",
                skill_nature="SPECIFIC",
                status="ACTIVE",
                created_at=now,
                updated_at=now,
            )
        )
    sync_session.execute(
        skill_aliases_table.insert().values(
            alias_id=uuid.uuid4(),
            skill_id=custom_source_id,
            alias_text="K8s",
            normalized_alias="k8s",
            verification_status="VERIFIED",
        )
    )
    sync_session.execute(
        skill_relationships_table.insert().values(
            relationship_id=uuid.uuid4(),
            source_skill_id=custom_source_id,
            target_skill_id=custom_target_id,
            relationship_type="NARROWER_THAN",
            verification_status="VERIFIED",
            evidence_note="Live SSKS taxonomy link",
            created_at=now,
            updated_at=now,
        )
    )
    sync_session.commit()

    user_uid = uuid.uuid4()
    stu = create_v1_2_user_profile(
        sync_session,
        user_id=user_uid,
        skills=[
            {
                "skill_id": None,
                "mapping_status": "UNMAPPED",
                "standard_name": "K8s",
                "primary_observed_term": "K8s",
                "observed_terms": ["K8s"],
                "proficiency_score": 0.8,
                "proficiency_level": "ADVANCED",
                "evidence_confidence": 1.0,
            }
        ],
    )
    role = create_v1_2_industry_profile(
        sync_session,
        role_id=_gen_role_id(),
        role_title="Platform Infrastructure Engineer",
        requirements=[
            {
                "skill_id": custom_target_id,
                "standard_name": "Container Orchestration",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 1.0,
            }
        ],
    )

    analysis, payload = run_coro(
        service.run_analysis(
            async_session,
            AnalysisCreateRequest(
                user_id=user_uid,
                user_skill_profile_id=stu.id,
                industry_profile_id=role.id,
                matching_method="RELATIONSHIP_AWARE",
            ),
            enable_candidate_discovery=False,
        )
    )
    assert analysis.status == "COMPLETED"
    assert float(analysis.readiness_percentage or 0) > 0.0
    assert payload["readinessScore"] > 0.0
