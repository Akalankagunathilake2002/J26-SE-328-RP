import uuid

import pytest

from app.models.core import Domain, RoleMergeMapping, Skill, SkillMergeMapping
from tests.conftest import TestingSessionLocal


async def _seed_domains(*domain_specs: tuple[str, str, str]) -> None:
    async with TestingSessionLocal() as session:
        for domain_id, name, code in domain_specs:
            session.add(
                Domain(
                    domain_id=domain_id,
                    name=name,
                    code=code,
                    description=f"{name} canonical functional domain description",
                    status="ACTIVE",
                )
            )
        await session.commit()


@pytest.mark.anyio
async def test_active_skill_domain_governance_and_retire_guards(client, admin_headers, user_headers):
    await _seed_domains(("DOM-IT", "Information Technology", "IT"))

    # Active skill without domains is rejected.
    res_no_dom = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "Kubernetes", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": []},
    )
    assert res_no_dom.status_code == 422

    # Valid domain creation requires 10+ char description and normalized code; duplicate name is blocked.
    bad_dom = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={"code": "eng", "name": "Engineering", "description": "short"},
    )
    assert bad_dom.status_code == 422

    good_dom = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={
            "code": "eng",
            "name": "Engineering",
            "description": "Engineering, manufacturing, and robotics domain",
        },
    )
    assert good_dom.status_code == 201
    assert good_dom.json()["domain_id"] == "DOM-ENG"
    assert good_dom.json()["code"] == "ENG"

    dup_name_dom = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={
            "code": "ENG2",
            "name": "  engineering ",
            "description": "Duplicate domain name check description",
        },
    )
    assert dup_name_dom.status_code == 409

    # Create active skill atomically with domain_ids.
    skill_res = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "ROS 2 Navigation",
            "skill_type": "SOFTWARE_OR_TOOL",
            "description": "Autonomous mobile robot navigation stack for ROS 2.",
            "domain_ids": ["DOM-ENG"],
        },
    )
    assert skill_res.status_code == 201
    skill_id = skill_res.json()["skill_id"]

    # Cannot retire DOM-ENG while active skill references it.
    retire_dom = await client.post("/ssks/domains/DOM-ENG/retire", headers=admin_headers)
    assert retire_dom.status_code == 409

    # Cannot remove the last active domain from an ACTIVE skill.
    del_last = await client.delete(
        f"/ssks/skills/{skill_id}/domains/DOM-ENG",
        headers=admin_headers,
    )
    assert del_last.status_code == 409

    # Once moved to another domain and removed from DOM-ENG, retiring DOM-ENG succeeds.
    add_dom = await client.put(f"/ssks/skills/{skill_id}/domains/DOM-IT", headers=admin_headers)
    assert add_dom.status_code == 200
    del_eng = await client.delete(f"/ssks/skills/{skill_id}/domains/DOM-ENG", headers=admin_headers)
    assert del_eng.status_code == 204
    retire_dom_ok = await client.post("/ssks/domains/DOM-ENG/retire", headers=admin_headers)
    assert retire_dom_ok.status_code == 200
    assert retire_dom_ok.json()["status"] == "RETIRED"

    # Retired domains cannot be associated to skills.
    assoc_retired = await client.put(f"/ssks/skills/{skill_id}/domains/DOM-ENG", headers=admin_headers)
    assert assoc_retired.status_code == 422

    dom_skills = await client.get(f"/ssks/skills/{skill_id}/domains", headers=user_headers)
    assert [d["domain_id"] for d in dom_skills.json()] == ["DOM-IT"]


