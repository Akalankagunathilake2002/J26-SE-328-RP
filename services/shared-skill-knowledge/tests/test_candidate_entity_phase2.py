import asyncio
from datetime import datetime, timedelta, timezone
import uuid

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidates import CandidateEntity
from app.models.core import Role, Skill
from tests.conftest import ADMIN_UUID, HR_UUID, TestingSessionLocal, test_engine


async def _seed_taxonomy_fixtures():
    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Skill(
                    skill_id="SK-000001",
                    preferred_name="Python",
                    skill_type="PROGRAMMING_LANGUAGE",
                    skill_nature="TECHNICAL",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-000002",
                    preferred_name="JavaScript",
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
                    preferred_name="Backend Developer",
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
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-000002",
                    alias_text="JS",
                    normalized_alias="js",
                    verification_status="VERIFIED",
                ),
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-000099",
                    alias_text="RetiredAlias",
                    normalized_alias="retiredalias",
                    verification_status="VERIFIED",
                ),
                RoleAlias(
                    alias_id=uuid.uuid4(),
                    role_id="RL-000001",
                    alias_text="Backend Eng",
                    normalized_alias="backend eng",
                    verification_status="VERIFIED",
                ),
            ]
        )
        await session.commit()


# --- Submission tests ---


@pytest.mark.anyio
async def test_phase2_valid_skill_and_role_submission_with_full_metadata(
    client: AsyncClient, service_headers, hr_headers
):
    res_skill = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "  LangGraph  ",
            "description": "Stateful multi-actor LLM workflow library",
            "proposed_skill_type": "SOFTWARE_OR_TOOL",
            "proposed_skill_nature": "TECHNICAL",
            "proposed_domain_ids": ["DOM-IT", "DOM-IT"],
            "source_component": "C01",
            "source_reference": "topjobs:TJ-1001",
            "submission_context": "Seen in 8 AI engineering ads",
            "normalization_context": {
                "status": "SUGGESTED",
                "matching_method": "FUZZY_SUGGESTION",
                "suggestions": [
                    {"canonical_id": "SK-001445", "preferred_name": "LangChain", "score": 0.84}
                ],
            },
            "submission_method": "LLM_PROPOSAL",
            "confidence_score": 0.92,
            "model_name": "c01-ner-v2",
            "evidence_reference": "job_market:TJ-1001",
        },
    )
    assert res_skill.status_code == 201, res_skill.text
    skill_data = res_skill.json()
    assert skill_data["submitted_name"] == "LangGraph"
    assert skill_data["normalized_name"] == "langgraph"
    assert skill_data["proposed_domain_ids"] == ["DOM-IT"]
    assert skill_data["review_status"] == "PENDING"
    assert skill_data["resolution_outcome"] is None
    assert skill_data["canonical_id"] is None
    assert skill_data["matched_entity_id"] is None
    assert skill_data["submission_count"] == 1
    assert skill_data["submitted_by"] is None
    assert skill_data["normalization_context"]["status"] == "SUGGESTED"
    assert len(skill_data["submissions"]) == 1
    sub = skill_data["submissions"][0]
    assert sub["source_component"] == "C01"
    assert sub["submission_method"] == "LLM_PROPOSAL"
    assert sub["confidence_score"] == 0.92
    assert sub["model_name"] == "c01-ner-v2"

    # Human submission without source_component defaults to ADMIN_UI and records submitted_by.
    res_role = await client.post(
        "/ssks/candidates/entities",
        headers=hr_headers,
        json={
            "entity_type": "ROLE",
            "submitted_name": "AI Platform Engineer",
            "proposed_domain_ids": ["DOM-IT"],
        },
    )
    assert res_role.status_code == 201, res_role.text
    role_data = res_role.json()
    assert role_data["entity_type"] == "ROLE"
    assert role_data["source_component"] == "ADMIN_UI"
    assert role_data["submitted_by"] == str(HR_UUID)
    assert role_data["submissions"][0]["submission_method"] == "MANUAL"

    # Service submission without source_component is rejected with 422.
    missing_src = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "MLOps Architect"},
    )
    assert missing_src.status_code == 422


