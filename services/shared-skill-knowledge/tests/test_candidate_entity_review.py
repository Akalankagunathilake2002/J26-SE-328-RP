import asyncio
import os
import uuid
from httpx import AsyncClient
import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_candidate_service
from app.main import app
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidates import CandidateEntity
from app.models.core import Domain, Role, Skill
from app.models.relationships import SkillDomain
from app.models.sources import KnowledgeSource, RoleExternalId, SkillExternalId
from tests.conftest import ADMIN_UUID, TestingSessionLocal, make_jwt


async def _seed_phase3_fixtures() -> uuid.UUID:
    source_id = uuid.UUID("aaaaaaaa-1111-4000-8000-000000000001")
    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Domain(domain_id="DOM-IT", name="Information Technology", code="IT", status="ACTIVE"),
                Domain(domain_id="DOM-BUS", name="Business", code="BUSINESS", status="ACTIVE"),
                Domain(domain_id="DOM-RET", name="Retired Domain", code="RET", status="RETIRED"),
                KnowledgeSource(
                    source_id=source_id,
                    source_code="SRC-ESCO",
                    source_name="ESCO Taxonomy",
                    source_version="1.2.1",
                ),
                Skill(
                    skill_id="SK-000001",
                    preferred_name="Python",
                    description="General purpose programming language",
                    skill_type="PROGRAMMING_LANGUAGE",
                    skill_nature="TECHNICAL",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-000099",
                    preferred_name="LegacyCobol",
                    skill_type="PROGRAMMING_LANGUAGE",
                    skill_nature="TECHNICAL",
                    status="RETIRED",
                ),
                Role(
                    role_id="RL-000001",
                    preferred_name="Backend Engineer",
                    description="Designs and builds backend APIs and data services",
                    domain_id="DOM-IT",
                    status="ACTIVE",
                ),
                Role(
                    role_id="RL-000099",
                    preferred_name="Legacy Webmaster",
                    status="RETIRED",
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                SkillDomain(skill_id="SK-000001", domain_id="DOM-IT"),
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-000001",
                    alias_text="Py3",
                    normalized_alias="py3",
                    verification_status="VERIFIED",
                ),
                RoleAlias(
                    alias_id=uuid.uuid4(),
                    role_id="RL-000001",
                    alias_text="Backend Eng",
                    normalized_alias="backend eng",
                    verification_status="VERIFIED",
                ),
                SkillExternalId(
                    external_id=uuid.uuid4(),
                    skill_id="SK-000001",
                    source_id=source_id,
                    external_identifier="esco:skill:existing-1",
                ),
            ]
        )
        await session.commit()
    return source_id


async def _submit_candidate(
    client: AsyncClient,
    service_headers: dict[str, str],
    *,
    entity_type: str,
    submitted_name: str,
    description: str | None = None,
    proposed_skill_type: str | None = None,
    proposed_skill_nature: str | None = None,
    source_component: str = "C01",
    source_reference: str = "ref-1",
    normalization_context: dict | None = None,
) -> dict:
    payload: dict = {
        "entity_type": entity_type,
        "submitted_name": submitted_name,
        "source_component": source_component,
        "source_reference": source_reference,
    }
    if description is not None:
        payload["description"] = description
    if proposed_skill_type is not None:
        payload["proposed_skill_type"] = proposed_skill_type
    if proposed_skill_nature is not None:
        payload["proposed_skill_nature"] = proposed_skill_nature
    if normalization_context is not None:
        payload["normalization_context"] = normalization_context
    res = await client.post("/ssks/candidates/entities", headers=service_headers, json=payload)
    assert res.status_code == 201, res.text
    return res.json()


# --- A. APPROVE_NEW tests ---


