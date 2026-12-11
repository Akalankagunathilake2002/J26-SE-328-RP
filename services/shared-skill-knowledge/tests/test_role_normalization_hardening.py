import asyncio
import csv
from datetime import timedelta
from pathlib import Path
import time
import uuid

import pytest

from app.config.settings import get_settings
from app.core.cache import TaxonomyCache, get_taxonomy_cache
from app.models.aliases import RoleAlias, SkillAlias
from app.models.core import Domain, Role, Skill
from app.models.sources import KnowledgeSource
from app.schemas.normalization import BulkNormalizeRequest
from app.services.normalization import NormalizationService
from tests.conftest import TestingSessionLocal, make_jwt

SEED_DIR = Path(__file__).resolve().parents[1] / "seed" / "ssks_neon_import"

_SOURCE_UUID_BY_CODE = {
    "SRC-C02_CUSTOM": uuid.UUID("c89373b3-5d19-5389-abe7-8e56418158aa"),
    "SRC-ESCO": uuid.UUID("d9360e4c-155c-577b-802e-e64f907a224c"),
    "SRC-ONET": uuid.UUID("84da183a-25f3-5e38-b453-30e9d12bccf0"),
    "SRC-ONET_SOFTWARE": uuid.UUID("f1659f2d-c48f-5067-8c93-46e6d41652d1"),
    "SRC-SSKS_CURATION": uuid.UUID("c77d3f89-c870-552e-8dc4-186309a1b203"),
}


def _load_csv(filename: str) -> list[dict[str, str]]:
    with open(SEED_DIR / filename, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class _CountingEntityRepo:
    def __init__(self, pairs: list[tuple[str, str]]):
        self.pairs = list(pairs)
        self.calls = 0

    async def list_id_name_pairs(self, *, active_only: bool = False) -> list[tuple[str, str]]:
        self.calls += 1
        return list(self.pairs)


class _CountingAliasRepo:
    def __init__(self, pairs: list[tuple[str, str, str]]):
        self.pairs = list(pairs)
        self.calls = 0

    async def list_verified_pairs(self) -> list[tuple[str, str, str]]:
        self.calls += 1
        return list(self.pairs)


async def _seed_full_taxonomy(*, include_skills: bool = False) -> dict[str, int]:
    """Load the full Phase 2B role taxonomy (and optional skill taxonomy) into the test DB."""
    domains = _load_csv("domains.csv")
    sources = _load_csv("knowledge_sources.csv")
    roles = _load_csv("roles.csv")
    role_aliases = _load_csv("role_aliases.csv")

    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Domain(
                    domain_id=d["domain_id"],
                    name=d["name"],
                    code=d["code"],
                    description=d["description"],
                    status=d["status"],
                )
                for d in domains
            ]
        )
        session.add_all(
            [
                KnowledgeSource(
                    source_id=_SOURCE_UUID_BY_CODE[s["source_id"]],
                    source_code=s["source_code"],
                    source_name=s["source_name"],
                    source_version=s["source_version"],
                )
                for s in sources
            ]
        )
        session.add_all(
            [
                Role(
                    role_id=r["role_id"],
                    preferred_name=r["preferred_name"],
                    description=r["description"],
                    domain_id=r["domain_id"] or None,
                    status=r["status"],
                )
                for r in roles
            ]
        )
        if include_skills:
            skills = _load_csv("skills.csv")
            session.add_all(
                [
                    Skill(
                        skill_id=s["skill_id"],
                        preferred_name=s["preferred_name"],
                        skill_type=s["skill_type"],
                        skill_nature=s["skill_nature"] or None,
                        description=s["description"],
                        status=s["status"],
                    )
                    for s in skills
                ]
            )
        await session.flush()

        session.add_all(
            [
                RoleAlias(
                    alias_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"hardening-role:{a['alias_id']}"),
                    role_id=a["role_id"],
                    alias_text=a["alias_text"],
                    normalized_alias=a["normalized_alias"],
                    source_id=_SOURCE_UUID_BY_CODE.get(a["source_id"]) if a["source_id"] != "NULL" else None,
                    verification_status=a["verification_status"],
                )
                for a in role_aliases
            ]
        )
        if include_skills:
            skill_aliases = _load_csv("skill_aliases.csv")
            session.add_all(
                [
                    SkillAlias(
                        alias_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"hardening-skill:{a['alias_id']}"),
                        skill_id=a["skill_id"],
                        alias_text=a["alias_text"],
                        normalized_alias=a["normalized_alias"],
                        source_id=_SOURCE_UUID_BY_CODE.get(a["source_id"]) if a["source_id"] != "NULL" else None,
                        verification_status=a["verification_status"],
                    )
                    for a in skill_aliases
                ]
            )
        await session.commit()

    get_taxonomy_cache().clear()
    return {"roles": len(roles), "role_aliases": len(role_aliases)}


