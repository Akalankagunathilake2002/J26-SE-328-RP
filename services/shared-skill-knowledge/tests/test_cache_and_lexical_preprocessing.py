import asyncio
from pathlib import Path
import time
import uuid

import pytest

from app.core.cache import TaxonomyCache, TaxonomySnapshot, get_taxonomy_cache
from app.core.text import lexical_lookup_variants, normalize_name
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidates import CandidateEntity
from app.models.core import Domain, Role, Skill
from app.schemas.normalization import BulkNormalizeRequest
from app.services.normalization import NormalizationService
from tests.conftest import ADMIN_UUID, TestingSessionLocal


class _SpyEntityRepo:
    def __init__(self, pairs: list[tuple[str, str]], *, delay: float = 0.0):
        self.pairs = list(pairs)
        self.delay = delay
        self.calls = 0

    async def list_id_name_pairs(self, *, active_only: bool = False) -> list[tuple[str, str]]:
        self.calls += 1
        if self.delay > 0:
            await asyncio.sleep(self.delay)
        return list(self.pairs)


class _SpyAliasRepo:
    def __init__(
        self,
        rows: list[tuple[str, str, str]],
        *,
        fail_on_calls: set[int] | None = None,
        delay: float = 0.0,
    ):
        self.rows = list(rows)
        self.fail_on_calls = fail_on_calls or set()
        self.delay = delay
        self.calls = 0

    async def list_verified_pairs(self) -> list[tuple[str, str, str]]:
        self.calls += 1
        if self.delay > 0:
            await asyncio.sleep(self.delay)
        if self.calls in self.fail_on_calls:
            raise RuntimeError("Simulated DB error during taxonomy refresh")
        return list(self.rows)


def _make_service(
    skill_repo,
    role_repo,
    skill_alias_repo,
    role_alias_repo,
    cache: TaxonomyCache,
) -> NormalizationService:
    return NormalizationService(
        skill_repo=skill_repo,
        role_repo=role_repo,
        skill_alias_repo=skill_alias_repo,
        role_alias_repo=role_alias_repo,
        taxonomy_cache=cache,
    )