@pytest.mark.anyio
async def test_phase3_approve_new_skill_and_role_with_domains_aliases_ext_ids(
    client: AsyncClient, admin_headers, service_headers, user_headers
):
    source_id = await _seed_phase3_fixtures()

    # Warm normalization cache so post-review invalidation is verified directly.
    warm = await client.post(
        "/ssks/normalize/skills", headers=user_headers, json={"items": ["LangGraph", "LangGraph.js"]}
    )
    assert [r["status"] for r in warm.json()["results"]] == ["UNMATCHED", "UNMATCHED"]

    skill_cand = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="langgraph",
        description="Initial candidate description",
        proposed_skill_type="SOFTWARE_OR_TOOL",
        proposed_skill_nature="TECHNICAL",
        source_component="C01",
        source_reference="tj-10",
    )
    skill_cid = skill_cand["candidate_entity_id"]

    # Add second provenance entry from C02 before review.
    dup = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "LangGraph",
            "source_component": "C02",
            "source_reference": "cv-22",
        },
    )
    assert dup.status_code == 409

    # Approve as new canonical SKILL with preferred_name override, domains, explicit alias, and external ID.
    rev_skill = await client.patch(
        f"/ssks/candidates/entities/{skill_cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "LangGraph",
            "description": "Stateful multi-actor LLM workflow library",
            "skill_type": "SOFTWARE_OR_TOOL",
            "skill_nature": "TECHNICAL",
            "domain_ids": ["DOM-IT"],
            "aliases": [
                {"alias_text": "LangGraph.js", "verification_status": "VERIFIED", "source_id": str(source_id)}
            ],
            "external_ids": [
                {"source_id": str(source_id), "external_identifier": "esco:skill:langgraph"}
            ],
            "review_note": "Distinct orchestration framework approved",
        },
    )
    assert rev_skill.status_code == 200, rev_skill.text
    sk_out = rev_skill.json()
    new_skill_id = sk_out["canonical_id"]
    assert new_skill_id.startswith("SK-")
    assert new_skill_id == sk_out["matched_entity_id"] == "SK-000100"
    assert sk_out["review_status"] == "APPROVED"
    assert sk_out["resolution_outcome"] == "NEW_CANONICAL"
    assert sk_out["resolved_name"] == "LangGraph"
    assert sk_out["canonical_preferred_name"] == "LangGraph"
    assert sk_out["assigned_domain_ids"] == ["DOM-IT"]
    assert len(sk_out["created_alias_ids"]) == 1
    assert sk_out["created_alias_id"] == sk_out["created_alias_ids"][0]
    assert sk_out["reviewed_by"] == str(ADMIN_UUID)
    assert sk_out["reviewed_at"] is not None
    assert sk_out["submission_count"] == 2
    assert [s["source_component"] for s in sk_out["submissions"]] == ["C01", "C02"]

    # Verify canonical entity, domains, aliases, and external ID persisted and normalization updated.
    sk_get = await client.get(f"/ssks/skills/{new_skill_id}", headers=user_headers)
    assert sk_get.status_code == 200
    assert sk_get.json()["preferred_name"] == "LangGraph"
    assert sk_get.json()["description"] == "Stateful multi-actor LLM workflow library"

    sk_domains = await client.get(f"/ssks/skills/{new_skill_id}/domains", headers=user_headers)
    assert [d["domain_id"] for d in sk_domains.json()] == ["DOM-IT"]

    sk_exts = await client.get(f"/ssks/skills/{new_skill_id}/external-ids", headers=user_headers)
    assert sk_exts.status_code == 200
    assert [e["external_identifier"] for e in sk_exts.json()] == ["esco:skill:langgraph"]

    norm_after = await client.post(
        "/ssks/normalize/skills", headers=user_headers, json={"items": ["LangGraph", "LangGraph.js"]}
    )
    n_res = norm_after.json()["results"]
    assert n_res[0]["canonical_id"] == new_skill_id
    assert n_res[0]["matching_method"] == "CANONICAL_NAME"
    assert n_res[1]["canonical_id"] == new_skill_id
    assert n_res[1]["matching_method"] == "VERIFIED_ALIAS"

    # Approve a pending ROLE candidate with active domains.
    role_cand = await _submit_candidate(
        client,
        service_headers,
        entity_type="ROLE",
        submitted_name="AI Platform Architect",
        description="Designs enterprise AI platform infrastructure",
    )
    role_cid = role_cand["candidate_entity_id"]
    # Multi-domain assignment is rejected for ROLE candidates (0..1 cardinality).
    bad_role_rev = await client.patch(
        f"/ssks/candidates/entities/{role_cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "domain_ids": ["DOM-IT", "DOM-BUS"],
            "review_note": "Invalid multi-domain role",
        },
    )
    assert bad_role_rev.status_code == 422

    rev_role = await client.patch(
        f"/ssks/candidates/entities/{role_cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "domain_id": "DOM-IT",
            "review_note": "Approved canonical role",
        },
    )
    assert rev_role.status_code == 200, rev_role.text
    rl_out = rev_role.json()
    new_role_id = rl_out["canonical_id"]
    assert new_role_id.startswith("RL-")
    assert new_role_id == "RL-000100"
    assert rl_out["review_status"] == "APPROVED"
    assert rl_out["resolution_outcome"] == "NEW_CANONICAL"
    assert rl_out["resolved_name"] == "AI Platform Architect"
    assert rl_out["assigned_domain_id"] == "DOM-IT"
    assert rl_out["assigned_domain_ids"] == ["DOM-IT"]

    rl_detail = await client.get(f"/ssks/roles/{new_role_id}", headers=user_headers)
    assert rl_detail.status_code == 200
    assert rl_detail.json()["domain_id"] == "DOM-IT"

    role_norm = await client.post(
        "/ssks/normalize/roles", headers=user_headers, json={"items": ["AI Platform Architect"]}
    )
    assert role_norm.json()["results"][0]["canonical_id"] == new_role_id