@pytest.mark.parametrize(
    "valid_name",
    [
        ".NET",
        "Node.js",
        "ASP.NET",
        "C++",
        "C#",
        "CI/CD",
        "R&D",
        "Human Resources Information System Analyst",
        "Senior Cloud Solutions Architect",
    ],
)
@pytest.mark.anyio
async def test_phase2_valid_technical_and_multiword_names_accepted(
    client: AsyncClient, service_headers, valid_name: str
):
    entity_type = "ROLE" if "Architect" in valid_name or "Analyst" in valid_name else "SKILL"
    payload = {
        "entity_type": entity_type,
        "submitted_name": valid_name,
        "source_component": "C01",
    }
    if entity_type == "SKILL":
        payload["proposed_skill_type"] = "SOFTWARE_OR_TOOL"
    res = await client.post("/ssks/candidates/entities", headers=service_headers, json=payload)
    assert res.status_code == 201, f"{valid_name}: {res.text}"
    assert res.json()["submitted_name"] == valid_name


@pytest.mark.parametrize(
    "invalid_name",
    [
        "",
        "   ",
        "Python\nFastAPI",
        "Python\r\nSQL",
        "Python\tDjango",
        "Must have strong Python experience.",
        "Looking for a backend developer?",
        "Great communication skills!",
        "Python; Django; PostgreSQL",
        "Know Python. Also know PostgreSQL",
        "This candidate description has way too many words to ever be a valid canonical skill name",
        "...",
    ],
)
@pytest.mark.anyio
async def test_phase2_invalid_names_control_chars_and_prose_rejected(
    client: AsyncClient, service_headers, invalid_name: str
):
    res = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": invalid_name,
            "proposed_skill_type": "OTHER_SKILL",
            "source_component": "C01",
        },
    )
    assert res.status_code == 422


@pytest.mark.anyio
async def test_phase2_validation_bounds_and_invalid_metadata(client: AsyncClient, service_headers):
    # ROLE with skill-only fields
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "ROLE",
                "submitted_name": "Platform Engineer",
                "proposed_skill_type": "SOFTWARE_OR_TOOL",
                "source_component": "C01",
            },
        )
    ).status_code == 422

    # Invalid source_component length (> 50)
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "Polars",
                "source_component": "x" * 51,
            },
        )
    ).status_code == 422

    # Invalid source_reference length (> 255)
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "Polars",
                "source_component": "C01",
                "source_reference": "r" * 256,
            },
        )
    ).status_code == 422

    # Invalid confidence scores
    for bad_score in (-0.1, 1.1):
        assert (
            await client.post(
                "/ssks/candidates/entities",
                headers=service_headers,
                json={
                    "entity_type": "SKILL",
                    "submitted_name": "Polars",
                    "source_component": "C01",
                    "confidence_score": bad_score,
                },
            )
        ).status_code == 422

    # Invalid submission method
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "Polars",
                "source_component": "C01",
                "submission_method": "AUTO_MAGIC",
            },
        )
    ).status_code == 422

    # MATCHED normalization_context is invalid for candidate submission
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "Polars",
                "source_component": "C01",
                "normalization_context": {"status": "MATCHED", "matching_method": None, "suggestions": []},
            },
        )
    ).status_code == 422

    # Invalid domain ID format
    assert (
        await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "Polars",
                "source_component": "C01",
                "proposed_domain_ids": ["INVALID_DOM"],
            },
        )
    ).status_code == 422


# --- Duplicate handling tests ---