@pytest.mark.anyio
async def test_retired_mutation_guard_alias_mutual_exclusion_and_merge_mappings(
    client, admin_headers, user_headers, service_headers
):
    await _seed_domains(("DOM-IT", "Information Technology", "IT"))

    s_keep = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "Python", "skill_type": "PROGRAMMING_LANGUAGE", "domain_ids": ["DOM-IT"]},
        )
    ).json()
    s_retire = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "Python3 Legacy", "skill_type": "PROGRAMMING_LANGUAGE", "domain_ids": ["DOM-IT"]},
        )
    ).json()
    r_keep = (
        await client.post(
            "/ssks/roles/",
            headers=admin_headers,
            json={"preferred_name": "Backend Developer", "domain_id": "DOM-IT"},
        )
    ).json()
    r_retire = (
        await client.post(
            "/ssks/roles/",
            headers=admin_headers,
            json={"preferred_name": "Legacy Backend Dev", "domain_id": "DOM-IT"},
        )
    ).json()

    # Self-name alias is rejected.
    self_alias = await client.post(
        f"/ssks/skills/{s_keep['skill_id']}/aliases",
        headers=admin_headers,
        json={"alias_text": " python ", "verification_status": "VERIFIED"},
    )
    assert self_alias.status_code == 409

    # Valid verified alias on active skill is created.
    ok_alias = await client.post(
        f"/ssks/skills/{s_keep['skill_id']}/aliases",
        headers=admin_headers,
        json={"alias_text": "CPython", "verification_status": "VERIFIED"},
    )
    assert ok_alias.status_code == 201

    # Creating a canonical skill with same name as an active skill's verified alias is blocked.
    canon_collides_alias = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "CPython", "skill_type": "PROGRAMMING_LANGUAGE", "domain_ids": ["DOM-IT"]},
    )
    assert canon_collides_alias.status_code == 409

    # Retire skill and role, add historical merge mappings, verify read + mutation blocks.
    assert (await client.post(f"/ssks/skills/{s_retire['skill_id']}/retire", headers=admin_headers)).status_code == 200
    assert (await client.post(f"/ssks/roles/{r_retire['role_id']}/retire", headers=admin_headers)).status_code == 200

    async with TestingSessionLocal() as session:
        session.add(
            SkillMergeMapping(
                mapping_id=uuid.uuid4(),
                retired_skill_id=s_retire["skill_id"],
                surviving_skill_id=s_keep["skill_id"],
                merge_reason="Consolidate duplicate Python record",
            )
        )
        session.add(
            RoleMergeMapping(
                mapping_id=uuid.uuid4(),
                retired_role_id=r_retire["role_id"],
                surviving_role_id=r_keep["role_id"],
                merge_reason="Consolidate duplicate role record",
            )
        )
        await session.commit()

    # Mutating or adding aliases to retired records returns 409.
    assert (
        await client.patch(
            f"/ssks/skills/{s_retire['skill_id']}",
            headers=admin_headers,
            json={"description": "Cannot mutate"},
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/ssks/skills/{s_retire['skill_id']}/aliases",
            headers=admin_headers,
            json={"alias_text": "Py3", "verification_status": "VERIFIED"},
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"/ssks/roles/{r_retire['role_id']}",
            headers=admin_headers,
            json={"description": "Cannot mutate"},
        )
    ).status_code == 409

    # Retired lookup surfaces merged_into_*_id and merge-mappings list endpoints return mappings.
    get_ret_s = await client.get(f"/ssks/skills/{s_retire['skill_id']}", headers=user_headers)
    assert get_ret_s.status_code == 200
    assert get_ret_s.json()["merged_into_skill_id"] == s_keep["skill_id"]

    get_ret_r = await client.get(f"/ssks/roles/{r_retire['role_id']}", headers=service_headers)
    assert get_ret_r.status_code == 200
    assert get_ret_r.json()["merged_into_role_id"] == r_keep["role_id"]

    s_maps = await client.get(
        f"/ssks/skills/merge-mappings?surviving_skill_id={s_keep['skill_id']}",
        headers=service_headers,
    )
    assert s_maps.status_code == 200
    assert len(s_maps.json()) == 1
    assert s_maps.json()[0]["retired_skill_id"] == s_retire["skill_id"]

    r_maps = await client.get(
        f"/ssks/roles/merge-mappings?surviving_role_id={r_keep['role_id']}",
        headers=service_headers,
    )
    assert r_maps.status_code == 200
    assert len(r_maps.json()) == 1
    assert r_maps.json()[0]["retired_role_id"] == r_retire["role_id"]


