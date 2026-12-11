"""Database-independent verification of C03 v1.2 ORM alignment against 001_v1_2_readiness_schema.sql."""

import re
import sys
import warnings
from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import RelationshipProperty, configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

import app.db as app_db  # noqa: E402
import app.db.session as db_session  # noqa: E402
import app.main  # noqa: E402, F401
import app.models as app_models  # noqa: E402
import app.models.cache as legacy_cache  # noqa: E402, F401
from app.db.base import Base  # noqa: E402

MIGRATION_001_PATH = SERVICE_ROOT / "migrations" / "001_v1_2_readiness_schema.sql"
MIGRATION_004_PATH = SERVICE_ROOT / "migrations" / "004_v1_2_preserve_nullable_requirement_flags.sql"
MIGRATION_006_PATH = SERVICE_ROOT / "migrations" / "006_v1_2_discovery_telemetry_and_partial_status.sql"

EXPECTED_18_TABLES = {
    "readiness.user_skill_profiles",
    "readiness.user_skill_profile_skills",
    "readiness.skill_evidence",
    "readiness.user_profile_education",
    "readiness.user_profile_experience",
    "readiness.industry_profiles",
    "readiness.industry_profile_requirements",
    "readiness.industry_skill_evidence",
    "readiness.industry_profile_education",
    "readiness.industry_profile_experience",
    "readiness.analyses",
    "readiness.analysis_skill_results",
    "readiness.analysis_priority_skills",
    "readiness.analysis_reports",
    "readiness.candidate_discovery_runs",
    "readiness.analysis_education_results",
    "readiness.analysis_experience_results",
    "readiness.analysis_experience_evidence",
}

EXPECTED_GOVERNANCE_TABLES = {
    "readiness.engine_settings",
    "readiness.scoring_config_snapshots",
    "readiness.sync_status",
}

PROHIBITED_CACHE_TABLES = {
    "knowledge_snapshots",
    "cached_skills",
    "cached_aliases",
    "cached_relationships",
    "cached_skill_embeddings",
    "readiness.knowledge_snapshots",
    "readiness.cached_skills",
    "readiness.cached_aliases",
    "readiness.cached_relationships",
    "readiness.cached_skill_embeddings",
}


def _normalize_sql_ws(text_val: str) -> str:
    return re.sub(r"\s+", " ", text_val).strip()


