"""Candidate discovery unit and integration tests aligned cleanly with C03 v1.2."""

import json as json_mod
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.models.analysis import Analysis, AnalysisStatus, CandidateDiscoveryRun
from app.repositories.ssks_repo import skill_embedding_status_table, skill_embeddings_table, skills_table
from app.schemas.analysis import AnalysisCreateRequest
from app.services.analysis_service import AnalysisService
from app.services.candidate_discovery_service import (
    CandidateDiscoveryService,
    CandidatePair,
    compute_cosine_similarity,
    filter_and_rank_candidates,
    generate_candidate_skill_pairs,
    submit_candidate_to_ssks,
)
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SqliteAsyncSessionMaker,
    SyncSqliteAsyncSession,
    create_v1_2_industry_profile,
    create_v1_2_user_profile,
    run_coro,
)


def _make_session_factory(sync_session: Session) -> SqliteAsyncSessionMaker:
    return SqliteAsyncSessionMaker(
        sessionmaker(
            bind=sync_session.get_bind(),
            class_=Session,
            expire_on_commit=False,
        )
    )


def _seed_parent_analysis(sync_session: Session) -> uuid.UUID:
    now = datetime.now(UTC)
    uid = uuid.uuid4()
    stu = create_v1_2_user_profile(
        sync_session,
        user_id=uid,
        skills=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python",
                "proficiency_score": 0.7,
                "proficiency_level": "INTERMEDIATE",
                "evidence_confidence": 0.9,
            }
        ],
    )
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=f"RL-{uuid.uuid4().int % 900000 + 100000}",
        role_title="Discovery Test Role",
        requirements=[
            {
                "skill_id": "SK-000200",
                "standard_name": "SQL",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 1.0,
            }
        ],
    )
    analysis_id = uuid.uuid4()
    sync_session.add(
        Analysis(
            analysis_id=analysis_id,
            user_id=uid,
            user_skill_profile_id=stu.id,
            industry_profile_id=ind.id,
            ssks_knowledge_version="live-ssks-v1",
            matching_method="RELATIONSHIP_AWARE",
            scoring_config_version="1.0",
            status="COMPLETED",
            readiness_percentage=Decimal("0.00"),
            total_demand_weight=Decimal("1.0000"),
            started_at=now,
            completed_at=now,
        )
    )
    sync_session.commit()
    return analysis_id


def _seed_ssks_embedding(
    sync_session: Session,
    skill_id: str,
    embedding: list[float],
    *,
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2",
    model_revision: str = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    status: str = "ACTIVE",
    sync_status: str = "READY",
    text_hash: str = "a" * 64,
    expected_text_hash: str | None = None,
    status_revision: str | None = None,
) -> None:
    now = datetime.now(UTC)
    existing_skill = sync_session.execute(
        select(skills_table.c.skill_id).where(skills_table.c.skill_id == skill_id)
    ).first()
    if existing_skill is None:
        sync_session.execute(
            skills_table.insert().values(
                skill_id=skill_id,
                preferred_name=f"Skill {skill_id}",
                description=None,
                skill_type="TECHNICAL",
                skill_nature="SPECIFIC",
                status=status,
                created_at=now,
                updated_at=now,
            )
        )
    sync_session.execute(
        skill_embeddings_table.insert().values(
            skill_id=skill_id,
            embedding_model=embedding_model,
            model_revision=model_revision,
            embedding_dimension=len(embedding),
            embedding_text_hash=text_hash,
            embedding=json_mod.dumps(embedding),
            generated_at=now,
        )
    )
    sync_session.execute(
        skill_embedding_status_table.insert().values(
            skill_id=skill_id,
            embedding_model=embedding_model,
            model_revision=status_revision or model_revision,
            sync_status=sync_status,
            expected_text_hash=expected_text_hash if expected_text_hash is not None else text_hash,
        )
    )
    sync_session.commit()


def test_01_cosine_similarity_normal_cases():
    assert compute_cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert compute_cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert compute_cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)
    sim = compute_cosine_similarity([3.0, 4.0], [4.0, 3.0])
    assert sim == pytest.approx(24.0 / 25.0)


def test_02_cosine_similarity_zero_vectors():
    assert compute_cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    assert compute_cosine_similarity([0.0, 0.0], [0.0, 0.0]) == 0.0