@pytest.mark.anyio
async def test_role_canonical_names_and_all_verified_aliases_full_corpus(client, service_headers):
    counts = await _seed_full_taxonomy()
    roles = _load_csv("roles.csv")
    active_roles = [r for r in roles if r["status"] == "ACTIVE"]
    role_aliases = _load_csv("role_aliases.csv")
    assert counts["roles"] == len(roles)
    assert len(active_roles) == 87
    assert counts["role_aliases"] == len(role_aliases)

    # Category A: All active canonical roles resolve via CANONICAL_NAME.
    canon_res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": [r["preferred_name"] for r in active_roles]},
    )
    assert canon_res.status_code == 200
    for role_row, item in zip(active_roles, canon_res.json()["results"], strict=True):
        assert item["input_name"] == role_row["preferred_name"]
        assert item["status"] == "MATCHED"
        assert item["canonical_id"] == role_row["role_id"]
        assert item["preferred_name"] == role_row["preferred_name"]
        assert item["matching_method"] == "CANONICAL_NAME"
        assert item["suggestions"] == []

    # Representative canonical spot checks & preserved taxonomy distinctions.
    rep_canon_res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={
            "items": [
                "Backend Developer",
                "Frontend Developer",
                "Full-Stack Developer",
                "Data Scientist",
                "DevOps Engineer",
                "Mobile Application Developer",
                "Robotics Software Engineer",
                "Software Developer",
                "Information Security Engineer",
            ]
        },
    )
    assert rep_canon_res.status_code == 200
    rep_canon = {r["input_name"]: r for r in rep_canon_res.json()["results"]}
    assert rep_canon["Backend Developer"]["canonical_id"] == "RL-000036"
    assert rep_canon["Frontend Developer"]["canonical_id"] == "RL-000037"
    assert rep_canon["Full-Stack Developer"]["canonical_id"] == "RL-000038"
    assert rep_canon["Data Scientist"]["canonical_id"] == "RL-000006"
    assert rep_canon["DevOps Engineer"]["canonical_id"] == "RL-000039"
    assert rep_canon["Mobile Application Developer"]["canonical_id"] == "RL-000040"
    assert rep_canon["Robotics Software Engineer"]["canonical_id"] == "RL-000094"
    assert rep_canon["Software Developer"]["canonical_id"] == "RL-000030"
    assert rep_canon["Information Security Engineer"]["canonical_id"] == "RL-000048"
    assert all(r["matching_method"] == "CANONICAL_NAME" for r in rep_canon.values())

    # Category B: All verified aliases resolve via VERIFIED_ALIAS, including consolidated historical forms.
    alias_results = []
    for start in range(0, len(role_aliases), 500):
        chunk = role_aliases[start : start + 500]
        res = await client.post(
            "/ssks/normalize/roles",
            headers=service_headers,
            json={"items": [a["alias_text"] for a in chunk]},
        )
        assert res.status_code == 200
        alias_results.extend(res.json()["results"])

    for alias_row, item in zip(role_aliases, alias_results, strict=True):
        assert item["input_name"] == alias_row["alias_text"]
        assert item["status"] == "MATCHED"
        assert item["canonical_id"] == alias_row["role_id"]
        assert item["matching_method"] == "VERIFIED_ALIAS"
        assert item["suggestions"] == []

    # Explicit verification for curated & consolidated IT/HR titles.
    verified_alias_checks = {
        "Software Engineer": ("RL-000030", "Software Developer"),
        "Full Stack Developer": ("RL-000038", "Full-Stack Developer"),
        "Cybersecurity Engineer": ("RL-000048", "Information Security Engineer"),
        "Back End Developer": ("RL-000036", "Backend Developer"),
        "Front End Developer": ("RL-000037", "Frontend Developer"),
        "Full Stack Engineer": ("RL-000038", "Full-Stack Developer"),
        "Embedded Software Engineer": ("RL-000008", "Embedded Systems Software Developer"),
        "NLP Engineer": ("RL-000047", "AI Engineer"),
        "MLOps Engineer": ("RL-000046", "Machine Learning Engineer"),
        "DevSecOps Engineer": ("RL-000039", "DevOps Engineer"),
        "Application Security Engineer": ("RL-000048", "Information Security Engineer"),
        "AppSec Engineer": ("RL-000048", "Information Security Engineer"),
        "iOS Developer": ("RL-000040", "Mobile Application Developer"),
        "Android Developer": ("RL-000040", "Mobile Application Developer"),
        "Solutions Architect": ("RL-000070", "Software Architect"),
        "SOC Analyst": ("RL-000028", "Information Security Analyst"),
        "Cybersecurity Specialist": ("RL-000028", "Information Security Analyst"),
    }
    alias_spot_res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": list(verified_alias_checks.keys())},
    )
    assert alias_spot_res.status_code == 200
    for item in alias_spot_res.json()["results"]:
        exp_id, exp_name = verified_alias_checks[item["input_name"]]
        assert item["status"] == "MATCHED"
        assert item["matching_method"] == "VERIFIED_ALIAS"
        assert item["canonical_id"] == exp_id
        assert item["preferred_name"] == exp_name