@pytest.mark.anyio
async def test_phase3_approve_new_submitted_name_alias_opt_in_vs_opt_out(
    client: AsyncClient, admin_headers, service_headers, user_headers
):
    await _seed_phase3_fixtures()

    # Case 1: preferred_name changed, add_submitted_name_as_alias=False (default) -> NO alias created for submitted_name.
    c1 = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="K8s Operator Framework",
        proposed_skill_type="SOFTWARE_OR_TOOL",
    )
    r1 = await client.patch(
        f"/ssks/candidates/entities/{c1['candidate_entity_id']}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "Kubernetes Operators",
            "add_submitted_name_as_alias": False,
            "domain_ids": ["DOM-IT"],
        },
    )
    assert r1.status_code == 200
    assert r1.json()["created_alias_id"] is None
    assert r1.json()["created_alias_ids"] == []
    aliases_1 = await client.get(f"/ssks/skills/{r1.json()['canonical_id']}/aliases", headers=user_headers)
    assert aliases_1.json() == []

    # Case 2: preferred_name changed, add_submitted_name_as_alias=True -> submitted_name added as VERIFIED alias.
    c2 = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="TF",
        proposed_skill_type="SOFTWARE_OR_TOOL",
    )
    r2 = await client.patch(
        f"/ssks/candidates/entities/{c2['candidate_entity_id']}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "preferred_name": "TensorFlow",
            "add_submitted_name_as_alias": True,
            "domain_ids": ["DOM-IT"],
        },
    )
    assert r2.status_code == 200
    assert r2.json()["created_alias_id"] is not None
    aliases_2 = await client.get(f"/ssks/skills/{r2.json()['canonical_id']}/aliases", headers=user_headers)
    assert len(aliases_2.json()) == 1
    assert aliases_2.json()[0]["alias_text"] == "TF"
    assert aliases_2.json()[0]["verification_status"] == "VERIFIED"


@pytest.mark.anyio
async def test_phase3_approve_new_rejects_conflicts_invalid_domains_and_role_skill_fields(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_phase3_fixtures()

    cand_skill = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="CustomSkill",
        source_component="C01",
    )
    cid = cand_skill["candidate_entity_id"]

    # Missing skill_type on SKILL -> 422
    r_missing_type = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW"},
    )
    assert r_missing_type.status_code == 422

    # Canonical name conflict with existing ACTIVE skill ("Python") -> 409
    r_canon_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "preferred_name": "python", "skill_type": "PROGRAMMING_LANGUAGE"},
    )
    assert r_canon_conflict.status_code == 409

    # Verified alias conflict ("Py3") -> 409
    r_alias_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "preferred_name": "Py3", "skill_type": "PROGRAMMING_LANGUAGE"},
    )
    assert r_alias_conflict.status_code == 409

    # Non-existent domain -> 404
    r_missing_dom = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-UNKNOWN"]},
    )
    assert r_missing_dom.status_code == 404

    # Inactive/retired domain -> 422
    r_ret_dom = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-RET"]},
    )
    assert r_ret_dom.status_code == 422

    # Candidate must still be PENDING after all failed reviews.
    still_pending = await client.get(f"/ssks/candidates/entities/{cid}", headers=admin_headers)
    assert still_pending.json()["review_status"] == "PENDING"

    # ROLE candidate cannot accept skill_type or skill_nature -> 422
    cand_role = await _submit_candidate(
        client, service_headers, entity_type="ROLE", submitted_name="Platform Lead"
    )
    r_role_skill = await client.patch(
        f"/ssks/candidates/entities/{cand_role['candidate_entity_id']}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW", "skill_type": "KNOWLEDGE"},
    )
    assert r_role_skill.status_code == 422


# --- B. MAP_EXISTING tests ---