def test_03_cosine_similarity_incompatible_and_invalid():
    assert compute_cosine_similarity([1.0, 2.0], [1.0, 2.0, 3.0]) is None
    assert compute_cosine_similarity([1.0, 2.0], [1.0, 2.0], expected_dim=384) is None
    assert compute_cosine_similarity([float("nan"), 1.0], [1.0, 2.0]) is None
    assert compute_cosine_similarity([float("inf"), 1.0], [1.0, 2.0]) is None
    assert compute_cosine_similarity(None, [1.0, 2.0]) is None
    assert compute_cosine_similarity([], []) is None


def test_04_configurable_threshold_behaviour():
    from app.config.settings import Settings

    pairs = [
        CandidatePair("SK-01", "SK-11", 0.5999),
        CandidatePair("SK-02", "SK-12", 0.6000),
        CandidatePair("SK-03", "SK-13", 0.7500),
    ]

    res_default = filter_and_rank_candidates(pairs, threshold=0.60, max_candidates=10)
    assert len(res_default) == 2
    assert {c.source_skill_id for c in res_default} == {"SK-02", "SK-03"}

    res_higher = filter_and_rank_candidates(pairs, threshold=0.70, max_candidates=10)
    assert len(res_higher) == 1
    assert res_higher[0].source_skill_id == "SK-03"

    settings = Settings()
    assert settings.candidate_similarity_threshold == 0.60

    override_settings = Settings(candidate_similarity_threshold=0.72)
    assert override_settings.candidate_similarity_threshold == 0.72


def test_05_exclusion_of_identical_and_verified_relationships():
    unmatched_stu = ["SK-01", "SK-02", "SK-03"]
    unmatched_req = ["SK-01", "SK-04", "SK-05"]
    verified_pairs = {("SK-02", "SK-04"), ("SK-04", "SK-02")}

    pairs = generate_candidate_skill_pairs(
        unmatched_student_skill_ids=unmatched_stu,
        unmatched_requirement_skill_ids=unmatched_req,
        verified_relationship_pairs=verified_pairs,
    )

    assert ("SK-01", "SK-01") not in pairs
    assert ("SK-02", "SK-04") not in pairs
    assert ("SK-04", "SK-02") not in pairs
    assert ("SK-02", "SK-05") in pairs
    assert ("SK-03", "SK-04") in pairs
    assert ("SK-03", "SK-05") in pairs


def test_05b_matched_skills_participate_in_discovery():
    student_skills = ["SK-01", "SK-02"]
    requirement_skills = ["SK-01", "SK-03"]
    verified_pairs = {("SK-02", "SK-03"), ("SK-03", "SK-02")}

    pairs = generate_candidate_skill_pairs(
        student_skill_ids=student_skills,
        requirement_skill_ids=requirement_skills,
        verified_relationship_pairs=verified_pairs,
    )

    assert ("SK-01", "SK-01") not in pairs
    assert ("SK-02", "SK-03") not in pairs
    assert ("SK-01", "SK-03") in pairs
    assert ("SK-02", "SK-01") in pairs


def test_06_candidate_ranking_and_max_limits():
    pairs = [
        CandidatePair("SK-02", "SK-10", 0.85),
        CandidatePair("SK-01", "SK-10", 0.85),
        CandidatePair("SK-03", "SK-10", 0.95),
        CandidatePair("SK-04", "SK-10", 0.78),
    ]

    ranked = filter_and_rank_candidates(pairs, threshold=0.75, max_candidates=2)
    assert len(ranked) == 2
    assert ranked[0].source_skill_id == "SK-03"
    assert ranked[0].similarity_score == 0.95
    assert ranked[1].source_skill_id == "SK-01"
    assert ranked[1].similarity_score == 0.85


def test_07_missing_embeddings_and_incompatible_models(sync_session):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    _seed_ssks_embedding(sync_session, "SK-000901", [0.1] * 384)
    # Seed SK-000902 only under a different embedding model so the active model lacks it.
    _seed_ssks_embedding(
        sync_session,
        "SK-000902",
        [0.1] * 384,
        embedding_model="other-model/v1",
    )

    run = run_coro(
        service.run_candidate_discovery(
            analysis_id=analysis_id,
            unmatched_requirement_skill_ids=["SK-000902"],
            unmatched_student_skill_ids=["SK-000901"],
            verified_relationship_pairs=set(),
            session_factory=_make_session_factory(sync_session),
        )
    )

    assert run is not None
    assert run.status == "COMPLETED"
    assert run.max_submissions == 10
    assert run.candidates_submitted_count == 0
    assert run.error_summary is None