@pytest.mark.anyio
async def test_role_formatting_variations_and_non_collapse(client, service_headers):
    await _seed_full_taxonomy()

    safe_format_cases = [
        ("backend developer", "RL-000036", "CANONICAL_NAME"),
        ("  BACKEND   DEVELOPER  ", "RL-000036", "CANONICAL_NAME"),
        ("\tDevOps\tEngineer\n", "RL-000039", "CANONICAL_NAME"),
        ("dEvOpS eNgInEeR", "RL-000039", "CANONICAL_NAME"),
        ("(Backend Developer)", "RL-000036", "CANONICAL_NAME"),
        ("[Frontend Developer]", "RL-000037", "CANONICAL_NAME"),
        ('"Software Engineer"', "RL-000030", "VERIFIED_ALIAS"),
        ("‘Software Engineer’", "RL-000030", "VERIFIED_ALIAS"),
        ("Backend Developer,", "RL-000036", "CANONICAL_NAME"),
        ("Backend Developer;", "RL-000036", "CANONICAL_NAME"),
        ("• DevOps Engineer", "RL-000039", "CANONICAL_NAME"),
        ("- Backend Developer", "RL-000036", "CANONICAL_NAME"),
        ("* Frontend Developer", "RL-000037", "CANONICAL_NAME"),
        ("UI / UX Designer", "RL-000045", "CANONICAL_NAME"),
        ("Learning & Development Specialist", "RL-000055", "CANONICAL_NAME"),
        ("Compensation & Benefits Analyst", "RL-000080", "CANONICAL_NAME"),
        ("Front\u2013End Developer", "RL-000037", "VERIFIED_ALIAS"),
        ("Front - End Developer", "RL-000037", "VERIFIED_ALIAS"),
        ("Full\u2014Stack Developer", "RL-000038", "CANONICAL_NAME"),
        ("Full - Stack Developer", "RL-000038", "CANONICAL_NAME"),
        ("Ｂａｃｋｅｎｄ\u3000Ｄｅｖｅｌｏｐｅｒ", "RL-000036", "CANONICAL_NAME"),
        ("Soft\u200bware Engi\u200bneer", "RL-000030", "VERIFIED_ALIAS"),
        ("Data\u00a0Scientist", "RL-000006", "CANONICAL_NAME"),
    ]
    res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": [raw for raw, _, _ in safe_format_cases]},
    )
    assert res.status_code == 200
    for (raw, exp_id, exp_method), item in zip(safe_format_cases, res.json()["results"], strict=True):
        assert item["input_name"] == raw
        assert item["status"] == "MATCHED"
        assert item["canonical_id"] == exp_id
        assert item["matching_method"] == exp_method

    # Conservative rule: hyphenated forms absent from verified_aliases (e.g., Full-Stack Engineer)
    # must not silently auto-match by aggressive hyphen-to-space folding.
    non_collapsed = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": ["Full-Stack Engineer", "Back-End Engineer", "Front-End Engineer"]},
    )
    assert non_collapsed.status_code == 200
    for item, exp_top in zip(non_collapsed.json()["results"], ["RL-000038", "RL-000036", "RL-000037"], strict=True):
        assert item["status"] == "SUGGESTED"
        assert item["canonical_id"] is None
        assert item["preferred_name"] is None
        assert item["matching_method"] == "FUZZY_SUGGESTION"
        assert item["suggestions"][0]["canonical_id"] == exp_top


