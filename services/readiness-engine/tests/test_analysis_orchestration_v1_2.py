"""Database-independent integration tests for Phase 3B AnalysisService and ExplanationService."""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, event, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

import app.models  # noqa: E402, F401
from app.models.analysis import (  # noqa: E402
    Analysis,
    AnalysisPrioritySkill,
    AnalysisReport,
    AnalysisSkillResult,
    AnalysisStatus,
)
from app.repositories.ssks_repo import (  # noqa: E402
    skill_aliases_table,
    skill_relationships_table,
    skills_table,
)
from app.repositories.upstream_c01_repo import (  # noqa: E402
    role_profile_education_table,
    role_profile_experience_table,
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (  # noqa: E402
    education_records_table,
    experience_records_table,
    profile_skills_table,
    student_profiles_table,
)
from app.schemas.analysis import AnalysisCreateRequest, C04AnalysisResponse  # noqa: E402
from app.services.analysis_service import (  # noqa: E402
    AnalysisService,
    UnassessableAnalysisError,
    UnavailableUpstreamProfileError,
)
from app.services.explanation_service import (  # noqa: E402
    build_analysis_explanation_report,
    build_readiness_summary,
)

# SQLite DDL mirroring v1.2 readiness schema + upstream schemas + lifecycle/immutability triggers
SQLITE_DDL_STATEMENTS = [
    # C01 job_market upstream tables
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
    # C02 skill_profile structured tables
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
    # SSKS knowledge tables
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
    # readiness v1.2 schema tables (1-18)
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
        created_at TIMESTAMP NOT NULL,
        UNIQUE (id, user_skill_profile_id)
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
        UNIQUE (user_skill_profile_id, source_education_id),
        UNIQUE (id, user_skill_profile_id)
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
        UNIQUE (user_skill_profile_id, source_experience_id),
        UNIQUE (id, user_skill_profile_id)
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
        UNIQUE (industry_profile_id, source_requirement_id),
        UNIQUE (id, industry_profile_id)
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
        UNIQUE (industry_profile_id, source_education_req_id),
        UNIQUE (id, industry_profile_id)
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
        UNIQUE (industry_profile_id, source_experience_req_id),
        UNIQUE (id, industry_profile_id)
    )
    """,
    """
    CREATE TABLE readiness.analyses (
        analysis_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL REFERENCES user_skill_profiles(id) ON DELETE RESTRICT,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        ssks_knowledge_version TEXT NOT NULL,
        matching_method TEXT NOT NULL CHECK (matching_method IN ('EXACT_BASELINE','RELATIONSHIP_AWARE')),
        scoring_config_version TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSING','COMPLETED','FAILED')),
        readiness_percentage NUMERIC(6,2) CHECK (readiness_percentage IS NULL OR (readiness_percentage >= 0 AND readiness_percentage <= 100)),
        total_demand_weight NUMERIC(8,4) CHECK (total_demand_weight IS NULL OR total_demand_weight >= 0),
        started_at TIMESTAMP NOT NULL,
        completed_at TIMESTAMP CHECK (completed_at IS NULL OR completed_at >= started_at),
        failure_code TEXT,
        failure_message TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, user_skill_profile_id, industry_profile_id),
        CHECK (status <> 'COMPLETED' OR (readiness_percentage IS NOT NULL AND completed_at IS NOT NULL))
    )
    """,
    """
    CREATE TABLE readiness.analysis_skill_results (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        industry_profile_id TEXT NOT NULL,
        industry_requirement_id TEXT NOT NULL,
        user_skill_profile_skill_id TEXT,
        match_type TEXT NOT NULL CHECK (match_type IN ('EXACT','EQUIVALENT','PARTIAL_RELATIONSHIP','NONE')),
        relationship_id TEXT,
        relationship_type TEXT,
        relationship_direction TEXT,
        relationship_coefficient NUMERIC(5,4),
        industry_weight NUMERIC(5,4) NOT NULL CHECK (industry_weight >= 0 AND industry_weight <= 1),
        required_proficiency_score NUMERIC(5,4),
        user_proficiency_score NUMERIC(5,4),
        coverage_coefficient NUMERIC(5,4),
        proficiency_alignment NUMERIC(5,4),
        evidence_confidence NUMERIC(5,4),
        capability_coverage NUMERIC(5,4),
        readiness_satisfaction NUMERIC(5,4),
        gap NUMERIC(5,4),
        weighted_contribution NUMERIC(8,4),
        result_status TEXT NOT NULL CHECK (result_status IN ('MATCHED','PARTIALLY_COVERED','MISSING','UNASSESSED')),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, industry_requirement_id),
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
            REFERENCES analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (industry_requirement_id, industry_profile_id)
            REFERENCES industry_profile_requirements(id, industry_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (user_skill_profile_skill_id, user_skill_profile_id)
            REFERENCES user_skill_profile_skills(id, user_skill_profile_id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE readiness.analysis_priority_skills (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id) ON DELETE RESTRICT,
        skill_id TEXT NOT NULL,
        skill_name TEXT NOT NULL,
        priority_rank INTEGER NOT NULL CHECK (priority_rank > 0),
        learning_priority NUMERIC(5,4) NOT NULL CHECK (learning_priority >= 0 AND learning_priority <= 1),
        gap NUMERIC(5,4) NOT NULL CHECK (gap >= 0 AND gap <= 1),
        required_proficiency_level TEXT CHECK (required_proficiency_level IS NULL OR required_proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, priority_rank),
        UNIQUE (analysis_id, skill_id)
    )
    """,
    """
    CREATE TABLE readiness.analysis_reports (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id) ON DELETE RESTRICT,
        generation_method TEXT NOT NULL CHECK (generation_method IN ('RULE_BASED','TEMPLATE','SERIALIZED_PAYLOAD')),
        status TEXT NOT NULL CHECK (status IN ('GENERATED','FAILED')),
        report_type TEXT NOT NULL CHECK (report_type IN ('BASELINE','EXPLANATION','C04_PAYLOAD')),
        report_version TEXT NOT NULL,
        report_payload JSON NOT NULL,
        generated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, report_type, report_version)
    )
    """,
    """
    CREATE TABLE readiness.candidate_discovery_runs (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id) ON DELETE RESTRICT,
        status TEXT NOT NULL CHECK (status IN ('PENDING','PROCESSING','COMPLETED','FAILED')),
        embedding_model TEXT NOT NULL,
        similarity_threshold NUMERIC(6,5) NOT NULL,
        max_submissions INTEGER NOT NULL,
        candidates_submitted_count INTEGER NOT NULL DEFAULT 0,
        started_at TIMESTAMP NOT NULL,
        completed_at TIMESTAMP,
        error_summary TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE readiness.analysis_education_results (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        industry_profile_id TEXT NOT NULL,
        education_requirement_id TEXT NOT NULL,
        matched_user_education_id TEXT,
        assessment_status TEXT NOT NULL,
        qualification_match BOOLEAN,
        field_match BOOLEAN,
        completion_match BOOLEAN,
        assessment_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE readiness.analysis_experience_results (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        industry_profile_id TEXT NOT NULL,
        experience_requirement_id TEXT NOT NULL,
        assessment_status TEXT NOT NULL,
        required_months INTEGER,
        qualifying_months INTEGER,
        experience_type_match BOOLEAN,
        relevance_match BOOLEAN,
        assessment_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE readiness.analysis_experience_evidence (
        id TEXT PRIMARY KEY,
        analysis_experience_result_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        user_experience_id TEXT NOT NULL,
        counted_months INTEGER NOT NULL DEFAULT 0,
        is_excluded BOOLEAN NOT NULL DEFAULT 0,
        exclusion_reason TEXT,
        relevance_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK (counted_months >= 0),
        CHECK (NOT is_excluded OR (counted_months = 0 AND exclusion_reason IS NOT NULL))
    )
    """,
    # Lifecycle audit & immutability triggers matching migration 002
    """
    CREATE TABLE readiness.lifecycle_audit (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id TEXT NOT NULL,
        status TEXT NOT NULL
    )
    """,
    """
    CREATE TRIGGER readiness.trg_audit_analysis_insert
    AFTER INSERT ON analyses
    BEGIN
        INSERT INTO lifecycle_audit(analysis_id, status) VALUES (NEW.analysis_id, NEW.status);
    END
    """,
    """
    CREATE TRIGGER readiness.trg_guard_analysis_update
    BEFORE UPDATE ON analyses
    BEGIN
        SELECT CASE
            WHEN OLD.status IN ('COMPLETED', 'FAILED') THEN
                RAISE(ABORT, 'Finalized readiness.analyses record is immutable')
            WHEN NEW.status = 'COMPLETED' AND (
                SELECT COUNT(*) FROM industry_profile_requirements ipr
                WHERE ipr.industry_profile_id = NEW.industry_profile_id
                  AND NOT EXISTS (
                      SELECT 1 FROM analysis_skill_results asr
                      WHERE asr.analysis_id = NEW.analysis_id
                        AND asr.industry_requirement_id = ipr.id
                  )
            ) > 0 THEN
                RAISE(ABORT, 'Cannot complete analysis: requirements lack skill result rows')
            WHEN NEW.status = 'COMPLETED' AND (
                SELECT COUNT(*) FROM analysis_skill_results asr
                JOIN industry_profile_requirements ipr ON ipr.id = asr.industry_requirement_id
                WHERE asr.analysis_id = NEW.analysis_id
                  AND (
                      ipr.mapping_status <> 'VERIFIED'
                      OR ipr.skill_id IS NULL
                      OR (ipr.required_proficiency_score IS NOT NULL AND ipr.required_proficiency_score <= 0)
                  )
                  AND asr.result_status <> 'UNASSESSED'
            ) > 0 THEN
                RAISE(ABORT, 'Cannot complete analysis: non-canonical or unscorable requirements not UNASSESSED')
            WHEN NEW.status = 'COMPLETED' AND (
                SELECT COUNT(*) FROM analysis_experience_results aer
                WHERE aer.analysis_id = NEW.analysis_id
                  AND aer.qualifying_months IS NOT NULL
                  AND aer.qualifying_months <> COALESCE((
                      SELECT SUM(aee.counted_months)
                      FROM analysis_experience_evidence aee
                      WHERE aee.analysis_experience_result_id = aer.id
                  ), 0)
            ) > 0 THEN
                RAISE(ABORT, 'Cannot complete analysis: experience results fail counted_months reconciliation')
        END;
    END
    """,
    """
    CREATE TRIGGER readiness.trg_audit_analysis_update
    AFTER UPDATE OF status ON analyses
    BEGIN
        INSERT INTO lifecycle_audit(analysis_id, status) VALUES (NEW.analysis_id, NEW.status);
    END
    """,
    """
    CREATE TRIGGER readiness.trg_guard_skill_result_insert
    BEFORE INSERT ON analysis_skill_results
    BEGIN
        SELECT CASE
            WHEN (SELECT status FROM analyses WHERE analysis_id = NEW.analysis_id) IN ('COMPLETED', 'FAILED') THEN
                RAISE(ABORT, 'Cannot insert child row into finalized analysis')
        END;
    END
    """,
    """
    CREATE TRIGGER readiness.trg_guard_report_insert
    BEFORE INSERT ON analysis_reports
    BEGIN
        SELECT CASE
            WHEN (SELECT status FROM analyses WHERE analysis_id = NEW.analysis_id) IN ('COMPLETED', 'FAILED') THEN
                RAISE(ABORT, 'Cannot insert report row into finalized analysis')
        END;
    END
    """,
]


class SyncSqliteAsyncSession:
    """AsyncSession-compatible wrapper over a synchronous SQLite Session for Windows-safe testing."""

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


class _AsyncTxWrapper:
    def __init__(self, sync_tx):
        self._tx = sync_tx

    async def __aenter__(self):
        return self._tx.__enter__()

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return self._tx.__exit__(exc_type, exc_val, exc_tb)


def _run_coro(coro):
    """Drive a synchronous-DB coroutine without spawning a Windows Proactor event loop."""
    result = None
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise RuntimeError("Coroutine unexpectedly yielded an unawaited future")


def _make_sqlite_session_factory() -> sessionmaker:
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _attach_schemas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("ATTACH DATABASE ':memory:' AS job_market")
        cursor.execute("ATTACH DATABASE ':memory:' AS skill_profile")
        cursor.execute("ATTACH DATABASE ':memory:' AS ssks")
        cursor.execute("ATTACH DATABASE ':memory:' AS readiness")
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    with engine.begin() as conn:
        for ddl in SQLITE_DDL_STATEMENTS:
            conn.execute(text(ddl))

    return sessionmaker(bind=engine, class_=Session, expire_on_commit=False)


def _seed_ssks_and_upstreams(
    sync_session: Session,
    *,
    req_prof_scores: dict[str, tuple[str | None, Decimal | None]],
    include_student: bool = True,
    student_prof_map: dict[str, tuple[str | None, Decimal | None, str | None]] | None = None,
    unmapped_skills: set[str] | None = None,
) -> dict[str, uuid.UUID]:
    now = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    ids = {
        "user_id": uuid.uuid4(),
        "c02_profile_id": uuid.uuid4(),
        "c01_profile_id": uuid.uuid4(),
        "req_python_id": uuid.uuid4(),
        "req_js_id": uuid.uuid4(),
        "req_node_id": uuid.uuid4(),
        "req_docker_id": uuid.uuid4(),
        "req_unmapped_id": uuid.uuid4(),
        "stu_python_id": uuid.uuid4(),
        "stu_js_alias_id": uuid.uuid4(),
        "stu_react_id": uuid.uuid4(),
        "rel_narrower_id": uuid.uuid4(),
        "rel_related_id": uuid.uuid4(),
        "rel_unverified_id": uuid.uuid4(),
        "alias_js_id": uuid.uuid4(),
    }

    # SSKS canonical skills
    for sid, name in [
        ("SK-000001", "Python"),
        ("SK-000458", "JavaScript"),
        ("SK-000700", "Node.js"),
        ("SK-000800", "React"),
        ("SK-000900", "Docker"),
        ("SK-000901", "Kubernetes"),
    ]:
        sync_session.execute(
            skills_table.insert().values(
                skill_id=sid,
                preferred_name=name,
                description=name,
                skill_type="TECHNICAL",
                skill_nature="TOOL",
                status="ACTIVE",
                created_at=now,
                updated_at=now,
            )
        )

    sync_session.execute(
        skill_aliases_table.insert().values(
            alias_id=ids["alias_js_id"],
            skill_id="SK-000458",
            alias_text="JS",
            normalized_alias="js",
            source_id=None,
            verification_status="VERIFIED",
        )
    )
    # Verified NARROWER_THAN: React (SK-000800) -> Node.js (SK-000700) [test partial 0.75]
    sync_session.execute(
        skill_relationships_table.insert().values(
            relationship_id=ids["rel_narrower_id"],
            source_skill_id="SK-000800",
            target_skill_id="SK-000700",
            relationship_type="NARROWER_THAN",
            verification_status="VERIFIED",
            created_at=now,
            updated_at=now,
        )
    )
    # Excluded RELATED_TO + unverified relationship
    sync_session.execute(
        skill_relationships_table.insert().values(
            relationship_id=ids["rel_related_id"],
            source_skill_id="SK-000800",
            target_skill_id="SK-000900",
            relationship_type="RELATED_TO",
            verification_status="VERIFIED",
            created_at=now,
            updated_at=now,
        )
    )
    sync_session.execute(
        skill_relationships_table.insert().values(
            relationship_id=ids["rel_unverified_id"],
            source_skill_id="SK-000800",
            target_skill_id="SK-000901",
            relationship_type="EQUIVALENT_TO",
            verification_status="CANDIDATE",
            created_at=now,
            updated_at=now,
        )
    )

    # C01 published ROLE profile
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=ids["c01_profile_id"],
            profile_type="ROLE",
            vacancy_id=None,
            role_id="RL-000101",
            candidate_role_id=None,
            primary_observed_title="Full Stack Developer",
            observed_titles=["Full Stack Engineer"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="2026.1",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="IT",
            job_posting_count=20,
            ads_with_text=18,
            published_at=now,
            created_at=now,
        )
    )

    unmapped_set = unmapped_skills or set()
    reqs = [
        ("req_python_id", "SK-000001", "Python", "UNMAPPED" if "SK-000001" in unmapped_set else "VERIFIED", Decimal("0.5000")),
        ("req_js_id", "SK-000458", "JavaScript", "UNMAPPED" if "SK-000458" in unmapped_set else "VERIFIED", Decimal("0.3000")),
        ("req_node_id", "SK-000700", "Node.js", "UNMAPPED" if "SK-000700" in unmapped_set else "VERIFIED", Decimal("0.2000")),
        ("req_docker_id", "SK-000900", "Docker", "UNMAPPED" if "SK-000900" in unmapped_set else "VERIFIED", Decimal("0.4000")),
    ]
    for key, sid, name, mstatus, weight in reqs:
        lvl, score = req_prof_scores[sid]
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=ids[key],
                profile_id=ids["c01_profile_id"],
                skill_id=None if mstatus == "UNMAPPED" else sid,
                candidate_skill_id=None,
                standard_name=name,
                primary_observed_term=name,
                observed_terms=[name],
                mapping_status=mstatus,
                skill_type="TECHNICAL",
                importance=None,
                demand_weight=weight,
                demand_frequency=weight,
                job_ads_containing_skill=10,
                required_proficiency_level=lvl,
                required_proficiency_score=score,
            )
        )

    # Also add education & experience on C01 (must remain outside skill readiness)
    sync_session.execute(
        role_profile_education_table.insert().values(
            education_req_id=uuid.uuid4(),
            profile_id=ids["c01_profile_id"],
            qualification_level="BACHELOR",
            accepted_fields=["Computer Science"],
            completion_requirement="COMPLETED",
            is_mandatory=True,
            job_ads_count=12,
        )
    )
    sync_session.execute(
        role_profile_experience_table.insert().values(
            experience_req_id=uuid.uuid4(),
            profile_id=ids["c01_profile_id"],
            minimum_years=Decimal("1.0"),
            relevant_experience_required=True,
            accepted_experience_types=["INTERNSHIP"],
            job_ads_count=10,
        )
    )

    if include_student:
        sync_session.execute(
            student_profiles_table.insert().values(
                profile_id=ids["c02_profile_id"],
                user_id=ids["user_id"],
                profile_version="stu-v1",
                domain_id="DOM-IT",
                completeness_score=Decimal("0.8500"),
                created_at=now,
            )
        )
        sp_map = student_prof_map or {
            "stu_python_id": ("INTERMEDIATE", Decimal("0.8000"), "ASSESSMENT"),
            "stu_js_alias_id": ("INTERMEDIATE", Decimal("0.8000"), "SELF_REPORTED"),
            "stu_react_id": ("INTERMEDIATE", Decimal("0.8000"), "ASSESSMENT"),
        }
        sync_session.execute(
            profile_skills_table.insert().values(
                profile_skill_id=ids["stu_python_id"],
                student_profile_id=ids["c02_profile_id"],
                skill_id="SK-000001",
                candidate_skill_id=None,
                standard_name="Python",
                primary_observed_term="Python",
                observed_terms=["Python"],
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                evidence_confidence=Decimal("1.0000"),
                proficiency_level=sp_map["stu_python_id"][0],
                proficiency_score=sp_map["stu_python_id"][1],
                proficiency_source=sp_map["stu_python_id"][2],
                created_at=now,
            )
        )
        # Student skill without canonical ID, matched via verified SSKS alias "JS"
        sync_session.execute(
            profile_skills_table.insert().values(
                profile_skill_id=ids["stu_js_alias_id"],
                student_profile_id=ids["c02_profile_id"],
                skill_id=None,
                candidate_skill_id=None,
                standard_name="JS",
                primary_observed_term="JS",
                observed_terms=["JS"],
                mapping_status="UNMAPPED",
                skill_type="TECHNICAL",
                evidence_confidence=Decimal("1.0000"),
                proficiency_level=sp_map["stu_js_alias_id"][0],
                proficiency_score=sp_map["stu_js_alias_id"][1],
                proficiency_source=sp_map["stu_js_alias_id"][2],
                created_at=now,
            )
        )
        # Student skill React matching Node.js via NARROWER_THAN 0.75
        sync_session.execute(
            profile_skills_table.insert().values(
                profile_skill_id=ids["stu_react_id"],
                student_profile_id=ids["c02_profile_id"],
                skill_id="SK-000800",
                candidate_skill_id=None,
                standard_name="React",
                primary_observed_term="React",
                observed_terms=["React"],
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                evidence_confidence=Decimal("1.0000"),
                proficiency_level=sp_map["stu_react_id"][0],
                proficiency_score=sp_map["stu_react_id"][1],
                proficiency_source=sp_map["stu_react_id"][2],
                created_at=now,
            )
        )
        sync_session.execute(
            education_records_table.insert().values(
                education_id=uuid.uuid4(),
                profile_id=ids["c02_profile_id"],
                qualification_level="BACHELOR",
                field_of_study="Computer Science",
                completion_status="COMPLETED",
                institution="Tech Univ",
            )
        )
        sync_session.execute(
            experience_records_table.insert().values(
                experience_id=uuid.uuid4(),
                profile_id=ids["c02_profile_id"],
                position="Software Intern",
                role_id=None,
                candidate_role_id=None,
                mapping_status="UNMAPPED",
                experience_type="INTERNSHIP",
                organisation="Acme Corp",
                is_current=False,
            )
        )

    sync_session.commit()
    return ids


def test_successful_orchestration_lifecycle_persistence_and_reports():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),  # Python: exact matched (1.0)
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),  # JS: alias matched -> EXACT (1.0)
                "SK-000700": ("ADVANCED", Decimal("0.8000")),      # Node.js: NARROWER_THAN 0.75 -> gap 0.20
                "SK-000900": (None, None),                         # Docker: UNMAPPED -> UNASSESSED
            },
            unmapped_skills={"SK-000900"},
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        service = AnalysisService()

        req = AnalysisCreateRequest(
            user_id=ids["user_id"],
            role_id="RL-000101",
            scoring_config_version="1.2.0",
        )
        analysis, c04_payload = _run_coro(
            service.run_analysis(
                async_session, req, enable_candidate_discovery=False
            )
        )

        # Verify lifecycle audit order: PENDING -> PROCESSING -> COMPLETED
        audit_rows = sync_session.execute(
            text(
                "SELECT status FROM readiness.lifecycle_audit "
                "WHERE analysis_id = :aid ORDER BY seq ASC"
            ),
            {"aid": analysis.analysis_id.hex},
        ).scalars().all()
        assert list(audit_rows) == ["PENDING", "PROCESSING", "COMPLETED"]

        # Readiness math: Python(0.5*1.0) + JS(0.3*1.0) + Node(0.2*0.75) = 0.95 / 1.00 = 95.00%
        assert analysis.status == AnalysisStatus.COMPLETED.value
        assert analysis.readiness_percentage == Decimal("95.00")
        assert analysis.total_demand_weight == Decimal("1.0000")
        assert analysis.completed_at is not None
        assert analysis.completed_at >= analysis.started_at
        assert analysis.ssks_knowledge_version.startswith("ssks-live:")
        assert len(analysis.ssks_knowledge_version) <= 100

        # Snapshot provenance preserved
        assert analysis.user_skill_profile_id != ids["c02_profile_id"]
        assert analysis.industry_profile_id != ids["c01_profile_id"]

        # Verify skill result persistence alignment
        stored_sr = sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == analysis.analysis_id
            )
        ).scalars().all()
        assert len(stored_sr) == 4
        sr_by_req = {sr.industry_requirement_id: sr for sr in stored_sr}

        # Map local snapshot req_id -> SK code via industry_profile
        ind_snap = _run_coro(
            service.readiness_repo.get_industry_snapshot_by_id(
                async_session, analysis.industry_profile_id
            )
        )
        assert ind_snap is not None
        assert ind_snap.source_profile_id == ids["c01_profile_id"]
        assert ind_snap.profile_version == "2026.1"
        req_id_by_skill = {r.skill_id or r.standard_name: r.id for r in ind_snap.requirements}

        py_sr = sr_by_req[req_id_by_skill["SK-000001"]]
        assert py_sr.match_type == "EXACT"
        assert py_sr.result_status == "MATCHED"
        assert py_sr.readiness_satisfaction == Decimal("1.0000")
        assert py_sr.weighted_contribution == Decimal("0.5000")

        js_sr = sr_by_req[req_id_by_skill["SK-000458"]]
        assert js_sr.match_type == "EXACT"
        assert js_sr.result_status == "MATCHED"
        assert js_sr.user_proficiency_score == Decimal("0.8000")

        node_sr = sr_by_req[req_id_by_skill["SK-000700"]]
        assert node_sr.match_type == "PARTIAL_RELATIONSHIP"
        assert node_sr.result_status == "PARTIALLY_COVERED"
        assert node_sr.relationship_id == ids["rel_narrower_id"]
        assert node_sr.relationship_type == "NARROWER_THAN"
        assert node_sr.relationship_direction == "STUDENT_IS_SOURCE"
        assert node_sr.relationship_coefficient == Decimal("0.7500")
        assert node_sr.coverage_coefficient == Decimal("0.7500")
        assert node_sr.gap == Decimal("0.2000")

        docker_sr = sr_by_req[req_id_by_skill["Docker"]]
        assert docker_sr.result_status == "UNASSESSED"
        assert docker_sr.required_proficiency_score is None
        assert docker_sr.weighted_contribution == Decimal("0.0000")

        # Priority skill persistence
        stored_prio = sync_session.execute(
            select(AnalysisPrioritySkill).where(
                AnalysisPrioritySkill.analysis_id == analysis.analysis_id
            )
        ).scalars().all()
        assert len(stored_prio) == 1
        assert stored_prio[0].skill_id == "SK-000700"
        assert stored_prio[0].required_proficiency_level == "ADVANCED"
        assert stored_prio[0].learning_priority == Decimal("0.0400")
        assert stored_prio[0].gap == Decimal("0.2000")

        # Reports persistence (C04_PAYLOAD, BASELINE, EXPLANATION)
        stored_reports = sync_session.execute(
            select(AnalysisReport).where(
                AnalysisReport.analysis_id == analysis.analysis_id
            )
        ).scalars().all()
        assert {r.report_type for r in stored_reports} == {
            "C04_PAYLOAD",
            "BASELINE",
            "EXPLANATION",
        }
        assert all(r.status == "GENERATED" for r in stored_reports)

        # C04 payload uses 0-1 readinessScore & baselineReadinessScore (0.95 & 0.80)
        assert c04_payload["readinessScore"] == 0.95
        assert c04_payload["baselineReadinessScore"] == 0.8
        assert c04_payload["prioritySkills"][0]["requiredProficiencyLevel"] == "ADVANCED"
        validated_c04 = C04AnalysisResponse.model_validate(c04_payload)
        assert validated_c04.readinessScore == 0.95

        # Mutate upstream C01 AFTER snapshot creation; re-running on snapshot ID stays deterministic
        sync_session.execute(
            update(role_profile_requirements_table)
            .where(role_profile_requirements_table.c.profile_id == ids["c01_profile_id"])
            .values(demand_weight=Decimal("0.0500"))
        )
        sync_session.commit()

        req_from_snapshot = AnalysisCreateRequest(
            user_skill_profile_id=analysis.user_skill_profile_id,
            industry_profile_id=analysis.industry_profile_id,
        )
        analysis_2, c04_2 = _run_coro(
            service.run_analysis(
                async_session, req_from_snapshot, enable_candidate_discovery=False
            )
        )
        assert analysis_2.readiness_percentage == Decimal("95.00")
        assert c04_2["readinessScore"] == 0.95

        # Completed analysis immutability verified by trigger & cached EXPLANATION report read
        _, expl_report = _run_coro(
            service.get_or_generate_explanation_report(async_session, analysis.analysis_id)
        )
        assert expl_report is not None
        assert expl_report.readinessSummary.readinessScore == 95.0
        assert expl_report.readinessSummary.unassessedCount == 1
        assert expl_report.readinessSummary.missingCount == 0
        js_expl = next(
            e for e in expl_report.skillExplanations if e.skillName == "JavaScript"
        )
        assert js_expl.matchType == "EXACT"
        assert js_expl.matchedViaAlias is True
        assert "alias" in js_expl.explanation.lower()
        assert len(expl_report.relationshipExplanations) == 1
        rel_expl = expl_report.relationshipExplanations[0]
        assert rel_expl.relationshipType == "NARROWER_THAN"
        assert rel_expl.relationshipDirection == "STUDENT_IS_SOURCE"
        assert rel_expl.relationshipCoefficient == 0.75

        with pytest.raises(IntegrityError):
            sync_session.execute(
                update(Analysis)
                .where(Analysis.analysis_id == analysis.analysis_id)
                .values(readiness_percentage=Decimal("10.00"))
            )
            sync_session.flush()
        sync_session.rollback()


def test_unavailable_c02_profile_raises_explicitly_without_fabrication():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": (None, None),
            },
            include_student=False,
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        service = AnalysisService()

        with pytest.raises(
            UnavailableUpstreamProfileError, match="skill_profile.student_profiles"
        ):
            _run_coro(
                service.run_analysis(
                    async_session,
                    AnalysisCreateRequest(user_id=ids["user_id"], role_id="RL-000101"),
                    enable_candidate_discovery=False,
                )
            )

        assert sync_session.execute(select(func.count(Analysis.analysis_id))).scalar_one() == 0


def test_all_unassessed_c01_profile_prevents_completed_and_preserves_null_readiness():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": (None, None),
                "SK-000458": (None, None),
                "SK-000700": (None, None),
                "SK-000900": (None, None),
            },
            unmapped_skills={"SK-000001", "SK-000458", "SK-000700", "SK-000900"},
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        service = AnalysisService()

        with pytest.raises(UnassessableAnalysisError) as exc_info:
            _run_coro(
                service.run_analysis(
                    async_session,
                    AnalysisCreateRequest(user_id=ids["user_id"], role_id="RL-000101"),
                    enable_candidate_discovery=False,
                )
            )

        err = exc_info.value
        assert err.overall_readiness.overall_readiness is None
        assert err.overall_readiness.status == "NO_ASSESSABLE_REQUIREMENTS"
        assert err.c04_payload["readinessScore"] is None
        assert err.analysis.status == AnalysisStatus.FAILED.value
        assert err.analysis.readiness_percentage is None
        assert err.analysis.failure_code == "NO_ASSESSABLE_REQUIREMENTS"

        # Persisted DB state never converts NULL to 0% or 100%, and preserves UNASSESSED skill results
        db_analysis = sync_session.execute(
            select(Analysis).where(Analysis.analysis_id == err.analysis.analysis_id)
        ).scalar_one()
        assert db_analysis.status == "FAILED"
        assert db_analysis.readiness_percentage is None
        db_results = sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == err.analysis.analysis_id
            )
        ).scalars().all()
        assert len(db_results) == 4
        assert all(sr.result_status == "UNASSESSED" for sr in db_results)

        summary = build_readiness_summary(
            readiness_score=db_analysis.readiness_percentage,
            skill_results=db_results,
            role_name="Full Stack Developer",
        )
        assert summary.readinessScore is None
        assert summary.tier == "Not Computed"
        assert summary.unassessedCount == 4
        assert summary.missingCount == 0


def test_transaction_rollback_on_persistence_failure_leaves_no_partial_children():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": ("BEGINNER", Decimal("0.5000")),
            },
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        service = AnalysisService()

        # Simulate persistence failure inside SQLAlchemy flush once analysis child rows are staged
        @event.listens_for(sync_session, "before_flush")
        def _fail_child_flush(session, _flush_context, _instances):
            if any(isinstance(obj, AnalysisSkillResult) for obj in session.new):
                raise RuntimeError("Simulated child persistence failure")

        with pytest.raises(RuntimeError, match="Simulated child persistence failure"):
            _run_coro(
                service.run_analysis(
                    async_session,
                    AnalysisCreateRequest(user_id=ids["user_id"], role_id="RL-000101"),
                    enable_candidate_discovery=False,
                )
            )

        db_analysis = sync_session.execute(select(Analysis)).scalar_one()
        assert db_analysis.status == "FAILED"
        assert db_analysis.failure_code == "RuntimeError"
        assert "Simulated child persistence failure" in (db_analysis.failure_message or "")
        assert db_analysis.readiness_percentage is None
        assert db_analysis.completed_at is not None

        assert (
            sync_session.execute(select(func.count(AnalysisSkillResult.id))).scalar_one()
            == 0
        )
        assert (
            sync_session.execute(select(func.count(AnalysisPrioritySkill.id))).scalar_one()
            == 0
        )
        assert (
            sync_session.execute(select(func.count(AnalysisReport.id))).scalar_one()
            == 0
        )


def test_null_student_proficiency_not_coerced_to_zero_in_service_persistence():
    SessionMaker = _make_sqlite_session_factory()
    with SessionMaker() as sync_session:
        ids = _seed_ssks_and_upstreams(
            sync_session,
            req_prof_scores={
                "SK-000001": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000458": ("INTERMEDIATE", Decimal("0.8000")),
                "SK-000700": ("ADVANCED", Decimal("0.8000")),
                "SK-000900": ("BEGINNER", Decimal("0.5000")),
            },
            student_prof_map={
                "stu_python_id": (None, None, "NOT_ASSESSED"),  # Exact skill match without numeric proficiency
                "stu_js_alias_id": ("INTERMEDIATE", Decimal("0.8000"), "SELF_REPORTED"),
                "stu_react_id": ("INTERMEDIATE", Decimal("0.8000"), "ASSESSMENT"),
            },
        )
        async_session = SyncSqliteAsyncSession(sync_session)
        service = AnalysisService()

        analysis, _c04 = _run_coro(
            service.run_analysis(
                async_session,
                AnalysisCreateRequest(user_id=ids["user_id"], role_id="RL-000101"),
                enable_candidate_discovery=False,
            )
        )
        ind_snap = _run_coro(
            service.readiness_repo.get_industry_snapshot_by_id(
                async_session, analysis.industry_profile_id
            )
        )
        assert ind_snap is not None
        req_id_by_skill = {r.skill_id or r.standard_name: r.id for r in ind_snap.requirements}

        py_sr = sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == analysis.analysis_id,
                AnalysisSkillResult.industry_requirement_id == req_id_by_skill["SK-000001"],
            )
        ).scalar_one()
        assert py_sr.match_type == "EXACT"
        assert py_sr.user_proficiency_score is None
        assert py_sr.proficiency_alignment is None
        # Industry requires proficiency (0.8000) and student is NOT_ASSESSED -> 0.0000 satisfaction
        assert py_sr.readiness_satisfaction == Decimal("0.0000")
        assert py_sr.result_status == "MISSING"

        docker_sr = sync_session.execute(
            select(AnalysisSkillResult).where(
                AnalysisSkillResult.analysis_id == analysis.analysis_id,
                AnalysisSkillResult.industry_requirement_id == req_id_by_skill["SK-000900"],
            )
        ).scalar_one()
        assert docker_sr.match_type == "NONE"
        assert docker_sr.result_status == "MISSING"

        # Verify list_analyses string role_id filter and post-COMPLETED explanation immutability
        listed, total = _run_coro(
            service.list_analyses(async_session, role_id="RL-000101")
        )
        assert total == 1
        assert listed[0].analysis_id == analysis.analysis_id

        # Delete cached EXPLANATION rows via fresh session bypass? Instead verify on-demand fallback on COMPLETED row
        sync_session.execute(
            text(
                "DELETE FROM readiness.analysis_reports WHERE analysis_id = :aid AND report_type = 'EXPLANATION'"
            ),
            {"aid": analysis.analysis_id.hex},
        )
        sync_session.commit()
        _, fallback_report = _run_coro(
            service.get_or_generate_explanation_report(async_session, analysis.analysis_id)
        )
        assert fallback_report is not None
        # Python (NOT_ASSESSED vs required 0.8000) and Docker (NONE) both classify as MISSING
        assert fallback_report.readinessSummary.missingCount == 2
        assert fallback_report.readinessSummary.unassessedCount == 0
        assert (
            sync_session.execute(
                select(func.count(AnalysisReport.id)).where(
                    AnalysisReport.analysis_id == analysis.analysis_id,
                    AnalysisReport.report_type == "EXPLANATION",
                )
            ).scalar_one()
            == 0
        )