@pytest.mark.anyio
async def test_relationship_ontology_dag_inverses_and_c03_assessment_outcomes(
    client, admin_headers, hr_headers, user_headers, service_headers
):
    await _seed_domains(("DOM-IT", "Information Technology", "IT"))
    sk_a = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "JavaScript", "skill_type": "PROGRAMMING_LANGUAGE", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]
    sk_b = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "TypeScript", "skill_type": "PROGRAMMING_LANGUAGE", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]
    sk_c = (
        await client.post(
            "/ssks/skills/",
            headers=admin_headers,
            json={"preferred_name": "Angular", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        )
    ).json()["skill_id"]

    # Verified relationship requires evidence.
    no_ev = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={"source_skill_id": sk_b, "target_skill_id": sk_a, "relationship_type": "NARROWER_THAN"},
    )
    assert no_ev.status_code == 422

    # Store one authoritative direction: TypeScript NARROWER_THAN JavaScript.
    rel1 = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={
            "source_skill_id": sk_b,
            "target_skill_id": sk_a,
            "relationship_type": "NARROWER_THAN",
            "evidence_note": "TypeScript is a typed superset specializing JavaScript",
        },
    )
    assert rel1.status_code == 201

    # Duplicate reverse inverse (JavaScript BROADER_THAN TypeScript) is blocked.
    inv_dup = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={
            "source_skill_id": sk_a,
            "target_skill_id": sk_b,
            "relationship_type": "BROADER_THAN",
            "evidence_note": "Reverse duplicate attempt",
        },
    )
    assert inv_dup.status_code == 409

    # Query-time inverse derivation exposes JavaScript BROADER_THAN TypeScript when include_inverses=True.
    derived = await client.get(
        f"/ssks/relationships?source_skill_id={sk_a}&relationship_type=BROADER_THAN&include_inverses=true",
        headers=user_headers,
    )
    assert derived.status_code == 200
    assert len(derived.json()) == 1
    assert derived.json()[0]["target_skill_id"] == sk_b
    assert derived.json()[0]["is_derived_inverse"] is True

    # Add Angular NARROWER_THAN TypeScript, then block hierarchy cycle JavaScript NARROWER_THAN Angular.
    rel2 = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={
            "source_skill_id": sk_c,
            "target_skill_id": sk_b,
            "relationship_type": "NARROWER_THAN",
            "evidence_note": "Angular uses TypeScript",
        },
    )
    assert rel2.status_code == 201

    cycle = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={
            "source_skill_id": sk_a,
            "target_skill_id": sk_c,
            "relationship_type": "NARROWER_THAN",
            "evidence_note": "Invalid cycle",
        },
    )
    assert cycle.status_code == 422
    assert "cycle" in cycle.json()["detail"].lower()

    # C03 internal service key can submit candidate relationships (201 PENDING), but cannot review them (403).
    c03_cand = await client.post(
        "/ssks/candidates/relationships",
        headers=service_headers,
        json={
            "source_skill_id": sk_a,
            "target_skill_id": sk_c,
            "proposed_relationship_type": "RELATED_TO",
            "confidence_score": 0.72,
        },
    )
    assert c03_cand.status_code == 201
    c03_cand_id = c03_cand.json()["candidate_relationship_id"]
    assert c03_cand.json()["review_status"] == "PENDING"

    svc_review = await client.patch(
        f"/ssks/candidates/relationships/{c03_cand_id}/review",
        headers=service_headers,
        json={"action": "ASSESS", "assessment_outcome": "NO_RELATION"},
    )
    assert svc_review.status_code == 403

    # Reviewer assesses candidate as NO_RELATION without polluting canonical skill_relationships.
    assess_res = await client.patch(
        f"/ssks/candidates/relationships/{c03_cand_id}/review",
        headers=hr_headers,
        json={
            "action": "ASSESS",
            "assessment_outcome": "NO_RELATION",
            "review_note": "Evaluated as distinct runtime vs framework",
        },
    )
    assert assess_res.status_code == 200
    assert assess_res.json()["review_status"] == "ASSESSED"
    assert assess_res.json()["assessment_outcome"] == "NO_RELATION"
    assert assess_res.json()["canonical_relationship_id"] is None