@pytest.mark.anyio
async def test_phase3_map_existing_without_and_with_explicit_alias(
    client: AsyncClient, admin_headers, service_headers, user_headers
):
    await _seed_phase3_fixtures()

    # 1. Map SKILL without creating an alias (e.g. related concept "Pydantic" -> Python without false synonym).
    c_no_alias = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="Python Scripting",
        proposed_skill_type="PROGRAMMING_SKILL",
        normalization_context={
            "status": "SUGGESTED",
            "matching_method": "FUZZY_SUGGESTION",
            "suggestions": [
                {
                    "canonical_id": "SK-000001",
                    "preferred_name": "Python",
                    "score": 72.0,
                }
            ],
        },
    )
    map_no_alias = await client.patch(
        f"/ssks/candidates/entities/{c_no_alias['candidate_entity_id']}/review",
        headers=admin_headers,
        json={
            "action": "MAP_EXISTING",
            "target_entity_id": "SK-000001",
            "create_alias": False,
            "domain_ids": ["DOM-BUS"],
            "review_note": "Mapped cleanly without promoting phrase as alias",
        },
    )
    assert map_no_alias.status_code == 200, map_no_alias.text
    m1 = map_no_alias.json()
    assert m1["review_status"] == "APPROVED"
    assert m1["resolution_outcome"] == "MAPPED_EXISTING"
    assert m1["canonical_id"] == "SK-000001"
    assert m1["matched_entity_id"] == "SK-000001"
    assert m1["resolved_name"] == "Python"
    assert m1["canonical_preferred_name"] == "Python"
    assert m1["created_alias_id"] is None
    assert m1["reviewed_by"] == str(ADMIN_UUID)

    # Target canonical entity was NOT renamed or stripped of existing domains.
    py_after = await client.get("/ssks/skills/SK-000001", headers=user_headers)
    assert py_after.json()["preferred_name"] == "Python"
    assert py_after.json()["description"] == "General purpose programming language"
    py_domains = await client.get("/ssks/skills/SK-000001/domains", headers=user_headers)
    assert {d["domain_id"] for d in py_domains.json()} == {"DOM-IT", "DOM-BUS"}

    # No alias was created automatically from submitted_name or normalization_context.
    norm_phrase = await client.post(
        "/ssks/normalize/skills", headers=user_headers, json={"items": ["Python Scripting"]}
    )
    assert norm_phrase.json()["results"][0]["status"] != "MATCHED"
    assert norm_phrase.json()["results"][0]["canonical_id"] is None

    # 2. Map ROLE using canonical_id + explicit create_alias=True + alias_name.
    c_role_alias = await _submit_candidate(
        client, service_headers, entity_type="ROLE", submitted_name="API Backend Dev"
    )
    map_with_alias = await client.patch(
        f"/ssks/candidates/entities/{c_role_alias['candidate_entity_id']}/review",
        headers=admin_headers,
        json={
            "action": "MAP_EXISTING",
            "canonical_id": "RL-000001",
            "create_alias": True,
            "alias_name": "Backend API Developer",
            "alias_verification_status": "VERIFIED",
            "review_note": "True synonym verified",
        },
    )
    assert map_with_alias.status_code == 200, map_with_alias.text
    m2 = map_with_alias.json()
    assert m2["review_status"] == "APPROVED"
    assert m2["resolution_outcome"] == "MAPPED_EXISTING"
    assert m2["canonical_id"] == "RL-000001"
    assert m2["resolved_name"] == "Backend Engineer"
    assert m2["created_alias_id"] is not None

    norm_role = await client.post(
        "/ssks/normalize/roles", headers=user_headers, json={"items": ["Backend API Developer", "API Backend Dev"]}
    )
    assert norm_role.json()["results"][0]["canonical_id"] == "RL-000001"
    assert norm_role.json()["results"][0]["matching_method"] == "VERIFIED_ALIAS"
    # Submitted name was NOT turned into an alias when admin approved a different explicit alias_name.
    assert norm_role.json()["results"][1]["canonical_id"] is None


@pytest.mark.anyio
async def test_phase3_map_existing_validation_errors_and_conflicts(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_phase3_fixtures()

    c_skill = await _submit_candidate(
        client, service_headers, entity_type="SKILL", submitted_name="Serverless Computing"
    )
    sid = c_skill["candidate_entity_id"]

    # Non-existent canonical -> 404
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-999999"},
        )
    ).status_code == 404

    # Retired canonical target -> 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000099"},
        )
    ).status_code == 422

    # Cross-type mapping SKILL candidate -> ROLE canonical -> 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "RL-000001"},
        )
    ).status_code == 422

    # create_alias=True without alias_name/alias_text -> 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000001", "create_alias": True},
        )
    ).status_code == 422

    # alias_name set when create_alias=False -> 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={
                "action": "MAP_EXISTING",
                "target_entity_id": "SK-000001",
                "create_alias": False,
                "alias_name": "Unexpected Alias",
            },
        )
    ).status_code == 422

    # Conflicting alias matching target canonical's own preferred_name or existing VERIFIED alias -> 409
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={
                "action": "MAP_EXISTING",
                "target_entity_id": "SK-000001",
                "create_alias": True,
                "alias_name": "Python",
            },
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{sid}/review",
            headers=admin_headers,
            json={
                "action": "MAP_EXISTING",
                "target_entity_id": "SK-000001",
                "create_alias": True,
                "alias_name": "Py3",
            },
        )
    ).status_code == 409

    # Cross-type mapping ROLE candidate -> SKILL canonical -> 422
    c_role = await _submit_candidate(
        client, service_headers, entity_type="ROLE", submitted_name="Junior Backend"
    )
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{c_role['candidate_entity_id']}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000001"},
        )
    ).status_code == 422


# --- C. REJECT tests ---