@pytest.mark.anyio
async def test_role_seniority_overlapping_and_unmatched_controls(client, service_headers):
    await _seed_full_taxonomy()

    # Category D: Seniority-qualified inputs must NOT silently drop seniority and auto-match.
    seniority_inputs = [
        "Senior Software Engineer",
        "Junior Backend Developer",
        "Lead Data Engineer",
        "Principal Software Architect",
        "Software Engineering Intern",
    ]
    sen_res = await client.post("/ssks/normalize/roles", headers=service_headers, json={"items": seniority_inputs})
    assert sen_res.status_code == 200
    for item in sen_res.json()["results"]:
        assert item["status"] != "MATCHED"
        assert item["canonical_id"] is None
        assert item["preferred_name"] is None

    # Category E: Consolidated singular canonicals match CANONICAL_NAME while historical forms resolve cleanly via VERIFIED_ALIAS.
    overlapping_exact = {
        "Data Scientist": ("RL-000006", "CANONICAL_NAME"),
        "Data Scientists": ("RL-000006", "VERIFIED_ALIAS"),
        "Web Developer": ("RL-000015", "CANONICAL_NAME"),
        "Web Developers": ("RL-000015", "VERIFIED_ALIAS"),
        "Marketing Manager": ("RL-000011", "CANONICAL_NAME"),
        "Marketing Managers": ("RL-000011", "VERIFIED_ALIAS"),
        "HR Manager": ("RL-000018", "VERIFIED_ALIAS"),
        "Human Resources Manager": ("RL-000018", "CANONICAL_NAME"),
        "Human Resources Managers": ("RL-000018", "VERIFIED_ALIAS"),
        "Business Analyst": ("RL-000010", "CANONICAL_NAME"),
        "ICT Business Analyst": ("RL-000019", "CANONICAL_NAME"),
        "Software Tester": ("RL-000003", "CANONICAL_NAME"),
        "Software Quality Assurance Analyst": ("RL-000031", "CANONICAL_NAME"),
        "Software Quality Assurance Analysts and Testers": ("RL-000031", "VERIFIED_ALIAS"),
    }
    ov_res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": list(overlapping_exact.keys())},
    )
    assert ov_res.status_code == 200
    for item in ov_res.json()["results"]:
        exp_id, exp_method = overlapping_exact[item["input_name"]]
        assert item["status"] == "MATCHED"
        assert item["canonical_id"] == exp_id
        assert item["matching_method"] == exp_method

    # Fuzzy query across consolidated HR Manager cohort suggests surviving canonical RL-000018 without splitting across retired duplicates.
    amb_res = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": ["Human Resources Manage"]},
    )
    assert amb_res.status_code == 200
    amb_item = amb_res.json()["results"][0]
    assert amb_item["status"] == "SUGGESTED"
    assert amb_item["canonical_id"] is None
    assert amb_item["preferred_name"] is None
    assert amb_item["matching_method"] == "FUZZY_SUGGESTION"
    assert amb_item["suggestions"][0]["canonical_id"] == "RL-000018"

    # Category F: Unmatched titles must never auto-assign canonical IDs.
    unmatched_inputs = [
        "QA Engineer",
        "Quality Assurance Engineer",
        "SQA Engineer",
        "Generative AI Engineer",
        "GenAI Engineer",
        "Platform Engineer",
        "Analytics Engineer",
        "Cloud Architect",
        "Penetration Tester",
        "Engineering Manager",
    ]
    unm_res = await client.post("/ssks/normalize/roles", headers=service_headers, json={"items": unmatched_inputs})
    assert unm_res.status_code == 200
    for item in unm_res.json()["results"]:
        assert item["status"] == "UNMATCHED"
        assert item["canonical_id"] is None
        assert item["preferred_name"] is None
        assert item["matching_method"] is None
        assert item["suggestions"] == []