async def _seed_core_and_lexical_db() -> dict[str, str]:
    async with TestingSessionLocal() as session:
        session.add(
            Domain(
                domain_id="DOM-IT",
                name="Information Technology",
                code="IT",
                description="Software and IT skills",
                status="ACTIVE",
            )
        )
        skills = [
            Skill(skill_id="SK-PY", preferred_name="Python", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-C", preferred_name="C", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-CPP", preferred_name="C++", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-CS", preferred_name="C#", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-DOTNET", preferred_name=".NET", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-K8S", preferred_name="Kubernetes", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-NODE", preferred_name="Node.js", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-REACT", preferred_name="ReactJS", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-BB", preferred_name="Backbone.js", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-EXT", preferred_name="ExtJS", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-DSA", preferred_name="Data Structures and Algorithms", skill_type="KNOWLEDGE", status="ACTIVE"),
            Skill(skill_id="SK-APPLE", preferred_name="Apple iOS", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-CISCO", preferred_name="Cisco IOS", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-CSS", preferred_name="CSS", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-RET", preferred_name="LegacyPerl", skill_type="PROGRAMMING_LANGUAGE", status="RETIRED"),
        ]
        roles = [
            Role(role_id="RL-BE-HYPH", preferred_name="Back-End Developer", status="ACTIVE"),
            Role(role_id="RL-BE-SP", preferred_name="Back End Developer", status="ACTIVE"),
            Role(role_id="RL-UIUX", preferred_name="UI/UX Designer", status="ACTIVE"),
            Role(role_id="RL-RN", preferred_name="React Native Developer", status="ACTIVE"),
            Role(role_id="RL-RET", preferred_name="Retired Role", status="RETIRED"),
        ]
        aliases = [
            SkillAlias(
                alias_id=uuid.uuid4(),
                skill_id="SK-K8S",
                alias_text="k8s",
                normalized_alias="k8s",
                verification_status="VERIFIED",
            ),
            SkillAlias(
                alias_id=uuid.uuid4(),
                skill_id="SK-NODE",
                alias_text="nodejs",
                normalized_alias="nodejs",
                verification_status="VERIFIED",
            ),
            SkillAlias(
                alias_id=uuid.uuid4(),
                skill_id="SK-PY",
                alias_text="py-unverified",
                normalized_alias="py-unverified",
                verification_status="UNVERIFIED",
            ),
            SkillAlias(
                alias_id=uuid.uuid4(),
                skill_id="SK-RET",
                alias_text="perl5",
                normalized_alias="perl5",
                verification_status="VERIFIED",
            ),
        ]
        role_aliases = [
            RoleAlias(
                alias_id=uuid.uuid4(),
                role_id="RL-RN",
                alias_text="rn dev",
                normalized_alias="rn dev",
                verification_status="VERIFIED",
            ),
        ]
        session.add_all(skills + roles)
        await session.flush()
        session.add_all(aliases + role_aliases)
        await session.commit()
    return {"candidate_id": ""}


@pytest.mark.anyio
async def test_taxonomy_cache_populates_once_reuses_and_keeps_skills_roles_separate():
    now = 100.0
    cache = TaxonomyCache(ttl_seconds=300.0, clock=lambda: now)

    skill_repo = _SpyEntityRepo([("SK-1", "Python")])
    skill_alias_repo = _SpyAliasRepo([("py", "SK-1", "a1")])
    role_repo = _SpyEntityRepo([("RL-1", "Backend Developer")])
    role_alias_repo = _SpyAliasRepo([("be dev", "RL-1", "r1")])
    service = _make_service(skill_repo, role_repo, skill_alias_repo, role_alias_repo, cache)

    res1 = await service.normalize_skills(BulkNormalizeRequest(items=["Python", "py"]))
    assert [r.canonical_id for r in res1.results] == ["SK-1", "SK-1"]
    assert skill_repo.calls == 1
    assert skill_alias_repo.calls == 1
    assert role_repo.calls == 0
    assert role_alias_repo.calls == 0

    # Second skill request reuses cached snapshot without hitting repositories.
    res2 = await service.normalize_skills(BulkNormalizeRequest(items=["py"]))
    assert res2.results[0].canonical_id == "SK-1"
    assert skill_repo.calls == 1
    assert skill_alias_repo.calls == 1

    # Role normalization populates only the role slot.
    role_res1 = await service.normalize_roles(BulkNormalizeRequest(items=["be dev"]))
    assert role_res1.results[0].canonical_id == "RL-1"
    assert role_repo.calls == 1
    assert role_alias_repo.calls == 1

    # Invalidating skills reloads skills on next call while leaving role snapshot cached.
    cache.invalidate_skills()
    await service.normalize_roles(BulkNormalizeRequest(items=["Backend Developer"]))
    assert role_repo.calls == 1
    assert role_alias_repo.calls == 1

    await service.normalize_skills(BulkNormalizeRequest(items=["Python"]))
    assert skill_repo.calls == 2
    assert skill_alias_repo.calls == 2

    # Invalidating roles leaves skill snapshot intact.
    cache.invalidate_roles()
    await service.normalize_skills(BulkNormalizeRequest(items=["py"]))
    assert skill_repo.calls == 2
    await service.normalize_roles(BulkNormalizeRequest(items=["be dev"]))
    assert role_repo.calls == 2


@pytest.mark.anyio
async def test_taxonomy_cache_ttl_expiry_and_concurrent_refresh_single_flight():
    now = 10.0
    cache = TaxonomyCache(ttl_seconds=60.0, clock=lambda: now)

    skill_repo = _SpyEntityRepo([("SK-1", "Python")], delay=0.02)
    skill_alias_repo = _SpyAliasRepo([("py", "SK-1", "a1")], delay=0.02)
    role_repo = _SpyEntityRepo([])
    role_alias_repo = _SpyAliasRepo([])
    service = _make_service(skill_repo, role_repo, skill_alias_repo, role_alias_repo, cache)

    # Concurrent cold requests share one repository reload.
    results = await asyncio.gather(
        *(service.normalize_skills(BulkNormalizeRequest(items=["Python"])) for _ in range(8))
    )
    assert all(res.results[0].canonical_id == "SK-1" for res in results)
    assert skill_repo.calls == 1
    assert skill_alias_repo.calls == 1

    # Before TTL boundary -> still cached.
    now = 69.9
    await service.normalize_skills(BulkNormalizeRequest(items=["py"]))
    assert skill_repo.calls == 1

    # At TTL boundary -> expires and reloads once under concurrency.
    now = 70.0
    skill_repo.pairs = [("SK-1", "Python"), ("SK-2", "Rust")]
    results = await asyncio.gather(
        *(service.normalize_skills(BulkNormalizeRequest(items=["Rust"])) for _ in range(5))
    )
    assert all(res.results[0].canonical_id == "SK-2" for res in results)
    assert skill_repo.calls == 2
    assert skill_alias_repo.calls == 2


@pytest.mark.anyio
async def test_taxonomy_cache_refresh_failure_preserves_atomic_snapshot_and_recovers():
    now = 0.0
    cache = TaxonomyCache(ttl_seconds=30.0, clock=lambda: now)

    skill_repo = _SpyEntityRepo([("SK-1", "Python")])
    skill_alias_repo = _SpyAliasRepo([("py", "SK-1", "a1")], fail_on_calls={2})
    role_repo = _SpyEntityRepo([])
    role_alias_repo = _SpyAliasRepo([])
    service = _make_service(skill_repo, role_repo, skill_alias_repo, role_alias_repo, cache)

    first = await service.normalize_skills(BulkNormalizeRequest(items=["Python"]))
    assert first.results[0].canonical_id == "SK-1"

    # Simulate expiry + new DB state where alias load fails after entity load succeeds.
    now = 45.0
    skill_repo.pairs = [("SK-1", "Python"), ("SK-2", "Go")]
    skill_alias_repo.rows = [("py", "SK-1", "a1"), ("golang", "SK-2", "a2")]

    with pytest.raises(RuntimeError, match="Simulated DB error"):
        await service.normalize_skills(BulkNormalizeRequest(items=["Go"]))

    # Valid previous snapshot remained intact (not replaced with partial snapshot) and invalidated state still forces reload.
    cached_snap = cache._skill_slot.snapshot
    assert isinstance(cached_snap, TaxonomySnapshot)
    assert "SK-2" not in cached_snap.canonical_by_id

    # Next request after transient DB failure recovers completely.
    recovered = await service.normalize_skills(BulkNormalizeRequest(items=["Go", "golang"]))
    assert [r.canonical_id for r in recovered.results] == ["SK-2", "SK-2"]
    assert skill_repo.calls == 3
    assert skill_alias_repo.calls == 3


@pytest.mark.anyio
async def test_api_taxonomy_and_alias_mutations_invalidate_cache_immediately(
    client,
    admin_headers,
    user_headers,
):
    await _seed_core_and_lexical_db()

    # Warm both skill and role caches via normalization endpoints.
    warm_skill = await client.post("/ssks/normalize/skills", json={"items": ["Python"]}, headers=user_headers)
    assert warm_skill.status_code == 200
    assert warm_skill.json()["results"][0]["canonical_id"] == "SK-PY"

    warm_role = await client.post("/ssks/normalize/roles", json={"items": ["rn dev"]}, headers=user_headers)
    assert warm_role.status_code == 200
    assert warm_role.json()["results"][0]["canonical_id"] == "RL-RN"

    # 1) Create new canonical skill -> reflected immediately.
    create_skill = await client.post(
        "/ssks/skills/",
        json={
            "skill_id": "SK-FASTAPI",
            "preferred_name": "FastAPI",
            "skill_type": "SOFTWARE_OR_TOOL",
            "domain_ids": ["DOM-IT"],
        },
        headers=admin_headers,
    )
    assert create_skill.status_code == 201
    norm_new = await client.post("/ssks/normalize/skills", json={"items": ["FastAPI"]}, headers=user_headers)
    assert norm_new.json()["results"][0]["canonical_id"] == "SK-FASTAPI"

    # 2) Update canonical skill preferred_name -> new name resolves, old canonical name no longer resolves automatically.
    patch_skill = await client.patch(
        "/ssks/skills/SK-FASTAPI",
        json={"preferred_name": "FastAPI Framework"},
        headers=admin_headers,
    )
    assert patch_skill.status_code == 200
    norm_renamed = await client.post(
        "/ssks/normalize/skills",
        json={"items": ["FastAPI Framework", "FastAPI"]},
        headers=user_headers,
    )
    renamed_res = norm_renamed.json()["results"]
    assert renamed_res[0]["canonical_id"] == "SK-FASTAPI"
    assert renamed_res[1]["canonical_id"] is None

    # 3) Create UNVERIFIED alias (must NOT match yet), then verify it (MUST match), update it, then delete it.
    create_alias = await client.post(
        "/ssks/skills/SK-PY/aliases",
        json={"alias_text": "py3lang", "verification_status": "UNVERIFIED"},
        headers=admin_headers,
    )
    assert create_alias.status_code == 201
    alias_id = create_alias.json()["alias_id"]

    norm_pending = await client.post("/ssks/normalize/skills", json={"items": ["py3lang"]}, headers=user_headers)
    assert norm_pending.json()["results"][0]["canonical_id"] is None

    verify_alias = await client.patch(
        f"/ssks/aliases/skills/{alias_id}/verify",
        json={"verification_status": "VERIFIED"},
        headers=admin_headers,
    )
    assert verify_alias.status_code == 200
    norm_verified = await client.post("/ssks/normalize/skills", json={"items": ["py3lang"]}, headers=user_headers)
    assert norm_verified.json()["results"][0]["canonical_id"] == "SK-PY"
    assert norm_verified.json()["results"][0]["matching_method"] == "VERIFIED_ALIAS"

    # Correct alias text -> old text stops matching, corrected text matches.
    correct_alias = await client.patch(
        f"/ssks/aliases/skills/{alias_id}",
        json={"alias_text": "cpython3"},
        headers=admin_headers,
    )
    assert correct_alias.status_code == 200
    norm_corrected = await client.post(
        "/ssks/normalize/skills",
        json={"items": ["py3lang", "cpython3"]},
        headers=user_headers,
    )
    assert norm_corrected.json()["results"][0]["canonical_id"] is None
    assert norm_corrected.json()["results"][1]["canonical_id"] == "SK-PY"

    # Delete alias -> no longer resolves.
    del_alias = await client.delete(f"/ssks/aliases/skills/{alias_id}", headers=admin_headers)
    assert del_alias.status_code == 204
    norm_deleted = await client.post("/ssks/normalize/skills", json={"items": ["cpython3"]}, headers=user_headers)
    assert norm_deleted.json()["results"][0]["canonical_id"] is None

    # 4) Retire skill -> stops resolving.
    retire_res = await client.post("/ssks/skills/SK-FASTAPI/retire", headers=admin_headers)
    assert retire_res.status_code == 200
    norm_retired = await client.post(
        "/ssks/normalize/skills", json={"items": ["FastAPI Framework"]}, headers=user_headers
    )
    assert norm_retired.json()["results"][0]["canonical_id"] is None

    # 5) Role create / alias / retire mutations also invalidate role cache.
    create_role = await client.post(
        "/ssks/roles/",
        json={"role_id": "RL-SRE", "preferred_name": "Site Reliability Engineer"},
        headers=admin_headers,
    )
    assert create_role.status_code == 201
    role_alias = await client.post(
        "/ssks/roles/RL-SRE/aliases",
        json={"alias_text": "SRE", "verification_status": "VERIFIED"},
        headers=admin_headers,
    )
    assert role_alias.status_code == 201
    norm_sre = await client.post("/ssks/normalize/roles", json={"items": ["SRE"]}, headers=user_headers)
    assert norm_sre.json()["results"][0]["canonical_id"] == "RL-SRE"

    retire_role = await client.post("/ssks/roles/RL-SRE/retire", headers=admin_headers)
    assert retire_role.status_code == 200
    norm_sre_retired = await client.post("/ssks/normalize/roles", json={"items": ["SRE"]}, headers=user_headers)
    assert norm_sre_retired.json()["results"][0]["canonical_id"] is None


@pytest.mark.anyio
async def test_candidate_approve_and_merge_invalidate_taxonomy_cache(
    client,
    admin_headers,
    user_headers,
):
    await _seed_core_and_lexical_db()
    # Warm cache before candidate changes.
    warm = await client.post("/ssks/normalize/skills", json={"items": ["Terraform", "Kube"]}, headers=user_headers)
    assert [r["status"] for r in warm.json()["results"]] == ["UNMATCHED", "UNMATCHED"]

    async with TestingSessionLocal() as session:
        cand_approve = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="Terraform",
            normalized_name=normalize_name("Terraform"),
            review_status="PENDING",
        )
        cand_merge = CandidateEntity(
            candidate_entity_id=uuid.uuid4(),
            entity_type="SKILL",
            submitted_name="Kube",
            normalized_name=normalize_name("Kube"),
            review_status="PENDING",
        )
        session.add_all([cand_approve, cand_merge])
        await session.commit()
        approve_id = str(cand_approve.candidate_entity_id)
        merge_id = str(cand_merge.candidate_entity_id)

    review_res = await client.patch(
        f"/ssks/candidates/entities/{approve_id}/review",
        json={"action": "APPROVE", "skill_type": "SOFTWARE_OR_TOOL", "domain_ids": ["DOM-IT"]},
        headers=admin_headers,
    )
    assert review_res.status_code == 200

    merge_res = await client.post(
        f"/ssks/candidates/entities/{merge_id}/merge-as-alias",
        json={"target_entity_id": "SK-K8S"},
        headers=admin_headers,
    )
    assert merge_res.status_code == 200

    after = await client.post("/ssks/normalize/skills", json={"items": ["Terraform", "Kube"]}, headers=user_headers)
    res_list = after.json()["results"]
    assert res_list[0]["status"] == "MATCHED"
    assert res_list[0]["matching_method"] == "CANONICAL_NAME"
    assert res_list[1]["canonical_id"] == "SK-K8S"
    assert res_list[1]["matching_method"] == "VERIFIED_ALIAS"


@pytest.mark.parametrize(
    ("raw_input", "expected_id", "expected_method"),
    [
        # Case & whitespace normalization
        ("python", "SK-PY", "CANONICAL_NAME"),
        ("  PYTHON   ", "SK-PY", "CANONICAL_NAME"),
        # Unicode compatibility, curly quotes, zero-width & NBSP spaces
        ("Ｐｙｔｈｏｎ", "SK-PY", "CANONICAL_NAME"),
        ("Py\u200bthon", "SK-PY", "CANONICAL_NAME"),
        ("Data\u00a0Structures and Algorithms", "SK-DSA", "CANONICAL_NAME"),
        ("‘Python’", "SK-PY", "CANONICAL_NAME"),
        # Safe punctuation wrapper / bullet / delimiter stripping
        ("(Python)", "SK-PY", "CANONICAL_NAME"),
        ("[Python]", "SK-PY", "CANONICAL_NAME"),
        ('"Python"', "SK-PY", "CANONICAL_NAME"),
        ("Python,", "SK-PY", "CANONICAL_NAME"),
        ("Python;", "SK-PY", "CANONICAL_NAME"),
        ("• Kubernetes", "SK-K8S", "CANONICAL_NAME"),
        ("- k8s", "SK-K8S", "VERIFIED_ALIAS"),
        ("* Kubernetes", "SK-K8S", "CANONICAL_NAME"),
        # & <-> and equivalence
        ("Data structures & algorithms", "SK-DSA", "CANONICAL_NAME"),
        ("Data   structures   &   algorithms", "SK-DSA", "CANONICAL_NAME"),
        # Safe .js / js formatting equivalence keeping suffix intact ("NodeJS" matches exact alias first)
        ("NodeJS", "SK-NODE", "VERIFIED_ALIAS"),
        ("Node JS", "SK-NODE", "CANONICAL_NAME"),
        ("Node.js", "SK-NODE", "CANONICAL_NAME"),
        ("React.js", "SK-REACT", "CANONICAL_NAME"),
        ("React js", "SK-REACT", "CANONICAL_NAME"),
        ("BackboneJS", "SK-BB", "CANONICAL_NAME"),
        ("Ext.js", "SK-EXT", "CANONICAL_NAME"),
        ("Ext js", "SK-EXT", "CANONICAL_NAME"),
        # Strictly preserved technical symbols (C / C++ / C# / .NET)
        ("C", "SK-C", "CANONICAL_NAME"),
        ("C++", "SK-CPP", "CANONICAL_NAME"),
        ("(C++)", "SK-CPP", "CANONICAL_NAME"),
        ("C#,", "SK-CS", "CANONICAL_NAME"),
        (".NET", "SK-DOTNET", "CANONICAL_NAME"),
        ("(.NET)", "SK-DOTNET", "CANONICAL_NAME"),
        (".NET,", "SK-DOTNET", "CANONICAL_NAME"),
    ],
)
@pytest.mark.anyio
async def test_conservative_lexical_preprocessing_skill_matches(
    client,
    user_headers,
    raw_input: str,
    expected_id: str,
    expected_method: str,
):
    await _seed_core_and_lexical_db()
    resp = await client.post("/ssks/normalize/skills", json={"items": [raw_input]}, headers=user_headers)
    assert resp.status_code == 200
    item = resp.json()["results"][0]
    assert item["input_name"] == raw_input
    assert item["status"] == "MATCHED"
    assert item["canonical_id"] == expected_id
    assert item["matching_method"] == expected_method


@pytest.mark.parametrize(
    ("raw_input", "expected_id"),
    [
        ("UI / UX Designer", "RL-UIUX"),
        ("UI/UX Designer", "RL-UIUX"),
        ("Back\u2013End Developer", "RL-BE-HYPH"),
        ("Back\u2014End Developer", "RL-BE-HYPH"),
        ("Back - End Developer", "RL-BE-HYPH"),
        ("Back End Developer", "RL-BE-SP"),
    ],
)
@pytest.mark.anyio
async def test_conservative_lexical_preprocessing_role_separators_without_hyphen_space_collision(
    client,
    user_headers,
    raw_input: str,
    expected_id: str,
):
    await _seed_core_and_lexical_db()
    resp = await client.post("/ssks/normalize/roles", json={"items": [raw_input]}, headers=user_headers)
    assert resp.status_code == 200
    item = resp.json()["results"][0]
    assert item["input_name"] == raw_input
    assert item["status"] == "MATCHED"
    assert item["canonical_id"] == expected_id


@pytest.mark.parametrize(
    "raw_input",
    [
        # NET must not match .NET
        "NET",
        # Bare Node must not match Node.js
        "Node",
        # Ambiguous iOS/IOS must not silently auto-map to Apple iOS or Cisco IOS
        "iOS",
        "IOS",
        # Version-specific strings must not silently strip versions
        "Python 3",
        "CSS3",
        "Node.js 18",
        # Unverified alias and retired entity must not match
        "py-unverified",
        "LegacyPerl",
        "perl5",
        # Genuine unmatched skill
        "Quantum Underwater Basket Weaving",
    ],
)
@pytest.mark.anyio
async def test_strictly_preserved_terms_and_unmatched_controls_do_not_false_match(
    client,
    user_headers,
    admin_headers,
    raw_input: str,
):
    await _seed_core_and_lexical_db()
    resp = await client.post("/ssks/normalize/skills", json={"items": [raw_input]}, headers=user_headers)
    assert resp.status_code == 200
    item = resp.json()["results"][0]
    assert item["input_name"] == raw_input
    assert item["canonical_id"] is None
    assert item["status"] in {"UNMATCHED", "SUGGESTED"}

    # Normalization must remain decoupled from candidate creation.
    cands = await client.get("/ssks/candidates/entities", headers=admin_headers)
    assert cands.status_code == 200
    assert cands.json() == []


@pytest.mark.anyio
async def test_cached_normalization_preserves_collision_detection_and_fuzzy_suggestion_invariants():
    cache = TaxonomyCache(ttl_seconds=300.0)
    # Two canonicals share normalized form + one verified alias collides with another canonical's preferred name.
    skill_repo = _SpyEntityRepo(
        [
            ("SK-1", "CSS"),
            ("SK-2", "Cascading Style Sheets"),
            ("SK-3", "Duplicate Name"),
            ("SK-4", "duplicate   name"),
        ]
    )
    skill_alias_repo = _SpyAliasRepo(
        [
            ("css", "SK-2", "a1"),
            ("shared alias", "SK-1", "a2"),
            ("shared alias", "SK-2", "a3"),
        ]
    )
    service = _make_service(
        skill_repo,
        _SpyEntityRepo([]),
        skill_alias_repo,
        _SpyAliasRepo([]),
        cache,
    )

    resp = await service.normalize_skills(
        BulkNormalizeRequest(items=["CSS", "Duplicate Name", "shared alias", "Cascading Style Shets"])
    )
    assert [r.status for r in resp.results] == ["SUGGESTED", "SUGGESTED", "SUGGESTED", "SUGGESTED"]
    for item in resp.results:
        assert item.canonical_id is None
        assert item.preferred_name is None
        assert item.matching_method == "FUZZY_SUGGESTION"
        assert len(item.suggestions) >= 1


def test_lexical_variants_helper_unit_invariants():
    assert normalize_name("Ｐｙ\u200bｔｈｏｎ") == "python"
    assert normalize_name("Front\u2013End") == "front-end"
    assert "node.js" in lexical_lookup_variants("NodeJS")
    assert "node" not in lexical_lookup_variants("NodeJS")
    assert "node" not in lexical_lookup_variants("Node.js")
    assert "python" not in lexical_lookup_variants("Python 3")
    assert "net" not in lexical_lookup_variants(".NET,")
    assert ".net" in lexical_lookup_variants(".NET,")