@pytest.mark.anyio
async def test_phase3_reject_requires_reason_preserves_provenance_and_hides_notes_from_service_reads(
    client: AsyncClient, admin_headers, service_headers, user_headers
):
    await _seed_phase3_fixtures()

    c_rej = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="Fast Paced Workplace",
        source_component="C01",
        source_reference="tj-50",
    )
    cid = c_rej["candidate_entity_id"]

    # Missing or blank review_note on REJECT -> 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={"action": "REJECT"},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={"action": "REJECT", "review_note": "   "},
        )
    ).status_code == 422

    # Valid rejection
    r_rej = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={"action": "REJECT", "review_note": "Workplace descriptor, not a skill"},
    )
    assert r_rej.status_code == 200
    body = r_rej.json()
    assert body["review_status"] == "REJECTED"
    assert body["resolution_outcome"] == "REJECTED"
    assert body["canonical_id"] is None
    assert body["matched_entity_id"] is None
    assert body["resolved_name"] is None
    assert body["created_alias_id"] is None
    assert body["review_note"] == "Workplace descriptor, not a skill"
    assert body["reviewed_by"] == str(ADMIN_UUID)
    assert len(body["submissions"]) == 1
    assert body["submissions"][0]["source_reference"] == "tj-50"

    # Normalization did not gain this term
    norm_res = await client.post(
        "/ssks/normalize/skills", headers=user_headers, json={"items": ["Fast Paced Workplace"]}
    )
    assert norm_res.json()["results"][0]["status"] == "UNMATCHED"

    # Internal service reconciliation reads expose REJECTED outcome without reviewer identity or review_note
    svc_get = await client.get(f"/ssks/candidates/entities/{cid}", headers=service_headers)
    assert svc_get.status_code == 200
    assert svc_get.json()["review_status"] == "REJECTED"
    assert svc_get.json()["resolution_outcome"] == "REJECTED"
    assert svc_get.json()["canonical_id"] is None
    assert "reviewed_by" not in svc_get.json()
    assert "review_note" not in svc_get.json()

    svc_batch = await client.post(
        "/ssks/candidates/entities/status",
        headers=service_headers,
        json={"candidate_entity_ids": [cid]},
    )
    assert svc_batch.status_code == 200
    item = svc_batch.json()["results"][0]
    assert item["resolution_outcome"] == "REJECTED"
    assert item["canonical_id"] is None
    assert "reviewed_by" not in item
    assert "review_note" not in item


# --- D. RBAC tests ---


@pytest.mark.anyio
async def test_phase3_review_rbac_and_authenticated_principal_identity(
    client: AsyncClient, admin_headers, hr_headers, user_headers, service_headers
):
    await _seed_phase3_fixtures()
    cand = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="DuckDB",
        proposed_skill_type="SOFTWARE_OR_TOOL",
    )
    cid = cand["candidate_entity_id"]
    spoof_uuid = "99999999-9999-4999-8999-999999999999"

    # Missing JWT -> 401
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 401

    # Invalid JWT -> 401
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers={"Authorization": "Bearer not-a-valid-jwt"},
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 401

    # User JWT -> 403
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=user_headers,
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 403

    # HR JWT -> 403
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=hr_headers,
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 403

    # Internal service keys (primary and alt headers) -> 403
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=service_headers,
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers={"X-Service-Key": service_headers["X-Internal-Service-Key"]},
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 403

    # Admin JWT succeeds, and spoofed X-Reviewer-Id / reviewed_by body field cannot override principal sub.
    custom_admin_uuid = uuid.UUID("44444444-4444-4444-8444-444444444444")
    custom_admin_headers = {
        "Authorization": f"Bearer {make_jwt(role='admin', user_id=custom_admin_uuid)}",
        "X-Reviewer-Id": spoof_uuid,
    }
    ok_res = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=custom_admin_headers,
        json={
            "action": "APPROVE_NEW",
            "domain_ids": ["DOM-IT"],
            "reviewed_by": spoof_uuid,
            "reviewer_id": spoof_uuid,
        },
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["reviewed_by"] == str(custom_admin_uuid)


# --- E. Lifecycle, rollback & concurrency tests ---