@pytest.mark.anyio
async def test_role_exact_and_fuzzy_collision_safety_and_fuzzy_validation():
    roles = _load_csv("roles.csv")
    role_aliases = _load_csv("role_aliases.csv")
    seed_role_pairs = [(r["role_id"], r["preferred_name"]) for r in roles if r["status"] == "ACTIVE"]
    seed_alias_pairs = [
        (a["normalized_alias"], a["role_id"], a["alias_id"])
        for a in role_aliases
        if a["verification_status"] == "VERIFIED"
    ]

    # 1. Verify full seed fuzzy validation: canonical typos, verified-alias typos, thresholds, and traps.
    seed_svc = NormalizationService(
        skill_repo=_CountingEntityRepo([]),
        role_repo=_CountingEntityRepo(seed_role_pairs),
        skill_alias_repo=_CountingAliasRepo([]),
        role_alias_repo=_CountingAliasRepo(seed_alias_pairs),
        taxonomy_cache=TaxonomyCache(ttl_seconds=300.0),
    )

    fuzzy_expectations = [
        # Canonical typos
        ("Backnd Developer", "RL-000036"),
        ("DevOps Enginer", "RL-000039"),
        ("Robotcs Software Engineer", "RL-000094"),
        ("  (Backnd Developer), ", "RL-000036"),
        # Verified-alias typos (proves verified role aliases are indexed in fuzzy candidate pool)
        ("Softwre Engineer", "RL-000030"),
        ("Full Stak Engineer", "RL-000038"),
        ("MLOps Enginer", "RL-000046"),
        ("AppSec Enginer", "RL-000048"),
        ("Andriod Developer", "RL-000040"),
        ("SOC Analst", "RL-000028"),
        # Above 0.82 threshold (13/15 = 0.8667)
        ("DevOps Engine", "RL-000039"),
    ]
    f_res = await seed_svc.normalize_roles(
        BulkNormalizeRequest(items=[text for text, _ in fuzzy_expectations])
    )
    for (text, exp_cid), r in zip(fuzzy_expectations, f_res.results, strict=True):
        assert r.input_name == text
        assert r.status == "SUGGESTED"
        assert r.canonical_id is None
        assert r.preferred_name is None
        assert r.matching_method == "FUZZY_SUGGESTION"
        assert 1 <= len(r.suggestions) <= 3
        assert r.suggestions[0].canonical_id == exp_cid
        assert r.suggestions[0].score >= 0.82
        scores = [s.score for s in r.suggestions]
        assert scores == sorted(scores, reverse=True)

    # Boundary & trap checks: below threshold, short acronyms (< 4 chars), misleading near-matches.
    traps = [
        "DevOps Engin",  # 12/15 = 0.80 < 0.82 threshold
        "QA",
        "AI",
        "ML",
        "PM",
        "SE",
        "IT",
        "HR",
        "CTO",
        "SWE",
        "QA Enginer",
        "Java Developer",
        "Python Developer",
        "Data Science",
        "Machine Learning",
        "Engineer",
        "Manager",
    ]
    trap_res = await seed_svc.normalize_roles(BulkNormalizeRequest(items=traps))
    for r in trap_res.results:
        assert r.status == "UNMATCHED", f"Expected UNMATCHED for {r.input_name!r}, got {r}"
        assert r.canonical_id is None
        assert r.preferred_name is None
        assert r.matching_method is None
        assert r.suggestions == []

    # Short verified aliases must match via exact VERIFIED_ALIAS despite fuzzy_min_length=4.
    short_exact = await seed_svc.normalize_roles(BulkNormalizeRequest(items=["BA", "SRE", "DBA", "HRBP", "BDM"]))
    assert [(r.status, r.canonical_id, r.matching_method) for r in short_exact.results] == [
        ("MATCHED", "RL-000010", "VERIFIED_ALIAS"),
        ("MATCHED", "RL-000072", "VERIFIED_ALIAS"),
        ("MATCHED", "RL-000041", "VERIFIED_ALIAS"),
        ("MATCHED", "RL-000051", "VERIFIED_ALIAS"),
        ("MATCHED", "RL-000059", "VERIFIED_ALIAS"),
    ]

    # 2. Controlled collision guard for roles: duplicate canonicals, alias-vs-canonical, and shared alias.
    collision_svc = NormalizationService(
        skill_repo=_CountingEntityRepo([]),
        role_repo=_CountingEntityRepo(
            [
                ("RL-101", "Data Architect"),
                ("RL-102", "data  architect"),
                ("RL-201", "Platform Engineer"),
                ("RL-202", "Infrastructure Engineer"),
            ]
        ),
        skill_alias_repo=_CountingAliasRepo([]),
        role_alias_repo=_CountingAliasRepo(
            [
                ("platform engineer", "RL-202", "a1"),
                ("shared cloud role", "RL-201", "a2"),
                ("shared cloud role", "RL-202", "a3"),
            ]
        ),
        taxonomy_cache=TaxonomyCache(ttl_seconds=300.0),
    )
    col_res = await collision_svc.normalize_roles(
        BulkNormalizeRequest(items=["Data Architect", "Platform Engineer", "shared cloud role"])
    )
    for item, exp_ids in zip(
        col_res.results,
        (["RL-101", "RL-102"], ["RL-201", "RL-202"], ["RL-201", "RL-202"]),
        strict=True,
    ):
        assert item.status == "SUGGESTED"
        assert item.canonical_id is None
        assert item.preferred_name is None
        assert item.matching_method == "FUZZY_SUGGESTION"
        assert [s.canonical_id for s in item.suggestions] == exp_ids
        assert all(s.score == 1.0 for s in item.suggestions)