def test_08_ssks_api_contract_and_successful_submission():
    captured_requests = []

    def mock_handler(request: httpx.Request):
        captured_requests.append(request)
        return httpx.Response(
            status_code=201,
            json={
                "candidate_relationship_id": "CR-000001",
                "source_skill_id": "SK-01",
                "target_skill_id": "SK-02",
                "proposed_relationship_type": "RELATED_TO",
                "confidence_score": 0.88,
                "review_status": "PENDING",
            },
        )

    async def _run():
        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            analysis_id = uuid.uuid4()
            return analysis_id, await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.88123,
                analysis_id=analysis_id,
            )

    analysis_id, (success, outcome) = run_coro(_run())
    assert success is True
    assert outcome == "CREATED"
    assert len(captured_requests) == 1

    req = captured_requests[0]
    assert req.method == "POST"
    assert req.url.path == "/ssks/candidates/relationships"

    body = json_mod.loads(req.content.decode())
    assert body["source_skill_id"] == "SK-01"
    assert body["target_skill_id"] == "SK-02"
    assert body["proposed_relationship_type"] == "RELATED_TO"
    assert body["confidence_score"] == 0.8812
    assert body["source_id"] is None
    assert "C03" in body["review_note"]
    assert str(analysis_id) in body["review_note"]


def test_08b_sbert_only_candidates_strictly_submitted_as_related_to():
    captured_payloads = []

    def mock_handler(request: httpx.Request):
        captured_payloads.append(json_mod.loads(request.content.decode()))
        return httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-001"})

    async def _run():
        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.999,
                analysis_id=uuid.uuid4(),
            )

    run_coro(_run())
    assert len(captured_payloads) == 1
    payload = captured_payloads[0]
    assert payload["proposed_relationship_type"] == "RELATED_TO"
    assert payload["proposed_relationship_type"] not in (
        "EQUIVALENT_TO",
        "PART_OF",
        "PREREQUISITE_OF",
        "NARROWER_THAN",
        "BROADER_THAN",
    )


def test_09_ssks_api_unsuccessful_responses():
    async def _run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(status_code=400, json={"detail": "Bad request"})
            )
        ) as client:
            res_400 = await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.80,
                analysis_id=uuid.uuid4(),
                max_retries=1,
            )

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    status_code=409,
                    json={"detail": "A pending candidate relationship already exists"},
                )
            )
        ) as client:
            res_409 = await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.80,
                analysis_id=uuid.uuid4(),
                max_retries=1,
            )
        return res_400, res_409

    res_400, res_409 = run_coro(_run())
    assert res_400 == (False, "HTTP_400")
    assert res_409 == (True, "ALREADY_EXISTS")


def test_10_retry_behaviour(monkeypatch):
    call_count = 0

    def mock_flaky_handler(request: httpx.Request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.ConnectTimeout("Connection timed out")
        if call_count == 2:
            return httpx.Response(
                status_code=409,
                json={"detail": "A pending candidate relationship already exists"},
            )
        return httpx.Response(status_code=201, json={"status": "ok"})

    async def _noop_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.services.candidate_discovery_service.asyncio.sleep", _noop_sleep)

    async def _run():
        transport = httpx.MockTransport(mock_flaky_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.85,
                analysis_id=uuid.uuid4(),
                max_retries=3,
            )

    success, outcome = run_coro(_run())
    assert success is True
    assert outcome == "ALREADY_EXISTS"
    assert call_count == 2


def test_11_run_status_and_count_persistence(sync_session):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    vec = [0.5] * 384
    _seed_ssks_embedding(sync_session, "SK-000911", vec)
    _seed_ssks_embedding(sync_session, "SK-000912", vec)

    transport = httpx.MockTransport(
        lambda req: httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-101"})
    )

    async def _run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await service.run_candidate_discovery(
                analysis_id=analysis_id,
                unmatched_requirement_skill_ids=["SK-000912"],
                unmatched_student_skill_ids=["SK-000911"],
                verified_relationship_pairs=set(),
                http_client=client,
                session_factory=_make_session_factory(sync_session),
            )

    run = run_coro(_run())

    assert run is not None
    assert run.status == "COMPLETED"
    assert run.max_submissions == 10
    assert run.candidates_submitted_count == 1
    assert run.error_summary is None
    assert run.completed_at is not None

    persisted = sync_session.execute(
        select(CandidateDiscoveryRun).where(CandidateDiscoveryRun.id == run.id)
    ).scalar_one()
    assert persisted.status == "COMPLETED"
    assert persisted.candidates_submitted_count == 1


def test_12_partial_success_when_some_submissions_fail(monkeypatch, sync_session):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)

    async def _noop_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.services.candidate_discovery_service.asyncio.sleep", _noop_sleep)

    vec = [0.5] * 384
    for sid in ("SK-000921", "SK-000922", "SK-000923"):
        _seed_ssks_embedding(sync_session, sid, vec)

    def mock_handler(request: httpx.Request):
        body = json_mod.loads(request.content.decode())
        if body["target_skill_id"] == "SK-000922":
            return httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-102"})
        return httpx.Response(status_code=500, json={"detail": "Internal Server Error"})

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_handler)) as client:
            return await service.run_candidate_discovery(
                analysis_id=analysis_id,
                unmatched_requirement_skill_ids=["SK-000922", "SK-000923"],
                unmatched_student_skill_ids=["SK-000921"],
                verified_relationship_pairs=set(),
                http_client=client,
                session_factory=_make_session_factory(sync_session),
            )

    run = run_coro(_run())

    assert run is not None
    assert run.status == "PARTIAL"
    assert run.candidates_submitted_count == 1
    assert run.failed_submissions_count == 1
    assert run.error_summary is not None
    assert "Partial submission failures" in run.error_summary


