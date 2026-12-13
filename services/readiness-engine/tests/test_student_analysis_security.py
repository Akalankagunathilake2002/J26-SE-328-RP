"""Security and ownership tests for C03 student-facing analysis endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import uuid

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import AuthenticatedUser, require_authenticated_user
from app.main import app
from app.models.analysis import Analysis
from app.repositories.upstream_c02_repo import profile_skills_table, student_profiles_table
from tests.conftest import DEFAULT_TEST_USER_ID, SyncTestClient


def test_student_analysis_endpoints_require_auth_and_enforce_ownership(
    client: SyncTestClient, sync_session: Session
):
    other_student_id = uuid.uuid4()
    other_profile_id = uuid.uuid4()

    # Seed a C02 structured profile belonging to other_student_id.
    now = datetime.now(UTC)
    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=other_profile_id,
            user_id=other_student_id,
            profile_version="v1",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.8000"),
            created_at=now,
        )
    )
    sync_session.execute(
        profile_skills_table.insert().values(
            profile_skill_id=uuid.uuid4(),
            student_profile_id=other_profile_id,
            skill_id="SK-000100",
            candidate_skill_id=None,
            standard_name="Python",
            primary_observed_term="Python",
            observed_terms=["Python"],
            mapping_status="VERIFIED",
            skill_type="TECHNICAL",
            evidence_confidence=Decimal("0.9000"),
            created_at=now,
        )
    )
    sync_session.commit()

    # Clear conftest's override to test real unauthenticated / invalid-token 401 enforcement.
    saved_override = app.dependency_overrides.pop(require_authenticated_user, None)
    try:
        # 1. Missing token -> 401 across all student-facing endpoints.
        assert client.get(f"/readiness/analyses?user_id={DEFAULT_TEST_USER_ID}").status_code == 401
        assert (
            client.post(
                "/readiness/analyses",
                json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
            ).status_code
            == 401
        )
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}").status_code == 401
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}/c04").status_code == 401
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}/baseline").status_code == 401
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}/report").status_code == 401
        assert (
            client.get(f"/readiness/analyses/{uuid.uuid4()}/candidate-discovery").status_code
            == 401
        )

        # 2. Malformed scheme (not Bearer) -> 401.
        assert (
            client.get(
                "/readiness/analyses",
                headers={"Authorization": "Basic dXNlcjpwYXNz"},
            ).status_code
            == 401
        )

        # Authenticate as Student A (DEFAULT_TEST_USER_ID).
        async def _student_a():
            return AuthenticatedUser(user_id=DEFAULT_TEST_USER_ID, role="user")

        app.dependency_overrides[require_authenticated_user] = _student_a

        # 3. Student A can create and read their own analysis.
        created = client.post(
            "/readiness/analyses",
            json={
                "user_id": str(DEFAULT_TEST_USER_ID),
                "role_id": "RL-000003",
                "matching_method": "RELATIONSHIP_AWARE",
                "scoring_config_version": "1.0",
            },
        )
        assert created.status_code == 201
        analysis_id = created.json()["analysisId"]

        assert client.get("/readiness/analyses").status_code == 200
        assert client.get(f"/readiness/analyses/{analysis_id}").status_code == 200
        assert client.get(f"/readiness/analyses/{analysis_id}/report").status_code == 200

        # 4. Student A cannot create or list for another student (via body, query, or X-User-Id).
        assert (
            client.post(
                "/readiness/analyses",
                json={"user_id": str(other_student_id), "role_id": "RL-000003"},
            ).status_code
            == 403
        )
        assert client.get(f"/readiness/analyses?user_id={other_student_id}").status_code == 403
        assert (
            client.get(
                "/readiness/analyses",
                headers={"X-User-Id": str(other_student_id)},
            ).status_code
            == 403
        )

        # 5. Student A cannot hijack Student B's user_skill_profile_id even when user_id is omitted.
        before_count = sync_session.execute(
            select(func.count(Analysis.analysis_id)).where(Analysis.user_id == other_student_id)
        ).scalar_one()
        hijack = client.post(
            "/readiness/analyses",
            json={
                "user_skill_profile_id": str(other_profile_id),
                "role_id": "RL-000003",
            },
        )
        assert hijack.status_code == 403
        after_count = sync_session.execute(
            select(func.count(Analysis.analysis_id)).where(Analysis.user_id == other_student_id)
        ).scalar_one()
        assert after_count == before_count == 0

        # 6. Switch to Student B and verify cross-student retrieval is blocked with 403.
        async def _student_b():
            return AuthenticatedUser(user_id=other_student_id, role="user")

        app.dependency_overrides[require_authenticated_user] = _student_b
        assert client.get(f"/readiness/analyses/{analysis_id}").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/c04").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/baseline").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/report").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/candidate-discovery").status_code == 403

        # 7. Admin access continues to work across students.
        async def _admin():
            return AuthenticatedUser(user_id=uuid.uuid4(), role="admin")

        app.dependency_overrides[require_authenticated_user] = _admin
        assert client.get(f"/readiness/analyses?user_id={DEFAULT_TEST_USER_ID}").status_code == 200
        assert client.get(f"/readiness/analyses/{analysis_id}").status_code == 200
        assert client.get(f"/readiness/analyses/{analysis_id}/report").status_code == 200
    finally:
        if saved_override is not None:
            app.dependency_overrides[require_authenticated_user] = saved_override
        else:
            app.dependency_overrides.pop(require_authenticated_user, None)


def test_student_jwt_verification_handles_invalid_token_and_auth_outage(
    client: SyncTestClient, monkeypatch
):
    saved_override = app.dependency_overrides.pop(require_authenticated_user, None)
    try:
        # 8. Invalid JWT rejected by auth-service -> 401.
        class _InvalidAuthClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, *args, **kwargs):
                return httpx.Response(401, json={"detail": "Invalid token"})

        monkeypatch.setattr("app.api.dependencies.httpx.AsyncClient", _InvalidAuthClient)
        invalid_resp = client.get(
            "/readiness/analyses",
            headers={"Authorization": "Bearer invalid-jwt"},
        )
        assert invalid_resp.status_code == 401

        # 9. Auth-service network outage -> 503.
        class _UnavailableAuthClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, *args, **kwargs):
                raise httpx.ConnectError("auth service down")

        monkeypatch.setattr("app.api.dependencies.httpx.AsyncClient", _UnavailableAuthClient)
        outage_resp = client.get(
            "/readiness/analyses",
            headers={"Authorization": "Bearer any-jwt"},
        )
        assert outage_resp.status_code == 503
    finally:
        if saved_override is not None:
            app.dependency_overrides[require_authenticated_user] = saved_override