def _parse_migration_001() -> dict[str, dict]:
    """Parse table definitions and supporting indexes from 001_v1_2_readiness_schema.sql."""
    sql = MIGRATION_001_PATH.read_text(encoding="utf-8")
    # Strip line comments
    sql_no_comments = re.sub(r"--[^\n]*", "", sql)

    tables: dict[str, dict] = {}
    table_pattern = re.compile(
        r"CREATE TABLE IF NOT EXISTS (readiness\.\w+)\s*\((.*?)\n\);",
        re.DOTALL,
    )
    for match in table_pattern.finditer(sql_no_comments):
        table_name = match.group(1)
        if table_name == "readiness.schema_migrations":
            continue
        body = match.group(2)

        # Split top-level comma-separated items
        items: list[str] = []
        buf: list[str] = []
        depth = 0
        in_str = False
        for ch in body:
            if ch == "'":
                in_str = not in_str
            elif not in_str:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif ch == "," and depth == 0:
                    items.append("".join(buf).strip())
                    buf = []
                    continue
            buf.append(ch)
        if buf and "".join(buf).strip():
            items.append("".join(buf).strip())

        columns: dict[str, dict] = {}
        constraints: dict[str, str] = {}
        for item in items:
            norm = _normalize_sql_ws(item)
            if norm.upper().startswith("CONSTRAINT "):
                cname = norm.split()[1]
                constraints[cname] = norm
            else:
                col_name = norm.split()[0]
                columns[col_name] = {"raw": norm}

        tables[table_name] = {
            "columns": columns,
            "constraints": constraints,
            "indexes": {},
        }

    idx_pattern = re.compile(
        r"CREATE\s+(UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+ON\s+(readiness\.\w+)\s*\((.*?)\)(?:\s+WHERE\s+(.*?))?;",
        re.DOTALL | re.IGNORECASE,
    )
    for match in idx_pattern.finditer(sql_no_comments):
        is_unique = bool(match.group(1))
        idx_name = match.group(2)
        table_name = match.group(3)
        cols_expr = _normalize_sql_ws(match.group(4))
        where_expr = _normalize_sql_ws(match.group(5)) if match.group(5) else None
        tables[table_name]["indexes"][idx_name] = {
            "unique": is_unique,
            "cols": cols_expr,
            "where": where_expr,
        }

    # Apply cumulative DROP NOT NULL overrides from forward migration 004
    if MIGRATION_004_PATH.exists():
        sql_004 = re.sub(r"--[^\n]*", "", MIGRATION_004_PATH.read_text(encoding="utf-8"))
        drop_nn_pattern = re.compile(
            r"ALTER\s+TABLE\s+(readiness\.\w+)\s+ALTER\s+COLUMN\s+(\w+)\s+DROP\s+NOT\s+NULL\s*;",
            re.DOTALL | re.IGNORECASE,
        )
        for dmatch in drop_nn_pattern.finditer(sql_004):
            tname, cname = dmatch.group(1), dmatch.group(2)
            if tname in tables and cname in tables[tname]["columns"]:
                tables[tname]["columns"][cname]["drop_not_null"] = True

    # Apply cumulative ADD COLUMN / CONSTRAINT overrides from forward migration 006
    if MIGRATION_006_PATH.exists():
        sql_006 = re.sub(r"--[^\n]*", "", MIGRATION_006_PATH.read_text(encoding="utf-8"))
        for stmt_match in re.finditer(r"ALTER\s+TABLE\s+(readiness\.\w+)\s+(.*?);", sql_006, re.DOTALL | re.IGNORECASE):
            tname = stmt_match.group(1)
            if tname not in tables:
                continue
            clauses = stmt_match.group(2)
            for col_match in re.finditer(r"ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+([^,]+)", clauses, re.IGNORECASE):
                cname = col_match.group(1)
                cdef = _normalize_sql_ws(f"{cname} {col_match.group(2)}")
                tables[tname]["columns"][cname] = {"raw": cdef}
            for drop_match in re.finditer(r"DROP\s+CONSTRAINT\s+IF\s+EXISTS\s+(\w+)", clauses, re.IGNORECASE):
                tables[tname]["constraints"].pop(drop_match.group(1), None)
            for add_con in re.finditer(r"ADD\s+CONSTRAINT\s+(\w+)\s+(CHECK\s*\(.*?\))(?:\s*,|\s*$)", clauses, re.DOTALL | re.IGNORECASE):
                con_name = add_con.group(1)
                tables[tname]["constraints"][con_name] = _normalize_sql_ws(f"CONSTRAINT {con_name} {add_con.group(2)}")

    return tables


def test_exactly_18_v1_2_tables_in_readiness_schema():
    configure_mappers()
    registered = set(Base.metadata.tables.keys())
    expected_all = EXPECTED_18_TABLES | EXPECTED_GOVERNANCE_TABLES
    assert registered == expected_all
    assert len(registered) == 21

    for table in Base.metadata.tables.values():
        assert table.schema == "readiness"


def test_prohibited_cache_tables_absent_from_active_metadata_and_exports():
    registered = set(Base.metadata.tables.keys())
    assert registered.isdisjoint(PROHIBITED_CACHE_TABLES)

    for prohibited in (
        "KnowledgeSnapshot",
        "CachedSkill",
        "CachedAlias",
        "CachedRelationship",
        "CachedSkillEmbedding",
    ):
        assert not hasattr(app_models, prohibited)
        assert prohibited not in app_models.__all__


def test_mappers_configure_without_warnings_and_no_delete_cascades():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        configure_mappers()
    sa_warnings = [w for w in caught if "sqlalchemy" in str(w.category).lower() or "SAWarning" in w.category.__name__]
    assert sa_warnings == [], f"Unexpected SQLAlchemy warnings: {[str(w.message) for w in sa_warnings]}"

    for mapper in Base.registry.mappers:
        for prop in mapper.iterate_properties:
            if isinstance(prop, RelationshipProperty):
                assert "delete" not in prop.cascade
                assert "delete-orphan" not in prop.cascade


def test_legacy_create_tables_removed_from_app_db():
    assert not hasattr(app_db, "create_tables")
    assert not hasattr(db_session, "create_tables")
    assert "create_tables" not in app_db.__all__