def test_13_discovery_failure_does_not_affect_analysis(sync_session):
    mock_discovery = MagicMock()
    mock_discovery.run_candidate_discovery = AsyncMock(
        side_effect=RuntimeError("SSKS service unavailable")
    )
    analysis_service = AnalysisService(candidate_discovery_service=mock_discovery)

    async_session = SyncSqliteAsyncSession(sync_session)
    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id="RL-000003",
        matching_method="RELATIONSHIP_AWARE",
    )

    scheduled_tasks = []

    class _FakeBackgroundTasks:
        def add_task(self, fn, *args, **kwargs):
            scheduled_tasks.append((fn, args, kwargs))

    bg = _FakeBackgroundTasks()
    analysis, c04_payload = run_coro(
        analysis_service.run_analysis(
            session=async_session,
            request=req,
            background_tasks=bg,
            enable_candidate_discovery=True,
        )
    )
    assert len(scheduled_tasks) == 1
    # Running the failing background task must swallow discovery exception without crashing
    run_coro(scheduled_tasks[0][0]())

    assert analysis.status == AnalysisStatus.COMPLETED.value
    assert "readinessScore" in c04_payload
    assert "prioritySkills" in c04_payload


def test_14_readiness_scoring_and_report_outputs_unchanged(sync_session):
    mock_discovery = MagicMock()
    mock_discovery.run_candidate_discovery = AsyncMock(return_value=None)
    analysis_service = AnalysisService(candidate_discovery_service=mock_discovery)
    async_session = SyncSqliteAsyncSession(sync_session)

    req = AnalysisCreateRequest(
        user_id=DEFAULT_TEST_USER_ID,
        role_id="RL-000003",
        matching_method="RELATIONSHIP_AWARE",
    )

    analysis_off, payload_off = run_coro(
        analysis_service.run_analysis(
            session=async_session,
            request=req,
            enable_candidate_discovery=False,
        )
    )

    scheduled_tasks = []

    class _FakeBackgroundTasks:
        def add_task(self, fn, *args, **kwargs):
            scheduled_tasks.append(fn)

    analysis_on, payload_on = run_coro(
        analysis_service.run_analysis(
            session=async_session,
            request=req,
            background_tasks=_FakeBackgroundTasks(),
            enable_candidate_discovery=True,
        )
    )

    assert analysis_off.readiness_percentage == analysis_on.readiness_percentage
    assert payload_off["readinessScore"] == payload_on["readinessScore"]
    assert payload_off["prioritySkills"] == payload_on["prioritySkills"]
    assert payload_off["roleId"] == payload_on["roleId"]


