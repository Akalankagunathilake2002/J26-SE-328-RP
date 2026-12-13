"""Security and ownership tests for C03 student-facing analysis endpoints."""

from __future__ import annotations

import uuid

from app.api.dependencies import AuthenticatedUser, require_authenticated_user
from app.main import app
from tests.conftest import DEFAULT_TEST_USER_ID, SyncTestClient


def test_student_analysis_endpoints_require_auth_and_enforce_ownership(client: SyncTestClient):
    other_student_id = uuid.uuid4()

    # Clear conftest's admin override to test real unauthenticated 401 enforcement.
    saved_override = app.dependency_overrides.pop(require_authenticated_user, None)
    try:
        assert client.get(f"/readiness/analyses?user_id={DEFAULT_TEST_USER_ID}").status_code == 401
        assert (
            client.post(
                "/readiness/analyses",
                json={"user_id": str(DEFAULT_TEST_USER_ID), "role_id": "RL-000003"},
            ).status_code
            == 401
        )
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}").status_code == 401
        assert client.get(f"/readiness/analyses/{uuid.uuid4()}/report").status_code == 401

        # Authenticate as Student A (DEFAULT_TEST_USER_ID).
        async def _student_a():
            return AuthenticatedUser(user_id=DEFAULT_TEST_USER_ID, role="user")

        app.dependency_overrides[require_authenticated_user] = _student_a

        # Student A can create and read their own analysis.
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

        assert client.get(f"/readiness/analyses/{analysis_id}").status_code == 200
        assert client.get(f"/readiness/analyses/{analysis_id}/report").status_code == 200

        # Student A cannot create or list for another student.
        assert (
            client.post(
                "/readiness/analyses",
                json={"user_id": str(other_student_id), "role_id": "RL-000003"},
            ).status_code
            == 403
        )
        assert client.get(f"/readiness/analyses?user_id={other_student_id}").status_code == 403

        # Switch to Student B and verify cross-student access is blocked with 403.
        async def _student_b():
            return AuthenticatedUser(user_id=other_student_id, role="user")

        app.dependency_overrides[require_authenticated_user] = _student_b
        assert client.get(f"/readiness/analyses/{analysis_id}").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/c04").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/baseline").status_code == 403
        assert client.get(f"/readiness/analyses/{analysis_id}/report").status_code == 403
    finally:
        if saved_override is not None:
            app.dependency_overrides[require_authenticated_user] = saved_override
        else:
            app.dependency_overrides.pop(require_authenticated_user, None)
