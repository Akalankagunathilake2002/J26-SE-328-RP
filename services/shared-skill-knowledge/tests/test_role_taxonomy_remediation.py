import csv
from pathlib import Path
import uuid

import pytest

from app.core.cache import get_taxonomy_cache
from app.models.aliases import RoleAlias
from app.models.core import Domain, Role
from app.models.relationships import RoleDomain
from app.models.sources import KnowledgeSource
from tests.conftest import TestingSessionLocal

SEED_DIR = Path(__file__).resolve().parents[1] / "seed" / "ssks_neon_import"


def _load_csv(name: str) -> list[dict[str, str]]:
    with open(SEED_DIR / name, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


async def _seed_roles_from_csv() -> None:
    """Populate isolated test DB with updated role taxonomy, domains, sources, and aliases."""
    domains = _load_csv("domains.csv")
    sources = _load_csv("knowledge_sources.csv")
    roles = _load_csv("roles.csv")
    role_domains = _load_csv("role_domains.csv")
    role_aliases = _load_csv("role_aliases.csv")

    source_uuid_by_code = {
        "SRC-C02_CUSTOM": uuid.UUID("c89373b3-5d19-5389-abe7-8e56418158aa"),
        "SRC-ESCO": uuid.UUID("d9360e4c-155c-577b-802e-e64f907a224c"),
        "SRC-ONET": uuid.UUID("84da183a-25f3-5e38-b453-30e9d12bccf0"),
        "SRC-ONET_SOFTWARE": uuid.UUID("f1659f2d-c48f-5067-8c93-46e6d41652d1"),
        "SRC-SSKS_CURATION": uuid.UUID("c77d3f89-c870-552e-8dc4-186309a1b203"),
    }

    async with TestingSessionLocal() as session:
        for d in domains:
            session.add(
                Domain(
                    domain_id=d["domain_id"],
                    name=d["name"],
                    code=d["code"],
                    description=d["description"],
                    status=d["status"],
                )
            )
        for s in sources:
            session.add(
                KnowledgeSource(
                    source_id=source_uuid_by_code[s["source_id"]],
                    source_code=s["source_code"],
                    source_name=s["source_name"],
                    source_version=s["source_version"],
                )
            )
        for r in roles:
            session.add(
                Role(
                    role_id=r["role_id"],
                    preferred_name=r["preferred_name"],
                    description=r["description"],
                    status=r["status"],
                )
            )
        await session.flush()

        for rd in role_domains:
            session.add(RoleDomain(role_id=rd["role_id"], domain_id=rd["domain_id"]))

        for a in role_aliases:
            src_id = source_uuid_by_code.get(a["source_id"]) if a["source_id"] != "NULL" else None
            session.add(
                RoleAlias(
                    alias_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"test:{a['alias_id']}"),
                    role_id=a["role_id"],
                    alias_text=a["alias_text"],
                    normalized_alias=a["normalized_alias"],
                    source_id=src_id,
                    verification_status=a["verification_status"],
                )
            )
        await session.commit()
    get_taxonomy_cache().clear()


@pytest.mark.anyio
async def test_remediated_role_aliases_and_domain_coverage(client, user_headers, service_headers):
    await _seed_roles_from_csv()

    # Verify RL-000094 has DOM-IT domain association.
    dom_res = await client.get("/ssks/roles/RL-000094/domains", headers=user_headers)
    assert dom_res.status_code == 200
    assert [d["domain_id"] for d in dom_res.json()] == ["DOM-IT"]

    # 1. All 32 reassigned aliases resolve to their approved canonical roles.
    reassigned_cases = [
        ("Back End Developer", "RL-000036"),
        ("Back End Engineer", "RL-000036"),
        ("Back End Software Engineer", "RL-000036"),
        ("Front End Developer", "RL-000037"),
        ("Front End Engineer", "RL-000037"),
        ("Front End React Developer", "RL-000037"),
        ("Front End Software Engineer", "RL-000037"),
        ("Front End Web Developer", "RL-000037"),
        ("Full Stack Engineer", "RL-000038"),
        ("Full Stack Software Engineer", "RL-000038"),
        ("Full Stack Web Developer", "RL-000038"),
        ("Embedded Software Engineer", "RL-000008"),
        ("Embedded Engineer", "RL-000008"),
        ("Cybersecurity Engineer", "RL-000048"),
        ("Test Automation Engineer", "RL-000044"),
        ("Automation Tester", "RL-000044"),
        ("Quality Assurance Automation Engineer (QA Automation Engineer)", "RL-000044"),
        ("Extract Transform Load Developer", "RL-000005"),
        ("Application Integration Engineer", "RL-000075"),
        ("Mobile Device Developer", "RL-000040"),
        ("HRIS Analyst (Human Resources Information System Analyst)", "RL-000082"),
        ("DevOps Engineer (Development Operations Engineer)", "RL-000039"),
        ("DevOps Developer (Development and Operations Developer)", "RL-000039"),
        ("AI Engineer (Artificial Intelligence Engineer)", "RL-000047"),
        ("Artificial Intelligence Specialist (AI Specialist)", "RL-000047"),
        ("AI Specialist (Artificial Intelligence Specialist)", "RL-000047"),
        ("NLP Engineer (Natural Language Processing Engineer)", "RL-000047"),
        ("Software Quality Engineer (SQE)", "RL-000031"),
        ("User Interface and User Experience Designer (UI/UX Designer)", "RL-000045"),
        ("HR Business Partner (Human Resources Business Partner)", "RL-000051"),
        ("HR Generalist (Human Resources Generalist)", "RL-000052"),
        ("UI Developer (User Interface Developer)", "RL-000037"),
    ]
    res_reassigned = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": [title for title, _ in reassigned_cases]},
    )
    assert res_reassigned.status_code == 200
    for item, (title, expected_id) in zip(res_reassigned.json()["results"], reassigned_cases, strict=True):
        assert item["input_name"] == title
        assert item["status"] == "MATCHED", f"Expected MATCHED for {title}, got {item}"
        assert item["canonical_id"] == expected_id
        assert item["matching_method"] == "VERIFIED_ALIAS"

    # 2. All 10 newly added IT aliases resolve to their approved canonical roles.
    added_cases = [
        ("NLP Engineer", "RL-000047"),
        ("MLOps Engineer", "RL-000046"),
        ("DevSecOps Engineer", "RL-000039"),
        ("Application Security Engineer", "RL-000048"),
        ("AppSec Engineer", "RL-000048"),
        ("iOS Developer", "RL-000040"),
        ("Android Developer", "RL-000040"),
        ("Solutions Architect", "RL-000070"),
        ("SOC Analyst", "RL-000028"),
        ("Cybersecurity Specialist", "RL-000028"),
    ]
    res_added = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": [title for title, _ in added_cases]},
    )
    assert res_added.status_code == 200
    for item, (title, expected_id) in zip(res_added.json()["results"], added_cases, strict=True):
        assert item["input_name"] == title
        assert item["status"] == "MATCHED", f"Expected MATCHED for {title}, got {item}"
        assert item["canonical_id"] == expected_id
        assert item["matching_method"] == "VERIFIED_ALIAS"