def test_15_no_individual_candidate_records_written(sync_session):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    vec = [0.5] * 384
    _seed_ssks_embedding(sync_session, "SK-000931", vec)
    _seed_ssks_embedding(sync_session, "SK-000932", vec)

    before_count = sync_session.scalar(select(func.count(CandidateDiscoveryRun.id))) or 0

    async def _run():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-103"})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await service.run_candidate_discovery(
                analysis_id=analysis_id,
                unmatched_requirement_skill_ids=["SK-000932"],
                unmatched_student_skill_ids=["SK-000931"],
                verified_relationship_pairs=set(),
                http_client=client,
                session_factory=_make_session_factory(sync_session),
            )

    run = run_coro(_run())
    assert run is not None
    after_count = sync_session.scalar(select(func.count(CandidateDiscoveryRun.id))) or 0
    assert after_count == before_count + 1


def test_16_analysis_triggers_broadened_discovery_with_all_skills(sync_session):
    mock_discovery = MagicMock()
    mock_discovery.run_candidate_discovery = AsyncMock(return_value=None)
    analysis_service = AnalysisService(candidate_discovery_service=mock_discovery)
    async_session = SyncSqliteAsyncSession(sync_session)

    user_uuid = uuid.uuid4()
    stu = create_v1_2_user_profile(
        sync_session,
        user_id=user_uuid,
        skills=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "proficiency_score": 0.8,
                "proficiency_level": "ADVANCED",
                "evidence_confidence": 0.9,
            },
            {
                "skill_id": "SK-000878",
                "standard_name": "MySQL",
                "proficiency_score": 0.7,
                "proficiency_level": "INTERMEDIATE",
                "evidence_confidence": 0.8,
            },
        ],
    )
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id="RL-777001",
        role_title="Backend Developer",
        requirements=[
            {
                "skill_id": "SK-000100",
                "standard_name": "Python Programming",
                "demand_weight": 1.0,
                "required_proficiency_score": 0.7,
                "required_proficiency_level": "INTERMEDIATE",
            },
            {
                "skill_id": "SK-000200",
                "standard_name": "SQL",
                "demand_weight": 1.0,
                "required_proficiency_score": 0.6,
                "required_proficiency_level": "INTERMEDIATE",
            },
        ],
    )

    scheduled_tasks = []

    class _FakeBackgroundTasks:
        def add_task(self, fn, *args, **kwargs):
            scheduled_tasks.append(fn)

    req = AnalysisCreateRequest(
        user_id=user_uuid,
        user_skill_profile_id=stu.id,
        industry_profile_id=ind.id,
        matching_method="RELATIONSHIP_AWARE",
    )
    analysis, _ = run_coro(
        analysis_service.run_analysis(
            session=async_session,
            request=req,
            background_tasks=_FakeBackgroundTasks(),
            enable_candidate_discovery=True,
        )
    )
    assert len(scheduled_tasks) == 1
    run_coro(scheduled_tasks[0]())

    assert analysis.status == AnalysisStatus.COMPLETED.value
    mock_discovery.run_candidate_discovery.assert_called_once()
    call_kwargs = mock_discovery.run_candidate_discovery.call_args.kwargs
    assert set(call_kwargs["requirement_skill_ids"]) == {"SK-000100", "SK-000200"}
    assert set(call_kwargs["student_skill_ids"]) == {"SK-000100", "SK-000878"}
    assert ("SK-000878", "SK-000200") in call_kwargs["verified_relationship_pairs"]
    assert ("SK-000200", "SK-000878") in call_kwargs["verified_relationship_pairs"]



@pytest.mark.parametrize("auth_status", [401, 403])
def test_17_ssks_authorization_rejection_fails_fast_and_persists_error_summary(
    sync_session, auth_status
):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    vec = [0.5] * 384
    for sid in ("SK-000941", "SK-000942", "SK-000943"):
        _seed_ssks_embedding(sync_session, sid, vec)

    post_attempts = 0

    def mock_handler(request: httpx.Request):
        nonlocal post_attempts
        post_attempts += 1
        return httpx.Response(
            status_code=auth_status,
            json={"detail": "Internal services are not authorized for this operation"},
        )

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_handler)) as client:
            return await service.run_candidate_discovery(
                analysis_id=analysis_id,
                unmatched_requirement_skill_ids=["SK-000942", "SK-000943"],
                unmatched_student_skill_ids=["SK-000941"],
                verified_relationship_pairs=set(),
                http_client=client,
                session_factory=_make_session_factory(sync_session),
            )

    run = run_coro(_run())

    # Fails fast after the first 401/403 without retries or remaining candidate submissions.
    assert post_attempts == 1
    assert run is not None
    assert run.status == "FAILED"
    assert run.candidates_submitted_count == 0
    assert run.completed_at is not None
    assert run.error_summary is not None
    assert f"HTTP_{auth_status}" in run.error_summary
    assert "SSKS_INTERNAL_SERVICE_KEY" in run.error_summary


