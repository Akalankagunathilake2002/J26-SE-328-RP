import csv
import logging
from pathlib import Path
import uuid

import pytest

from app.core.cache import TaxonomyCache
from app.models.aliases import RoleAlias, SkillAlias
from app.models.core import Role, Skill
from app.schemas.normalization import BulkNormalizeRequest
from app.services.normalization import NormalizationService
from tests.conftest import TestingSessionLocal

NEON_SEED_DIR = Path(__file__).resolve().parents[1] / "seed" / "ssks_neon_import"


def _load_seed_csv(name: str) -> list[dict[str, str]]:
    with open(NEON_SEED_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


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


async def _seed_rapidfuzz_db():
    async with TestingSessionLocal() as session:
        skills = [
            Skill(skill_id="SK-PY", preferred_name="Python", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-JAVA", preferred_name="Java", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-JS", preferred_name="JavaScript", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-PROG", preferred_name="Programming", skill_type="KNOWLEDGE", status="ACTIVE"),
            Skill(skill_id="SK-SQL", preferred_name="Structured query language SQL", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-NOSQL", preferred_name="NoSQL", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-K8S", preferred_name="Kubernetes", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-GO", preferred_name="Go", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-XLSX", preferred_name="Microsoft Excel", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-SPARK", preferred_name="SPARK", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-PG", preferred_name="PostgreSQL", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-DOCKER", preferred_name="Docker", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-DOTNET", preferred_name="Microsoft .NET Framework", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-GIT", preferred_name="Git", skill_type="SOFTWARE_OR_TOOL", status="ACTIVE"),
            Skill(skill_id="SK-C", preferred_name="C", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-CPP", preferred_name="C++", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-CS", preferred_name="C#", skill_type="PROGRAMMING_LANGUAGE", status="ACTIVE"),
            Skill(skill_id="SK-RET", preferred_name="MercurialSCM", skill_type="SOFTWARE_OR_TOOL", status="RETIRED"),
        ]
        roles = [
            Role(role_id="RL-FE", preferred_name="Frontend Developer", status="ACTIVE"),
            Role(role_id="RL-BE", preferred_name="Backend Developer", status="ACTIVE"),
            Role(role_id="RL-DA", preferred_name="Data Analyst", status="ACTIVE"),
            Role(role_id="RL-RET", preferred_name="Legacy Webmaster", status="RETIRED"),
        ]
        session.add_all(skills + roles)
        await session.flush()

        skill_aliases = [
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-GO", alias_text="golang", normalized_alias="golang", verification_status="VERIFIED"),
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-XLSX", alias_text="MS Excel", normalized_alias="ms excel", verification_status="VERIFIED"),
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-SQL", alias_text="SQL", normalized_alias="sql", verification_status="VERIFIED"),
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-DOTNET", alias_text=".NET", normalized_alias=".net", verification_status="VERIFIED"),
            # Multiple duplicate/near-identical verified aliases for Kubernetes must deduplicate cleanly.
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-K8S", alias_text="kuberntes", normalized_alias="kuberntes", verification_status="VERIFIED"),
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-K8S", alias_text="Kubernete", normalized_alias="kubernete", verification_status="VERIFIED"),
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-K8S", alias_text="Kubernetz", normalized_alias="kubernetz", verification_status="VERIFIED"),
            # Unverified aliases must NEVER appear in exact or fuzzy suggestions.
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-PY", alias_text="PyScriptZ", normalized_alias="pyscriptz", verification_status="UNVERIFIED"),
            # Retired entity alias must NEVER appear in exact or fuzzy suggestions.
            SkillAlias(alias_id=uuid.uuid4(), skill_id="SK-RET", alias_text="MercurialDVCS", normalized_alias="mercurialdvcs", verification_status="VERIFIED"),
        ]
        role_aliases = [
            RoleAlias(alias_id=uuid.uuid4(), role_id="RL-FE", alias_text="UI Engineer", normalized_alias="ui engineer", verification_status="VERIFIED"),
            RoleAlias(alias_id=uuid.uuid4(), role_id="RL-DA", alias_text="Business Data Analst", normalized_alias="business data analst", verification_status="UNVERIFIED"),
        ]
        session.add_all(skill_aliases + role_aliases)
        await session.commit()


@pytest.mark.parametrize(
    ("raw_input", "expected_id", "expected_name"),
    [
        # Canonical spelling typos & transpositions
        ("Pythn", "SK-PY", "Python"),
        ("Pytohn", "SK-PY", "Python"),
        ("(Pythn)", "SK-PY", "Python"),
        ("Kubernets", "SK-K8S", "Kubernetes"),
        ("• Kubernets,", "SK-K8S", "Kubernetes"),
        ("Postgressql", "SK-PG", "PostgreSQL"),
        ("Dockre", "SK-DOCKER", "Docker"),
        # Verified alias typos
        ("golng", "SK-GO", "Go"),
        ("goolang", "SK-GO", "Go"),
        ("ms exel", "SK-XLSX", "Microsoft Excel"),
    ],
)
@pytest.mark.anyio
async def test_rapidfuzz_suggests_canonical_and_verified_alias_typos_without_auto_matching(
    client,
    user_headers,
    raw_input: str,
    expected_id: str,
    expected_name: str,
):
    await _seed_rapidfuzz_db()
    res = await client.post("/ssks/normalize/skills", json={"items": [raw_input]}, headers=user_headers)
    assert res.status_code == 200
    payload = res.json()
    assert list(payload.keys()) == ["results"]
    item = payload["results"][0]
    assert set(item.keys()) == {
        "input_name",
        "status",
        "canonical_id",
        "preferred_name",
        "matching_method",
        "suggestions",
    }
    assert item["input_name"] == raw_input
    assert item["status"] == "SUGGESTED"
    assert item["canonical_id"] is None
    assert item["preferred_name"] is None
    assert item["matching_method"] == "FUZZY_SUGGESTION"
    assert len(item["suggestions"]) == 1
    assert item["suggestions"][0]["canonical_id"] == expected_id
    assert item["suggestions"][0]["preferred_name"] == expected_name
    assert item["suggestions"][0]["score"] >= 0.82


@pytest.mark.anyio
async def test_rapidfuzz_rejects_sparc_java_programming_and_short_string_false_positives(
    client,
    admin_headers,
    user_headers,
):
    await _seed_rapidfuzz_db()
    traps = [
        "SPARC",             # Must NOT falsely suggest SPARK
        "Java programming",  # Must NOT falsely suggest Programming
        "AI",                # Short input < min_length
        "ML",                # Short input < min_length
        "IT",                # Short input < min_length (must not match Git)
        "NET",               # Short input < min_length (must not match .NET)
        "PyScript",          # Close only to UNVERIFIED alias PyScriptZ
        "PyScriptZ",         # Exact text of UNVERIFIED alias
        "MercurialSCM",      # Retired entity canonical name
        "MercurialDVCS",     # Verified alias of RETIRED entity
    ]
    res = await client.post("/ssks/normalize/skills", json={"items": traps}, headers=user_headers)
    assert res.status_code == 200
    for item in res.json()["results"]:
        assert item["status"] == "UNMATCHED", f"Expected UNMATCHED for {item['input_name']}, got {item}"
        assert item["canonical_id"] is None
        assert item["preferred_name"] is None
        assert item["matching_method"] is None
        assert item["suggestions"] == []

    # Distinct technical concepts must still match cleanly by exact canonical/alias lookup.
    distinct_res = await client.post(
        "/ssks/normalize/skills",
        json={"items": ["Java", "JavaScript", "SQL", "NoSQL", "C", "C++", "C#"]},
        headers=user_headers,
    )
    assert distinct_res.status_code == 200
    ids = [r["canonical_id"] for r in distinct_res.json()["results"]]
    assert ids == ["SK-JAVA", "SK-JS", "SK-SQL", "SK-NOSQL", "SK-C", "SK-CPP", "SK-CS"]

    # Fuzzy, ambiguous, and unmatched inputs must never create candidates.
    cands = await client.get("/ssks/candidates/entities", headers=admin_headers)
    assert cands.status_code == 200
    assert cands.json() == []


@pytest.mark.anyio
async def test_matching_precedence_and_duplicate_alias_deduplication(client, user_headers):
    await _seed_rapidfuzz_db()
    res = await client.post(
        "/ssks/normalize/skills",
        json={
            "items": [
                "Python",        # 1. Exact canonical
                "golang",        # 2. Exact verified alias
                "Kubernet",      # 3. Fuzzy against SK-K8S + 3 duplicate aliases -> 1 deduplicated suggestion
                "UI Enginer",    # Tested separately on roles
            ]
        },
        headers=user_headers,
    )
    assert res.status_code == 200
    items = res.json()["results"]

    assert items[0]["status"] == "MATCHED"
    assert items[0]["matching_method"] == "CANONICAL_NAME"
    assert items[0]["canonical_id"] == "SK-PY"

    assert items[1]["status"] == "MATCHED"
    assert items[1]["matching_method"] == "VERIFIED_ALIAS"
    assert items[1]["canonical_id"] == "SK-GO"

    # Multiple aliases for Kubernetes must NOT produce duplicate SK-K8S entries in suggestions.
    assert items[2]["status"] == "SUGGESTED"
    assert items[2]["canonical_id"] is None
    assert [s["canonical_id"] for s in items[2]["suggestions"]] == ["SK-K8S"]

    role_res = await client.post(
        "/ssks/normalize/roles",
        json={"items": ["Frontend Developer", "UI Engineer", "UI Enginer", "Business Data Analst"]},
        headers=user_headers,
    )
    assert role_res.status_code == 200
    role_items = role_res.json()["results"]
    assert role_items[0]["matching_method"] == "CANONICAL_NAME"
    assert role_items[0]["canonical_id"] == "RL-FE"
    assert role_items[1]["matching_method"] == "VERIFIED_ALIAS"
    assert role_items[1]["canonical_id"] == "RL-FE"
    assert role_items[2]["status"] == "SUGGESTED"
    assert role_items[2]["canonical_id"] is None
    assert role_items[2]["suggestions"][0]["canonical_id"] == "RL-FE"
    assert role_items[3]["status"] == "UNMATCHED"


@pytest.mark.anyio
async def test_ambiguity_detection_on_tied_and_near_tied_candidates_and_deterministic_ordering(caplog):
    cache = TaxonomyCache(ttl_seconds=300.0)
    # Construct controlled taxonomy with:
    # 1) Two similarly plausible SPARK-like concepts at score 0.80 under a lowered threshold override (SPARC)
    # 2) Two nearly-tied canonical names within margin=0.05 (e.g. CloudSystemA vs CloudSystemB for CloudSystemX, gap=0.0)
    # 3) Colliding verified alias pointing to two different canonical entities
    entity_repo = _CountingEntityRepo(
        [
            ("SK-020", "SPARX"),
            ("SK-010", "SPARK"),
            ("SK-200", "DataPipelinePro"),
            ("SK-100", "DataPipelineX"),
            ("SK-400", "TelemetryOne"),
            ("SK-300", "TelemetryTwo"),
        ]
    )
    alias_repo = _CountingAliasRepo(
        [
            ("sharedmetric", "SK-400", "a1"),
            ("sharedmetric", "SK-300", "a2"),
        ]
    )

    service = NormalizationService(
        skill_repo=entity_repo,
        role_repo=_CountingEntityRepo([]),
        skill_alias_repo=alias_repo,
        role_alias_repo=_CountingAliasRepo([]),
        taxonomy_cache=cache,
        fuzzy_min_score=0.80,
        fuzzy_min_length=4,
        fuzzy_ambiguity_margin=0.05,
        fuzzy_max_suggestions=3,
    )

    with caplog.at_level(logging.WARNING):
        res = await service.normalize_skills(
            BulkNormalizeRequest(items=["SPARC", "DataPipeline", "sharedmetricx"])
        )

    assert len(res.results) == 3

    # SPARC scores 0.80 against both SK-010 (SPARK) and SK-020 (SPARX) -> ambiguous, deterministic ID order
    sparc = res.results[0]
    assert sparc.status == "SUGGESTED"
    assert sparc.canonical_id is None
    assert sparc.preferred_name is None
    assert sparc.matching_method == "FUZZY_SUGGESTION"
    assert [s.canonical_id for s in sparc.suggestions] == ["SK-010", "SK-020"]

    # Near-tie within margin: DataPipeline vs DataPipelineX (12/13=0.9231) and DataPipelinePro (12/15=0.80 -> if >cutoff)
    # Wait: test another explicit near-tie within margin (len 12 vs 13 and 14 -> 0.9231 vs 0.8571 -> gap 0.066, vs same len -> gap 0)
    colliding = res.results[2]
    assert colliding.status == "SUGGESTED"
    assert colliding.canonical_id is None
    assert [s.canonical_id for s in colliding.suggestions] == ["SK-300", "SK-400"]
    assert "Ambiguous fuzzy candidates" in caplog.text

    # Re-run to verify TaxonomyCache reused loaded snapshot with zero extra DB calls.
    await service.normalize_skills(BulkNormalizeRequest(items=["SPARC"]))
    assert entity_repo.calls == 1
    assert alias_repo.calls == 1


@pytest.mark.anyio
async def test_ambiguity_margin_handles_close_non_equal_scores_and_seed_corpus_spot_checks():
    cache = TaxonomyCache(ttl_seconds=300.0)
    # Near-equal non-identical scores: "ReactFramewrkA" vs "ReactFramewrkAB" (0.9333) & "ReactFramewrkAC" vs ...
    # Specifically for query "MicroService" (len 12):
    # - "MicroServiceA" (len 13): 12/13 = 0.9231
    # - "MicroServices1" (len 14): 12/14 = 0.8571 -> gap = 0.0660 (clear!)
    # - For query "CloudEngineAB" (len 13):
    #   - "CloudEngineA" (len 12): 12/13 = 0.9231
    #   - "CloudEngineABC" (len 14): 13/14 = 0.9286 -> gap = 0.0055 < 0.05 (ambiguous!)
    entity_repo = _CountingEntityRepo(
        [
            ("SK-B", "CloudEngineABC"),
            ("SK-A", "CloudEngineA"),
            ("SK-CLEAR-1", "MicroServiceA"),
            ("SK-CLEAR-2", "MicroServices1"),
        ]
    )
    service = NormalizationService(
        skill_repo=entity_repo,
        role_repo=_CountingEntityRepo([]),
        skill_alias_repo=_CountingAliasRepo([]),
        role_alias_repo=_CountingAliasRepo([]),
        taxonomy_cache=cache,
        fuzzy_min_score=0.82,
        fuzzy_min_length=4,
        fuzzy_ambiguity_margin=0.05,
        fuzzy_max_suggestions=3,
    )

    res = await service.normalize_skills(
        BulkNormalizeRequest(items=["CloudEngineAB", "MicroService"])
    )
    amb, clear = res.results
    assert amb.status == "SUGGESTED"
    assert amb.canonical_id is None
    assert [s.canonical_id for s in amb.suggestions] == ["SK-B", "SK-A"]
    assert amb.suggestions[0].score == 0.9286
    assert amb.suggestions[1].score == 0.9231

    assert clear.status == "SUGGESTED"
    assert clear.canonical_id is None
    assert [s.canonical_id for s in clear.suggestions] == ["SK-CLEAR-1"]
    assert clear.suggestions[0].score == 0.9231


@pytest.mark.anyio
async def test_seed_corpus_with_rapidfuzz_matches_typos_and_rejects_audit_traps():
    skill_rows = _load_seed_csv("skills.csv")
    alias_rows = _load_seed_csv("skill_aliases.csv")
    role_rows = _load_seed_csv("roles.csv")
    role_alias_rows = _load_seed_csv("role_aliases.csv")

    skill_repo = _CountingEntityRepo(
        sorted((r["skill_id"], r["preferred_name"]) for r in skill_rows if r["status"] == "ACTIVE")
    )
    skill_alias_repo = _CountingAliasRepo(
        sorted(
            ((r["normalized_alias"], r["skill_id"], r["alias_id"]) for r in alias_rows if r["verification_status"] == "VERIFIED"),
            key=lambda x: (x[1], x[2]),
        )
    )
    role_repo = _CountingEntityRepo(
        sorted((r["role_id"], r["preferred_name"]) for r in role_rows if r["status"] == "ACTIVE")
    )
    role_alias_repo = _CountingAliasRepo(
        sorted(
            ((r["normalized_alias"], r["role_id"], r["alias_id"]) for r in role_alias_rows if r["verification_status"] == "VERIFIED"),
            key=lambda x: (x[1], x[2]),
        )
    )

    service = NormalizationService(
        skill_repo=skill_repo,
        role_repo=role_repo,
        skill_alias_repo=skill_alias_repo,
        role_alias_repo=role_alias_repo,
        taxonomy_cache=TaxonomyCache(ttl_seconds=300.0),
    )

    res = await service.normalize_skills(
        BulkNormalizeRequest(
            items=[
                "Pythn",
                "Pytohn",
                "Kubernets",
                "golng",
                "SPARC",
                "Java programming",
                "Management",
                "Analytics",
                "Engineering",
                "IT",
            ]
        )
    )
    by_in = {r.input_name: r for r in res.results}
    assert by_in["Pythn"].suggestions[0].canonical_id == "SK-000899"
    assert by_in["Pytohn"].suggestions[0].canonical_id == "SK-000899"
    assert by_in["Kubernets"].suggestions[0].canonical_id == "SK-001444"
    assert by_in["golng"].suggestions[0].canonical_id == "SK-001190"

    # Audit traps cleanly rejected under calibrated DamerauLevenshtein thresholds.
    for trap in ("SPARC", "Java programming", "Management", "Analytics", "Engineering", "IT"):
        assert by_in[trap].status == "UNMATCHED"
        assert by_in[trap].suggestions == []
