"""Regression tests for SSKS candidate approval conflict causes, diagnostics, and atomic rollback."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_candidate_service
from app.main import app
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidates import CandidateEntity
from app.models.core import Domain, Role, Skill
from app.models.sources import KnowledgeSource, RoleExternalId, SkillExternalId
from app.repositories.base import generate_prefixed_sequence_id
from tests.conftest import TestingSessionLocal


async def _seed_role_approval_fixtures() -> tuple[uuid.UUID, uuid.UUID]:
    esco_id = uuid.UUID("bbbbbbbb-2222-4000-8000-000000000001")
    onet_id = uuid.UUID("bbbbbbbb-2222-4000-8000-000000000002")
    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Domain(domain_id="DOM-IT", name="Information Technology", code="IT", status="ACTIVE"),
                KnowledgeSource(
                    source_id=esco_id,
                    source_code="SRC-ESCO",
                    source_name="ESCO Taxonomy",
                    source_version="1.2.1",
                ),
                KnowledgeSource(
                    source_id=onet_id,
                    source_code="SRC-ONET",
                    source_name="O*NET Taxonomy",
                    source_version="28.0",
                ),
                Skill(
                    skill_id="SK-000001",
                    preferred_name="Python",
                    skill_type="PROGRAMMING_LANGUAGE",
                    skill_nature="TECHNICAL",
                    status="ACTIVE",
                ),
                Role(
                    role_id="RL-000001",
                    preferred_name="Backend Engineer",
                    description="Existing active role",
                    domain_id="DOM-IT",
                    status="ACTIVE",
                ),
                Role(
                    role_id="RL-000015",
                    preferred_name="Data Platform Engineer",
                    description="Seeded higher-ID active role",
                    domain_id="DOM-IT",
                    status="ACTIVE",
                ),
                Role(
                    role_id="RL-000090",
                    preferred_name="Retired Web Specialist",
                    status="RETIRED",
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                SkillExternalId(
                    external_id=uuid.uuid4(),
                    skill_id="SK-000001",
                    source_id=esco_id,
                    external_identifier="http://data.europa.eu/esco/skill/shared-100",
                ),
                RoleExternalId(
                    external_id=uuid.uuid4(),
                    role_id="RL-000001",
                    source_id=esco_id,
                    external_identifier="http://data.europa.eu/esco/occupation/existing-role-1",
                ),
                RoleAlias(
                    alias_id=uuid.uuid4(),
                    role_id="RL-000001",
                    alias_text="Server Engineer",
                    normalized_alias="server engineer",
                    verification_status="VERIFIED",
                ),
                RoleAlias(
                    alias_id=uuid.uuid4(),
                    role_id="RL-000090",
                    alias_text="Retired Web Alias",
                    normalized_alias="retired web alias",
                    verification_status="VERIFIED",
                ),
            ]
        )
        await session.commit()
    return esco_id, onet_id


async def _submit_role_candidate(
    client: AsyncClient,
    service_headers: dict[str, str],
    submitted_name: str = "AI Systems Reliability Engineer",
) -> dict:
    res = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "ROLE",
            "submitted_name": submitted_name,
            "proposed_domain_id": "DOM-IT",
            "source_component": "C01",
            "source_reference": "job-post-42",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


@pytest.mark.anyio
async def test_lagging_postgres_sequence_resyncs_automatically_and_never_collides(setup_db, monkeypatch):
    await _seed_role_approval_fixtures()

    async with TestingSessionLocal() as session:
        # Simulate a PostgreSQL connection whose seq_role_id lags behind seeded RL-000090 (nextval returns 1).
        setval_calls: list[tuple[str, int]] = []
        orig_execute = session.execute

        class _FakeDialect:
            name = "postgresql"

        class _FakeBind:
            dialect = _FakeDialect()

        async def _fake_execute(stmt, params=None, *args, **kwargs):
            sql_text = str(stmt)
            if "to_regclass" in sql_text:
                return type("_R", (), {"scalar": lambda self: True})()
            if "nextval" in sql_text:
                return type("_R", (), {"scalar_one": lambda self: 1})()
            if "setval" in sql_text and isinstance(params, dict):
                setval_calls.append((params["seq_name"], int(params["target_val"])))
                return type("_R", (), {"scalar_one": lambda self: params["target_val"]})()
            return await orig_execute(stmt, params, *args, **kwargs)

        monkeypatch.setattr(session, "get_bind", lambda: _FakeBind())
        monkeypatch.setattr(session, "execute", _fake_execute)

        allocated = await generate_prefixed_sequence_id(
            session, Role.role_id, "RL-", sequence_name="seq_role_id"
        )
        assert allocated == "RL-000091"
        assert setval_calls == [("seq_role_id", 91)]


@pytest.mark.anyio
async def test_new_role_candidate_with_description_aliases_and_esco_id_approves_cleanly(
    client: AsyncClient, admin_headers, service_headers
):
    esco_id, _ = await _seed_role_approval_fixtures()
    cand = await _submit_role_candidate(client, service_headers, "AI Systems Reliability Engineer")
    cid = cand["candidate_entity_id"]

    # Same external identifier string attached to a SKILL must NOT block a ROLE candidate (type-scoped table).
    res = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "AI Systems Reliability Engineer",
            "description": "Designs and monitors resilient production AI pipelines.",
            "domain_id": "DOM-IT",
            "aliases": [
                {"alias_text": "AI SRE", "verification_status": "VERIFIED", "source_id": str(esco_id)},
                {"alias_text": "ML Reliability Specialist", "verification_status": "UNVERIFIED"},
            ],
            "external_ids": [
                {
                    "source_id": str(esco_id),
                    "external_identifier": "http://data.europa.eu/esco/skill/shared-100",
                }
            ],
            "review_note": "Approved from AI suggestion workflow",
        },
    )
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["review_status"] == "APPROVED"
    assert out["resolution_outcome"] == "NEW_CANONICAL"
    assert out["canonical_id"] == "RL-000091"

    # Re-submitting approval on an already-approved candidate fails cleanly without creating duplicates.
    repeat = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "AI Systems Reliability Engineer",
        },
    )
    assert repeat.status_code == 409

    async with TestingSessionLocal() as session:
        roles = (
            await session.execute(
                sa.select(Role).where(Role.preferred_name == "AI Systems Reliability Engineer")
            )
        ).scalars().all()
        assert len(roles) == 1
        exts = (
            await session.execute(sa.select(RoleExternalId).where(RoleExternalId.role_id == roles[0].role_id))
        ).scalars().all()
        assert len(exts) == 1


@pytest.mark.anyio
async def test_conflict_diagnostics_rollback_and_pending_preservation_across_retries(
    client: AsyncClient, admin_headers, service_headers
):
    esco_id, onet_id = await _seed_role_approval_fixtures()
    cand = await _submit_role_candidate(client, service_headers, "Platform Modernization Specialist")
    cid = cand["candidate_entity_id"]

    # 1. Duplicate canonical role name (case + whitespace normalized) -> 409 CANONICAL_ENTITY_EXISTS
    dup_canon = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "preferred_name": "  backend   ENGINEER "},
    )
    assert dup_canon.status_code == 409
    assert dup_canon.json()["error_code"] == "CANONICAL_ENTITY_EXISTS"
    assert dup_canon.json()["canonical_id"] == "RL-000001"

    # 2. Alias assigned to another active role -> 409 VERIFIED_ALIAS_EXISTS with field & owner details
    active_alias_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "aliases": [{"alias_text": "Server Engineer", "verification_status": "VERIFIED"}],
        },
    )
    assert active_alias_conflict.status_code == 409
    body_a = active_alias_conflict.json()
    assert body_a["error_code"] == "VERIFIED_ALIAS_EXISTS"
    assert body_a["conflicting_field"] == "aliases"
    assert body_a["canonical_id"] == "RL-000001"

    # 3. Verified alias assigned to a RETIRED role (caught BEFORE transaction rather than opaque IntegrityError)
    retired_alias_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "aliases": [{"alias_text": "Retired Web Alias", "verification_status": "VERIFIED"}],
        },
    )
    assert retired_alias_conflict.status_code == 409
    body_ret = retired_alias_conflict.json()
    assert body_ret["error_code"] == "VERIFIED_ALIAS_EXISTS"
    assert body_ret["conflicting_field"] == "aliases"
    assert body_ret["canonical_id"] == "RL-000090"
    assert body_ret["entity_status"] == "RETIRED"

    # 4. ESCO external ID assigned to another canonical role -> 409 EXTERNAL_ID_ALREADY_ASSIGNED
    ext_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "external_ids": [
                {
                    "source_id": str(esco_id),
                    "external_identifier": "http://data.europa.eu/esco/occupation/existing-role-1",
                }
            ],
        },
    )
    assert ext_conflict.status_code == 409
    body_ext = ext_conflict.json()
    assert body_ext["error_code"] == "EXTERNAL_ID_ALREADY_ASSIGNED"
    assert body_ext["conflicting_field"] == "external_ids"
    assert body_ext["canonical_id"] == "RL-000001"
    assert body_ext["source_code"] == "SRC-ESCO"

    # 5. Duplicate external IDs in same payload -> 422 DUPLICATE_CANDIDATE_VALUE
    dup_payload_ext = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "external_ids": [
                {"source_id": str(esco_id), "external_identifier": "esco:role:new-1"},
                {"source_id": str(esco_id), "external_identifier": " esco:role:new-1 "},
            ],
        },
    )
    assert dup_payload_ext.status_code == 422
    assert dup_payload_ext.json()["error_code"] == "DUPLICATE_CANDIDATE_VALUE"
    assert dup_payload_ext.json()["conflicting_field"] == "external_ids"

    # 6. Simulated DB IntegrityError on external ID constraint mid-transaction rolls back role and preserves PENDING
    async def _fail_ext_stage(*_args, **_kwargs):
        raise IntegrityError(
            "INSERT INTO role_external_ids ...",
            {},
            Exception("duplicate key value violates unique constraint \"uq_role_ext_id_source\""),
        )

    orig_override = app.dependency_overrides.get(get_candidate_service)

    async def _override_ext_fail():
        async with TestingSessionLocal() as s:
            svc = get_candidate_service(s)
            svc.role_ext_repo.stage_add = _fail_ext_stage  # type: ignore[method-assign]
            yield svc

    app.dependency_overrides[get_candidate_service] = _override_ext_fail
    try:
        mid_fail = await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={
                "action": "APPROVE_NEW",
                "description": "Updated description during failed retry",
                "aliases": [{"alias_text": "Modernization Lead", "verification_status": "VERIFIED"}],
                "external_ids": [{"source_id": str(esco_id), "external_identifier": "esco:role:new-99"}],
            },
        )
        assert mid_fail.status_code == 409
        mid_body = mid_fail.json()
        assert mid_body["error_code"] == "EXTERNAL_ID_ALREADY_ASSIGNED"
        assert mid_body["conflicting_field"] == "external_ids"
        # Internal SQL statement must not leak to API callers.
        assert "INSERT INTO" not in mid_body["detail"]
    finally:
        if orig_override is not None:
            app.dependency_overrides[get_candidate_service] = orig_override
        else:
            app.dependency_overrides.pop(get_candidate_service, None)

    # Confirm complete rollback: zero partial Role/RoleAlias rows, and candidate still PENDING.
    async with TestingSessionLocal() as session:
        c_row = await session.get(CandidateEntity, uuid.UUID(cid))
        assert c_row is not None and c_row.review_status == "PENDING"
        created_role = (
            await session.execute(
                sa.select(Role).where(Role.preferred_name == "Platform Modernization Specialist")
            )
        ).scalars().first()
        assert created_role is None
        created_alias = (
            await session.execute(
                sa.select(RoleAlias).where(RoleAlias.normalized_alias == "modernization lead")
            )
        ).scalars().first()
        assert created_alias is None

    # 7. Corrected retry succeeds cleanly after all prior failed attempts!
    retry_ok = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "Platform Modernization Specialist",
            "description": "Leads legacy-to-cloud platform modernization.",
            "domain_id": "DOM-IT",
            "aliases": [{"alias_text": "Modernization Lead", "verification_status": "VERIFIED"}],
            "external_ids": [{"source_id": str(onet_id), "external_identifier": "15-1252.00"}],
        },
    )
    assert retry_ok.status_code == 200, retry_ok.text
    assert retry_ok.json()["review_status"] == "APPROVED"


@pytest.mark.anyio
async def test_map_existing_same_entity_alias_conflict_and_idempotent_external_id(
    client: AsyncClient, admin_headers, service_headers
):
    esco_id, _ = await _seed_role_approval_fixtures()
    cand = await _submit_role_candidate(client, service_headers, "Backend Microservices Specialist")
    cid = cand["candidate_entity_id"]

    # Same-entity alias creation raises structured 409 ALIAS_ALREADY_ASSIGNED naming target RL-000001
    same_alias_res = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "MAP_EXISTING",
            "target_entity_id": "RL-000001",
            "create_alias": True,
            "alias_name": "Server Engineer",
        },
    )
    assert same_alias_res.status_code == 409
    assert same_alias_res.json()["error_code"] == "ALIAS_ALREADY_ASSIGNED"
    assert same_alias_res.json()["canonical_id"] == "RL-000001"

    # Mapping with an external ID that already belongs to the SAME target RL-000001 is idempotent (succeeds cleanly)
    map_ok = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "MAP_EXISTING",
            "target_entity_id": "RL-000001",
            "create_alias": True,
            "alias_name": "Backend Microservices Specialist",
            "external_ids": [
                {
                    "source_id": str(esco_id),
                    "external_identifier": "http://data.europa.eu/esco/occupation/existing-role-1",
                }
            ],
        },
    )
    assert map_ok.status_code == 200, map_ok.text
    assert map_ok.json()["review_status"] == "APPROVED"
    assert map_ok.json()["matched_entity_id"] == "RL-000001"
