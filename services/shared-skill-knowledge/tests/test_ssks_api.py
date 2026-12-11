import uuid
import pytest
import sqlalchemy as sa
from app.models.core import Skill, Domain
from app.models.relationships import SkillDomain, SkillRelationship
from tests.conftest import TestingSessionLocal


@pytest.mark.anyio
async def test_invalid_skill_type(client, admin_headers):
    res = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={
            "skill_id": "SK-001",
            "preferred_name": "Test",
            "skill_type": "INVALID_TYPE",
        },
    )
    assert res.status_code == 422


@pytest.mark.anyio
async def test_invalid_self_reference(setup_db):
    async with TestingSessionLocal() as session:
        skill = Skill(skill_id="SK-1", preferred_name="S1", skill_type="KNOWLEDGE")
        session.add(skill)
        await session.commit()

        rel = SkillRelationship(
            relationship_id=uuid.uuid4(),
            source_skill_id="SK-1",
            target_skill_id="SK-1",
            relationship_type="RELATED_TO",
        )
        session.add(rel)
        try:
            await session.commit()
            assert False, "Should have raised IntegrityError for self-reference"
        except sa.exc.IntegrityError:
            await session.rollback()


@pytest.mark.anyio
async def test_crud_domains(client, admin_headers, user_headers):
    res = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={
            "domain_id": "DOM-1",
            "name": "Information Technology",
            "code": "IT",
            "description": "Information Technology Domain",
        },
    )
    assert res.status_code == 201
    assert res.json()["domain_id"] == "DOM-1"

    res = await client.get("/ssks/domains/", headers=user_headers)
    assert res.status_code == 200
    assert len(res.json()) == 1


async def _seed_domains():
    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Domain(domain_id="DOM-IT", name="Information Technology", code="IT"),
                Domain(domain_id="DOM-HR", name="Human Resources", code="HR"),
                Domain(domain_id="DOM-BUS", name="Business", code="BUS"),
            ]
        )
        await session.commit()


def _skill(skill_id="SK-1", domain_ids=None, **extra):
    payload = {
        "skill_id": skill_id,
        "preferred_name": f"Skill {skill_id}",
        "skill_type": "KNOWLEDGE",
        **extra,
    }
    if domain_ids is not None:
        payload["domain_ids"] = domain_ids
    elif payload.get("status", "ACTIVE") == "ACTIVE":
        payload["domain_ids"] = ["DOM-IT"]
    return payload


@pytest.mark.anyio
async def test_domain_duplicates_and_required_fields(client, admin_headers, user_headers):
    await _seed_domains()
    before = (await client.get("/ssks/domains/", headers=user_headers)).json()
    assert [d["domain_id"] for d in before] == ["DOM-BUS", "DOM-HR", "DOM-IT"]

    dup_id = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={"domain_id": "DOM-IT", "name": "X", "code": "X1", "description": "Duplicate domain id check"},
    )
    assert dup_id.status_code == 409
    dup_code = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={"domain_id": "DOM-X", "name": "X", "code": "IT", "description": "Duplicate domain code check"},
    )
    assert dup_code.status_code == 409
    missing = await client.post(
        "/ssks/domains/", headers=admin_headers, json={"domain_id": "DOM-X", "name": "X"}
    )
    assert missing.status_code == 422
    blank = await client.post(
        "/ssks/domains/", headers=admin_headers, json={"domain_id": "DOM-X", "name": "  ", "code": "X"}
    )
    assert blank.status_code == 422

    assert (await client.get("/ssks/domains/", headers=user_headers)).json() == before


@pytest.mark.anyio
async def test_skill_create_get_and_errors(client, admin_headers, user_headers):
    await _seed_domains()
    res = await client.post(
        "/ssks/skills/", headers=admin_headers, json=_skill("SK-1", skill_nature="TECHNICAL")
    )
    assert res.status_code == 201
    assert res.json()["skill_nature"] == "TECHNICAL"
    assert res.json()["status"] == "ACTIVE"

    got = await client.get("/ssks/skills/SK-1", headers=user_headers)
    assert got.status_code == 200
    assert got.json()["skill_id"] == "SK-1"

    assert (await client.get("/ssks/skills/NOPE", headers=user_headers)).status_code == 404
    assert (await client.post("/ssks/skills/", headers=admin_headers, json=_skill("SK-1"))).status_code == 409
    assert (
        await client.post("/ssks/skills/", headers=admin_headers, json=_skill("SK-2", skill_nature="BAD"))
    ).status_code == 422
    assert (await client.post("/ssks/skills/", headers=admin_headers, json={"skill_id": "SK-3"})).status_code == 422
    assert (
        await client.post("/ssks/skills/", headers=admin_headers, json=_skill("SK-4", skill_nature=None))
    ).status_code == 201