@pytest.mark.anyio
async def test_phase3_re_review_conflicts_and_invalid_actions_do_not_mutate_state(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_phase3_fixtures()

    c1 = await _submit_candidate(
        client, service_headers, entity_type="SKILL", submitted_name="Polars", proposed_skill_type="SOFTWARE_OR_TOOL"
    )
    cid1 = c1["candidate_entity_id"]

    # Unknown action -> 422 and state stays PENDING
    bad_action = await client.patch(
        f"/ssks/candidates/entities/{cid1}/review",
        headers=admin_headers,
        json={"action": "UNKNOWN_OUTCOME"},
    )
    assert bad_action.status_code == 422
    assert (await client.get(f"/ssks/candidates/entities/{cid1}", headers=admin_headers)).json()[
        "review_status"
    ] == "PENDING"

    # Pending -> APPROVED (NEW_CANONICAL) -> re-review (MAP_EXISTING or REJECT) returns 409
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid1}/review",
            headers=admin_headers,
            json={"action": "APPROVE_NEW", "domain_ids": ["DOM-IT"]},
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid1}/review",
            headers=admin_headers,
            json={"action": "REJECT", "review_note": "Cannot reverse"},
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid1}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000001"},
        )
    ).status_code == 409

    # Pending -> REJECTED -> re-review (APPROVE_NEW) returns 409
    c2 = await _submit_candidate(client, service_headers, entity_type="ROLE", submitted_name="Noise Role")
    cid2 = c2["candidate_entity_id"]
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid2}/review",
            headers=admin_headers,
            json={"action": "REJECT", "review_note": "Noise"},
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{cid2}/review",
            headers=admin_headers,
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 409


@pytest.mark.anyio
async def test_phase3_atomic_rollback_on_mid_transaction_failures(
    client: AsyncClient, admin_headers, service_headers
):
    source_id = await _seed_phase3_fixtures()
    cand = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="RollbackFramework",
        proposed_skill_type="SOFTWARE_OR_TOOL",
    )
    cid = cand["candidate_entity_id"]

    # 1. Duplicate external ID conflict against existing source+identifier rolls back canonical creation.
    r_ext_conflict = await client.patch(
        f"/ssks/candidates/entities/{cid}/review",
        headers=admin_headers,
        json={
            "action": "APPROVE_NEW",
            "domain_ids": ["DOM-IT"],
            "external_ids": [
                {"source_id": str(source_id), "external_identifier": "esco:skill:existing-1"}
            ],
        },
    )
    assert r_ext_conflict.status_code == 409

    async def _assert_no_partial_state():
        async with TestingSessionLocal() as session:
            c_row = await session.get(CandidateEntity, uuid.UUID(cid))
            assert c_row is not None and c_row.review_status == "PENDING"
            sk = (
                await session.execute(sa.select(Skill).where(Skill.preferred_name == "RollbackFramework"))
            ).scalars().first()
            assert sk is None

    await _assert_no_partial_state()

    # 2. Simulated failure during alias staging rolls back canonical skill and domains.
    async def _fail_alias_stage(*_args, **_kwargs):
        raise IntegrityError("stmt", {}, Exception("simulated alias constraint failure"))

    # 3. Simulated failure during domain association staging rolls back canonical skill.
    async def _fail_domain_stage(*_args, **_kwargs):
        raise RuntimeError("simulated domain insert failure")

    # Test rollback via injected failure in skill_alias_repo.stage_create after skill_repo.stage_create flushed.
    orig_override = app.dependency_overrides.get(get_candidate_service)

    async def _override_alias_fail():
        async with TestingSessionLocal() as s:
            svc = get_candidate_service(s)
            svc.skill_alias_repo.stage_create = _fail_alias_stage  # type: ignore[method-assign]
            yield svc

    app.dependency_overrides[get_candidate_service] = _override_alias_fail
    try:
        res_alias_fail = await client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={
                "action": "APPROVE_NEW",
                "domain_ids": ["DOM-IT"],
                "aliases": [{"alias_text": "RFW", "verification_status": "VERIFIED"}],
            },
        )
        assert res_alias_fail.status_code == 409
    finally:
        if orig_override is not None:
            app.dependency_overrides[get_candidate_service] = orig_override
        else:
            app.dependency_overrides.pop(get_candidate_service, None)

    await _assert_no_partial_state()

    # Test rollback via injected failure in domain_assoc_repo.stage_skill_domain after skill_repo.stage_create flushed.
    async def _override_domain_fail():
        async with TestingSessionLocal() as s:
            svc = get_candidate_service(s)
            svc.domain_assoc_repo.stage_skill_domain = _fail_domain_stage  # type: ignore[method-assign]
            yield svc

    app.dependency_overrides[get_candidate_service] = _override_domain_fail
    try:
        with pytest.raises(RuntimeError, match="simulated domain insert failure"):
            await client.patch(
                f"/ssks/candidates/entities/{cid}/review",
                headers=admin_headers,
                json={"action": "APPROVE_NEW", "domain_ids": ["DOM-IT"]},
            )
    finally:
        if orig_override is not None:
            app.dependency_overrides[get_candidate_service] = orig_override
        else:
            app.dependency_overrides.pop(get_candidate_service, None)

    await _assert_no_partial_state()