@pytest.mark.anyio
async def test_embedding_sync_lifecycle_and_candidate_quarantine(
    client, admin_headers, user_headers, service_headers
):
    await _seed_domains(("DOM-IT", "Information Technology", "IT"))

    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "Apache Kafka",
            "skill_type": "SOFTWARE_OR_TOOL",
            "description": "Distributed event streaming platform",
            "domain_ids": ["DOM-IT"],
        },
    )
    assert created.status_code == 201
    sk_id = created.json()["skill_id"]

    statuses = await client.get("/ssks/embeddings/skills/status?sync_status=PENDING", headers=admin_headers)
    assert statuses.status_code == 200
    assert any(item["skill_id"] == sk_id and item["sync_status"] == "PENDING" for item in statuses.json())

    # Upserting embedding marks sync_status READY.
    vec = [0.01] * 384
    upsert = await client.put(
        f"/ssks/embeddings/skills/{sk_id}",
        headers=admin_headers,
        json={
            "embedding": vec,
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "embedding_text_hash": "a" * 64,
        },
    )
    assert upsert.status_code == 200

    # Updating description marks sync_status STALE.
    patch_desc = await client.patch(
        f"/ssks/skills/{sk_id}",
        headers=admin_headers,
        json={"description": "Distributed event streaming and messaging platform"},
    )
    assert patch_desc.status_code == 200
    stale_list = await client.get("/ssks/embeddings/skills/status?sync_status=STALE", headers=admin_headers)
    assert any(item["skill_id"] == sk_id and item["sync_status"] == "STALE" for item in stale_list.json())

    # Retiring skill marks sync_status NOT_REQUIRED.
    await client.post(f"/ssks/skills/{sk_id}/retire", headers=admin_headers)
    retired_list = await client.get(
        "/ssks/embeddings/skills/status?sync_status=NOT_REQUIRED", headers=admin_headers
    )
    assert any(item["skill_id"] == sk_id and item["sync_status"] == "NOT_REQUIRED" for item in retired_list.json())

    # Candidate submitted with test source_reference is auto-quarantined and cannot be approved.
    test_cand = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "ROLE",
            "submitted_name": "Synthetic QA Bot",
            "source_component": "C01",
            "source_reference": "postman-test-run-42",
        },
    )
    assert test_cand.status_code == 201
    assert test_cand.json()["is_quarantined"] is True
    tc_id = test_cand.json()["candidate_entity_id"]

    block_approve = await client.patch(
        f"/ssks/candidates/entities/{tc_id}/review",
        headers=admin_headers,
        json={"action": "APPROVE_NEW"},
    )
    assert block_approve.status_code == 409

    # Rejecting a quarantined test candidate works normally.
    ok_reject = await client.patch(
        f"/ssks/candidates/entities/{tc_id}/review",
        headers=admin_headers,
        json={"action": "REJECT", "review_note": "Rejected quarantined test artifact"},
    )
    assert ok_reject.status_code == 200

    # Manual admin quarantine endpoint blocks promotion on ordinary candidates too.
    normal_cand = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Temp Test Role", "source_component": "C02"},
    )
    nc_id = normal_cand.json()["candidate_entity_id"]
    q_res = await client.post(
        f"/ssks/candidates/entities/{nc_id}/quarantine",
        headers=admin_headers,
        json={"reason": "Confirmed internal QA harness submission"},
    )
    assert q_res.status_code == 200
    assert q_res.json()["is_quarantined"] is True
    assert (
        await client.patch(
            f"/ssks/candidates/entities/{nc_id}/review",
            headers=admin_headers,
            json={"action": "APPROVE_NEW"},
        )
    ).status_code == 409