@pytest.mark.anyio
@pytest.mark.parametrize(
    "skill_type",
    [
        "PROGRAMMING_LANGUAGE",
        "PROGRAMMING_SKILL",
        "PROGRAMMING_PARADIGM",
        "SOFTWARE_OR_TOOL",
        "KNOWLEDGE",
        "OTHER_SKILL",
    ],
)
async def test_skill_type_allowed_values(client, admin_headers, skill_type):
    await _seed_domains()
    res = await client.post("/ssks/skills/", headers=admin_headers, json=_skill("SK-T", skill_type=skill_type))
    assert res.status_code == 201


@pytest.mark.anyio
async def test_skill_pagination_and_filters(client, admin_headers, user_headers):
    await _seed_domains()
    await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json=_skill("SK-1", skill_type="KNOWLEDGE", skill_nature="TECHNICAL", domain_ids=["DOM-BUS"]),
    )
    await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json=_skill("SK-2", skill_type="PROGRAMMING_LANGUAGE", skill_nature="TECHNICAL", domain_ids=["DOM-IT"]),
    )
    await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json=_skill("SK-3", skill_type="KNOWLEDGE", skill_nature="BEHAVIOURAL", status="INACTIVE"),
    )

    ids = lambda r: [s["skill_id"] for s in r.json()]
    assert ids(await client.get("/ssks/skills/", headers=user_headers)) == ["SK-1", "SK-2", "SK-3"]
    assert ids(await client.get("/ssks/skills/?limit=2", headers=user_headers)) == ["SK-1", "SK-2"]
    assert ids(await client.get("/ssks/skills/?limit=2&offset=2", headers=user_headers)) == ["SK-3"]
    assert ids(await client.get("/ssks/skills/?status=INACTIVE", headers=user_headers)) == ["SK-3"]
    assert ids(await client.get("/ssks/skills/?skill_type=KNOWLEDGE", headers=user_headers)) == ["SK-1", "SK-3"]
    assert ids(await client.get("/ssks/skills/?skill_nature=BEHAVIOURAL", headers=user_headers)) == ["SK-3"]
    assert ids(await client.get("/ssks/skills/?domain_id=DOM-IT", headers=user_headers)) == ["SK-2"]
    assert (await client.get("/ssks/skills/?skill_type=BAD", headers=user_headers)).status_code == 422
    assert (await client.get("/ssks/skills/?limit=0", headers=user_headers)).status_code == 422
    assert (await client.get("/ssks/skills/?offset=-1", headers=user_headers)).status_code == 422


@pytest.mark.anyio
async def test_role_crud_pagination_and_filters(client, admin_headers, user_headers):
    await _seed_domains()
    for rid, status, dom in [("RL-1", "ACTIVE", None), ("RL-2", "ACTIVE", "DOM-HR"), ("RL-3", "INACTIVE", None)]:
        res = await client.post(
            "/ssks/roles/",
            headers=admin_headers,
            json={"role_id": rid, "preferred_name": rid, "status": status, **({"domain_id": dom} if dom else {})},
        )
        assert res.status_code == 201

    ids = lambda r: [x["role_id"] for x in r.json()]
    assert (await client.get("/ssks/roles/RL-1", headers=user_headers)).json()["role_id"] == "RL-1"
    assert (await client.get("/ssks/roles/NOPE", headers=user_headers)).status_code == 404
    assert (
        await client.post("/ssks/roles/", headers=admin_headers, json={"role_id": "RL-1", "preferred_name": "Dup"})
    ).status_code == 409
    assert (await client.post("/ssks/roles/", headers=admin_headers, json={"role_id": "RL-9"})).status_code == 422
    assert ids(await client.get("/ssks/roles/?limit=2&offset=1", headers=user_headers)) == ["RL-2", "RL-3"]
    assert ids(await client.get("/ssks/roles/?status=INACTIVE", headers=user_headers)) == ["RL-3"]
    assert ids(await client.get("/ssks/roles/?domain_id=DOM-HR", headers=user_headers)) == ["RL-2"]


@pytest.mark.anyio
async def test_repository_rolls_back_on_conflict(setup_db):
    from app.repositories.core import ConflictError, SkillRepository
    from app.schemas.core import SkillCreate

    await _seed_domains()
    async with TestingSessionLocal() as session:
        repo = SkillRepository(session)
        await repo.create(SkillCreate(**_skill("SK-1")))
        with pytest.raises(ConflictError):
            await repo.create(SkillCreate(**_skill("SK-1")))
        await repo.create(SkillCreate(**_skill("SK-2")))
        assert len(await repo.get_all()) == 2