@pytest.mark.anyio
async def test_role_normalization_regression_protection_and_cache_isolation(client, admin_headers, user_headers):
    await _seed_full_taxonomy(include_skills=True)

    # Verify SQL and .NET skill normalization remain unaffected.
    skill_res = await client.post(
        "/ssks/normalize/skills",
        headers=user_headers,
        json={"items": ["SQL", ".NET", "NET"]},
    )
    assert skill_res.status_code == 200
    s_items = skill_res.json()["results"]
    assert s_items[0]["canonical_id"] == "SK-000919"
    assert s_items[0]["matching_method"] == "VERIFIED_ALIAS"
    assert s_items[1]["canonical_id"] == "SK-001208"
    assert s_items[1]["matching_method"] == "VERIFIED_ALIAS"
    assert s_items[2]["canonical_id"] is None

    # Role normalization preserves isolated cache slots (verify role mutation does not drop skills and vice versa).
    skill_repo = _CountingEntityRepo([("SK-000919", "Structured query language SQL")])
    skill_alias_repo = _CountingAliasRepo([("sql", "SK-000919", "s1")])
    role_repo = _CountingEntityRepo([("RL-000036", "Backend Developer")])
    role_alias_repo = _CountingAliasRepo([("back end developer", "RL-000036", "r1")])
    cache = TaxonomyCache(ttl_seconds=300.0)
    svc = NormalizationService(
        skill_repo=skill_repo,
        role_repo=role_repo,
        skill_alias_repo=skill_alias_repo,
        role_alias_repo=role_alias_repo,
        taxonomy_cache=cache,
    )

    await svc.normalize_skills(BulkNormalizeRequest(items=["SQL"]))
    await svc.normalize_roles(BulkNormalizeRequest(items=["Backend Developer"]))
    assert (skill_repo.calls, role_repo.calls) == (1, 1)

    cache.invalidate_roles()
    await svc.normalize_skills(BulkNormalizeRequest(items=["SQL"]))
    assert skill_repo.calls == 1
    await svc.normalize_roles(BulkNormalizeRequest(items=["back end developer"]))
    assert role_repo.calls == 2

    cache.invalidate_skills()
    await svc.normalize_roles(BulkNormalizeRequest(items=["Backend Developer"]))
    assert role_repo.calls == 2

    # HTTP mutation on role alias immediately invalidates role cache while skill endpoints remain intact.
    create_alias = await client.post(
        "/ssks/roles/RL-000094/aliases",
        headers=admin_headers,
        json={"alias_text": "ROS2 Robotics Engineer", "verification_status": "VERIFIED"},
    )
    assert create_alias.status_code == 201
    norm_new = await client.post(
        "/ssks/normalize/roles",
        headers=user_headers,
        json={"items": ["ROS2 Robotics Engineer"]},
    )
    assert norm_new.status_code == 200
    assert norm_new.json()["results"][0]["canonical_id"] == "RL-000094"


