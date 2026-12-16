import os
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy import String, cast, select
from sqlalchemy.dialects import postgresql

import app.models  # noqa: F401
from app.db.base import Base
from app.models.candidates import CandidateEntity, CandidateEntitySubmission
from app.models.embeddings import SkillEmbedding
from app.models.relationships import SkillRelationship
from scripts.migration.common import ColumnContract, EXPECTED_NEON_V2_SCHEMA, TABLE_PRIMARY_KEYS


def test_orm_models_match_neon_v2_schema_contract():
    """Verify every SQLAlchemy table, column, nullability, and PK matches setup.sql (post-006 & post-007)."""
    expected_schema = {
        k: v for k, v in EXPECTED_NEON_V2_SCHEMA.items() if k != "role_domains"
    }
    roles_cols = list(expected_schema["roles"])
    roles_cols.insert(3, ColumnContract("domain_id", "varchar", 50, True))
    expected_schema["roles"] = roles_cols

    cand_cols = list(expected_schema["candidate_entities"]) + [
        ColumnContract("is_quarantined", "bool", None, False),
        ColumnContract("quarantine_reason", "text", None, True),
    ]
    expected_schema["candidate_entities"] = cand_cols

    cand_rel_cols = [
        ColumnContract("reviewed_by", "uuid", None, True) if c.name == "reviewed_by" else c
        for c in expected_schema["candidate_skill_relationships"]
    ]
    rev_idx = next(i for i, c in enumerate(cand_rel_cols) if c.name == "review_status") + 1
    cand_rel_cols.insert(rev_idx, ColumnContract("assessment_outcome", "varchar", 50, True))
    expected_schema["candidate_skill_relationships"] = cand_rel_cols

    expected_schema["role_merge_mappings"] = [
        ColumnContract("mapping_id", "uuid", None, False),
        ColumnContract("retired_role_id", "varchar", 50, False),
        ColumnContract("surviving_role_id", "varchar", 50, False),
        ColumnContract("merge_reason", "text", None, True),
        ColumnContract("merged_by", "uuid", None, True),
        ColumnContract("merged_at", "timestamptz", None, False),
    ]
    expected_schema["skill_merge_mappings"] = [
        ColumnContract("mapping_id", "uuid", None, False),
        ColumnContract("retired_skill_id", "varchar", 50, False),
        ColumnContract("surviving_skill_id", "varchar", 50, False),
        ColumnContract("merge_reason", "text", None, True),
        ColumnContract("merged_by", "uuid", None, True),
        ColumnContract("merged_at", "timestamptz", None, False),
    ]
    expected_schema["skill_embeddings"] = [
        ColumnContract("skill_id", "varchar", 50, False),
        ColumnContract("embedding_model", "varchar", 150, False),
        ColumnContract("model_revision", "varchar", 64, False),
        ColumnContract("embedding_dimension", "int2", None, False),
        ColumnContract("embedding_text_hash", "bpchar", 64, False),
        ColumnContract("embedding", "vector", None, False),
        ColumnContract("generated_at", "timestamptz", None, False),
    ]
    cand_rel_cols = list(expected_schema["candidate_skill_relationships"])
    src_idx = next(i for i, c in enumerate(cand_rel_cols) if c.name == "source_id") + 1
    cand_rel_cols.insert(src_idx, ColumnContract("source_component", "varchar", 50, True))
    cand_rel_cols.insert(src_idx + 1, ColumnContract("source_reference", "varchar", 255, True))
    expected_schema["candidate_skill_relationships"] = cand_rel_cols

    expected_schema["skill_embedding_status"] = [
        ColumnContract("skill_id", "varchar", 50, False),
        ColumnContract("embedding_model", "varchar", 150, False),
        ColumnContract("model_revision", "varchar", 64, False),
        ColumnContract("sync_status", "varchar", 30, False),
        ColumnContract("expected_text_hash", "bpchar", 64, True),
        ColumnContract("retry_count", "int4", None, False),
        ColumnContract("next_retry_at", "timestamptz", None, True),
        ColumnContract("locked_until", "timestamptz", None, True),
        ColumnContract("locked_by", "varchar", 100, True),
        ColumnContract("last_error", "text", None, True),
        ColumnContract("requested_at", "timestamptz", None, False),
        ColumnContract("synced_at", "timestamptz", None, True),
    ]
    expected_schema["skill_embedding_jobs"] = [
        ColumnContract("job_id", "uuid", None, False),
        ColumnContract("embedding_model", "varchar", 150, False),
        ColumnContract("model_revision", "varchar", 64, False),
        ColumnContract("trigger_type", "varchar", 30, False),
        ColumnContract("status", "varchar", 20, False),
        ColumnContract("batch_size", "int4", None, False),
        ColumnContract("total_eligible", "int4", None, False),
        ColumnContract("processed_count", "int4", None, False),
        ColumnContract("success_count", "int4", None, False),
        ColumnContract("failed_count", "int4", None, False),
        ColumnContract("triggered_by", "uuid", None, True),
        ColumnContract("error_summary", "text", None, True),
        ColumnContract("created_at", "timestamptz", None, False),
        ColumnContract("started_at", "timestamptz", None, True),
        ColumnContract("completed_at", "timestamptz", None, True),
        ColumnContract("updated_at", "timestamptz", None, False),
    ]
    expected_schema["candidate_entity_analyses"] = [
        ColumnContract("analysis_id", "uuid", None, False),
        ColumnContract("candidate_entity_id", "uuid", None, False),
        ColumnContract("entity_type", "varchar", 20, False),
        ColumnContract("content_hash", "bpchar", 64, False),
        ColumnContract("prompt_version", "varchar", 50, False),
        ColumnContract("model_id", "varchar", 100, False),
        ColumnContract("analysis_status", "varchar", 20, False),
        ColumnContract("recommended_outcome", "varchar", 30, True),
        ColumnContract("suggested_canonical_id", "varchar", 50, True),
        ColumnContract("confidence_score", "float8", None, True),
        ColumnContract("explanation", "text", None, True),
        ColumnContract("supporting_evidence", "jsonb", None, True),
        ColumnContract("retrieved_candidates", "jsonb", None, True),
        ColumnContract("error_message", "text", None, True),
        ColumnContract("analyzed_at", "timestamptz", None, False),
        ColumnContract("completed_at", "timestamptz", None, True),
    ]
    expected_schema["system_settings"] = [
        ColumnContract("setting_key", "varchar", 80, False),
        ColumnContract("display_name", "varchar", 160, False),
        ColumnContract("description", "text", None, False),
        ColumnContract("category", "varchar", 40, False),
        ColumnContract("value_text", "text", None, False),
        ColumnContract("value_type", "varchar", 20, False),
        ColumnContract("min_value", "numeric", None, True),
        ColumnContract("max_value", "numeric", None, True),
        ColumnContract("updated_at", "timestamptz", None, False),
        ColumnContract("updated_by", "varchar", 100, True),
    ]
    expected_schema["candidate_relationship_analyses"] = [
        ColumnContract("analysis_id", "uuid", None, False),
        ColumnContract("candidate_relationship_id", "uuid", None, False),
        ColumnContract("content_hash", "bpchar", 64, False),
        ColumnContract("prompt_version", "varchar", 50, False),
        ColumnContract("model_id", "varchar", 100, False),
        ColumnContract("analysis_status", "varchar", 20, False),
        ColumnContract("assessment_outcome", "varchar", 30, True),
        ColumnContract("suggested_relationship_type", "varchar", 50, True),
        ColumnContract("confidence_score", "float8", None, True),
        ColumnContract("explanation", "text", None, True),
        ColumnContract("supporting_evidence", "jsonb", None, True),
        ColumnContract("retrieved_context", "jsonb", None, True),
        ColumnContract("error_message", "text", None, True),
        ColumnContract("analyzed_at", "timestamptz", None, False),
        ColumnContract("updated_at", "timestamptz", None, False),
        ColumnContract("completed_at", "timestamptz", None, True),
    ]

    expected_pks = {
        **TABLE_PRIMARY_KEYS,
        "role_merge_mappings": ("mapping_id",),
        "skill_merge_mappings": ("mapping_id",),
        "skill_embedding_status": ("skill_id", "embedding_model"),
        "skill_embedding_jobs": ("job_id",),
        "candidate_entity_analyses": ("analysis_id",),
        "system_settings": ("setting_key",),
        "candidate_relationship_analyses": ("analysis_id",),
    }

    assert set(expected_schema.keys()) == set(Base.metadata.tables.keys())

    for table_name, expected_cols in expected_schema.items():
        table = Base.metadata.tables[table_name]
        actual_cols = {col.name: col for col in table.columns}
        expected_names = [c.name for c in expected_cols]
        assert list(actual_cols.keys()) == expected_names, f"Column mismatch on {table_name}"

        for spec in expected_cols:
            col = actual_cols[spec.name]
            assert col.nullable == spec.nullable, f"Nullability mismatch on {table_name}.{spec.name}"
            if spec.udt_name == "uuid":
                assert isinstance(col.type, sa.Uuid), f"Expected UUID column for {table_name}.{spec.name}"

        actual_pk = tuple(col.name for col in table.primary_key.columns)
        assert actual_pk == expected_pks[table_name], f"PK mismatch on {table_name}"