def test_18_all_submissions_failing_with_server_errors_persist_failed_run(
    monkeypatch, sync_session
):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)

    async def _noop_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.services.candidate_discovery_service.asyncio.sleep", _noop_sleep)

    vec = [0.5] * 384
    _seed_ssks_embedding(sync_session, "SK-000951", vec)
    _seed_ssks_embedding(sync_session, "SK-000952", vec)

    async def _run():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(status_code=503, json={"detail": "Unavailable"})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await service.run_candidate_discovery(
                analysis_id=analysis_id,
                unmatched_requirement_skill_ids=["SK-000952"],
                unmatched_student_skill_ids=["SK-000951"],
                verified_relationship_pairs=set(),
                http_client=client,
                session_factory=_make_session_factory(sync_session),
            )

    run = run_coro(_run())

    assert run is not None
    assert run.status == "FAILED"
    assert run.candidates_submitted_count == 0
    assert run.error_summary is not None
    assert "MAX_RETRIES_EXCEEDED" in run.error_summary


def test_19_discovery_run_immutability_trigger_blocks_post_finalization_mutations(sync_session):
    from sqlalchemy.exc import IntegrityError

    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    run = run_coro(
        service.run_candidate_discovery(
            analysis_id=analysis_id,
            unmatched_requirement_skill_ids=[],
            unmatched_student_skill_ids=[],
            verified_relationship_pairs=set(),
            session_factory=_make_session_factory(sync_session),
        )
    )
    assert run is not None
    assert run.status == "COMPLETED"

    with pytest.raises(IntegrityError):
        sync_session.execute(
            update(CandidateDiscoveryRun)
            .where(CandidateDiscoveryRun.id == run.id)
            .values(status="FAILED")
        )
        sync_session.flush()
    sync_session.rollback()

    with pytest.raises(IntegrityError):
        sync_session.execute(
            delete(CandidateDiscoveryRun).where(CandidateDiscoveryRun.id == run.id)
        )
        sync_session.flush()
    sync_session.rollback()


def test_20_zero_readiness_credit_even_when_high_cosine_embeddings_submitted(sync_session):
    vec = [1.0] + [0.0] * 383
    _seed_ssks_embedding(sync_session, "SK-000961", vec)
    _seed_ssks_embedding(sync_session, "SK-000962", vec)

    user_uid = uuid.uuid4()
    stu = create_v1_2_user_profile(
        sync_session,
        user_id=user_uid,
        skills=[
            {
                "skill_id": "SK-000961",
                "standard_name": "Skill SK-000961",
                "proficiency_score": 0.9,
                "proficiency_level": "ADVANCED",
                "evidence_confidence": 1.0,
            }
        ],
    )
    ind = create_v1_2_industry_profile(
        sync_session,
        role_id=f"RL-{uuid.uuid4().int % 900000 + 100000}",
        role_title="Embedding Zero Credit Role",
        requirements=[
            {
                "skill_id": "SK-000962",
                "standard_name": "Skill SK-000962",
                "required_proficiency_level": "INTERMEDIATE",
                "required_proficiency_score": 0.7,
                "demand_weight": 1.0,
            }
        ],
    )

    discovery_service = CandidateDiscoveryService()
    analysis_service = AnalysisService(candidate_discovery_service=discovery_service)
    async_session = SyncSqliteAsyncSession(sync_session)

    scheduled_tasks = []

    class _FakeBackgroundTasks:
        def add_task(self, fn, *args, **kwargs):
            scheduled_tasks.append(fn)

    analysis, c04_payload = run_coro(
        analysis_service.run_analysis(
            session=async_session,
            request=AnalysisCreateRequest(
                user_id=user_uid,
                user_skill_profile_id=stu.id,
                industry_profile_id=ind.id,
                matching_method="RELATIONSHIP_AWARE",
            ),
            background_tasks=_FakeBackgroundTasks(),
            enable_candidate_discovery=True,
        )
    )
    assert len(scheduled_tasks) == 1
    # Discovery uses live ssks.skill_embeddings without affecting completed readiness score.
    assert float(analysis.readiness_percentage or 0) == 0.0
    assert c04_payload["readinessScore"] == 0.0