@pytest.mark.anyio
async def test_role_normalization_api_contract_validation_and_auth(
    client, user_headers, hr_headers, admin_headers, service_headers, monkeypatch
):
    await _seed_full_taxonomy()

    # Supported auth mechanisms (user, hr, admin JWTs; X-Internal-Service-Key; alt X-Service-Key)
    alt_service_headers = {"X-Service-Key": get_settings().internal_service_key}
    for headers in (user_headers, hr_headers, admin_headers, service_headers, alt_service_headers):
        res = await client.post(
            "/ssks/normalize/roles",
            headers=headers,
            json={"items": ["Backend Developer"]},
        )
        assert res.status_code == 200
        payload = res.json()
        assert list(payload.keys()) == ["results"]
        item = payload["results"][0]
        assert list(item.keys()) == [
            "input_name",
            "status",
            "canonical_id",
            "preferred_name",
            "matching_method",
            "suggestions",
        ]

    # Auth failure paths
    assert (await client.post("/ssks/normalize/roles", json={"items": ["Backend Developer"]})).status_code == 401
    assert (
        await client.post(
            "/ssks/normalize/roles",
            headers={"X-Internal-Service-Key": "invalid-service-key"},
            json={"items": ["Backend Developer"]},
        )
    ).status_code == 401
    expired_tok = make_jwt(role="user", expires_delta=timedelta(minutes=-5))
    assert (
        await client.post(
            "/ssks/normalize/roles",
            headers={"Authorization": f"Bearer {expired_tok}"},
            json={"items": ["Backend Developer"]},
        )
    ).status_code == 401

    with monkeypatch.context() as mp:
        mp.setenv("INTERNAL_SERVICE_KEY", "")
        get_settings.cache_clear()
        try:
            assert (
                await client.post(
                    "/ssks/normalize/roles",
                    headers={"X-Internal-Service-Key": "anything"},
                    json={"items": ["Backend Developer"]},
                )
            ).status_code == 503
        finally:
            mp.undo()
            get_settings.cache_clear()

    # Contract inputs: ordering, duplicates with distinct raw formatting, empty & whitespace-only, 500 max batch
    contract_items = [
        "Backend Developer",
        "backend developer",
        "Software Engineer",
        "Software Enginer",
        "Generative AI Engineer",
        "",
        "   ",
    ]
    c_res = await client.post("/ssks/normalize/roles", headers=service_headers, json={"items": contract_items})
    assert c_res.status_code == 200
    c_results = c_res.json()["results"]
    assert [r["input_name"] for r in c_results] == contract_items
    assert c_results[0]["canonical_id"] == "RL-000036"
    assert c_results[1]["canonical_id"] == "RL-000036"
    assert c_results[2]["canonical_id"] == "RL-000030"
    assert c_results[3]["status"] == "SUGGESTED" and c_results[3]["canonical_id"] is None
    assert c_results[4]["status"] == "UNMATCHED" and c_results[4]["canonical_id"] is None
    assert c_results[5]["status"] == "UNMATCHED" and c_results[5]["canonical_id"] is None
    assert c_results[6]["status"] == "UNMATCHED" and c_results[6]["canonical_id"] is None

    max_batch = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": ["Backend Developer"] * 500},
    )
    assert max_batch.status_code == 200
    assert len(max_batch.json()["results"]) == 500

    # Validation rejections (HTTP 422)
    invalid_payloads = [
        {"items": []},
        {"items": ["Backend Developer"] * 501},
        {"items": [123]},
        {"items": ["Backend Developer", None]},
        {"items": "Backend Developer"},
        {},
    ]
    for bad_payload in invalid_payloads:
        bad_res = await client.post("/ssks/normalize/roles", headers=service_headers, json=bad_payload)
        assert bad_res.status_code == 422, f"Expected 422 for {bad_payload!r}, got {bad_res.status_code}"


