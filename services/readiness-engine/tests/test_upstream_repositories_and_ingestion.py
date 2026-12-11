"""Database-independent tests for C03 Phase 2 Step 2B upstream repositories and snapshot ingestion."""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

import app.models  # noqa: E402, F401
from app.db.base import Base  # noqa: E402
from app.models.profiles import (  # noqa: E402
    IndustryProfile,
    IndustryProfileEducation,
    IndustryProfileExperience,
    IndustryProfileRequirement,
    IndustrySkillEvidence,
    SkillEvidence,
    UserProfileEducation,
    UserProfileExperience,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.repositories.ssks_repo import (  # noqa: E402
    domains_table,
    roles_table,
    skill_aliases_table,
    skill_embeddings_table,
    skill_relationships_table,
    skills_table,
)
from app.repositories.upstream_c01_repo import (  # noqa: E402
    requirement_evidence_table,
    role_profile_education_table,
    role_profile_experience_table,
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (  # noqa: E402
    education_records_table,
    experience_records_table,
    profile_evidence_table,
    profile_skills_table,
    student_profiles_table,
)
from app.repositories import (  # noqa: E402
    C01EducationRequirementRecord,
    C01ExperienceRequirementRecord,
    C01IndustryProfileBundle,
    C01IndustryProfileHeader,
    C01RequirementEvidenceRecord,
    C01RequirementRecord,
    C02EducationRecord,
    C02ExperienceRecord,
    C02ProfileAvailability,
    C02ProfileEvidenceRecord,
    C02ProfileSkillRecord,
    C02StudentProfileBundle,
    C02StudentProfileHeader,
    IngestionStatus,
    ReadinessSnapshotRepository,
    SSKSRepository,
    SnapshotConflictError,
    SnapshotIntegrityError,
    UpstreamC01Repository,
    UpstreamC02Repository,
    UpstreamQueryError,
    job_market_metadata,
    skill_profile_metadata,
    ssks_metadata,
)

SQLITE_DDL_STATEMENTS = [
    # job_market schema tables (read-only upstream fixtures)
    """
    CREATE TABLE job_market.role_profiles (
        profile_id TEXT PRIMARY KEY,
        profile_type TEXT NOT NULL,
        vacancy_id TEXT,
        role_id TEXT,
        candidate_role_id TEXT,
        primary_observed_title TEXT NOT NULL,
        observed_titles JSON,
        mapping_status TEXT NOT NULL,
        profile_status TEXT NOT NULL,
        profile_version TEXT NOT NULL,
        career_level TEXT,
        domain_id TEXT,
        sector TEXT,
        job_posting_count INTEGER,
        ads_with_text INTEGER,
        observation_period_from DATE,
        observation_period_to DATE,
        published_at TIMESTAMP,
        created_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE job_market.role_profile_requirements (
        requirement_id TEXT PRIMARY KEY,
        profile_id TEXT NOT NULL,
        skill_id TEXT,
        candidate_skill_id TEXT,
        standard_name TEXT NOT NULL,
        primary_observed_term TEXT,
        observed_terms JSON,
        mapping_status TEXT NOT NULL,
        skill_type TEXT NOT NULL,
        importance TEXT,
        demand_weight NUMERIC(5,4) NOT NULL,
        demand_frequency NUMERIC(5,4),
        job_ads_containing_skill INTEGER,
        required_proficiency_level TEXT,
        required_proficiency_score NUMERIC(5,4)
    )
    """,
    """
    CREATE TABLE job_market.requirement_evidence (
        requirement_id TEXT NOT NULL,
        site TEXT NOT NULL,
        job_id TEXT NOT NULL,
        text_excerpt TEXT,
        PRIMARY KEY (requirement_id, site, job_id)
    )
    """,
    """
    CREATE TABLE job_market.role_profile_education (
        education_req_id TEXT PRIMARY KEY,
        profile_id TEXT NOT NULL,
        qualification_level TEXT NOT NULL,
        accepted_fields JSON,
        completion_requirement TEXT,
        is_mandatory BOOLEAN,
        job_ads_count INTEGER
    )
    """,
    """
    CREATE TABLE job_market.role_profile_experience (
        experience_req_id TEXT PRIMARY KEY,
        profile_id TEXT NOT NULL,
        minimum_years NUMERIC(4,1),
        relevant_experience_required BOOLEAN,
        accepted_experience_types JSON,
        job_ads_count INTEGER
    )
    """,
    # skill_profile structured schema tables (read-only upstream fixtures)
    """
    CREATE TABLE skill_profile.student_profiles (
        profile_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        profile_version TEXT NOT NULL,
        domain_id TEXT,
        completeness_score NUMERIC(5,4),
        created_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE skill_profile.profile_skills (
        profile_skill_id TEXT PRIMARY KEY,
        student_profile_id TEXT NOT NULL,
        skill_id TEXT,
        candidate_skill_id TEXT,
        standard_name TEXT NOT NULL,
        primary_observed_term TEXT,
        observed_terms JSON NOT NULL,
        mapping_status TEXT NOT NULL,
        skill_type TEXT NOT NULL,
        evidence_confidence NUMERIC(5,4),
        proficiency_score NUMERIC(5,4),
        proficiency_level TEXT,
        proficiency_source TEXT,
        created_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE skill_profile.profile_evidence (
        evidence_id TEXT PRIMARY KEY,
        profile_skill_id TEXT NOT NULL,
        source_type TEXT,
        source_name TEXT,
        evidence_type TEXT,
        excerpt TEXT,
        verified BOOLEAN NOT NULL
    )
    """,
    """
    CREATE TABLE skill_profile.education_records (
        education_id TEXT PRIMARY KEY,
        profile_id TEXT NOT NULL,
        qualification_level TEXT,
        field_of_study TEXT,
        completion_status TEXT,
        institution TEXT,
        start_date DATE,
        end_date DATE
    )
    """,
    """
    CREATE TABLE skill_profile.experience_records (
        experience_id TEXT PRIMARY KEY,
        profile_id TEXT NOT NULL,
        position TEXT,
        role_id TEXT,
        candidate_role_id TEXT,
        mapping_status TEXT,
        experience_type TEXT,
        organisation TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN,
        description TEXT
    )
    """,
    # ssks schema tables (read-only upstream fixtures)
    """
    CREATE TABLE ssks.skills (
        skill_id TEXT PRIMARY KEY,
        preferred_name TEXT NOT NULL,
        description TEXT,
        skill_type TEXT NOT NULL,
        skill_nature TEXT,
        status TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE ssks.roles (
        role_id TEXT PRIMARY KEY,
        preferred_name TEXT NOT NULL,
        description TEXT,
        domain_id TEXT,
        status TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE ssks.domains (
        domain_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        code TEXT NOT NULL UNIQUE,
        description TEXT,
        status TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE ssks.skill_domains (
        skill_id TEXT NOT NULL,
        domain_id TEXT NOT NULL,
        PRIMARY KEY (skill_id, domain_id)
    )
    """,
    """
    CREATE TABLE ssks.skill_aliases (
        alias_id TEXT PRIMARY KEY,
        skill_id TEXT NOT NULL,
        alias_text TEXT NOT NULL,
        normalized_alias TEXT NOT NULL,
        source_id TEXT,
        verification_status TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE ssks.skill_relationships (
        relationship_id TEXT PRIMARY KEY,
        source_skill_id TEXT NOT NULL,
        target_skill_id TEXT NOT NULL,
        relationship_type TEXT NOT NULL,
        verification_status TEXT NOT NULL,
        source_id TEXT,
        evidence_note TEXT,
        evidence_description TEXT,
        evidence_url TEXT,
        reviewed_by TEXT,
        created_at TIMESTAMP NOT NULL,
        updated_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE ssks.skill_embeddings (
        skill_id TEXT NOT NULL,
        embedding_model TEXT NOT NULL,
        model_revision TEXT NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41',
        embedding_dimension INTEGER NOT NULL,
        embedding_text_hash TEXT NOT NULL,
        embedding TEXT NOT NULL,
        generated_at TIMESTAMP NOT NULL,
        PRIMARY KEY (skill_id, embedding_model)
    )
    """,
    """
    CREATE TABLE ssks.skill_embedding_status (
        skill_id TEXT NOT NULL,
        embedding_model TEXT NOT NULL,
        model_revision TEXT NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41',
        sync_status TEXT NOT NULL DEFAULT 'PENDING',
        expected_text_hash TEXT,
        PRIMARY KEY (skill_id, embedding_model)
    )
    """,
    # readiness v1.2 snapshot tables (1-10)
    """
    CREATE TABLE readiness.user_skill_profiles (
        id TEXT PRIMARY KEY,
        source_profile_id TEXT NOT NULL UNIQUE,
        user_id TEXT NOT NULL,
        profile_version TEXT NOT NULL,
        domain_id TEXT,
        completeness_score NUMERIC(5,4),
        source_message_id TEXT UNIQUE,
        raw_payload JSON,
        source_created_at TIMESTAMP,
        received_at TIMESTAMP NOT NULL,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (user_id, profile_version)
    )
    """,
    """
    CREATE TABLE readiness.user_skill_profile_skills (
        id TEXT PRIMARY KEY,
        user_skill_profile_id TEXT NOT NULL REFERENCES user_skill_profiles(id) ON DELETE RESTRICT,
        skill_id TEXT,
        candidate_skill_id TEXT,
        standard_name TEXT NOT NULL,
        primary_observed_term TEXT,
        observed_terms JSON NOT NULL,
        mapping_status TEXT NOT NULL,
        skill_type TEXT NOT NULL,
        evidence_confidence NUMERIC(5,4),
        proficiency_score NUMERIC(5,4),
        proficiency_level TEXT,
        proficiency_source TEXT,
        created_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE readiness.skill_evidence (
        id TEXT PRIMARY KEY,
        user_skill_profile_skill_id TEXT NOT NULL REFERENCES user_skill_profile_skills(id) ON DELETE RESTRICT,
        evidence_id TEXT NOT NULL,
        source_type TEXT,
        source_name TEXT,
        evidence_type TEXT,
        excerpt TEXT,
        verified BOOLEAN NOT NULL,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (user_skill_profile_skill_id, evidence_id)
    )
    """,
    """
    CREATE TABLE readiness.user_profile_education (
        id TEXT PRIMARY KEY,
        user_skill_profile_id TEXT NOT NULL REFERENCES user_skill_profiles(id) ON DELETE RESTRICT,
        source_education_id TEXT NOT NULL,
        qualification_level TEXT NOT NULL,
        field_of_study TEXT,
        completion_status TEXT NOT NULL,
        institution TEXT,
        start_date DATE,
        end_date DATE,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (user_skill_profile_id, source_education_id)
    )
    """,
    """
    CREATE TABLE readiness.user_profile_experience (
        id TEXT PRIMARY KEY,
        user_skill_profile_id TEXT NOT NULL REFERENCES user_skill_profiles(id) ON DELETE RESTRICT,
        source_experience_id TEXT NOT NULL,
        position TEXT NOT NULL,
        role_id TEXT,
        candidate_role_id TEXT,
        mapping_status TEXT NOT NULL,
        experience_type TEXT NOT NULL,
        organisation TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN NOT NULL,
        description TEXT,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (user_skill_profile_id, source_experience_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_profiles (
        id TEXT PRIMARY KEY,
        source_profile_id TEXT NOT NULL UNIQUE,
        source_message_id TEXT UNIQUE,
        raw_payload JSON,
        profile_type TEXT NOT NULL,
        vacancy_id TEXT,
        role_id TEXT,
        candidate_role_id TEXT,
        primary_observed_title TEXT,
        observed_titles JSON NOT NULL,
        mapping_status TEXT NOT NULL,
        profile_status TEXT NOT NULL,
        profile_version TEXT NOT NULL,
        career_level TEXT,
        domain_id TEXT,
        sector TEXT,
        job_posting_count INTEGER,
        ads_with_text INTEGER,
        observation_period_from DATE,
        observation_period_to DATE,
        published_at TIMESTAMP,
        source_created_at TIMESTAMP,
        received_at TIMESTAMP NOT NULL,
        created_at TIMESTAMP NOT NULL
    )
    """,
    """
    CREATE TABLE readiness.industry_profile_requirements (
        id TEXT PRIMARY KEY,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        source_requirement_id TEXT NOT NULL,
        skill_id TEXT,
        candidate_skill_id TEXT,
        standard_name TEXT NOT NULL,
        primary_observed_term TEXT,
        observed_terms JSON NOT NULL,
        mapping_status TEXT NOT NULL,
        skill_type TEXT NOT NULL,
        importance TEXT,
        demand_weight NUMERIC(5,4) NOT NULL,
        demand_frequency NUMERIC(5,4),
        job_ads_containing_skill INTEGER,
        required_proficiency_level TEXT,
        required_proficiency_score NUMERIC(5,4),
        required_count INTEGER,
        preferred_count INTEGER,
        mentioned_count INTEGER,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (industry_profile_id, source_requirement_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_skill_evidence (
        id TEXT PRIMARY KEY,
        requirement_id TEXT NOT NULL REFERENCES industry_profile_requirements(id) ON DELETE RESTRICT,
        site TEXT NOT NULL,
        job_id TEXT NOT NULL,
        company TEXT,
        job_title TEXT,
        source_date DATE,
        text_excerpt TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (requirement_id, site, job_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_profile_education (
        id TEXT PRIMARY KEY,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        source_education_req_id TEXT NOT NULL,
        qualification_level TEXT NOT NULL,
        accepted_fields JSON NOT NULL,
        completion_requirement TEXT NOT NULL,
        is_mandatory BOOLEAN,
        job_ads_count INTEGER,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (industry_profile_id, source_education_req_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_profile_experience (
        id TEXT PRIMARY KEY,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        source_experience_req_id TEXT NOT NULL,
        minimum_years NUMERIC(4,1),
        relevant_experience_required BOOLEAN,
        accepted_experience_types JSON NOT NULL,
        job_ads_count INTEGER,
        created_at TIMESTAMP NOT NULL,
        UNIQUE (industry_profile_id, source_experience_req_id)
    )
    """,
]

READINESS_SNAPSHOT_TABLES = (
    "user_skill_profiles",
    "user_skill_profile_skills",
    "skill_evidence",
    "user_profile_education",
    "user_profile_experience",
    "industry_profiles",
    "industry_profile_requirements",
    "industry_skill_evidence",
    "industry_profile_education",
    "industry_profile_experience",
)


class _AsyncTxWrapper:
    def __init__(self, sync_tx):
        self._tx = sync_tx

    async def __aenter__(self):
        return self._tx.__enter__()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return self._tx.__exit__(exc_type, exc_val, exc_tb)


class SyncSqliteAsyncSession:
    """AsyncSession-compatible wrapper over a real synchronous SQLAlchemy Session on SQLite."""

    def __init__(self, sync_session: Session):
        self._sync = sync_session

    async def execute(self, *args, **kwargs):
        return self._sync.execute(*args, **kwargs)

    def add(self, instance):
        return self._sync.add(instance)

    def add_all(self, instances):
        return self._sync.add_all(instances)

    async def flush(self):
        return self._sync.flush()

    async def commit(self):
        return self._sync.commit()

    async def rollback(self):
        return self._sync.rollback()

    def in_transaction(self) -> bool:
        return self._sync.in_transaction()

    def begin(self):
        return _AsyncTxWrapper(self._sync.begin())

    def begin_nested(self):
        return _AsyncTxWrapper(self._sync.begin_nested())


class _SessionContext:
    def __init__(self, maker: sessionmaker):
        self._maker = maker
        self._sync: Session | None = None

    async def __aenter__(self) -> SyncSqliteAsyncSession:
        self._sync = self._maker()
        return SyncSqliteAsyncSession(self._sync)

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._sync is not None:
            self._sync.close()


class _SessionFactory:
    def __init__(self, maker: sessionmaker):
        self._maker = maker

    def __call__(self) -> _SessionContext:
        return _SessionContext(self._maker)


class _EngineAdapter:
    def __init__(self, sync_engine):
        self._engine = sync_engine

    async def dispose(self):
        self._engine.dispose()


def _run_coro(coro):
    """Drive an async coroutine to completion without spawning an OS event loop."""
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


async def _create_test_env():
    engine = create_engine("sqlite:///:memory:")
    executed_sql: list[str] = []

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys = ON")
        for schema in ("job_market", "skill_profile", "ssks", "readiness"):
            cur.execute(f"ATTACH DATABASE ':memory:' AS {schema}")
        cur.close()

    @event.listens_for(engine, "before_cursor_execute")
    def _track_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        executed_sql.append(statement)

    with engine.begin() as conn:
        for ddl in SQLITE_DDL_STATEMENTS:
            conn.execute(text(ddl))
        # Enforce snapshot immutability triggers matching migration 002
        for tbl in READINESS_SNAPSHOT_TABLES:
            conn.execute(
                text(
                    f"""
                    CREATE TRIGGER readiness.trg_no_update_{tbl}
                    BEFORE UPDATE ON {tbl}
                    BEGIN
                        SELECT RAISE(ABORT, 'Immutable readiness snapshot');
                    END;
                    """
                )
            )
            conn.execute(
                text(
                    f"""
                    CREATE TRIGGER readiness.trg_no_delete_{tbl}
                    BEFORE DELETE ON {tbl}
                    BEGIN
                        SELECT RAISE(ABORT, 'Immutable readiness snapshot');
                    END;
                    """
                )
            )

    executed_sql.clear()
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    return _EngineAdapter(engine), _SessionFactory(maker), executed_sql


def _assert_no_upstream_writes(executed_sql: list[str]) -> None:
    write_prefixes = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE")
    for stmt in executed_sql:
        upper = stmt.lstrip().upper()
        if upper.startswith(write_prefixes):
            for upstream_schema in ("JOB_MARKET.", "SKILL_PROFILE.", "SSKS."):
                assert upstream_schema not in upper, f"Forbidden write to upstream schema: {stmt}"
        # Ensure readiness snapshots are never updated or deleted
        if upper.startswith(("UPDATE ", "DELETE ")):
            for tbl in READINESS_SNAPSHOT_TABLES:
                assert f"READINESS.{tbl.upper()}" not in upper and f" {tbl.upper()} " not in upper, (
                    f"Forbidden mutation on snapshot table: {stmt}"
                )


def test_upstream_metadata_isolated_from_readiness_base():
    assert job_market_metadata.schema == "job_market"
    assert skill_profile_metadata.schema == "skill_profile"
    assert ssks_metadata.schema == "ssks"

    readiness_tables = set(Base.metadata.tables.keys())
    assert len(readiness_tables) == 21
    assert all(t.startswith("readiness.") for t in readiness_tables)

    upstream_tables = (
        set(job_market_metadata.tables.keys())
        | set(skill_profile_metadata.tables.keys())
        | set(ssks_metadata.tables.keys())
    )
    assert readiness_tables.isdisjoint(upstream_tables)
    assert "skill_profile.user_profiles" not in skill_profile_metadata.tables
    assert set(skill_profile_metadata.tables.keys()) == {
        "skill_profile.student_profiles",
        "skill_profile.profile_skills",
        "skill_profile.profile_evidence",
        "skill_profile.education_records",
        "skill_profile.experience_records",
    }
    assert set(job_market_metadata.tables.keys()) == {
        "job_market.role_profiles",
        "job_market.role_profile_requirements",
        "job_market.requirement_evidence",
        "job_market.role_profile_education",
        "job_market.role_profile_experience",
    }


def test_c01_role_and_vacancy_retrieval_and_null_proficiency_preservation():
    async def _run():
        engine, factory, executed_sql = await _create_test_env()
        try:
            now = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
            role_pid = uuid.uuid4()
            draft_pid = uuid.uuid4()
            vacancy_pid = uuid.uuid4()
            vacancy_id = uuid.uuid4()
            req_role_1 = uuid.uuid4()
            req_vac_1 = uuid.uuid4()
            req_vac_2 = uuid.uuid4()
            edu_req_id = uuid.uuid4()
            exp_req_id = uuid.uuid4()

            async with factory() as seed_sess:
                await seed_sess.execute(
                    role_profiles_table.insert(),
                    [
                        {
                            "profile_id": role_pid,
                            "profile_type": "ROLE",
                            "vacancy_id": None,
                            "role_id": "RL-BE",
                            "candidate_role_id": None,
                            "primary_observed_title": "Backend Engineer",
                            "observed_titles": ["Backend Dev"],
                            "mapping_status": "VERIFIED",
                            "profile_status": "PUBLISHED",
                            "profile_version": "2026-12-05",
                            "career_level": "JUNIOR",
                            "domain_id": None,
                            "sector": "IT",
                            "job_posting_count": 10,
                            "ads_with_text": 8,
                            "observation_period_from": date(2026, 11, 1),
                            "observation_period_to": date(2026, 12, 1),
                            "published_at": now,
                            "created_at": now,
                        },
                        {
                            "profile_id": draft_pid,
                            "profile_type": "ROLE",
                            "vacancy_id": None,
                            "role_id": "RL-BE",
                            "candidate_role_id": None,
                            "primary_observed_title": "Backend Engineer",
                            "observed_titles": ["Backend Dev"],
                            "mapping_status": "VERIFIED",
                            "profile_status": "DRAFT",
                            "profile_version": "2026-12-06",
                            "career_level": "JUNIOR",
                            "domain_id": None,
                            "sector": "IT",
                            "job_posting_count": 2,
                            "ads_with_text": 2,
                            "observation_period_from": date(2026, 12, 2),
                            "observation_period_to": date(2026, 12, 5),
                            "published_at": None,
                            "created_at": now,
                        },
                        {
                            "profile_id": vacancy_pid,
                            "profile_type": "VACANCY",
                            "vacancy_id": vacancy_id,
                            "role_id": None,
                            "candidate_role_id": None,
                            "primary_observed_title": "Full Stack Intern",
                            "observed_titles": ["Full Stack Intern"],
                            "mapping_status": "UNMAPPED",
                            "profile_status": "PUBLISHED",
                            "profile_version": "v1",
                            "career_level": "INTERN",
                            "domain_id": None,
                            "sector": "Fintech",
                            "job_posting_count": 1,
                            "ads_with_text": 1,
                            "observation_period_from": None,
                            "observation_period_to": None,
                            "published_at": now,
                            "created_at": now,
                        },
                    ],
                )
                await seed_sess.execute(
                    role_profile_requirements_table.insert(),
                    [
                        {
                            "requirement_id": req_role_1,
                            "profile_id": role_pid,
                            "skill_id": "SK-PY",
                            "candidate_skill_id": None,
                            "standard_name": "Python",
                            "primary_observed_term": "Python",
                            "observed_terms": ["Python 3"],
                            "mapping_status": "VERIFIED",
                            "skill_type": "TECHNICAL",
                            "importance": None,
                            "demand_weight": Decimal("0.7500"),
                            "demand_frequency": Decimal("0.7500"),
                            "job_ads_containing_skill": 6,
                            "required_proficiency_level": None,
                            "required_proficiency_score": None,
                        },
                        {
                            "requirement_id": req_vac_1,
                            "profile_id": vacancy_pid,
                            "skill_id": "SK-REACT",
                            "candidate_skill_id": None,
                            "standard_name": "React",
                            "primary_observed_term": "React",
                            "observed_terms": ["React"],
                            "mapping_status": "VERIFIED",
                            "skill_type": "TECHNICAL",
                            "importance": "REQUIRED",
                            "demand_weight": Decimal("1.0000"),
                            "demand_frequency": None,
                            "job_ads_containing_skill": None,
                            "required_proficiency_level": None,
                            "required_proficiency_score": None,
                        },
                        {
                            "requirement_id": req_vac_2,
                            "profile_id": vacancy_pid,
                            "skill_id": "SK-DOCKER",
                            "candidate_skill_id": None,
                            "standard_name": "Docker",
                            "primary_observed_term": "Docker",
                            "observed_terms": ["Docker"],
                            "mapping_status": "VERIFIED",
                            "skill_type": "TECHNICAL",
                            "importance": "PREFERRED",
                            "demand_weight": Decimal("0.5000"),
                            "demand_frequency": None,
                            "job_ads_containing_skill": None,
                            "required_proficiency_level": None,
                            "required_proficiency_score": None,
                        },
                    ],
                )
                await seed_sess.execute(
                    requirement_evidence_table.insert(),
                    [
                        {
                            "requirement_id": req_role_1,
                            "site": "topjobs",
                            "job_id": "TJ-101",
                            "text_excerpt": None,
                        }
                    ],
                )
                await seed_sess.execute(
                    role_profile_education_table.insert(),
                    [
                        {
                            "education_req_id": edu_req_id,
                            "profile_id": role_pid,
                            "qualification_level": "SLQF_5",
                            "accepted_fields": None,
                            "completion_requirement": None,
                            "is_mandatory": None,
                            "job_ads_count": 5,
                        }
                    ],
                )
                await seed_sess.execute(
                    role_profile_experience_table.insert(),
                    [
                        {
                            "experience_req_id": exp_req_id,
                            "profile_id": role_pid,
                            "minimum_years": Decimal("2.0"),
                            "relevant_experience_required": None,
                            "accepted_experience_types": None,
                            "job_ads_count": 4,
                        }
                    ],
                )
                await seed_sess.commit()

            executed_sql.clear()
            c01_repo = UpstreamC01Repository()
            readiness_repo = ReadinessSnapshotRepository()

            async with factory() as sess:
                published = await c01_repo.list_published_profiles(sess)
                assert {p.profile_id for p in published} == {role_pid, vacancy_pid}

                # Draft profile is excluded when published_only=True
                assert await c01_repo.get_profile_bundle_by_id(sess, draft_pid) is None

                role_bundle = await c01_repo.get_latest_published_role_profile(
                    sess, role_id="RL-BE", career_level="JUNIOR"
                )
                assert role_bundle is not None
                assert role_bundle.header.profile_id == role_pid
                assert role_bundle.header.domain_id is None
                assert len(role_bundle.requirements) == 1
                assert role_bundle.requirements[0].required_proficiency_level is None
                assert role_bundle.requirements[0].required_proficiency_score is None
                assert role_bundle.requirements[0].importance is None
                assert role_bundle.requirements[0].demand_weight == Decimal("0.7500")
                assert len(role_bundle.evidence) == 1
                assert role_bundle.evidence[0].text_excerpt is None
                assert len(role_bundle.education_requirements) == 1
                assert len(role_bundle.experience_requirements) == 1

                vac_bundle = await c01_repo.get_latest_published_vacancy_profile(
                    sess, vacancy_id=vacancy_id
                )
                assert vac_bundle is not None
                assert vac_bundle.header.profile_type == "VACANCY"
                assert vac_bundle.header.mapping_status == "UNMAPPED"
                assert [r.importance for r in vac_bundle.requirements] == [
                    "REQUIRED",
                    "PREFERRED",
                ]

                # Ingest ROLE snapshot into readiness.* and confirm NULL proficiency preserved & coalescing applied
                role_ingest = await readiness_repo.ingest_industry_profile_snapshot(
                    sess, role_bundle
                )
                assert role_ingest.status == IngestionStatus.CREATED
                assert role_ingest.snapshot is not None
                assert role_ingest.requirement_id_map[req_role_1] != req_role_1

                snap_req = role_ingest.snapshot.requirements[0]
                assert snap_req.source_requirement_id == req_role_1
                assert snap_req.required_proficiency_level is None
                assert snap_req.required_proficiency_score is None
                assert snap_req.sample_evidence[0].text_excerpt == ""
                assert snap_req.sample_evidence[0].site == "topjobs"
                assert snap_req.sample_evidence[0].job_id == "TJ-101"

                snap_edu = role_ingest.snapshot.education_requirements[0]
                assert snap_edu.source_education_req_id == edu_req_id
                assert snap_edu.accepted_fields == []
                assert snap_edu.completion_requirement == "EITHER"
                assert snap_edu.is_mandatory is None

                snap_exp = role_ingest.snapshot.experience_requirements[0]
                assert snap_exp.source_experience_req_id == exp_req_id
                assert snap_exp.relevant_experience_required is None
                assert snap_exp.accepted_experience_types == []

                # Ingest VACANCY snapshot
                vac_ingest = await readiness_repo.ingest_industry_profile_snapshot(
                    sess, vac_bundle
                )
                assert vac_ingest.status == IngestionStatus.CREATED
                assert vac_ingest.snapshot is not None
                assert vac_ingest.snapshot.vacancy_id == vacancy_id
                assert vac_ingest.snapshot.mapping_status == "UNMAPPED"

                # Repeat ingestion is idempotent (EXISTING, no duplicates)
                repeat_ingest = await readiness_repo.ingest_industry_profile_snapshot(
                    sess, role_bundle
                )
                assert repeat_ingest.status == IngestionStatus.EXISTING
                assert repeat_ingest.snapshot.id == role_ingest.snapshot.id

                count = (
                    await sess.execute(select(func.count()).select_from(IndustryProfile))
                ).scalar_one()
                assert count == 2

            _assert_no_upstream_writes(executed_sql)
        finally:
            await engine.dispose()

    _run_coro(_run())


def test_c02_unavailable_vs_empty_structured_profile_and_query_error():
    async def _run():
        engine, factory, executed_sql = await _create_test_env()
        try:
            c02_repo = UpstreamC02Repository()
            readiness_repo = ReadinessSnapshotRepository()

            missing_user_id = uuid.uuid4()
            empty_user_id = uuid.uuid4()
            empty_profile_id = uuid.uuid4()
            now = datetime(2026, 12, 5, 11, 0, tzinfo=UTC)

            async with factory() as seed_sess:
                await seed_sess.execute(
                    student_profiles_table.insert(),
                    [
                        {
                            "profile_id": empty_profile_id,
                            "user_id": empty_user_id,
                            "profile_version": "2026-12-05T11:00:00Z",
                            "domain_id": "DOM-IT",
                            "completeness_score": Decimal("0.1000"),
                            "created_at": now,
                        }
                    ],
                )
                await seed_sess.commit()

            executed_sql.clear()
            async with factory() as sess:
                # 1. Missing structured profile -> UNAVAILABLE, and ingestion returns UNAVAILABLE without creating row
                missing_res = await c02_repo.get_latest_profile_for_user(
                    sess, missing_user_id
                )
                assert missing_res.status == C02ProfileAvailability.UNAVAILABLE
                assert missing_res.profile is None
                assert missing_res.reason is not None

                ingest_missing = await readiness_repo.ingest_student_profile_snapshot(
                    sess, missing_res
                )
                assert ingest_missing.status == IngestionStatus.UNAVAILABLE
                assert ingest_missing.snapshot is None

                # 2. Valid structured profile with zero child records -> AVAILABLE and ingests cleanly
                empty_res = await c02_repo.get_latest_profile_for_user(sess, empty_user_id)
                assert empty_res.status == C02ProfileAvailability.AVAILABLE
                assert empty_res.profile is not None
                assert empty_res.profile.skills == ()
                assert empty_res.profile.education_records == ()
                assert empty_res.profile.experience_records == ()

                ingest_empty = await readiness_repo.ingest_student_profile_snapshot(
                    sess, empty_res
                )
                assert ingest_empty.status == IngestionStatus.CREATED
                assert ingest_empty.snapshot is not None
                assert ingest_empty.snapshot.source_profile_id == empty_profile_id

            _assert_no_upstream_writes(executed_sql)

            # 3. Database / query failure -> raises UpstreamQueryError (distinct from UNAVAILABLE)
            broken_session = AsyncMock()
            broken_session.execute.side_effect = OperationalError(
                "SELECT 1", {}, Exception("connection lost")
            )
            with pytest.raises(UpstreamQueryError) as exc_info:
                await c02_repo.get_latest_profile_for_user(broken_session, missing_user_id)
            assert exc_info.value.schema == "skill_profile"
        finally:
            await engine.dispose()

    _run_coro(_run())


def test_c02_snapshot_ingestion_idempotency_mapping_and_skip_policy():
    async def _run():
        engine, factory, executed_sql = await _create_test_env()
        try:
            c02_repo = UpstreamC02Repository()
            readiness_repo = ReadinessSnapshotRepository()

            user_id = uuid.uuid4()
            source_profile_id = uuid.uuid4()
            sk1_id = uuid.uuid4()
            sk2_id = uuid.uuid4()
            ev1_id = uuid.uuid4()
            edu_valid_id = uuid.uuid4()
            edu_invalid_id = uuid.uuid4()
            exp_valid_id = uuid.uuid4()
            exp_invalid_id = uuid.uuid4()
            now = datetime(2026, 12, 5, 11, 30, tzinfo=UTC)

            async with factory() as seed_sess:
                await seed_sess.execute(
                    student_profiles_table.insert(),
                    [
                        {
                            "profile_id": source_profile_id,
                            "user_id": user_id,
                            "profile_version": "v2026-12-05",
                            "domain_id": "DOM-IT",
                            "completeness_score": Decimal("0.8500"),
                            "created_at": now,
                        }
                    ],
                )
                await seed_sess.execute(
                    profile_skills_table.insert(),
                    [
                        {
                            "profile_skill_id": sk1_id,
                            "student_profile_id": source_profile_id,
                            "skill_id": "SK-PY",
                            "candidate_skill_id": None,
                            "standard_name": "Python",
                            "primary_observed_term": "Python",
                            "observed_terms": ["Python"],
                            "mapping_status": "VERIFIED",
                            "skill_type": "TECHNICAL",
                            "evidence_confidence": Decimal("0.9000"),
                            "proficiency_score": Decimal("0.8000"),
                            "proficiency_level": "ADVANCED",
                            "proficiency_source": "ASSESSMENT",
                            "created_at": now,
                        },
                        {
                            "profile_skill_id": sk2_id,
                            "student_profile_id": source_profile_id,
                            "skill_id": "SK-SQL",
                            "candidate_skill_id": None,
                            "standard_name": "SQL",
                            "primary_observed_term": "PostgreSQL",
                            "observed_terms": ["SQL", "PostgreSQL"],
                            "mapping_status": "VERIFIED",
                            "skill_type": "TECHNICAL",
                            "evidence_confidence": Decimal("0.6500"),
                            "proficiency_score": None,
                            "proficiency_level": None,
                            "proficiency_source": "NOT_ASSESSED",
                            "created_at": now,
                        },
                    ],
                )
                await seed_sess.execute(
                    profile_evidence_table.insert(),
                    [
                        {
                            "evidence_id": ev1_id,
                            "profile_skill_id": sk1_id,
                            "source_type": "certificate",
                            "source_name": "Python Cert",
                            "evidence_type": "certificate_supported",
                            "excerpt": "Passed Python exam",
                            "verified": True,
                        }
                    ],
                )
                await seed_sess.execute(
                    education_records_table.insert(),
                    [
                        {
                            "education_id": edu_valid_id,
                            "profile_id": source_profile_id,
                            "qualification_level": "SLQF_5",
                            "field_of_study": "Computer Science",
                            "completion_status": "COMPLETED",
                            "institution": "UCSC",
                            "start_date": date(2022, 1, 1),
                            "end_date": date(2025, 12, 1),
                        },
                        {
                            "education_id": edu_invalid_id,
                            "profile_id": source_profile_id,
                            "qualification_level": None,
                            "field_of_study": "Data Science",
                            "completion_status": None,
                            "institution": "Test Inst",
                            "start_date": None,
                            "end_date": None,
                        },
                    ],
                )
                await seed_sess.execute(
                    experience_records_table.insert(),
                    [
                        {
                            "experience_id": exp_valid_id,
                            "profile_id": source_profile_id,
                            "position": "Software Intern",
                            "role_id": "RL-SWE",
                            "candidate_role_id": None,
                            "mapping_status": None,
                            "experience_type": "INTERNSHIP",
                            "organisation": "Acme Tech",
                            "start_date": date(2025, 1, 1),
                            "end_date": None,
                            "is_current": True,
                            "description": "Built APIs",
                        },
                        {
                            "experience_id": exp_invalid_id,
                            "profile_id": source_profile_id,
                            "position": "Current Role With End",
                            "role_id": None,
                            "candidate_role_id": None,
                            "mapping_status": "UNMAPPED",
                            "experience_type": "FULL_TIME_EMPLOYMENT",
                            "organisation": "Bad Co",
                            "start_date": date(2024, 1, 1),
                            "end_date": date(2024, 6, 1),
                            "is_current": True,
                            "description": "Inconsistent",
                        },
                    ],
                )
                await seed_sess.commit()

            executed_sql.clear()
            async with factory() as sess:
                lookup = await c02_repo.get_latest_profile_for_user(sess, user_id)
                assert lookup.status == C02ProfileAvailability.AVAILABLE

                first = await readiness_repo.ingest_student_profile_snapshot(sess, lookup)
                assert first.status == IngestionStatus.CREATED
                assert first.snapshot is not None
                assert first.snapshot.source_profile_id == source_profile_id
                assert len(first.snapshot.skills) == 2
                assert first.skill_id_map[sk1_id] != sk1_id

                # Verify evidence mapped to new local skill id & verified flag preserved
                skills_by_sid = {s.skill_id: s for s in first.snapshot.skills}
                assert skills_by_sid["SK-PY"].evidence[0].evidence_id == ev1_id
                assert skills_by_sid["SK-PY"].evidence[0].verified is True
                assert skills_by_sid["SK-SQL"].proficiency_score is None
                assert skills_by_sid["SK-SQL"].proficiency_source == "NOT_ASSESSED"

                # Verify valid edu/exp copied and incomplete/invalid rows skipped without fabrication
                assert len(first.snapshot.education_records) == 1
                assert first.snapshot.education_records[0].source_education_id == edu_valid_id
                assert len(first.snapshot.experience_records) == 1
                assert first.snapshot.experience_records[0].source_experience_id == exp_valid_id
                assert first.snapshot.experience_records[0].mapping_status == "VERIFIED"
                assert {s.source_id: s.reason for s in first.skipped_records} == {
                    str(edu_invalid_id): "missing_qualification_level",
                    str(exp_invalid_id): "current_experience_with_end_date",
                }

                # Repeat ingestion is idempotent (returns EXISTING, no mutation, no duplicate)
                second = await readiness_repo.ingest_student_profile_snapshot(sess, lookup)
                assert second.status == IngestionStatus.EXISTING
                assert second.snapshot.id == first.snapshot.id
                total_profiles = (
                    await sess.execute(select(func.count()).select_from(UserSkillProfile))
                ).scalar_one()
                assert total_profiles == 1

                # Different source_profile_id with colliding (user_id, profile_version) raises SnapshotConflictError
                conflicting_bundle = C02StudentProfileBundle(
                    header=C02StudentProfileHeader(
                        profile_id=uuid.uuid4(),
                        user_id=user_id,
                        profile_version="v2026-12-05",
                        domain_id="DOM-IT",
                        completeness_score=Decimal("0.8500"),
                        created_at=now,
                    ),
                    skills=(),
                    evidence=(),
                    education_records=(),
                    experience_records=(),
                )
                with pytest.raises(SnapshotConflictError):
                    await readiness_repo.ingest_student_profile_snapshot(
                        sess, conflicting_bundle
                    )

            _assert_no_upstream_writes(executed_sql)
        finally:
            await engine.dispose()

    _run_coro(_run())


def test_ssks_active_verified_filtering_and_relationship_direction():
    async def _run():
        engine, factory, executed_sql = await _create_test_env()
        try:
            now = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
            a_verified = uuid.uuid4()
            a_unverified = uuid.uuid4()
            a_retired_skill = uuid.uuid4()
            rel_verified = uuid.uuid4()
            rel_unverified = uuid.uuid4()
            rel_inactive_endpoint = uuid.uuid4()

            async with factory() as seed_sess:
                await seed_sess.execute(
                    skills_table.insert(),
                    [
                        {
                            "skill_id": "SK-REACT",
                            "preferred_name": "React",
                            "description": "UI lib",
                            "skill_type": "SOFTWARE_OR_TOOL",
                            "skill_nature": "TECHNICAL",
                            "status": "ACTIVE",
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "skill_id": "SK-JS",
                            "preferred_name": "JavaScript",
                            "description": "Lang",
                            "skill_type": "PROGRAMMING_LANGUAGE",
                            "skill_nature": "TECHNICAL",
                            "status": "ACTIVE",
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "skill_id": "SK-OLD",
                            "preferred_name": "Old Tech",
                            "description": "Retired",
                            "skill_type": "OTHER_SKILL",
                            "skill_nature": "TECHNICAL",
                            "status": "RETIRED",
                            "created_at": now,
                            "updated_at": now,
                        },
                    ],
                )
                await seed_sess.execute(
                    roles_table.insert(),
                    [
                        {
                            "role_id": "RL-FE",
                            "preferred_name": "Frontend Developer",
                            "description": "FE role",
                            "domain_id": "DOM-IT",
                            "status": "ACTIVE",
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "role_id": "RL-OLD",
                            "preferred_name": "Legacy Role",
                            "description": "Retired role",
                            "domain_id": "DOM-OLD",
                            "status": "RETIRED",
                            "created_at": now,
                            "updated_at": now,
                        },
                    ],
                )
                await seed_sess.execute(
                    domains_table.insert(),
                    [
                        {
                            "domain_id": "DOM-IT",
                            "name": "Information Technology",
                            "code": "IT",
                            "description": None,
                            "status": "ACTIVE",
                        },
                        {
                            "domain_id": "DOM-OLD",
                            "name": "Old Domain",
                            "code": "OLD",
                            "description": None,
                            "status": "RETIRED",
                        },
                    ],
                )
                await seed_sess.execute(
                    skill_aliases_table.insert(),
                    [
                        {
                            "alias_id": a_verified,
                            "skill_id": "SK-REACT",
                            "alias_text": "React.js",
                            "normalized_alias": "react.js",
                            "source_id": None,
                            "verification_status": "VERIFIED",
                        },
                        {
                            "alias_id": a_unverified,
                            "skill_id": "SK-REACT",
                            "alias_text": "ReactJS Unverified",
                            "normalized_alias": "reactjs unverified",
                            "source_id": None,
                            "verification_status": "UNVERIFIED",
                        },
                        {
                            "alias_id": a_retired_skill,
                            "skill_id": "SK-OLD",
                            "alias_text": "Old Alias",
                            "normalized_alias": "old alias",
                            "source_id": None,
                            "verification_status": "VERIFIED",
                        },
                    ],
                )
                await seed_sess.execute(
                    skill_relationships_table.insert(),
                    [
                        {
                            "relationship_id": rel_verified,
                            "source_skill_id": "SK-REACT",
                            "target_skill_id": "SK-JS",
                            "relationship_type": "NARROWER_THAN",
                            "verification_status": "VERIFIED",
                            "source_id": None,
                            "evidence_note": "note",
                            "evidence_description": "desc",
                            "evidence_url": None,
                            "reviewed_by": None,
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "relationship_id": rel_unverified,
                            "source_skill_id": "SK-JS",
                            "target_skill_id": "SK-REACT",
                            "relationship_type": "BROADER_THAN",
                            "verification_status": "UNVERIFIED",
                            "source_id": None,
                            "evidence_note": None,
                            "evidence_description": None,
                            "evidence_url": None,
                            "reviewed_by": None,
                            "created_at": now,
                            "updated_at": now,
                        },
                        {
                            "relationship_id": rel_inactive_endpoint,
                            "source_skill_id": "SK-OLD",
                            "target_skill_id": "SK-JS",
                            "relationship_type": "RELATED_TO",
                            "verification_status": "VERIFIED",
                            "source_id": None,
                            "evidence_note": None,
                            "evidence_description": None,
                            "evidence_url": None,
                            "reviewed_by": None,
                            "created_at": now,
                            "updated_at": now,
                        },
                    ],
                )
                await seed_sess.execute(
                    text(
                        """
                        INSERT INTO ssks.skill_embeddings VALUES
                        ('SK-REACT', 'minilm', 'rev1', 384, 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', '[0.1, 0.2]', '2026-12-05T09:00:00Z'),
                        ('SK-OLD', 'minilm', 'rev1', 384, 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', '[0.3, 0.4]', '2026-12-05T09:00:00Z')
                        """
                    )
                )
                await seed_sess.execute(
                    text(
                        """
                        INSERT INTO ssks.skill_embedding_status VALUES
                        ('SK-REACT', 'minilm', 'rev1', 'READY', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'),
                        ('SK-OLD', 'minilm', 'rev1', 'NOT_REQUIRED', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb')
                        """
                    )
                )
                await seed_sess.commit()

            executed_sql.clear()
            ssks_repo = SSKSRepository()
            async with factory() as sess:
                skills = await ssks_repo.get_active_skills(sess)
                assert [s.skill_id for s in skills] == ["SK-JS", "SK-REACT"]

                aliases = await ssks_repo.get_verified_aliases(sess)
                assert len(aliases) == 1
                assert aliases[0].alias_id == a_verified
                assert aliases[0].skill_id == "SK-REACT"

                rels = await ssks_repo.get_verified_relationships(sess)
                assert len(rels) == 1
                assert rels[0].relationship_id == rel_verified
                assert rels[0].source_skill_id == "SK-REACT"
                assert rels[0].target_skill_id == "SK-JS"
                assert rels[0].relationship_type == "NARROWER_THAN"
                assert not hasattr(rels[0], "coefficient")

                roles = await ssks_repo.get_active_roles(sess)
                assert [r.role_id for r in roles] == ["RL-FE"]

                role_domains = await ssks_repo.get_role_domains(sess, ["RL-FE"])
                assert [d.domain_id for d in role_domains["RL-FE"]] == ["DOM-IT"]

                embs = await ssks_repo.get_skill_embeddings(
                    sess, skill_ids=["SK-REACT", "SK-OLD"], embedding_model="minilm"
                )
                assert len(embs) == 1
                assert embs[0].skill_id == "SK-REACT"
                assert embs[0].embedding == (0.1, 0.2)

            _assert_no_upstream_writes(executed_sql)
        finally:
            await engine.dispose()

    _run_coro(_run())


def test_snapshot_transaction_rollback_on_child_failure():
    async def _run():
        engine, factory, _ = await _create_test_env()
        try:
            readiness_repo = ReadinessSnapshotRepository()
            now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)

            # Student snapshot fails on orphan evidence (references nonexistent profile_skill_id)
            bad_student_bundle = C02StudentProfileBundle(
                header=C02StudentProfileHeader(
                    profile_id=uuid.uuid4(),
                    user_id=uuid.uuid4(),
                    profile_version="v1",
                    domain_id="DOM-IT",
                    completeness_score=Decimal("0.5000"),
                    created_at=now,
                ),
                skills=(
                    C02ProfileSkillRecord(
                        profile_skill_id=uuid.uuid4(),
                        student_profile_id=uuid.uuid4(),
                        skill_id="SK-PY",
                        candidate_skill_id=None,
                        standard_name="Python",
                        primary_observed_term="Python",
                        observed_terms=("Python",),
                        mapping_status="VERIFIED",
                        skill_type="TECHNICAL",
                        evidence_confidence=Decimal("0.8000"),
                        proficiency_score=None,
                        proficiency_level=None,
                        proficiency_source=None,
                        created_at=now,
                    ),
                ),
                evidence=(
                    C02ProfileEvidenceRecord(
                        evidence_id=uuid.uuid4(),
                        profile_skill_id=uuid.uuid4(),  # unknown skill -> triggers SnapshotIntegrityError
                        source_type="cv",
                        source_name="cv.pdf",
                        evidence_type="cv_self_reported",
                        excerpt="Python",
                        verified=False,
                    ),
                ),
                education_records=(),
                experience_records=(),
            )

            # Also test DB-level child failure (duplicate source_requirement_id inside industry bundle)
            ind_profile_id = uuid.uuid4()
            dup_req_source_id = uuid.uuid4()
            bad_industry_bundle = C01IndustryProfileBundle(
                header=C01IndustryProfileHeader(
                    profile_id=ind_profile_id,
                    profile_type="ROLE",
                    vacancy_id=None,
                    role_id="RL-BE",
                    candidate_role_id=None,
                    primary_observed_title="Backend Engineer",
                    observed_titles=("Backend Engineer",),
                    mapping_status="VERIFIED",
                    profile_status="PUBLISHED",
                    profile_version="2026-12-05",
                    career_level="JUNIOR",
                    domain_id=None,
                    sector="IT",
                    job_posting_count=5,
                    ads_with_text=5,
                    observation_period_from=date(2026, 11, 1),
                    observation_period_to=date(2026, 12, 1),
                    published_at=now,
                    created_at=now,
                ),
                requirements=(
                    C01RequirementRecord(
                        requirement_id=dup_req_source_id,
                        profile_id=ind_profile_id,
                        skill_id="SK-1",
                        candidate_skill_id=None,
                        standard_name="Skill One",
                        primary_observed_term="Skill One",
                        observed_terms=("Skill One",),
                        mapping_status="VERIFIED",
                        skill_type="TECHNICAL",
                        importance=None,
                        demand_weight=Decimal("0.5000"),
                        demand_frequency=Decimal("0.5000"),
                        job_ads_containing_skill=2,
                        required_proficiency_level=None,
                        required_proficiency_score=None,
                    ),
                    C01RequirementRecord(
                        requirement_id=dup_req_source_id,  # duplicate source_requirement_id -> SQLite UNIQUE IntegrityError
                        profile_id=ind_profile_id,
                        skill_id="SK-2",
                        candidate_skill_id=None,
                        standard_name="Skill Two",
                        primary_observed_term="Skill Two",
                        observed_terms=("Skill Two",),
                        mapping_status="VERIFIED",
                        skill_type="TECHNICAL",
                        importance=None,
                        demand_weight=Decimal("0.5000"),
                        demand_frequency=Decimal("0.5000"),
                        job_ads_containing_skill=2,
                        required_proficiency_level=None,
                        required_proficiency_score=None,
                    ),
                ),
                evidence=(),
                education_requirements=(),
                experience_requirements=(),
            )

            async with factory() as sess:
                with pytest.raises(SnapshotIntegrityError):
                    await readiness_repo.ingest_student_profile_snapshot(
                        sess, bad_student_bundle
                    )

                assert (
                    await sess.execute(select(func.count()).select_from(UserSkillProfile))
                ).scalar_one() == 0

                with pytest.raises(Exception):
                    await readiness_repo.ingest_industry_profile_snapshot(
                        sess, bad_industry_bundle
                    )

                # Confirm rolled back cleanly: zero industry_profiles or requirements persisted
                async with factory() as check_sess:
                    assert (
                        await check_sess.execute(
                            select(func.count()).select_from(IndustryProfile)
                        )
                    ).scalar_one() == 0
                    assert (
                        await check_sess.execute(
                            select(func.count()).select_from(IndustryProfileRequirement)
                        )
                    ).scalar_one() == 0
        finally:
            await engine.dispose()

    _run_coro(_run())