@pytest.mark.anyio
async def test_auto_generated_ids_and_search(client, admin_headers, user_headers):
    res_dom = await client.post(
        "/ssks/domains/",
        headers=admin_headers,
        json={"name": "Artificial Intelligence", "code": "AI", "description": "AI and ML Domain"},
    )
    assert res_dom.status_code == 201
    assert res_dom.json()["domain_id"] == "DOM-AI"

    res_skill1 = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "Deep Learning", "skill_type": "KNOWLEDGE", "skill_nature": "TECHNICAL", "domain_ids": ["DOM-AI"]},
    )
    assert res_skill1.status_code == 201
    skill1_data = res_skill1.json()
    assert skill1_data["skill_id"].startswith("SK-")

    res_skill2 = await client.post(
        "/ssks/skills/",
        headers=admin_headers,
        json={"preferred_name": "Neural Networks", "skill_type": "KNOWLEDGE", "skill_nature": "TECHNICAL", "domain_ids": ["DOM-AI"]},
    )
    assert res_skill2.status_code == 201
    skill2_data = res_skill2.json()
    assert skill2_data["skill_id"].startswith("SK-")
    assert skill1_data["skill_id"] != skill2_data["skill_id"]

    search_res = await client.get("/ssks/skills/?search=Neural", headers=user_headers)
    assert search_res.status_code == 200
    assert any(s["skill_id"] == skill2_data["skill_id"] for s in search_res.json())

    res_role = await client.post(
        "/ssks/roles/",
        headers=admin_headers,
        json={"preferred_name": "AI Engineer", "description": "Designs neural models"},
    )
    assert res_role.status_code == 201
    role_data = res_role.json()
    assert role_data["role_id"].startswith("RL-")

    role_search = await client.get("/ssks/roles/?search=Engineer", headers=user_headers)
    assert role_search.status_code == 200
    assert any(r["role_id"] == role_data["role_id"] for r in role_search.json())

    res_rel = await client.post(
        "/ssks/relationships",
        headers=admin_headers,
        json={
            "source_skill_id": skill1_data["skill_id"],
            "target_skill_id": skill2_data["skill_id"],
            "relationship_type": "RELATED_TO",
            "evidence_note": "Deep learning uses neural networks",
        },
    )
    assert res_rel.status_code == 201
    rel_data = res_rel.json()
    uuid.UUID(rel_data["relationship_id"])

    rel_search = await client.get(
        f"/ssks/relationships?search={rel_data['relationship_id'][:8]}",
        headers=user_headers,
    )
    assert rel_search.status_code == 200
    assert len(rel_search.json()) == 1
    assert rel_search.json()[0]["relationship_id"] == rel_data["relationship_id"]


@pytest.mark.anyio
async def test_canonical_collection_routes_avoid_307_redirects_without_trailing_slash(
    client, admin_headers, user_headers
):
    from app.models.core import Domain, Role, Skill

    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Domain(domain_id="DOM-SEARCH", name="Search Domain", code="SRCH", status="ACTIVE"),
                Skill(
                    skill_id="SK-SRCH1",
                    preferred_name="Python",
                    skill_type="PROGRAMMING_LANGUAGE",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-SRCH2",
                    preferred_name="RetiredSkill",
                    skill_type="KNOWLEDGE",
                    status="RETIRED",
                ),
                Role(role_id="RL-SRCH1", preferred_name="AI Engineer", status="ACTIVE"),
                Role(role_id="RL-SRCH2", preferred_name="Retired Role", status="RETIRED"),
            ]
        )
        await session.commit()

    # Unauthorized request is rejected with 401
    assert (await client.get("/ssks/skills?status=ACTIVE")).status_code == 401
    assert (await client.get("/ssks/roles?status=ACTIVE")).status_code == 401

    # Routes without trailing slash return 200 directly (never 307)
    r_skill = await client.get(
        "/ssks/skills?limit=30&offset=0&status=ACTIVE&search=Pyt", headers=admin_headers
    )
    assert r_skill.status_code == 200
    assert [s["skill_id"] for s in r_skill.json()] == ["SK-SRCH1"]

    r_none = await client.get(
        "/ssks/skills?limit=30&offset=0&status=ACTIVE&search=LangGraph", headers=admin_headers
    )
    assert r_none.status_code == 200
    assert r_none.json() == []

    r_empty_q = await client.get("/ssks/skills?limit=30&offset=0&status=ACTIVE", headers=admin_headers)
    assert r_empty_q.status_code == 200
    assert [s["skill_id"] for s in r_empty_q.json()] == ["SK-SRCH1"]

    r_role = await client.get(
        "/ssks/roles?limit=30&offset=0&status=ACTIVE&search=Eng", headers=admin_headers
    )
    assert r_role.status_code == 200
    assert [r["role_id"] for r in r_role.json()] == ["RL-SRCH1"]

    r_dom = await client.get("/ssks/domains?status=ACTIVE", headers=user_headers)
    assert r_dom.status_code == 200
    assert [d["domain_id"] for d in r_dom.json()] == ["DOM-SEARCH"]