@pytest.mark.anyio
async def test_phase3_concurrent_reviews_resolve_candidate_only_once(
    client: AsyncClient, admin_headers, service_headers
):
    await _seed_phase3_fixtures()
    cand = await _submit_candidate(
        client,
        service_headers,
        entity_type="SKILL",
        submitted_name="TemporalIO",
        proposed_skill_type="SOFTWARE_OR_TOOL",
    )
    cid = cand["candidate_entity_id"]

    # Race an APPROVE_NEW and a MAP_EXISTING against the same PENDING candidate under SQLite asyncio concurrency.
    r1, r2 = await asyncio.gather(
        client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={"action": "APPROVE_NEW", "domain_ids": ["DOM-IT"]},
        ),
        client.patch(
            f"/ssks/candidates/entities/{cid}/review",
            headers=admin_headers,
            json={"action": "MAP_EXISTING", "target_entity_id": "SK-000001"},
        ),
    )
    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409], f"Expected [200, 409], got {(r1.status_code, r1.text, r2.status_code, r2.text)}"

    async with TestingSessionLocal() as session:
        c_row = await session.get(CandidateEntity, uuid.UUID(cid))
        assert c_row is not None and c_row.review_status == "APPROVED"
        matches = (
            await session.execute(sa.select(Skill).where(Skill.preferred_name == "TemporalIO"))
        ).scalars().all()
        assert len(matches) == (1 if c_row.resolution_outcome == "NEW_CANONICAL" else 0)


@pytest.mark.anyio
async def test_phase3_postgres_select_for_update_concurrency_if_configured():
    """Live PostgreSQL FOR UPDATE verification (runs only when SSKS_PG_TEST_URL is configured)."""
    pg_url = os.environ.get("SSKS_PG_TEST_URL")
    if not pg_url:
        pytest.skip("SSKS_PG_TEST_URL not set; skipping live PostgreSQL FOR UPDATE concurrency test")

    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.db.base import Base
    from app.db.session import create_configured_async_engine
    from app.repositories.candidates import CandidateRepository
    from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
    from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
    from app.repositories.relationships import DomainAssociationRepository
    from app.repositories.sources import KnowledgeSourceRepository
    from app.schemas.candidates import CandidateEntityReview
    from app.services.candidates import CandidateService
    from app.core.text import normalize_name

    schema = os.environ.get("DB_SCHEMA", "ssks")
    engine = create_configured_async_engine(pg_url, db_schema=schema)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    cid = uuid.uuid4()
    unique_name = f"PgLockTestSkill-{cid.hex[:8]}"
    created_domain = False
    try:
        async with engine.begin() as conn:
            has_tbl = (
                await conn.execute(sa.text("SELECT to_regclass('candidate_entities') IS NOT NULL"))
            ).scalar_one()
            if not has_tbl:
                await conn.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
                await conn.run_sync(Base.metadata.create_all)

        async with sm() as s:
            if await DomainRepository(s).get_by_id("DOM-IT") is None:
                s.add(
                    Domain(
                        domain_id="DOM-IT",
                        name="Information Technology",
                        code="IT",
                        description="Information technology systems and software engineering",
                        status="ACTIVE",
                    )
                )
                created_domain = True
            s.add(
                CandidateEntity(
                    candidate_entity_id=cid,
                    entity_type="SKILL",
                    submitted_name=unique_name,
                    normalized_name=normalize_name(unique_name),
                    proposed_skill_type="SOFTWARE_OR_TOOL",
                    proposed_domain_ids=["DOM-IT"],
                    review_status="PENDING",
                )
            )
            await s.commit()

        async def _run_review():
            async with sm() as s:
                svc = CandidateService(
                    candidate_repo=CandidateRepository(s),
                    skill_repo=SkillRepository(s),
                    role_repo=RoleRepository(s),
                    skill_alias_repo=SkillAliasRepository(s),
                    role_alias_repo=RoleAliasRepository(s),
                    source_repo=KnowledgeSourceRepository(s),
                    domain_repo=DomainRepository(s),
                    domain_assoc_repo=DomainAssociationRepository(s),
                )
                return await svc.review_candidate(
                    cid,
                    CandidateEntityReview(action="APPROVE_NEW", domain_ids=["DOM-IT"]),
                    reviewer_id=ADMIN_UUID,
                )

        res = await asyncio.gather(_run_review(), _run_review(), return_exceptions=True)
        successes = [x for x in res if not isinstance(x, Exception)]
        failures = [x for x in res if isinstance(x, Exception)]
        assert len(successes) == 1, f"Expected 1 winner, got res={res!r}"
        assert len(failures) == 1
    finally:
        try:
            async with sm() as s:
                cand = await s.get(CandidateEntity, cid)
                if cand is not None:
                    matched_skill_id = cand.matched_entity_id
                    await s.execute(sa.delete(CandidateEntity).where(CandidateEntity.candidate_entity_id == cid))
                    if matched_skill_id:
                        await s.execute(sa.delete(Skill).where(Skill.skill_id == matched_skill_id))
                if created_domain:
                    await s.execute(sa.delete(Domain).where(Domain.domain_id == "DOM-IT"))
                await s.commit()
        finally:
            await engine.dispose()