@pytest.mark.anyio
async def test_role_normalization_offloads_large_fuzzy_batch_without_blocking_event_loop():
    roles = _load_csv("roles.csv")
    role_aliases = _load_csv("role_aliases.csv")
    svc = NormalizationService(
        skill_repo=_CountingEntityRepo([]),
        role_repo=_CountingEntityRepo([(r["role_id"], r["preferred_name"]) for r in roles if r["status"] == "ACTIVE"]),
        skill_alias_repo=_CountingAliasRepo([]),
        role_alias_repo=_CountingAliasRepo(
            [
                (a["normalized_alias"], a["role_id"], a["alias_id"])
                for a in role_aliases
                if a["verification_status"] == "VERIFIED"
            ]
        ),
        taxonomy_cache=TaxonomyCache(ttl_seconds=300.0),
    )

    # Warm role cache first.
    await svc.normalize_roles(BulkNormalizeRequest(items=["Backend Developer"]))

    heavy_batch = [f"Unmatched Niche Specialist Role {i}" for i in range(500)]
    heartbeat_lags_ms: list[float] = []
    finished = False

    async def heartbeat():
        while not finished:
            start = time.perf_counter()
            await asyncio.sleep(0.01)
            heartbeat_lags_ms.append((time.perf_counter() - start - 0.01) * 1000.0)

    async def run_heavy():
        nonlocal finished
        res = await svc.normalize_roles(BulkNormalizeRequest(items=heavy_batch))
        finished = True
        return res

    heavy_res, _ = await asyncio.gather(run_heavy(), heartbeat())
    assert len(heavy_res.results) == 500
    assert all(r.status == "UNMATCHED" and r.canonical_id is None for r in heavy_res.results)
    # Heartbeats must continue firing while the 500-item RapidFuzz batch runs on the thread pool.
    assert len(heartbeat_lags_ms) >= 3