@pytest.mark.anyio
async def test_phase2_duplicate_canonical_alias_and_retired_handling(
    client: AsyncClient, service_headers
):
    await _seed_taxonomy_fixtures()

    # Active canonical conflict
    r_canon = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "  python ", "source_component": "C01"},
    )
    assert r_canon.status_code == 409
    assert r_canon.json()["error_code"] == "CANONICAL_ENTITY_EXISTS"
    assert r_canon.json()["canonical_id"] == "SK-000001"

    # Verified alias on active canonical conflict
    r_alias = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "backend eng", "source_component": "C02"},
    )
    assert r_alias.status_code == 409
    assert r_alias.json()["error_code"] == "VERIFIED_ALIAS_EXISTS"
    assert r_alias.json()["canonical_id"] == "RL-000001"

    # Retired canonical skill must NOT block submission, and is recorded as review context
    r_retired_skill = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "LegacyCobol", "source_component": "C01"},
    )
    assert r_retired_skill.status_code == 201, r_retired_skill.text
    retired_ctx = r_retired_skill.json()["normalization_context"]["retired_canonical_match"]
    assert retired_ctx["canonical_id"] == "SK-000099"
    assert retired_ctx["status"] == "RETIRED"

    # Verified alias on retired canonical skill also must NOT block submission
    r_retired_alias = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "RetiredAlias", "source_component": "C02"},
    )
    assert r_retired_alias.status_code == 201


@pytest.mark.anyio
async def test_phase2_pending_duplicate_reuse_provenance_and_retry_idempotency(
    client: AsyncClient, service_headers, admin_headers
):
    # 1. C01 submits
    r1 = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "DuckDB",
            "source_component": "C01",
            "source_reference": "topjobs:TJ-501",
            "submission_context": "Found in 3 data engineering ads",
        },
    )
    assert r1.status_code == 201
    cand_id = r1.json()["candidate_entity_id"]

    # 2. C02 submits same normalized name -> 409 with existing candidate_entity_id + provenance appended
    r2 = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "  duckdb ",
            "source_component": "C02",
            "source_reference": "cv:STU-22",
            "submission_context": "Found in student CV project",
        },
    )
    assert r2.status_code == 409
    b2 = r2.json()
    assert b2["error_code"] == "PENDING_CANDIDATE_EXISTS"
    assert b2["candidate_entity_id"] == cand_id
    assert b2["submission_count"] == 2
    assert b2["provenance_recorded"] is True

    # 3. Exact retry from C02 -> 409, idempotent (no new submission row, count stays 2)
    r3 = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={
            "entity_type": "SKILL",
            "submitted_name": "duckdb",
            "source_component": "C02",
            "source_reference": "cv:STU-22",
            "submission_context": "Found in student CV project",
        },
    )
    assert r3.status_code == 409
    b3 = r3.json()
    assert b3["candidate_entity_id"] == cand_id
    assert b3["submission_count"] == 2
    assert b3["provenance_recorded"] is False

    # Admin detail shows both C01 and C02 provenance rows
    detail = await client.get(f"/ssks/candidates/entities/{cand_id}", headers=admin_headers)
    assert detail.status_code == 200
    d_json = detail.json()
    assert d_json["submission_count"] == 2
    assert [s["source_component"] for s in d_json["submissions"]] == ["C01", "C02"]
    assert [s["source_reference"] for s in d_json["submissions"]] == ["topjobs:TJ-501", "cv:STU-22"]


