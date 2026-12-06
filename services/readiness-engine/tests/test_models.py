"""Model and fixture integrity tests aligned with C03 v1.2 schema (18 tables)."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from tests.mock_db import EXPECTED_18_READINESS_TABLES, PROHIBITED_CACHE_TABLES


def test_all_eighteen_v1_2_models_registered():
    registered_tables = set(Base.metadata.tables.keys())
    assert registered_tables == EXPECTED_18_READINESS_TABLES
    assert len(registered_tables) == 18
    assert registered_tables.isdisjoint(PROHIBITED_CACHE_TABLES)


def test_user_skill_profile_and_analysis_schema_fields():
    tables = Base.metadata.tables

    usp_table = tables["readiness.user_skill_profiles"]
    assert "user_id" in usp_table.columns
    assert "source_profile_id" in usp_table.columns
    assert "profile_version" in usp_table.columns
    assert "student_id" not in usp_table.columns
    uq_names = {
        uc.name
        for uc in usp_table.constraints
        if uc.__class__.__name__ == "UniqueConstraint"
    }
    assert "uq_user_skill_profiles_user_version" in uq_names
    assert "uq_user_skill_profiles_source_profile" in uq_names

    usps_table = tables["readiness.user_skill_profile_skills"]
    assert "user_skill_profile_id" in usps_table.columns
    assert any(
        fk.target_fullname == "readiness.user_skill_profiles.id"
        for fk in usps_table.foreign_keys
    )

    se_table = tables["readiness.skill_evidence"]
    assert "user_skill_profile_skill_id" in se_table.columns
    assert any(
        fk.target_fullname == "readiness.user_skill_profile_skills.id"
        for fk in se_table.foreign_keys
    )

    analyses_table = tables["readiness.analyses"]
    assert "user_id" in analyses_table.columns
    assert "user_skill_profile_id" in analyses_table.columns
    assert "ssks_knowledge_version" in analyses_table.columns
    assert "readiness_percentage" in analyses_table.columns
    assert "failure_code" in analyses_table.columns
    assert "failure_message" in analyses_table.columns
    assert "snapshot_id" not in analyses_table.columns
    assert "readiness_score" not in analyses_table.columns
    assert "error_message" not in analyses_table.columns

    asr_table = tables["readiness.analysis_skill_results"]
    assert "user_skill_profile_skill_id" in asr_table.columns
    assert "required_proficiency_score" in asr_table.columns
    assert "user_proficiency_score" in asr_table.columns
    assert "readiness_satisfaction" in asr_table.columns
    assert "relationship_type" in asr_table.columns
    assert "relationship_direction" in asr_table.columns
    assert "relationship_coefficient" in asr_table.columns
    assert "coverage_credit" not in asr_table.columns

    aps_table = tables["readiness.analysis_priority_skills"]
    assert "learning_priority" in aps_table.columns
    assert "required_proficiency_level" in aps_table.columns
    assert "learning_priority_score" not in aps_table.columns


def test_neon_database_connection_blocked_in_tests():
    import app.db.session as db_session

    with pytest.raises(RuntimeError, match="Strict Database Isolation"):
        db_session.get_engine()


def test_sqlite_fixture_creates_schemas_constraints_and_triggers(sync_session):
    for schema_name, expected_table in [
        ("job_market", "role_profiles"),
        ("skill_profile", "student_profiles"),
        ("ssks", "skills"),
        ("readiness", "analyses"),
    ]:
        row = sync_session.execute(
            text(
                f"SELECT name FROM {schema_name}.sqlite_master WHERE type='table' AND name=:t"
            ),
            {"t": expected_table},
        ).fetchone()
        assert row is not None

    # Verify snapshot immutability trigger rejects mutation on readiness.industry_profiles
    ind_id = str(uuid.uuid4())
    sync_session.execute(
        text(
            """
            INSERT INTO readiness.industry_profiles
            (id, source_profile_id, profile_type, role_id, primary_observed_title, mapping_status, profile_status, profile_version, career_level)
            VALUES (:id, :src, 'ROLE', 'RL-123456', 'Role', 'VERIFIED', 'PUBLISHED', '1.0', 'JUNIOR')
            """
        ),
        {"id": ind_id, "src": str(uuid.uuid4())},
    )
    sync_session.commit()

    with pytest.raises(Exception, match="Immutable readiness snapshot table"):
        sync_session.execute(
            text(
                "UPDATE readiness.industry_profiles SET primary_observed_title='Tampered' WHERE id=:id"
            ),
            {"id": ind_id},
        )
    sync_session.rollback()

    # Verify CHECK constraint rejects invalid demand_weight > 1 on industry_profile_requirements
    with pytest.raises(IntegrityError):
        sync_session.execute(
            text(
                """
                INSERT INTO readiness.industry_profile_requirements
                (id, industry_profile_id, source_requirement_id, skill_id, standard_name, mapping_status, skill_type, demand_weight)
                VALUES (:id, :pid, :src, 'SK-000001', 'Python', 'VERIFIED', 'TECHNICAL', 1.5)
                """
            ),
            {"id": str(uuid.uuid4()), "pid": ind_id, "src": str(uuid.uuid4())},
        )
    sync_session.rollback()
