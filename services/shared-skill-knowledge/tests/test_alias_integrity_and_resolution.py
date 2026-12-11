import csv
from pathlib import Path
import uuid

import pytest

from app.core.text import normalize_name
from app.models.aliases import RoleAlias, SkillAlias
from app.models.core import Role, Skill
from app.schemas.normalization import BulkNormalizeRequest
from app.services.normalization import NormalizationService
from tests.conftest import TestingSessionLocal

NEON_SEED_DIR = Path(__file__).resolve().parents[1] / "seed" / "ssks_neon_import"


def _load_seed_csv(name: str) -> list[dict[str, str]]:
    with open(NEON_SEED_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class _CsvEntityRepo:
    """In-memory active entity repository backed by ssks_neon_import CSV rows."""

    def __init__(self, rows: list[dict[str, str]], id_col: str):
        self._pairs = sorted(
            (r[id_col], r["preferred_name"])
            for r in rows
            if r["status"] == "ACTIVE"
        )

    async def list_id_name_pairs(self, *, active_only: bool = False) -> list[tuple[str, str]]:
        return list(self._pairs)


class _CsvAliasRow:
    def __init__(self, row: dict[str, str], id_col: str):
        self.alias_id = row["alias_id"]
        setattr(self, id_col, row[id_col])
        self.alias_text = row["alias_text"]
        self.normalized_alias = row["normalized_alias"]
        self.verification_status = row["verification_status"]


class _CsvAliasRepo:
    """In-memory verified alias repository backed by ssks_neon_import CSV rows."""

    def __init__(self, rows: list[dict[str, str]], id_col: str):
        self._id_col = id_col
        self._rows = [_CsvAliasRow(r, id_col) for r in rows if r["verification_status"] == "VERIFIED"]

    async def get_verified_by_normalized_aliases(self, normalized_aliases: set[str]):
        return sorted(
            (r for r in self._rows if r.normalized_alias in normalized_aliases),
            key=lambda r: (getattr(r, self._id_col), r.alias_id),
        )


def test_seed_aliases_have_no_collisions_or_integrity_errors():
    skills = {r["skill_id"]: r for r in _load_seed_csv("skills.csv")}
    roles = {r["role_id"]: r for r in _load_seed_csv("roles.csv")}
    sources = {r["source_id"] for r in _load_seed_csv("knowledge_sources.csv")}
    skill_aliases = _load_seed_csv("skill_aliases.csv")
    role_aliases = _load_seed_csv("role_aliases.csv")

    assert "SRC-SSKS_CURATION" in sources

    sk_canon_norms = {normalize_name(s["preferred_name"]): sid for sid, s in skills.items() if s["status"] == "ACTIVE"}
    seen_sk_ids = set()
    seen_sk_norms = set()
    for row in skill_aliases:
        aid = row["alias_id"]
        assert aid not in seen_sk_ids
        seen_sk_ids.add(aid)
        assert row["skill_id"] in skills
        assert skills[row["skill_id"]]["status"] == "ACTIVE"
        assert row["verification_status"] == "VERIFIED"
        assert row["normalized_alias"] == normalize_name(row["alias_text"])
        assert row["normalized_alias"] not in sk_canon_norms
        assert row["normalized_alias"] not in seen_sk_norms
        seen_sk_norms.add(row["normalized_alias"])
        if row["source_id"] != "NULL":
            assert row["source_id"] in sources

    rl_canon_norms = {normalize_name(r["preferred_name"]): rid for rid, r in roles.items() if r["status"] == "ACTIVE"}
    seen_rl_ids = set()
    seen_rl_norms = set()
    for row in role_aliases:
        aid = row["alias_id"]
        assert aid not in seen_rl_ids
        seen_rl_ids.add(aid)
        assert row["role_id"] in roles
        assert roles[row["role_id"]]["status"] == "ACTIVE"
        assert row["verification_status"] == "VERIFIED"
        assert row["normalized_alias"] == normalize_name(row["alias_text"])
        assert row["normalized_alias"] not in rl_canon_norms
        assert row["normalized_alias"] not in seen_rl_norms
        seen_rl_norms.add(row["normalized_alias"])


@pytest.mark.anyio
async def test_remediated_seed_normalization_resolution_and_negatives():
    service = NormalizationService(
        skill_repo=_CsvEntityRepo(_load_seed_csv("skills.csv"), "skill_id"),
        role_repo=_CsvEntityRepo(_load_seed_csv("roles.csv"), "role_id"),
        skill_alias_repo=_CsvAliasRepo(_load_seed_csv("skill_aliases.csv"), "skill_id"),
        role_alias_repo=_CsvAliasRepo(_load_seed_csv("role_aliases.csv"), "role_id"),
    )

    skill_res = await service.normalize_skills(
        BulkNormalizeRequest(
            items=[
                "SQL",
                ".NET",
                "MS Excel",
                "Visual Studio",
                "Agile",
                "data analysis",
                "CSS",
                "git",
                "Python",
                "AWS",
                "k8s",
                "golang",
                "NodeJS",
                "Node JS",
                "ReactJS",
                "Mocha",
                "big data",
                "metadata",
                "NOC",
                "CI/CD",
                "iOS",
            ]
        )
    )
    by_input = {r.input_name: r for r in skill_res.results}

    # Corrected aliases resolve to intended canonical IDs.
    assert by_input["SQL"].status == "MATCHED"
    assert by_input["SQL"].canonical_id == "SK-000919"
    assert by_input["SQL"].matching_method == "VERIFIED_ALIAS"

    assert by_input[".NET"].status == "MATCHED"
    assert by_input[".NET"].canonical_id == "SK-001208"

    assert by_input["MS Excel"].status == "MATCHED"
    assert by_input["MS Excel"].canonical_id == "SK-000862"

    assert by_input["Visual Studio"].status == "MATCHED"
    assert by_input["Visual Studio"].canonical_id == "SK-001219"

    assert by_input["Agile"].status == "MATCHED"
    assert by_input["Agile"].canonical_id == "SK-000029"

    assert by_input["data analysis"].status == "MATCHED"
    assert by_input["data analysis"].canonical_id == "SK-000124"

    # Canonical names no longer collided by broad ESCO aliases.
    assert by_input["CSS"].status == "MATCHED"
    assert by_input["CSS"].canonical_id == "SK-000657"
    assert by_input["CSS"].matching_method == "CANONICAL_NAME"

    assert by_input["git"].status == "MATCHED"
    assert by_input["git"].canonical_id == "SK-001189"
    assert by_input["git"].matching_method == "CANONICAL_NAME"

    assert by_input["Python"].status == "MATCHED"
    assert by_input["Python"].canonical_id == "SK-000899"
    assert by_input["Python"].matching_method == "CANONICAL_NAME"

    # New verified aliases resolve cleanly.
    assert by_input["AWS"].canonical_id == "SK-000790"
    assert by_input["k8s"].canonical_id == "SK-001444"
    assert by_input["golang"].canonical_id == "SK-001190"
    assert by_input["NodeJS"].canonical_id == "SK-001222"
    assert by_input["Node JS"].canonical_id == "SK-001222"
    assert by_input["ReactJS"].canonical_id == "SK-001606"

    # Removed erroneous aliases no longer match wrong canonical IDs.
    assert by_input["Mocha"].status != "MATCHED"
    assert by_input["Mocha"].canonical_id is None
    assert by_input["big data"].status != "MATCHED"
    assert by_input["metadata"].status != "MATCHED"
    assert by_input["NOC"].status != "MATCHED"

    # Approved C02 handover aliases resolve cleanly to canonical targets.
    assert by_input["CI/CD"].status == "MATCHED"
    assert by_input["CI/CD"].canonical_id == "SK-001746"
    assert by_input["iOS"].status == "MATCHED"
    assert by_input["iOS"].canonical_id == "SK-001497"

    # Role canonical collisions fixed.
    role_res = await service.normalize_roles(
        BulkNormalizeRequest(items=["Product Manager", "Scrum Master", "Data Engineer"])
    )
    role_by_input = {r.input_name: r for r in role_res.results}
    assert role_by_input["Product Manager"].canonical_id == "RL-000049"
    assert role_by_input["Scrum Master"].canonical_id == "RL-000050"
    assert role_by_input["Data Engineer"].canonical_id == "RL-000005"


@pytest.mark.anyio
async def test_runtime_collision_detection_and_deterministic_resolution(client, admin_headers, hr_headers, user_headers):
    async with TestingSessionLocal() as session:
        session.add_all(
            [
                Skill(
                    skill_id="SK-000657",
                    preferred_name="CSS",
                    skill_type="KNOWLEDGE",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-000557",
                    preferred_name="style sheet languages",
                    skill_type="KNOWLEDGE",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-000919",
                    preferred_name="Structured query language SQL",
                    skill_type="SOFTWARE_OR_TOOL",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-000499",
                    preferred_name="database management systems",
                    skill_type="KNOWLEDGE",
                    status="ACTIVE",
                ),
                Skill(
                    skill_id="SK-001444",
                    preferred_name="Kubernetes",
                    skill_type="SOFTWARE_OR_TOOL",
                    status="ACTIVE",
                ),
                Role(role_id="RL-000049", preferred_name="Product Manager", status="ACTIVE"),
                Role(role_id="RL-000020", preferred_name="Marketing Managers", status="ACTIVE"),
            ]
        )
        await session.flush()

        # DB partial unique index prevents duplicate verified aliases; simulate canonical-vs-alias & single verified alias here
        session.add_all(
            [
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-000557",
                    alias_text="CSS",
                    normalized_alias="css",
                    verification_status="VERIFIED",
                ),
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-000919",
                    alias_text="SQL",
                    normalized_alias="sql",
                    verification_status="VERIFIED",
                ),
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-001444",
                    alias_text="k8s",
                    normalized_alias="k8s",
                    verification_status="VERIFIED",
                ),
                SkillAlias(
                    alias_id=uuid.uuid4(),
                    skill_id="SK-001444",
                    alias_text="Kube",
                    normalized_alias="kube",
                    verification_status="UNVERIFIED",
                ),
                RoleAlias(
                    alias_id=uuid.uuid4(),
                    role_id="RL-000020",
                    alias_text="Product Manager",
                    normalized_alias="product manager",
                    verification_status="VERIFIED",
                ),
            ]
        )
        await session.commit()

    # Verify NormalizationService handles in-memory multi-target verified alias collisions defensively.
    mem_norm = NormalizationService(
        skill_repo=_CsvEntityRepo(
            [
                {"skill_id": "SK-000499", "preferred_name": "database management systems", "status": "ACTIVE"},
                {"skill_id": "SK-000919", "preferred_name": "Structured query language SQL", "status": "ACTIVE"},
            ],
            "skill_id",
        ),
        role_repo=_CsvEntityRepo([], "role_id"),
        skill_alias_repo=_CsvAliasRepo(
            [
                {"alias_id": "a1", "skill_id": "SK-000919", "alias_text": "SQL", "normalized_alias": "sql", "verification_status": "VERIFIED"},
                {"alias_id": "a2", "skill_id": "SK-000499", "alias_text": "sql", "normalized_alias": "sql", "verification_status": "VERIFIED"},
            ],
            "skill_id",
        ),
        role_alias_repo=_CsvAliasRepo([], "role_id"),
    )
    mem_sql = (await mem_norm.normalize_skills(BulkNormalizeRequest(items=["SQL"]))).results[0]
    assert mem_sql.status == "SUGGESTED"
    assert mem_sql.canonical_id is None
    assert mem_sql.matching_method == "FUZZY_SUGGESTION"
    assert [s.canonical_id for s in mem_sql.suggestions] == ["SK-000499", "SK-000919"]

    # Canonical-vs-alias collision (CSS) must not silently match; unique SQL/k8s resolve deterministically.
    res = await client.post(
        "/ssks/normalize/skills",
        headers=user_headers,
        json={"items": ["CSS", "SQL", "k8s", "Kube", "Kubernets", "UnknownTermXYZ"]},
    )
    assert res.status_code == 200
    payload = res.json()
    assert list(payload.keys()) == ["results"]
    results = {item["input_name"]: item for item in payload["results"]}

    # Contract fields preserved on every result item.
    expected_keys = {"input_name", "status", "canonical_id", "preferred_name", "matching_method", "suggestions"}
    for item in payload["results"]:
        assert set(item.keys()) == expected_keys

    assert results["CSS"]["status"] == "SUGGESTED"
    assert results["CSS"]["canonical_id"] is None
    assert results["CSS"]["preferred_name"] is None
    assert results["CSS"]["matching_method"] == "FUZZY_SUGGESTION"
    assert [s["canonical_id"] for s in results["CSS"]["suggestions"]] == ["SK-000557", "SK-000657"]

    assert results["SQL"]["status"] == "MATCHED"
    assert results["SQL"]["canonical_id"] == "SK-000919"
    assert results["SQL"]["matching_method"] == "VERIFIED_ALIAS"

    # Duplicate verified aliases pointing to the same entity resolve deterministically.
    assert results["k8s"]["status"] == "MATCHED"
    assert results["k8s"]["canonical_id"] == "SK-001444"
    assert results["k8s"]["matching_method"] == "VERIFIED_ALIAS"

    # Unverified alias is not matched.
    assert results["Kube"]["status"] != "MATCHED"
    assert results["Kube"]["canonical_id"] is None

    # Fuzzy suggestion keeps canonical_id=None.
    assert results["Kubernets"]["status"] == "SUGGESTED"
    assert results["Kubernets"]["canonical_id"] is None
    assert results["Kubernets"]["suggestions"][0]["canonical_id"] == "SK-001444"

    # Unmatched term remains unmatched and triggers zero candidate creation.
    assert results["UnknownTermXYZ"]["status"] == "UNMATCHED"
    assert results["UnknownTermXYZ"]["canonical_id"] is None
    cands_res = await client.get("/ssks/candidates/entities", headers=hr_headers)
    assert cands_res.status_code == 200
    assert cands_res.json() == []

    # Role canonical-vs-alias collision also detected deterministically.
    role_res = await client.post(
        "/ssks/normalize/roles",
        headers=user_headers,
        json={"items": ["Product Manager"]},
    )
    assert role_res.status_code == 200
    role_item = role_res.json()["results"][0]
    assert role_item["status"] == "SUGGESTED"
    assert role_item["canonical_id"] is None
    assert [s["canonical_id"] for s in role_item["suggestions"]] == ["RL-000020", "RL-000049"]

    # Alias API blocks creating a new verified alias colliding with a different canonical preferred name.
    collide_create = await client.post(
        "/ssks/skills/SK-000499/aliases",
        headers=admin_headers,
        json={"alias_text": "Kubernetes", "verification_status": "VERIFIED"},
    )
    assert collide_create.status_code == 409
    assert "collides with canonical skill" in collide_create.json()["detail"].lower()

    # Creating as UNVERIFIED is permitted, while verifying it is blocked by collision guard.
    unver_create = await client.post(
        "/ssks/skills/SK-000499/aliases",
        headers=admin_headers,
        json={"alias_text": "Kubernetes", "verification_status": "UNVERIFIED"},
    )
    assert unver_create.status_code == 201
    unver_id = unver_create.json()["alias_id"]
    verify_block = await client.patch(
        f"/ssks/aliases/skills/{unver_id}/verify",
        headers=admin_headers,
        json={"verification_status": "VERIFIED"},
    )
    assert verify_block.status_code == 409