@pytest.mark.anyio
async def test_phase3_postgres_submission_vs_review_race_if_configured():
    """Live PostgreSQL verification of the fix for Salma's second review (11 Dec 2026, points 1/2): a
    submission racing a review of the same candidate must never be appended once the review has resolved
    it, whichever side's transaction commits first (runs only when SSKS_PG_TEST_URL is configured)."""
    pg_url = os.environ.get("SSKS_PG_TEST_URL")
    if not pg_url:
        pytest.skip("SSKS_PG_TEST_URL not set; skipping live PostgreSQL submission-vs-review race test")

    from sqlalchemy.ext.asyncio import async_sessionmaker
    from app.db.base import Base
    from app.db.session import create_configured_async_engine
    from app.repositories.candidates import CandidateRepository
    from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
    from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
    from app.repositories.base import ConflictError
    from app.repositories.relationships import DomainAssociationRepository
    from app.repositories.sources import KnowledgeSourceRepository
    from app.schemas.candidates import CandidateEntityCreate, CandidateEntityReview
    from app.services.candidates import CandidateService
    from app.core.text import normalize_name

    schema = os.environ.get("DB_SCHEMA", "ssks")
    engine = create_configured_async_engine(pg_url, db_schema=schema)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    cid = uuid.uuid4()
    unique_name = f"PgRaceTestSkill-{cid.hex[:8]}"
    created_domain = False
    try:
        async with engine.begin() as conn:
            has_tbl = (
                await conn.execute(sa.text("SELECT to_regclass('candidate_entities') IS NOT NULL"))
            ).scalar_one()
            if not has_tbl:
                await conn.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
                await conn.run_sync(Base.metadata.create_all)

        async with sm() as s:
            if await DomainRepository(s).get_by_id("DOM-IT") is None:
                s.add(Domain(domain_id="DOM-IT", name="Information Technology", code="IT-RACE", status="ACTIVE"))
                created_domain = True
            s.add(
                CandidateEntity(
                    candidate_entity_id=cid,
                    entity_type="SKILL",
                    submitted_name=unique_name,
                    normalized_name=normalize_name(unique_name),
                    proposed_skill_type="SOFTWARE_OR_TOOL",
                    proposed_domain_ids=["DOM-IT"],
                    review_status="PENDING",
                )
            )
            await s.commit()

        def make_service(s):
            return CandidateService(
                candidate_repo=CandidateRepository(s),
                skill_repo=SkillRepository(s),
                role_repo=RoleRepository(s),
                skill_alias_repo=SkillAliasRepository(s),
                role_alias_repo=RoleAliasRepository(s),
                source_repo=KnowledgeSourceRepository(s),
                domain_repo=DomainRepository(s),
                domain_assoc_repo=DomainAssociationRepository(s),
            )

        async def _run_review():
            async with sm() as s:
                return await make_service(s).review_candidate(
                    cid, CandidateEntityReview(action="APPROVE_NEW", domain_ids=["DOM-IT"]),
                    reviewer_id=ADMIN_UUID,
                )

        async def _run_submission():
            async with sm() as s:
                return await CandidateRepository(s).append_submission_if_new(
                    cid,
                    data=CandidateEntityCreate(entity_type="SKILL", submitted_name=unique_name,
                                               proposed_domain_ids=["DOM-BUS"], source_component="C01"),
                    source_component="C01", submission_method="SERVICE", submitted_by=None,
                    normalization_context_payload=None,
                )

        review_res, submit_res = await asyncio.gather(_run_review(), _run_submission(), return_exceptions=True)
        assert not isinstance(review_res, Exception), f"review failed: {review_res!r}"

        async with sm() as s:
            final = await s.get(CandidateEntity, cid)
            assert final.review_status == "APPROVED"
            if isinstance(submit_res, Exception):
                # The submission lost the race: it must not have changed anything about the now-resolved
                # candidate (the lost-update this fix closes).
                assert isinstance(submit_res, ConflictError), f"wrong exception type: {submit_res!r}"
                assert final.submission_count == 1
            else:
                # The submission won the race (committed while still PENDING, before the review's
                # conditional UPDATE ran): a real outcome too, and still correct either way.
                assert submit_res[1] is True
    finally:
        try:
            async with sm() as s:
                cand = await s.get(CandidateEntity, cid)
                if cand is not None:
                    matched_skill_id = cand.matched_entity_id
                    await s.execute(sa.delete(CandidateEntity).where(CandidateEntity.candidate_entity_id == cid))
                    if matched_skill_id:
                        await s.execute(sa.delete(Skill).where(Skill.skill_id == matched_skill_id))
                if created_domain:
                    await s.execute(sa.delete(Domain).where(Domain.domain_id == "DOM-IT"))
                await s.commit()
        finally:
            await engine.dispose()