@pytest.mark.anyio
async def test_phase2_rejected_resubmission_and_approved_mapped_without_alias_conflict(
    client: AsyncClient, service_headers, admin_headers
):
    await _seed_taxonomy_fixtures()

    # 1. Submit and reject a candidate, then resubmit -> creates new PENDING record while preserving rejected one
    r_sub = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "htmx", "source_component": "C01"},
    )
    assert r_sub.status_code == 201
    rej_id = r_sub.json()["candidate_entity_id"]

    r_rej = await client.patch(
        f"/ssks/candidates/entities/{rej_id}/review",
        headers=admin_headers,
        json={"action": "REJECT", "review_note": "Insufficient market demand initially"},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["review_status"] == "REJECTED"

    r_resub = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "HTMX", "source_component": "C02"},
    )
    assert r_resub.status_code == 201
    new_id = r_resub.json()["candidate_entity_id"]
    assert new_id != rej_id

    # 2. Approved candidate mapped without alias blocks duplicate resubmission
    mapped_id = uuid.uuid4()
    async with TestingSessionLocal() as session:
        session.add(
            CandidateEntity(
                candidate_entity_id=mapped_id,
                entity_type="SKILL",
                submitted_name="ECMAScript",
                normalized_name="ecmascript",
                review_status="APPROVED",
                resolution_outcome="MAPPED_EXISTING",
                matched_entity_id="SK-000002",
                resolved_name="JavaScript",
                source_component="C01",
                reviewed_by=ADMIN_UUID,
                reviewed_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()

    r_mapped_dup = await client.post(
        "/ssks/candidates/entities",
        headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "ecmascript", "source_component": "C02"},
    )
    assert r_mapped_dup.status_code == 409
    assert r_mapped_dup.json()["error_code"] == "APPROVED_CANDIDATE_EXISTS"
    assert r_mapped_dup.json()["canonical_id"] == "SK-000002"
    assert r_mapped_dup.json()["candidate_entity_id"] == str(mapped_id)


@pytest.mark.anyio
async def test_phase2_concurrent_pending_submissions_create_single_record(
    client: AsyncClient, service_headers, admin_headers
):
    payloads = [
        {
            "entity_type": "SKILL",
            "submitted_name": "PyTorch Lightning",
            "source_component": f"C0{i}",
            "source_reference": f"ref-{i}",
        }
        for i in range(1, 6)
    ]
    responses = await asyncio.gather(
        *(client.post("/ssks/candidates/entities", headers=service_headers, json=p) for p in payloads)
    )
    created = [r for r in responses if r.status_code == 201]
    conflicts = [r for r in responses if r.status_code == 409]
    assert len(created) == 1
    assert len(conflicts) == 4
    cand_id = created[0].json()["candidate_entity_id"]
    for c in conflicts:
        assert c.json()["candidate_entity_id"] == cand_id
        assert c.json()["error_code"] == "PENDING_CANDIDATE_EXISTS"

    listing = await client.get("/ssks/candidates/entities", headers=admin_headers)
    assert len(listing.json()) == 1


# --- Retrieval & filtering tests ---


@pytest.mark.anyio
async def test_phase2_retrieval_filters_pagination_rbac_and_service_isolation(
    client: AsyncClient, service_headers, admin_headers, user_headers
):
    await _seed_taxonomy_fixtures()

    now = datetime.now(timezone.utc)
    id_pending = uuid.uuid4()
    id_approved = uuid.uuid4()
    id_rejected = uuid.uuid4()

    async with TestingSessionLocal() as session:
        session.add_all(
            [
                CandidateEntity(
                    candidate_entity_id=id_pending,
                    entity_type="SKILL",
                    submitted_name="Zig",
                    normalized_name="zig",
                    source_component="C01",
                    source_reference="tj-1",
                    review_status="PENDING",
                    created_at=now - timedelta(hours=3),
                    updated_at=now - timedelta(hours=3),
                ),
                CandidateEntity(
                    candidate_entity_id=id_approved,
                    entity_type="SKILL",
                    submitted_name="Py3",
                    normalized_name="py3",
                    source_component="C02",
                    source_reference="cv-2",
                    review_status="APPROVED",
                    resolution_outcome="MAPPED_EXISTING",
                    matched_entity_id="SK-000001",
                    resolved_name="Python",
                    review_note="Private admin audit note",
                    reviewed_by=ADMIN_UUID,
                    reviewed_at=now - timedelta(hours=1),
                    created_at=now - timedelta(hours=2),
                    updated_at=now - timedelta(hours=1),
                ),
                CandidateEntity(
                    candidate_entity_id=id_rejected,
                    entity_type="ROLE",
                    submitted_name="Rockstar Ninja",
                    normalized_name="rockstar ninja",
                    source_component="C01",
                    source_reference="tj-3",
                    review_status="REJECTED",
                    resolution_outcome="REJECTED",
                    review_note="Not an industry role",
                    reviewed_by=ADMIN_UUID,
                    reviewed_at=now - timedelta(hours=5),
                    created_at=now - timedelta(hours=6),
                    updated_at=now - timedelta(hours=5),
                ),
            ]
        )
        await session.commit()

    # End-user JWT is rejected with 403 on all candidate retrieval endpoints
    assert (await client.get("/ssks/candidates/entities", headers=user_headers)).status_code == 403
    assert (await client.get(f"/ssks/candidates/entities/{id_approved}", headers=user_headers)).status_code == 403
    assert (
        await client.post(
            "/ssks/candidates/entities/status",
            headers=user_headers,
            json={"candidate_entity_ids": [str(id_approved)]},
        )
    ).status_code == 403

    # Missing candidate returns 404
    assert (await client.get(f"/ssks/candidates/entities/{uuid.uuid4()}", headers=admin_headers)).status_code == 404

    # Admin detail includes private audit fields + canonical_preferred_name
    admin_detail = await client.get(f"/ssks/candidates/entities/{id_approved}", headers=admin_headers)
    assert admin_detail.status_code == 200
    a_json = admin_detail.json()
    assert a_json["reviewed_by"] == str(ADMIN_UUID)
    assert a_json["review_note"] == "Private admin audit note"
    assert a_json["canonical_preferred_name"] == "Python"
    assert a_json["canonical_id"] == "SK-000001"

    # Service-key detail returns minimal reconciliation response without private fields
    svc_detail = await client.get(f"/ssks/candidates/entities/{id_approved}", headers=service_headers)
    assert svc_detail.status_code == 200
    s_json = svc_detail.json()
    assert s_json["canonical_id"] == "SK-000001"
    assert s_json["canonical_preferred_name"] == "Python"
    assert s_json["resolution_outcome"] == "MAPPED_EXISTING"
    for forbidden in ("reviewed_by", "review_note", "submissions", "submitted_by", "source_reference", "submission_context"):
        assert forbidden not in s_json

    # Filters: resolution_outcome, source_component, search, reviewed_after, pagination
    f_outcome = await client.get(
        "/ssks/candidates/entities?resolution_outcome=MAPPED_EXISTING", headers=admin_headers
    )
    assert [x["candidate_entity_id"] for x in f_outcome.json()] == [str(id_approved)]

    f_source = await client.get("/ssks/candidates/entities?source_component=C01", headers=admin_headers)
    assert [x["candidate_entity_id"] for x in f_source.json()] == [str(id_pending), str(id_rejected)]

    f_search = await client.get("/ssks/candidates/entities?search=SK-000001", headers=admin_headers)
    assert [x["candidate_entity_id"] for x in f_search.json()] == [str(id_approved)]

    after_ts = (now - timedelta(hours=2)).isoformat()
    f_after = await client.get(
        "/ssks/candidates/entities", params={"reviewed_after": after_ts}, headers=service_headers
    )
    assert [x["candidate_entity_id"] for x in f_after.json()] == [str(id_approved)]

    # Pagination preserves created_at DESC ordering
    p1 = (await client.get("/ssks/candidates/entities?limit=2&offset=0", headers=admin_headers)).json()
    p2 = (await client.get("/ssks/candidates/entities?limit=2&offset=2", headers=admin_headers)).json()
    assert [x["candidate_entity_id"] for x in p1] == [str(id_approved), str(id_pending)]
    assert [x["candidate_entity_id"] for x in p2] == [str(id_rejected)]


# --- Batch status lookup tests ---


@pytest.mark.anyio
async def test_phase2_batch_status_lookup_cases_limits_and_no_n_plus_one(
    client: AsyncClient, service_headers
):
    await _seed_taxonomy_fixtures()

    ids: list[uuid.UUID] = []
    now = datetime.now(timezone.utc)
    async with TestingSessionLocal() as session:
        c_pend = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="Rust",
            normalized_name="rust",
            review_status="PENDING",
            created_at=now,
            updated_at=now,
        )
        c_appr = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="PyLang",
            normalized_name="pylang",
            review_status="APPROVED",
            resolution_outcome="NEW_CANONICAL",
            matched_entity_id="SK-000001",
            resolved_name="Python",
            created_at=now,
            updated_at=now,
            reviewed_at=now,
            reviewed_by=ADMIN_UUID,
        )
        c_rej = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="ROLE",
            submitted_name="Guru",
            normalized_name="guru",
            review_status="REJECTED",
            resolution_outcome="REJECTED",
            created_at=now,
            updated_at=now,
            reviewed_at=now,
            reviewed_by=ADMIN_UUID,
        )
        session.add_all([c_pend, c_appr, c_rej])
        ids = [c_pend.candidate_entity_id, c_appr.candidate_entity_id, c_rej.candidate_entity_id]
        for idx in range(47):
            extra = CandidateEntity(
                candidate_entity_id=uuid.uuid4(),
                entity_type="SKILL",
                submitted_name=f"BatchSkill{idx}",
                normalized_name=f"batchskill{idx}",
                review_status="APPROVED",
                resolution_outcome="MAPPED_EXISTING",
                matched_entity_id="SK-000002",
                resolved_name="JavaScript",
                created_at=now,
                updated_at=now,
                reviewed_at=now,
            )
            session.add(extra)
            ids.append(extra.candidate_entity_id)
        await session.commit()

    # 1. Single candidate
    r_one = await client.post(
        "/ssks/candidates/entities/status",
        headers=service_headers,
        json={"candidate_entity_ids": [str(ids[0])]},
    )
    assert r_one.status_code == 200
    assert len(r_one.json()["results"]) == 1
    assert r_one.json()["not_found_ids"] == []

    # 2. Mixed + duplicate + missing IDs preserve deterministic ordering
    missing_id = str(uuid.uuid4())
    r_mix = await client.post(
        "/ssks/candidates/entities/status",
        headers=service_headers,
        json={
            "candidate_entity_ids": [
                str(ids[2]),
                str(ids[1]),
                missing_id,
                str(ids[0]),
                str(ids[1]),
                missing_id,
            ]
        },
    )
    assert r_mix.status_code == 200
    mix_data = r_mix.json()
    assert [x["candidate_entity_id"] for x in mix_data["results"]] == [
        str(ids[2]),
        str(ids[1]),
        str(ids[0]),
        str(ids[1]),
    ]
    assert mix_data["results"][0]["resolution_outcome"] == "REJECTED"
    assert mix_data["results"][1]["canonical_id"] == "SK-000001"
    assert mix_data["results"][1]["canonical_preferred_name"] == "Python"
    assert mix_data["results"][2]["review_status"] == "PENDING"
    assert mix_data["not_found_ids"] == [missing_id]

    # 3. 500 IDs allowed; 501 rejected with 422
    max_500 = [str(ids[i % len(ids)]) for i in range(500)]
    r_500 = await client.post(
        "/ssks/candidates/entities/status",
        headers=service_headers,
        json={"candidate_entity_ids": max_500},
    )
    assert r_500.status_code == 200
    assert len(r_500.json()["results"]) == 500

    r_501 = await client.post(
        "/ssks/candidates/entities/status",
        headers=service_headers,
        json={"candidate_entity_ids": max_500 + [str(ids[0])]},
    )
    assert r_501.status_code == 422

    # 4. Verify no N+1 SQL queries for 50 distinct candidates
    select_statements: list[str] = []

    def _count_selects(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            select_statements.append(statement)

    sa.event.listen(test_engine.sync_engine, "before_cursor_execute", _count_selects)
    try:
        r_batch = await client.post(
            "/ssks/candidates/entities/status",
            headers=service_headers,
            json={"candidate_entity_ids": [str(x) for x in ids]},
        )
        assert r_batch.status_code == 200
        assert len(r_batch.json()["results"]) == 50
    finally:
        sa.event.remove(test_engine.sync_engine, "before_cursor_execute", _count_selects)

    # 1 query for candidate_entities + 1 query for skills (0 for roles since none matched) = 2 SELECTs
    assert len(select_statements) <= 3, f"Expected <=3 SELECT queries, saw {len(select_statements)}: {select_statements}"


@pytest.mark.anyio
async def test_phase4_1_legacy_pre_004_schema_read_compatibility_and_write_503(
    client: AsyncClient, admin_headers, service_headers, user_headers
):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.db.session import get_session
    from app.main import app as ssks_app
    from tests.conftest import override_get_session

    legacy_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    legacy_session_factory = async_sessionmaker(legacy_engine, expire_on_commit=False)

    async def _legacy_get_session():
        async with legacy_session_factory() as s:
            yield s

    pending_id = uuid.uuid4()
    approved_id = uuid.uuid4()
    now_iso = datetime.now(timezone.utc).isoformat()

    async with legacy_engine.begin() as conn:
        await conn.execute(
            sa.text(
                """
                CREATE TABLE skills (
                    skill_id VARCHAR(50) PRIMARY KEY,
                    preferred_name VARCHAR(255) NOT NULL,
                    skill_type VARCHAR(100) NOT NULL,
                    skill_nature VARCHAR(50),
                    description TEXT,
                    status VARCHAR(50) NOT NULL,
                    created_at DATETIME,
                    updated_at DATETIME,
                    retired_at DATETIME
                )
                """
            )
        )
        await conn.execute(
            sa.text(
                """
                CREATE TABLE roles (
                    role_id VARCHAR(50) PRIMARY KEY,
                    preferred_name VARCHAR(255) NOT NULL,
                    description TEXT,
                    status VARCHAR(50) NOT NULL,
                    created_at DATETIME,
                    updated_at DATETIME,
                    retired_at DATETIME
                )
                """
            )
        )
        await conn.execute(
            sa.text(
                """
                CREATE TABLE candidate_entities (
                    candidate_entity_id CHAR(32) PRIMARY KEY,
                    entity_type VARCHAR(20) NOT NULL,
                    submitted_name VARCHAR(255) NOT NULL,
                    normalized_name VARCHAR(255) NOT NULL,
                    description TEXT,
                    proposed_skill_type VARCHAR(100),
                    proposed_skill_nature VARCHAR(50),
                    source_component VARCHAR(50),
                    source_reference VARCHAR(255),
                    review_status VARCHAR(50) NOT NULL,
                    review_note TEXT,
                    matched_entity_id VARCHAR(50),
                    created_at DATETIME NOT NULL,
                    reviewed_at DATETIME,
                    reviewed_by CHAR(32)
                )
                """
            )
        )
        await conn.execute(
            sa.text(
                "INSERT INTO skills (skill_id, preferred_name, skill_type, status) VALUES ('SK-000001', 'Python', 'PROGRAMMING_LANGUAGE', 'ACTIVE')"
            )
        )

    ssks_app.dependency_overrides[get_session] = _legacy_get_session
    try:
        # Empty legacy table returns 200 [] instead of 500 ProgrammingError
        res_empty = await client.get(
            "/ssks/candidates/entities?limit=25&offset=0&review_status=PENDING",
            headers=admin_headers,
        )
        assert res_empty.status_code == 200
        assert res_empty.json() == []

        # Seed 1 PENDING and 1 APPROVED row with only the 15 legacy columns
        async with legacy_engine.begin() as conn:
            await conn.execute(
                sa.text(
                    """
                    INSERT INTO candidate_entities (
                        candidate_entity_id, entity_type, submitted_name, normalized_name,
                        source_component, source_reference, review_status, created_at
                    ) VALUES (
                        :cid, 'SKILL', 'Polars', 'polars', 'C01', 'tj-legacy', 'PENDING', :now
                    )
                    """
                ),
                {"cid": pending_id.hex, "now": now_iso},
            )
            await conn.execute(
                sa.text(
                    """
                    INSERT INTO candidate_entities (
                        candidate_entity_id, entity_type, submitted_name, normalized_name,
                        source_component, review_status, review_note, matched_entity_id, created_at, reviewed_at
                    ) VALUES (
                        :cid, 'SKILL', 'Python3', 'python3', 'C02', 'APPROVED', 'Legacy approved', 'SK-000001', :now, :now
                    )
                    """
                ),
                {"cid": approved_id.hex, "now": now_iso},
            )

        res_pending = await client.get(
            "/ssks/candidates/entities?limit=25&offset=0&review_status=PENDING",
            headers=admin_headers,
        )
        assert res_pending.status_code == 200
        pending_rows = res_pending.json()
        assert len(pending_rows) == 1
        assert pending_rows[0]["candidate_entity_id"] == str(pending_id)
        assert pending_rows[0]["submitted_name"] == "Polars"
        assert pending_rows[0]["proposed_domain_ids"] == []
        assert pending_rows[0]["submissions"] == []
        assert pending_rows[0]["submission_count"] == 1
        assert pending_rows[0]["resolution_outcome"] is None

        res_approved = await client.get(
            "/ssks/candidates/entities?review_status=APPROVED",
            headers=admin_headers,
        )
        assert res_approved.status_code == 200
        approved_rows = res_approved.json()
        assert len(approved_rows) == 1
        assert approved_rows[0]["canonical_id"] == "SK-000001"
        assert approved_rows[0]["canonical_preferred_name"] == "Python"

        # Filtering by resolution_outcome on legacy schema returns 200 [] cleanly
        res_outcome = await client.get(
            "/ssks/candidates/entities?resolution_outcome=NEW_CANONICAL",
            headers=admin_headers,
        )
        assert res_outcome.status_code == 200
        assert res_outcome.json() == []

        # Single-item detail + service read + batch status all return 200
        res_detail = await client.get(f"/ssks/candidates/entities/{pending_id}", headers=admin_headers)
        assert res_detail.status_code == 200
        assert res_detail.json()["submitted_name"] == "Polars"

        res_svc = await client.get(f"/ssks/candidates/entities/{approved_id}", headers=service_headers)
        assert res_svc.status_code == 200
        assert res_svc.json()["canonical_preferred_name"] == "Python"

        res_batch = await client.post(
            "/ssks/candidates/entities/status",
            headers=service_headers,
            json={"candidate_entity_ids": [str(pending_id), str(approved_id)]},
        )
        assert res_batch.status_code == 200
        assert len(res_batch.json()["results"]) == 2

        # RBAC still enforced
        assert (await client.get("/ssks/candidates/entities")).status_code == 401
        assert (await client.get("/ssks/candidates/entities", headers=user_headers)).status_code == 403

        # Writes fail cleanly with 503 instead of 500 ProgrammingError on unmigrated schema
        res_create = await client.post(
            "/ssks/candidates/entities",
            headers=service_headers,
            json={
                "entity_type": "SKILL",
                "submitted_name": "DuckDB",
                "source_component": "C01",
            },
        )
        assert res_create.status_code == 503

        res_review = await client.patch(
            f"/ssks/candidates/entities/{pending_id}/review",
            headers=admin_headers,
            json={"action": "REJECT", "review_note": "Wait for migration"},
        )
        assert res_review.status_code == 503
    finally:
        ssks_app.dependency_overrides[get_session] = override_get_session
        await legacy_engine.dispose()
