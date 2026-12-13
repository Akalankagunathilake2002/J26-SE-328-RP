"""Tests for Stage 2.2 C03 embedding consumption and candidate discovery diagnostics."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, status
from sqlalchemy.orm import sessionmaker

from app.api.dependencies import AdminPrincipal, require_admin_user
from app.main import app
from app.models.analysis import Analysis, CandidateDiscoveryRun
from app.models.profiles import IndustryProfile, IndustryProfileRequirement, UserSkillProfile
from app.repositories.common import UpstreamQueryError
from app.repositories.ssks_repo import (
    SSKSRepository,
    compute_skill_embedding_hash,
    skill_embedding_status_table,
    skill_embeddings_table,
    skills_table,
    ssks_metadata,
)
from tests.conftest import SyncTestClient
from tests.mock_db import (
    DEFAULT_TEST_USER_ID,
    SqliteAsyncSessionMaker,
    SyncSqliteAsyncSession,
    make_sqlite_session_factory,
    run_coro,
)

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
REV_1 = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"


def _create_ssks_tables(session_factory: SqliteAsyncSessionMaker) -> None:
    bind = session_factory.kw["bind"]
    ssks_metadata.create_all(
        bind,
        tables=[skills_table, skill_embeddings_table, skill_embedding_status_table],
    )


def _seed_skill_and_embedding(
    session_factory: SqliteAsyncSessionMaker,
    *,
    skill_id: str,
    name: str,
    skill_status: str = "ACTIVE",
    sync_status: str | None = "READY",
    status_rev: str = REV_1,
    emb_rev: str | None = REV_1,
    emb_dim: int | None = 384,
    override_expected_hash: str | None = None,
    override_emb_hash: str | None = None,
) -> None:
    now = datetime.now(UTC)
    canonical_hash = compute_skill_embedding_hash(name, None)
    expected_hash = override_expected_hash or canonical_hash
    emb_hash = override_emb_hash or canonical_hash

    with session_factory() as s:
        s.execute(
            skills_table.insert().values(
                skill_id=skill_id,
                preferred_name=name,
                description=None,
                skill_type="SOFTWARE_OR_TOOL",
                skill_nature="TECHNICAL",
                status=skill_status,
                created_at=now,
                updated_at=now,
            )
        )
        if sync_status is not None:
            s.execute(
                skill_embedding_status_table.insert().values(
                    skill_id=skill_id,
                    embedding_model=MODEL_ID,
                    model_revision=status_rev,
                    sync_status=sync_status,
                    expected_text_hash=expected_hash,
                )
            )
        if emb_rev is not None and emb_dim is not None:
            s.execute(
                skill_embeddings_table.insert().values(
                    skill_id=skill_id,
                    embedding_model=MODEL_ID,
                    model_revision=emb_rev,
                    embedding_dimension=emb_dim,
                    embedding_text_hash=emb_hash,
                    embedding=json.dumps([0.01] * emb_dim),
                    generated_at=now,
                )
            )
        s.commit()


def test_embedding_consumption_diagnostics_classifies_all_cases_and_paginates():
    factory = make_sqlite_session_factory()
    _create_ssks_tables(factory)

    # 1. READY & compatible
    _seed_skill_and_embedding(factory, skill_id="SK-000001", name="Python")
    # 2. Missing status & embedding
    _seed_skill_and_embedding(
        factory, skill_id="SK-000002", name="MissingSkill", sync_status=None, emb_rev=None, emb_dim=None
    )
    # 3. PENDING
    _seed_skill_and_embedding(
        factory, skill_id="SK-000003", name="PendingSkill", sync_status="PENDING", emb_rev=None, emb_dim=None
    )
    # 4. STALE
    _seed_skill_and_embedding(factory, skill_id="SK-000004", name="StaleSkill", sync_status="STALE")
    # 5. FAILED
    _seed_skill_and_embedding(
        factory, skill_id="SK-000005", name="FailedSkill", sync_status="FAILED", emb_rev=None, emb_dim=None
    )
    # 6. Revision mismatch
    _seed_skill_and_embedding(
        factory, skill_id="SK-000006", name="RevMismatchSkill", sync_status="READY", emb_rev="old-rev"
    )
    # 7. Hash mismatch
    _seed_skill_and_embedding(
        factory,
        skill_id="SK-000007",
        name="HashMismatchSkill",
        sync_status="READY",
        override_emb_hash="b" * 64,
    )
    # 8. Dimension mismatch
    _seed_skill_and_embedding(
        factory, skill_id="SK-000008", name="DimMismatchSkill", sync_status="READY", emb_dim=128
    )
    # 9. Inactive skill
    _seed_skill_and_embedding(
        factory, skill_id="SK-000009", name="InactiveSkill", skill_status="INACTIVE"
    )

    repo = SSKSRepository()
    async def _run():
        async with SyncSqliteAsyncSession(factory()) as session:
            return await repo.get_embedding_consumption_diagnostics(
                session,
                embedding_model=MODEL_ID,
                limit=3,
                offset=0,
            )

    diag = run_coro(_run())
    assert diag["total_relevant_skills"] == 9
    assert diag["ready_compatible_count"] == 1
    assert diag["excluded_from_discovery_count"] == 8
    assert diag["missing_embedding_count"] == 1
    assert diag["pending_count"] == 1
    assert diag["stale_count"] == 1
    assert diag["failed_count"] == 1
    assert diag["revision_mismatch_count"] == 1
    assert diag["hash_mismatch_count"] == 1
    assert diag["dimension_mismatch_count"] == 1
    assert diag["inactive_or_retired_count"] == 1
    assert diag["excluded_total"] == 8
    assert len(diag["excluded_skills"]) == 3

    # Verify strict get_skill_embeddings only returns SK-000001.
    async def _get_valid():
        async with SyncSqliteAsyncSession(factory()) as session:
            return await repo.get_skill_embeddings(
                session,
                skill_ids=[f"SK-00000{i}" for i in range(1, 10)],
                embedding_model=MODEL_ID,
            )

    valid = run_coro(_get_valid())
    assert [r.skill_id for r in valid] == ["SK-000001"]


def test_diagnostics_endpoints_auth_profiles_scope_discovery_and_error_sanitization(
    client: SyncTestClient,
    sync_session,
):

    # Unauthenticated requests must be rejected with 401.
    assert client.request("GET", "/readiness/diagnostics/embeddings").status_code == 401
    assert client.request("GET", "/readiness/diagnostics/discovery").status_code == 401

    # Non-admin role must be rejected with 403.
    with patch(
        "app.api.dependencies.verify_admin_token",
        side_effect=HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges are required",
        ),
    ):
        non_admin_res = client.request(
            "GET",
            "/readiness/diagnostics/embeddings",
            headers={"Authorization": "Bearer user-token"},
        )
        assert non_admin_res.status_code == 403

    # Override require_admin_user for authorized admin tests.
    admin_principal = AdminPrincipal(
        user_id=uuid.uuid4(), email="admin@skillaro.test", full_name="Admin", role="admin"
    )
    async def _fake_admin():
        return admin_principal

    app.dependency_overrides[require_admin_user] = _fake_admin
    try:
        # When SSKS tables are unavailable, /diagnostics/embeddings returns 503 (never fabricated zeros).
        with patch(
            "app.api.routers.diagnostics._ssks_repo.get_embedding_consumption_diagnostics",
            side_effect=UpstreamQueryError("ssks", "SSKS unavailable"),
        ):
            unavail_res = client.request("GET", "/readiness/diagnostics/embeddings")
            assert unavail_res.status_code == 503

        # Empty discovery runs state.
        empty_disc = client.request("GET", "/readiness/diagnostics/discovery")
        assert empty_disc.status_code == 200
        assert empty_disc.json()["summary"]["total_runs"] == 0
        assert empty_disc.json()["items"] == []

        # Clear pre-seeded SSKS rows in isolated SQLite so counts are deterministic.
        sync_factory = sessionmaker(bind=sync_session.get_bind(), expire_on_commit=False)
        with sync_factory() as s:
            s.execute(skill_embeddings_table.delete())
            s.execute(skill_embedding_status_table.delete())
            s.execute(skills_table.delete())
            s.commit()

        _seed_skill_and_embedding(sync_factory, skill_id="SK-000001", name="Python")
        _seed_skill_and_embedding(
            sync_factory, skill_id="SK-000002", name="Kubernetes", sync_status="STALE"
        )

        # Link SK-000002 to published industry profile to test scope=profiles.
        ind_id = uuid.uuid4()
        usr_prof_id = uuid.uuid4()
        with sync_factory() as s:
            s.add(
                IndustryProfile(
                    id=ind_id,
                    source_profile_id=uuid.uuid4(),
                    profile_type="ROLE",
                    role_id="RL-000001",
                    primary_observed_title="Backend Engineer",
                    mapping_status="VERIFIED",
                    profile_status="PUBLISHED",
                    profile_version="v1",
                    career_level="JUNIOR",
                )
            )
            s.add(
                UserSkillProfile(
                    id=usr_prof_id,
                    user_id=DEFAULT_TEST_USER_ID,
                    source_profile_id=uuid.uuid4(),
                    profile_version="v1",
                )
            )
            s.add(
                IndustryProfileRequirement(
                    id=uuid.uuid4(),
                    industry_profile_id=ind_id,
                    source_requirement_id=uuid.uuid4(),
                    skill_id="SK-000002",
                    standard_name="Kubernetes",
                    mapping_status="VERIFIED",
                    skill_type="TECHNICAL",
                    demand_weight=Decimal("0.8000"),
                    demand_frequency=Decimal("0.8000"),
                )
            )
            analysis_id = uuid.uuid4()
            now = datetime.now(UTC)
            s.add(
                Analysis(
                    analysis_id=analysis_id,
                    user_id=DEFAULT_TEST_USER_ID,
                    user_skill_profile_id=usr_prof_id,
                    industry_profile_id=ind_id,
                    ssks_knowledge_version="ssks-v1",
                    matching_method="RELATIONSHIP_AWARE",
                    scoring_config_version="v1.2",
                    status="COMPLETED",
                    readiness_percentage=Decimal("0.7500"),
                    completed_at=now,
                )
            )
            s.add(
                CandidateDiscoveryRun(
                    id=uuid.uuid4(),
                    analysis_id=analysis_id,
                    status="COMPLETED",
                    embedding_model=MODEL_ID,
                    similarity_threshold=Decimal("0.60000"),
                    max_submissions=10,
                    candidates_submitted_count=2,
                    skills_requested_count=5,
                    skills_missing_embedding_count=1,
                    skills_unready_embedding_count=1,
                    pairs_evaluated_count=6,
                    pairs_above_threshold_count=3,
                    already_exists_count=1,
                    failed_submissions_count=0,
                    started_at=now,
                    completed_at=now,
                )
            )
            s.add(
                CandidateDiscoveryRun(
                    id=uuid.uuid4(),
                    analysis_id=analysis_id,
                    status="FAILED",
                    embedding_model=MODEL_ID,
                    similarity_threshold=Decimal("0.60000"),
                    max_submissions=10,
                    candidates_submitted_count=0,
                    skills_requested_count=4,
                    skills_missing_embedding_count=0,
                    skills_unready_embedding_count=2,
                    pairs_evaluated_count=2,
                    pairs_above_threshold_count=1,
                    already_exists_count=0,
                    failed_submissions_count=1,
                    started_at=now,
                    completed_at=now,
                    error_summary="SSKS error at https://internal:8005/ssks/candidates/relationships",
                )
            )
            s.commit()

        # Global scope shows 2 skills (1 ready, 1 stale).
        all_emb = client.request("GET", "/readiness/diagnostics/embeddings?scope=all")
        assert all_emb.status_code == 200
        body_all = all_emb.json()
        assert body_all["total_relevant_skills"] == 2
        assert body_all["ready_compatible_count"] == 1
        assert body_all["stale_count"] == 1
        assert body_all["excluded_total"] == 1
        assert body_all["excluded_skills"][0]["exclusion_reason"] == "STALE"

        # Profile scope shows only SK-000002 (referenced by published profile).
        prof_emb = client.request("GET", "/readiness/diagnostics/embeddings?scope=profiles")
        assert prof_emb.status_code == 200
        body_prof = prof_emb.json()
        assert body_prof["total_relevant_skills"] == 1
        assert body_prof["stale_count"] == 1

        # Discovery diagnostics aggregates across runs and sanitizes error URLs.
        disc_res = client.request("GET", "/readiness/diagnostics/discovery?limit=1&offset=0")
        assert disc_res.status_code == 200
        disc_body = disc_res.json()
        assert disc_body["total"] == 2
        assert len(disc_body["items"]) == 1
        summary = disc_body["summary"]
        assert summary["total_runs"] == 2
        assert summary["completed_runs"] == 1
        assert summary["failed_runs"] == 1
        assert summary["total_pairs_evaluated"] == 8
        assert summary["total_pairs_above_threshold"] == 4
        assert summary["total_pairs_below_threshold"] == 4
        assert summary["total_candidates_submitted"] == 2
        assert summary["total_duplicates_suppressed"] == 1
        assert summary["total_failed_submissions"] == 1

        # Status filter for FAILED run checks sanitized error_summary.
        failed_disc = client.request("GET", "/readiness/diagnostics/discovery?status=FAILED")
        assert failed_disc.status_code == 200
        failed_item = failed_disc.json()["items"][0]
        assert failed_item["role_name"] == "Backend Engineer"
        assert "https://internal:8005" not in (failed_item["error_summary"] or "")
        assert "[redacted-url]" in (failed_item["error_summary"] or "")
    finally:
        app.dependency_overrides.pop(require_admin_user, None)