def test_postgresql_dialect_sql_compilation_for_vectors_and_uuid_search():
    """Verify pgvector CAST and UUID text CAST compile cleanly for PostgreSQL."""
    vec_stmt = sa.insert(SkillEmbedding).values(
        skill_id="SK-000001",
        embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        embedding_dimension=384,
        embedding_text_hash="a" * 64,
        embedding=[0.1] * 384,
    )
    compiled_vec = str(vec_stmt.compile(dialect=postgresql.dialect()))
    assert "CAST(%(embedding)s AS vector(384))" in compiled_vec

    search_stmt = select(SkillRelationship).where(
        cast(SkillRelationship.relationship_id, String).ilike("%abc%")
    )
    compiled_search = str(search_stmt.compile(dialect=postgresql.dialect()))
    assert "CAST(skill_relationships.relationship_id AS VARCHAR)" in compiled_search

    cand_insert = sa.insert(CandidateEntity).values(
        candidate_entity_id=uuid.uuid4(),
        entity_type="SKILL",
        submitted_name="LangGraph",
        normalized_name="langgraph",
        proposed_domain_ids=["DOM-IT"],
        normalization_context={"status": "UNMATCHED", "matching_method": None, "suggestions": []},
        submission_count=1,
    )
    compiled_cand = str(cand_insert.compile(dialect=postgresql.dialect()))
    assert "candidate_entities" in compiled_cand
    assert "JSONB" in str(CandidateEntity.__table__.c.proposed_domain_ids.type.compile(dialect=postgresql.dialect()))

    sub_insert = sa.insert(CandidateEntitySubmission).values(
        submission_id=uuid.uuid4(),
        candidate_entity_id=uuid.uuid4(),
        source_component="C01",
        submission_method="SERVICE",
        confidence_score=0.9,
    )
    compiled_sub = str(sub_insert.compile(dialect=postgresql.dialect()))
    assert "candidate_entity_submissions" in compiled_sub

    constraint_names = {c.name for c in CandidateEntity.__table__.constraints}
    assert "check_candidate_lifecycle_consistency" in constraint_names

    lock_stmt = (
        select(CandidateEntity)
        .where(CandidateEntity.candidate_entity_id == uuid.uuid4())
        .with_for_update()
    )
    compiled_lock = str(lock_stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in compiled_lock


def test_normalize_asyncpg_url_for_neon_pooler():
    """Verify libpq-style Neon URLs are translated cleanly for asyncpg and pooler search_path."""
    from app.db.session import normalize_asyncpg_url

    url, connect_args, schema = normalize_asyncpg_url(
        "postgresql://user:pass@ep-test-pooler.aws.neon.tech/skillaro?sslmode=require&channel_binding=require",
        db_schema="ssks",
    )
    assert url == "postgresql+asyncpg://user:pass@ep-test-pooler.aws.neon.tech/skillaro"
    assert connect_args["ssl"] == "require"
    assert connect_args["server_settings"] == {"search_path": "ssks, public"}
    assert schema == "ssks"


@pytest.mark.anyio
async def test_postgres_live_readonly_compatibility_if_configured():
    """When SSKS_PG_TEST_URL is provided, verify ORM queries execute cleanly against PostgreSQL."""
    pg_url = os.environ.get("SSKS_PG_TEST_URL")
    if not pg_url:
        pytest.skip("SSKS_PG_TEST_URL not set; skipping live PostgreSQL test")

    from sqlalchemy.ext.asyncio import AsyncSession
    from app.db.session import create_configured_async_engine

    schema = os.environ.get("DB_SCHEMA", "ssks")
    engine = create_configured_async_engine(pg_url, db_schema=schema)
    try:
        async with AsyncSession(engine) as session:
            active_schema = (await session.execute(sa.text("SELECT current_schema()"))).scalar_one()
            assert active_schema == schema
            skills_count = (await session.execute(sa.text("SELECT count(*) FROM skills"))).scalar_one()
            emb_row = (await session.scalars(select(SkillEmbedding).limit(1))).first()
            rel_rows = (
                await session.scalars(
                    select(SkillRelationship)
                    .where(cast(SkillRelationship.relationship_id, String).ilike("%-%"))
                    .limit(5)
                )
            ).all()
            assert skills_count > 0
            assert emb_row is not None
            assert len(emb_row.embedding) == 384
            for rel in rel_rows:
                assert isinstance(rel.relationship_id, uuid.UUID)
    finally:
        await engine.dispose()