def test_orm_columns_types_nullability_constraints_and_indexes_match_migration_001():
    sql_spec = _parse_migration_001()
    assert set(sql_spec.keys()) == EXPECTED_18_TABLES

    pg_dialect = postgresql.dialect()

    for table_name, expected in sql_spec.items():
        table = Base.metadata.tables[table_name]

        # 1. Exact column set and order
        orm_col_names = [c.name for c in table.columns]
        sql_col_names = list(expected["columns"].keys())
        assert orm_col_names == sql_col_names, f"{table_name} column mismatch: {orm_col_names} != {sql_col_names}"

        # 2. Exact column SQL type, nullability, and defaults
        compiled_create = str(CreateTable(table).compile(dialect=pg_dialect))
        for col_name, col_info in expected["columns"].items():
            col = table.columns[col_name]
            sql_raw = col_info["raw"]
            sql_upper = sql_raw.upper()

            # Nullability (001 baseline adjusted by 004 DROP NOT NULL alterations)
            expected_not_null = (
                (" NOT NULL" in sql_upper) or (" PRIMARY KEY" in sql_upper)
            ) and not col_info.get("drop_not_null", False)
            assert (not col.nullable) == expected_not_null, (
                f"{table_name}.{col_name} nullable mismatch: col.nullable={col.nullable}, sql={sql_raw}"
            )

            # Type check against compiled PostgreSQL type string
            compiled_type = col.type.compile(dialect=pg_dialect).upper()
            sql_tokens = sql_raw.split()
            sql_type_token = sql_tokens[1].upper()
            if sql_type_token.startswith("NUMERIC"):
                # SQLAlchemy compiles Numeric(5, 4) as NUMERIC(5, 4); SQL writes NUMERIC(5,4)
                assert compiled_type.replace(" ", "") == sql_type_token.replace(" ", ""), (
                    f"{table_name}.{col_name} type mismatch: {compiled_type} vs {sql_type_token}"
                )
            elif sql_type_token == "TIMESTAMPTZ":
                assert compiled_type == "TIMESTAMP WITH TIME ZONE"
            elif sql_type_token == "TEXT[]":
                assert compiled_type == "TEXT[]"
            elif sql_type_token.startswith("VARCHAR"):
                assert compiled_type == sql_type_token
            else:
                assert compiled_type == sql_type_token, (
                    f"{table_name}.{col_name} type mismatch: {compiled_type} vs {sql_type_token}"
                )

            # Server default presence
            if " DEFAULT " in sql_upper:
                assert col.server_default is not None, f"{table_name}.{col_name} missing server_default"

        # 3. Exact constraints (UNIQUE, CHECK, FOREIGN KEY with ON DELETE RESTRICT)
        orm_constraint_names = {c.name for c in table.constraints if c.name}
        sql_constraint_names = set(expected["constraints"].keys())
        assert sql_constraint_names.issubset(orm_constraint_names), (
            f"{table_name} missing constraints: {sql_constraint_names - orm_constraint_names}"
        )

        # Verify every foreign key uses ON DELETE RESTRICT and points to readiness.*
        for fk in table.foreign_keys:
            assert fk.ondelete == "RESTRICT", f"{table_name}.{fk.parent.name} FK missing ON DELETE RESTRICT"
            assert fk.column.table.schema == "readiness", (
                f"{table_name}.{fk.parent.name} cross-schema FK to {fk.column.table.schema}"
            )

        # Verify composite FK columns match SQL constraints
        for cname, csql in expected["constraints"].items():
            if "FOREIGN KEY" in csql.upper():
                assert cname in orm_constraint_names
                assert "ON DELETE RESTRICT" in csql.upper()
                # Check compiled DDL contains exact constraint name and ON DELETE RESTRICT
                assert f"CONSTRAINT {cname} FOREIGN KEY" in compiled_create
                assert "ON DELETE RESTRICT" in compiled_create

        # 4. Exact supporting & partial unique indexes
        orm_indexes = {idx.name: idx for idx in table.indexes}
        assert set(orm_indexes.keys()) == set(expected["indexes"].keys()), (
            f"{table_name} index mismatch: {set(orm_indexes.keys())} != {set(expected['indexes'].keys())}"
        )
        for idx_name, idx_spec in expected["indexes"].items():
            idx = orm_indexes[idx_name]
            assert idx.unique == idx_spec["unique"], f"{table_name}.{idx_name} uniqueness mismatch"
            compiled_idx = str(CreateIndex(idx).compile(dialect=pg_dialect))
            if idx_spec["where"]:
                assert " WHERE " in compiled_idx, f"{table_name}.{idx_name} missing partial WHERE clause"
            if "DESC" in idx_spec["cols"].upper():
                assert " DESC" in compiled_idx.upper(), f"{table_name}.{idx_name} missing DESC ordering"