def test_21_submit_candidate_sends_internal_service_key_header(monkeypatch):
    from app.config.settings import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "ssks_internal_service_key", "c03-test-service-secret")
    captured_headers = {}

    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-201"})

    async def _run():
        transport = httpx.MockTransport(mock_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            return await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.88,
                analysis_id=uuid.uuid4(),
            )

    success, outcome = run_coro(_run())
    assert success is True
    assert outcome == "CREATED"
    assert captured_headers.get("x-internal-service-key") == "c03-test-service-secret"


def test_22_c03_excludes_pending_stale_failed_hash_and_revision_mismatches(sync_session):
    from app.repositories.ssks_repo import SSKSRepository

    vec = [0.5] * 384
    _seed_ssks_embedding(sync_session, "SK-000971", vec, sync_status="READY")
    _seed_ssks_embedding(sync_session, "SK-000972", vec, sync_status="PENDING")
    _seed_ssks_embedding(sync_session, "SK-000973", vec, sync_status="STALE")
    _seed_ssks_embedding(sync_session, "SK-000974", vec, sync_status="FAILED")
    _seed_ssks_embedding(
        sync_session,
        "SK-000975",
        vec,
        sync_status="READY",
        text_hash="a" * 64,
        expected_text_hash="b" * 64,
    )
    _seed_ssks_embedding(
        sync_session,
        "SK-000976",
        vec,
        sync_status="READY",
        model_revision="rev-old",
        status_revision="rev-new",
    )
    _seed_ssks_embedding(sync_session, "SK-000977", vec, status="RETIRED", sync_status="NOT_REQUIRED")

    repo = SSKSRepository()
    async_sess = SyncSqliteAsyncSession(sync_session)
    all_ids = [f"SK-00097{i}" for i in range(1, 8)] + ["SK-000979"]

    embs = run_coro(
        repo.get_skill_embeddings(
            async_sess,
            skill_ids=all_ids,
            embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        )
    )
    assert [e.skill_id for e in embs] == ["SK-000971"]

    diag = run_coro(
        repo.get_skill_embedding_diagnostics(
            async_sess,
            skill_ids=all_ids,
            embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        )
    )
    assert diag["skills_requested_count"] == 8
    assert diag["skills_ready_count"] == 1
    assert diag["skills_missing_embedding_count"] == 0
    assert diag["skills_unready_embedding_count"] == 7


def test_23_c03_records_telemetry_with_missing_or_unready_without_failing(sync_session):
    service = CandidateDiscoveryService()
    analysis_id = _seed_parent_analysis(sync_session)
    vec = [0.5] * 384
    _seed_ssks_embedding(sync_session, "SK-000981", vec, sync_status="READY")
    _seed_ssks_embedding(sync_session, "SK-000982", vec, sync_status="STALE")

    run = run_coro(
        service.run_candidate_discovery(
            analysis_id=analysis_id,
            requirement_skill_ids=["SK-000982", "SK-000983"],
            student_skill_ids=["SK-000981"],
            verified_relationship_pairs=set(),
            session_factory=_make_session_factory(sync_session),
        )
    )
    assert run is not None
    assert run.status == "COMPLETED"
    assert run.skills_requested_count == 3
    assert run.skills_unready_embedding_count == 2
    assert run.pairs_evaluated_count == 0
    assert run.candidates_submitted_count == 0


def test_24_c03_symmetric_related_to_dedup_within_run_and_source_reference():
    pairs = generate_candidate_skill_pairs(
        student_skill_ids=["SK-01", "SK-02"],
        requirement_skill_ids=["SK-01", "SK-02"],
        verified_relationship_pairs=set(),
    )
    assert len(pairs) == 1

    captured = []
    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured.append(json_mod.loads(request.content.decode()))
        return httpx.Response(status_code=201, json={"candidate_relationship_id": "CR-301"})

    aid = uuid.uuid4()
    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_handler)) as client:
            return await submit_candidate_to_ssks(
                client=client,
                ssks_base_url="http://ssks:8005",
                source_skill_id="SK-01",
                target_skill_id="SK-02",
                similarity_score=0.91,
                analysis_id=aid,
            )

    success, outcome = run_coro(_run())
    assert success and outcome == "CREATED"
    assert captured[0]["source_component"] == "C03"
    assert captured[0]["source_reference"] == str(aid)