def test_remediated_seed_catalogue_invariants_and_c02_handover():
    import csv
    from pathlib import Path
    from app.core.text import normalize_name

    seed_dir = Path(__file__).resolve().parents[1] / "seed" / "ssks_neon_import"

    def _read(name: str) -> list[dict[str, str]]:
        with open(seed_dir / name, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    assert not (seed_dir / "role_domains.csv").exists()
    domains = {d["domain_id"]: d for d in _read("domains.csv")}
    assert {"DOM-IT", "DOM-HR", "DOM-BUS", "DOM-AGR"}.issubset(domains)
    assert domains["DOM-AGR"]["description"] and len(domains["DOM-AGR"]["description"]) >= 10

    roles = {r["role_id"]: r for r in _read("roles.csv")}
    assert roles["RL-000095"]["status"] == "RETIRED"
    role_maps = _read("role_merge_mappings.csv")
    assert len(role_maps) == 7
    for m in role_maps:
        assert roles[m["retired_role_id"]]["status"] == "RETIRED"
        assert roles[m["surviving_role_id"]]["status"] == "ACTIVE"

    skills = {s["skill_id"]: s for s in _read("skills.csv")}
    skill_maps = _read("skill_merge_mappings.csv")
    assert len(skill_maps) == 30
    for m in skill_maps:
        assert skills[m["retired_skill_id"]]["status"] == "RETIRED"
        assert skills[m["surviving_skill_id"]]["status"] == "ACTIVE"

    # Distinct punctuation-sensitive / homonym skills remain active and unmerged.
    for kept_id in ("SK-000804", "SK-000214", "SK-000526", "SK-000507", "SK-001173", "SK-001886"):
        assert skills[kept_id]["status"] == "ACTIVE"

    # Every active canonical skill has a description and at least one valid active domain.
    skill_domains = _read("skill_domains.csv")
    dom_by_skill: dict[str, set[str]] = {}
    for sd in skill_domains:
        assert sd["domain_id"] in domains and domains[sd["domain_id"]]["status"] == "ACTIVE"
        dom_by_skill.setdefault(sd["skill_id"], set()).add(sd["domain_id"])

    for sid, s in skills.items():
        if s["status"] == "ACTIVE":
            assert s["description"].strip(), f"Active skill {sid} has empty description"
            assert dom_by_skill.get(sid), f"Active skill {sid} has no domain assignment"

    # High-impact wrong aliases resolved cleanly & C02 handover terms present.
    sk_aliases = _read("skill_aliases.csv")
    sk_alias_by_norm = {a["normalized_alias"]: a for a in sk_aliases}
    for term, exp_sid in (
        ("vb.net", "SK-001449"),
        ("html5", "SK-000836"),
        ("css3", "SK-000657"),
        ("ci/cd", "SK-001746"),
        ("ios", "SK-001497"),
        ("data visualization", "SK-000294"),
    ):
        assert sk_alias_by_norm[term]["skill_id"] == exp_sid
    assert "scrutinize" not in sk_alias_by_norm
    assert "novell" not in sk_alias_by_norm

    active_sk_names = {normalize_name(s["preferred_name"]): sid for sid, s in skills.items() if s["status"] == "ACTIVE"}
    for elevated_name in ("scrum", "agile methodology", "microcontrollers", "nixos", "latex", "prezi", "deep learning", "sqlite", "cypress"):
        assert elevated_name in active_sk_names

    # All canonical relationships reference ACTIVE endpoints, have evidence & reviewer, and have no inverse duplicates.
    rels = _read("skill_relationships.csv")
    edge_set = {(r["source_skill_id"], r["target_skill_id"], r["relationship_type"]) for r in rels}
    for r in rels:
        assert skills[r["source_skill_id"]]["status"] == "ACTIVE"
        assert skills[r["target_skill_id"]]["status"] == "ACTIVE"
        assert r["source_skill_id"] != r["target_skill_id"]
        if r["verification_status"] == "VERIFIED":
            assert r["evidence_description"].strip()
            assert r["reviewed_by"] and r["reviewed_by"] != "NULL"
        if r["relationship_type"] == "BROADER_THAN":
            assert (r["target_skill_id"], r["source_skill_id"], "NARROWER_THAN") not in edge_set
        if r["relationship_type"] == "NARROWER_THAN":
            assert (r["target_skill_id"], r["source_skill_id"], "BROADER_THAN") not in edge_set


@pytest.mark.anyio
async def test_retired_skills_blocked_from_embedding_upserts_and_script_filters_active(client, admin_headers):
    from pathlib import Path

    await _seed_domains(("DOM-IT", "Information Technology", "IT"))
    created = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "preferred_name": "Deprecated Soap Client",
            "skill_type": "SOFTWARE_OR_TOOL",
            "description": "Legacy SOAP client scheduled for retirement.",
            "domain_ids": ["DOM-IT"],
        },
    )
    assert created.status_code == 201
    sk_id = created.json()["skill_id"]

    await client.post(f"/ssks/skills/{sk_id}/retire", headers=admin_headers)
    blocked = await client.put(
        f"/ssks/embeddings/skills/{sk_id}",
        headers=admin_headers,
        json={
            "embedding": [0.02] * 384,
            "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
            "embedding_text_hash": "b" * 64,
        },
    )
    assert blocked.status_code == 409

    script_text = (
        Path(__file__).resolve().parents[1]
        / "scripts"
        / "migration"
        / "generate_skill_embeddings.py"
    ).read_text(encoding="utf-8")
    assert "WHERE status = 'ACTIVE'" in script_text

    mig_dir = Path(__file__).resolve().parents[1] / "migrations"
    for fname in (
        "007_ssks_schema_hardening_and_merge_history.sql",
        "007_ssks_schema_hardening_and_merge_history_down.sql",
        "008_ssks_catalogue_remediation.sql",
        "008_ssks_catalogue_remediation_down.sql",
    ):
        sql = (mig_dir / fname).read_text(encoding="utf-8")
        assert "SET LOCAL search_path TO ssks, public;" in sql