@pytest.mark.anyio
async def test_remediated_role_removals_holds_and_500_batch_invariants(client, service_headers):
    await _seed_roles_from_csv()

    # 1. Removed aliases must never produce MATCHED canonical IDs.
    removed_inputs = [
        "Data Science Intern",
        "senior project manager",
        "compensation lead",
        "IT security chief",
        "ICT security chief",
        "embedded software developerl embedded systems engineer",
        "UI Designer (User Interface Designer)",
        "User Experience Designer (UX Designer)",
        "User Interface Designer (UI Designer)",
        "Software Requirements Engineer (SRE)",
        "Project Manager (PM)",
        "BD Manager (Business Development Manager)",
        "Bug Bounty Hunter",
        "Malware Analyst",
        "Software Installer",
        "Tableau Developer",
        "Digital Solutions Manager",
        "Scientist",
        "Prisoner Classification Interviewer",
        "Enlisted Advisor",
        "Business Intelligence Engineer",
    ]
    res_removed = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": removed_inputs},
    )
    assert res_removed.status_code == 200
    for item in res_removed.json()["results"]:
        assert item["status"] != "MATCHED", f"Removed alias still matched: {item}"
        assert item["canonical_id"] is None

    # 2. Explicitly held items must remain un-promoted (canonical_id is None).
    held_inputs = [
        "QA Engineer",
        "Quality Assurance Engineer",
        "SQA Engineer",
        "Generative AI Engineer",
        "GenAI Engineer",
        "Platform Engineer",
        "Analytics Engineer",
        "Penetration Tester",
        "UI/UX Architect",
        "Cloud Architect",
    ]
    res_held = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": held_inputs},
    )
    assert res_held.status_code == 200
    for item in res_held.json()["results"]:
        assert item["status"] != "MATCHED", f"Held item must not auto-match: {item}"
        assert item["canonical_id"] is None

    # 3. Canonical names, fuzzy typos, unmatched controls, duplicates, and 500-item batch invariant.
    base_items = [
        ("Backend Developer", "MATCHED", "RL-000036", "CANONICAL_NAME"),
        ("Backend Developer", "MATCHED", "RL-000036", "CANONICAL_NAME"),
        ("Robotics Software Engineer", "MATCHED", "RL-000094", "CANONICAL_NAME"),
        ("Software Enginer", "SUGGESTED", None, "FUZZY_SUGGESTION"),
        ("Quantum Underwater Architect", "UNMATCHED", None, None),
        ("", "UNMATCHED", None, None),
    ]
    batch_500 = ([t for t, _, _, _ in base_items] * 84)[:500]
    res_500 = await client.post(
        "/ssks/normalize/roles",
        headers=service_headers,
        json={"items": batch_500},
    )
    assert res_500.status_code == 200
    results_500 = res_500.json()["results"]
    assert len(results_500) == 500

    for idx, result in enumerate(results_500):
        expected_in, expected_status, expected_cid, expected_method = base_items[idx % len(base_items)]
        assert result["input_name"] == expected_in
        assert result["status"] == expected_status
        assert result["canonical_id"] == expected_cid
        assert result["matching_method"] == expected_method
        if result["status"] != "MATCHED":
            assert result["canonical_id"] is None
            assert result["preferred_name"] is None
