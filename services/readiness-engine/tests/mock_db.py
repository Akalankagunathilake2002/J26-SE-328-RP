"""Isolated SQLite v1.2 test fixture mirroring deployed readiness and upstream PostgreSQL schemas.

SQLite Compatibility & Differences vs PostgreSQL 18 (Neon):
1. UUID columns: PostgreSQL UUID(as_uuid=True) columns map to SQLite TEXT; SQLAlchemy's
   UUID type processor serializes/deserializes Python uuid.UUID objects consistently.
   Server defaults using gen_random_uuid() are supplied client-side by ORM defaults.
2. ARRAY and JSONB columns: Observed-term arrays and JSONB payloads map to SQLite JSON via
   `.with_variant(JSON(), "sqlite")` on ORM columns; `jsonb_typeof(report_payload) = 'object'`
   is approximated with SQLite's `json_valid(report_payload) AND json_type(report_payload) = 'object'`.
3. Partial unique indexes & FK DELETE RESTRICT: Supported natively in SQLite (>= 3.8) with
   `PRAGMA foreign_keys = ON`.
4. NUMERIC(p, s): SQLite uses numeric affinity rather than fixed-point enforcement; SQLAlchemy
   coerces results back to Decimal/float per ORM mapping.
5. Triggers: PostgreSQL PL/pgSQL trigger functions from `002_v1_2_triggers_and_integrity.sql`
   are expressed as SQLite `BEFORE`/`AFTER` triggers raising `ABORT` on violations.
6. pgvector (`ssks.skill_embeddings.embedding`): Stored as JSON text in SQLite; vector cosine
   similarity runs in Python using floats.
7. Cross-schema foreign keys & grants: Attached `:memory:` databases (`job_market`,
   `skill_profile`, `ssks`, `readiness`) isolate schemas cleanly; intra-schema FKs inside
   `readiness` resolve within the `readiness` attached database; PG `GRANT` statements do not apply.
"""

from __future__ import annotations

import json as json_mod
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.models.profiles import (
    IndustryProfile,
    IndustryProfileRequirement,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.repositories.ssks_repo import (
    domains_table,
    roles_table,
    skill_aliases_table,
    skill_embeddings_table,
    skill_relationships_table,
    skills_table,
)
from app.repositories.upstream_c01_repo import (
    UpstreamC01Repository,
    requirement_evidence_table,
    role_profile_requirements_table,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (
    UpstreamC02Repository,
    profile_evidence_table,
    profile_skills_table,
    student_profiles_table,
)

DEFAULT_TEST_USER_ID = uuid.UUID("1f40007d-6a6c-49ff-b8cc-dea297d258f2")

EXPECTED_21_READINESS_TABLES = {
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
    "readiness.engine_settings",
    "readiness.scoring_config_snapshots",
    "readiness.sync_status",
}
EXPECTED_18_READINESS_TABLES = EXPECTED_21_READINESS_TABLES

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


def verify_active_orm_metadata() -> None:
    """Confirm Base.metadata exposes only the authorized v1.2 + governance tables and zero cache tables."""
    registered = set(Base.metadata.tables.keys())
    if registered != EXPECTED_21_READINESS_TABLES:
        raise AssertionError(
            f"Active ORM metadata drift detected: expected {sorted(EXPECTED_21_READINESS_TABLES)}, got {sorted(registered)}"
        )
    if not registered.isdisjoint(PROHIBITED_CACHE_TABLES):
        raise AssertionError(
            f"Prohibited cache tables present in active Base.metadata: {registered & PROHIBITED_CACHE_TABLES}"
        )


SQLITE_DDL_STATEMENTS: list[str] = [
    # --- Upstream C01 job_market schema (read-only upstream fixture tables) ---
    """
    CREATE TABLE job_market.role_profiles (
        profile_id TEXT PRIMARY KEY,
        profile_type TEXT NOT NULL CHECK (profile_type IN ('ROLE','VACANCY')),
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
        company TEXT,
        job_title TEXT,
        source_date DATE,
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
    # --- Upstream C02 skill_profile schema (structured student tables) ---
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
    # --- Upstream SSKS knowledge schema ---
    """
    CREATE TABLE ssks.domains (
        domain_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        code TEXT NOT NULL,
        description TEXT,
        status TEXT NOT NULL
    )
    """,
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
        embedding_model TEXT NOT NULL DEFAULT 'sentence-transformers/all-MiniLM-L6-v2',
        model_revision TEXT NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41',
        sync_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (sync_status IN ('PENDING','STALE','READY','FAILED','NOT_REQUIRED')),
        expected_text_hash TEXT,
        retry_count INTEGER NOT NULL DEFAULT 0,
        next_retry_at TIMESTAMP,
        locked_until TIMESTAMP,
        locked_by TEXT,
        last_error TEXT,
        requested_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        synced_at TIMESTAMP,
        PRIMARY KEY (skill_id, embedding_model)
    )
    """,
    # --- Readiness v1.2 schema (Tables 1-18 matching 001_v1_2_readiness_schema.sql) ---
    """
    CREATE TABLE readiness.user_skill_profiles (
        id TEXT PRIMARY KEY,
        source_profile_id TEXT NOT NULL UNIQUE,
        user_id TEXT NOT NULL,
        profile_version TEXT NOT NULL,
        domain_id TEXT,
        completeness_score NUMERIC(5,4) CHECK (completeness_score IS NULL OR (completeness_score >= 0 AND completeness_score <= 1)),
        source_message_id TEXT UNIQUE,
        raw_payload JSON,
        source_created_at TIMESTAMP,
        received_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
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
        observed_terms JSON NOT NULL DEFAULT '[]',
        mapping_status TEXT NOT NULL CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
        skill_type TEXT NOT NULL CHECK (skill_type IN ('TECHNICAL','BEHAVIOURAL')),
        evidence_confidence NUMERIC(5,4) CHECK (evidence_confidence IS NULL OR (evidence_confidence >= 0 AND evidence_confidence <= 1)),
        proficiency_score NUMERIC(5,4) CHECK (proficiency_score IS NULL OR (proficiency_score >= 0 AND proficiency_score <= 1)),
        proficiency_level TEXT CHECK (proficiency_level IS NULL OR proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')),
        proficiency_source TEXT CHECK (proficiency_source IS NULL OR proficiency_source IN ('SELF_REPORTED','ASSESSMENT','INFERRED','NOT_ASSESSED')),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (id, user_skill_profile_id),
        CHECK (
            (mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR
            (mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR
            (mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)
        )
    )
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_user_skill_canonical_per_profile
        ON user_skill_profile_skills(user_skill_profile_id, skill_id)
        WHERE skill_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_user_skill_candidate_per_profile
        ON user_skill_profile_skills(user_skill_profile_id, candidate_skill_id)
        WHERE candidate_skill_id IS NOT NULL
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
        verified BOOLEAN NOT NULL DEFAULT 0,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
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
        completion_status TEXT NOT NULL CHECK (completion_status IN ('COMPLETED','IN_PROGRESS','NOT_COMPLETED')),
        institution TEXT,
        start_date DATE,
        end_date DATE,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_skill_profile_id, source_education_id),
        UNIQUE (id, user_skill_profile_id),
        CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date)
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
        mapping_status TEXT NOT NULL CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
        experience_type TEXT NOT NULL,
        organisation TEXT,
        start_date DATE,
        end_date DATE,
        is_current BOOLEAN NOT NULL DEFAULT 0,
        description TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (user_skill_profile_id, source_experience_id),
        UNIQUE (id, user_skill_profile_id),
        CHECK (
            (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
            (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR
            (mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL)
        ),
        CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date),
        CHECK (NOT is_current OR end_date IS NULL)
    )
    """,
    """
    CREATE TABLE readiness.industry_profiles (
        id TEXT PRIMARY KEY,
        source_profile_id TEXT NOT NULL UNIQUE,
        source_message_id TEXT UNIQUE,
        raw_payload JSON,
        profile_type TEXT NOT NULL CHECK (profile_type IN ('ROLE','VACANCY')),
        vacancy_id TEXT,
        role_id TEXT,
        candidate_role_id TEXT,
        primary_observed_title TEXT,
        observed_titles JSON NOT NULL DEFAULT '[]',
        mapping_status TEXT NOT NULL CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
        profile_status TEXT NOT NULL CHECK (profile_status IN ('DRAFT','PUBLISHED','ARCHIVED')),
        profile_version TEXT NOT NULL,
        career_level TEXT CHECK (career_level IS NULL OR career_level IN ('INTERN','TRAINEE','JUNIOR','MID_LEVEL','SENIOR','LEAD','PRINCIPAL','EXECUTIVE')),
        domain_id TEXT,
        sector TEXT,
        job_posting_count INTEGER,
        ads_with_text INTEGER,
        observation_period_from DATE,
        observation_period_to DATE,
        published_at TIMESTAMP,
        source_created_at TIMESTAMP,
        received_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK (
            (
                profile_type = 'ROLE' AND vacancy_id IS NULL AND career_level IS NOT NULL AND
                (
                    (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
                    (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL)
                )
            ) OR (
                profile_type = 'VACANCY' AND vacancy_id IS NOT NULL AND
                (
                    (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
                    (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR
                    (mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL)
                )
            )
        ),
        CHECK ((job_posting_count IS NULL OR job_posting_count >= 0) AND (ads_with_text IS NULL OR ads_with_text >= 0)),
        CHECK (observation_period_from IS NULL OR observation_period_to IS NULL OR observation_period_to >= observation_period_from)
    )
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_industry_role_version
        ON industry_profiles(role_id, career_level, profile_version)
        WHERE profile_type = 'ROLE' AND role_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_industry_candidate_role_version
        ON industry_profiles(candidate_role_id, career_level, profile_version)
        WHERE profile_type = 'ROLE' AND candidate_role_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_industry_vacancy_version
        ON industry_profiles(vacancy_id, profile_version)
        WHERE profile_type = 'VACANCY'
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
        observed_terms JSON NOT NULL DEFAULT '[]',
        mapping_status TEXT NOT NULL CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
        skill_type TEXT NOT NULL CHECK (skill_type IN ('TECHNICAL','BEHAVIOURAL')),
        importance TEXT CHECK (importance IS NULL OR importance IN ('REQUIRED','PREFERRED')),
        demand_weight NUMERIC(5,4) NOT NULL CHECK (demand_weight >= 0 AND demand_weight <= 1),
        demand_frequency NUMERIC(5,4) CHECK (demand_frequency IS NULL OR (demand_frequency >= 0 AND demand_frequency <= 1)),
        job_ads_containing_skill INTEGER,
        required_proficiency_level TEXT CHECK (required_proficiency_level IS NULL OR required_proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')),
        required_proficiency_score NUMERIC(5,4) CHECK (required_proficiency_score IS NULL OR (required_proficiency_score >= 0 AND required_proficiency_score <= 1)),
        required_count INTEGER,
        preferred_count INTEGER,
        mentioned_count INTEGER,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (industry_profile_id, source_requirement_id),
        UNIQUE (id, industry_profile_id),
        CHECK (
            (mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR
            (mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR
            (mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)
        ),
        CHECK (
            (job_ads_containing_skill IS NULL OR job_ads_containing_skill >= 0) AND
            (required_count IS NULL OR required_count >= 0) AND
            (preferred_count IS NULL OR preferred_count >= 0) AND
            (mentioned_count IS NULL OR mentioned_count >= 0)
        )
    )
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_industry_requirement_skill
        ON industry_profile_requirements(industry_profile_id, skill_id)
        WHERE skill_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX readiness.uq_industry_requirement_candidate
        ON industry_profile_requirements(industry_profile_id, candidate_skill_id)
        WHERE candidate_skill_id IS NOT NULL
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
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (requirement_id, site, job_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_profile_education (
        id TEXT PRIMARY KEY,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        source_education_req_id TEXT NOT NULL,
        qualification_level TEXT NOT NULL,
        accepted_fields JSON NOT NULL DEFAULT '[]',
        completion_requirement TEXT NOT NULL CHECK (completion_requirement IN ('COMPLETED','IN_PROGRESS','EITHER')),
        is_mandatory BOOLEAN,
        job_ads_count INTEGER CHECK (job_ads_count IS NULL OR job_ads_count >= 0),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (industry_profile_id, source_education_req_id),
        UNIQUE (id, industry_profile_id)
    )
    """,
    """
    CREATE TABLE readiness.industry_profile_experience (
        id TEXT PRIMARY KEY,
        industry_profile_id TEXT NOT NULL REFERENCES industry_profiles(id) ON DELETE RESTRICT,
        source_experience_req_id TEXT NOT NULL,
        minimum_years NUMERIC(4,1) CHECK (minimum_years IS NULL OR minimum_years >= 0),
        relevant_experience_required BOOLEAN,
        accepted_experience_types JSON NOT NULL DEFAULT '[]',
        job_ads_count INTEGER CHECK (job_ads_count IS NULL OR job_ads_count >= 0),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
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
        started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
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
        relationship_coefficient NUMERIC(5,4) CHECK (relationship_coefficient IS NULL OR (relationship_coefficient >= 0 AND relationship_coefficient <= 1)),
        industry_weight NUMERIC(5,4) NOT NULL CHECK (industry_weight >= 0 AND industry_weight <= 1),
        required_proficiency_score NUMERIC(5,4) CHECK (required_proficiency_score IS NULL OR (required_proficiency_score >= 0 AND required_proficiency_score <= 1)),
        user_proficiency_score NUMERIC(5,4) CHECK (user_proficiency_score IS NULL OR (user_proficiency_score >= 0 AND user_proficiency_score <= 1)),
        coverage_coefficient NUMERIC(5,4) CHECK (coverage_coefficient IS NULL OR (coverage_coefficient >= 0 AND coverage_coefficient <= 1)),
        proficiency_alignment NUMERIC(5,4) CHECK (proficiency_alignment IS NULL OR (proficiency_alignment >= 0 AND proficiency_alignment <= 1)),
        evidence_confidence NUMERIC(5,4) CHECK (evidence_confidence IS NULL OR (evidence_confidence >= 0 AND evidence_confidence <= 1)),
        capability_coverage NUMERIC(5,4) CHECK (capability_coverage IS NULL OR (capability_coverage >= 0 AND capability_coverage <= 1)),
        readiness_satisfaction NUMERIC(5,4) CHECK (readiness_satisfaction IS NULL OR (readiness_satisfaction >= 0 AND readiness_satisfaction <= 1)),
        gap NUMERIC(5,4) CHECK (gap IS NULL OR (gap >= 0 AND gap <= 1)),
        weighted_contribution NUMERIC(8,4) CHECK (weighted_contribution IS NULL OR weighted_contribution >= 0),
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
        status TEXT NOT NULL DEFAULT 'GENERATED' CHECK (status IN ('GENERATED','FAILED')),
        report_type TEXT NOT NULL CHECK (report_type IN ('BASELINE','EXPLANATION','C04_PAYLOAD')),
        report_version TEXT NOT NULL,
        report_payload JSON NOT NULL CHECK (json_valid(report_payload) AND json_type(report_payload) = 'object'),
        generated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, report_type, report_version)
    )
    """,
    """
    CREATE TABLE readiness.candidate_discovery_runs (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL REFERENCES analyses(analysis_id) ON DELETE RESTRICT,
        status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSING','COMPLETED','PARTIAL','FAILED')),
        embedding_model TEXT NOT NULL,
        similarity_threshold NUMERIC(6,5) NOT NULL CHECK (similarity_threshold >= -1 AND similarity_threshold <= 1),
        max_submissions INTEGER NOT NULL,
        candidates_submitted_count INTEGER NOT NULL DEFAULT 0,
        skills_requested_count INTEGER NOT NULL DEFAULT 0,
        skills_missing_embedding_count INTEGER NOT NULL DEFAULT 0,
        skills_unready_embedding_count INTEGER NOT NULL DEFAULT 0,
        pairs_evaluated_count INTEGER NOT NULL DEFAULT 0,
        pairs_above_threshold_count INTEGER NOT NULL DEFAULT 0,
        already_exists_count INTEGER NOT NULL DEFAULT 0,
        failed_submissions_count INTEGER NOT NULL DEFAULT 0,
        started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP CHECK (completed_at IS NULL OR completed_at >= started_at),
        error_summary TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        CHECK (max_submissions >= 0 AND candidates_submitted_count >= 0)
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
        assessment_status TEXT NOT NULL CHECK (assessment_status IN ('MET','PARTIAL_OR_IN_PROGRESS','NOT_MET','STUDENT_DATA_UNAVAILABLE')),
        qualification_match BOOLEAN,
        field_match BOOLEAN,
        completion_match BOOLEAN,
        assessment_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, education_requirement_id),
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
            REFERENCES analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (education_requirement_id, industry_profile_id)
            REFERENCES industry_profile_education(id, industry_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (matched_user_education_id, user_skill_profile_id)
            REFERENCES user_profile_education(id, user_skill_profile_id) ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE readiness.analysis_experience_results (
        id TEXT PRIMARY KEY,
        analysis_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        industry_profile_id TEXT NOT NULL,
        experience_requirement_id TEXT NOT NULL,
        assessment_status TEXT NOT NULL CHECK (assessment_status IN ('MET','PARTIAL','NOT_MET','STUDENT_DATA_UNAVAILABLE')),
        required_months INTEGER,
        qualifying_months INTEGER,
        experience_type_match BOOLEAN,
        relevance_match BOOLEAN,
        assessment_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_id, experience_requirement_id),
        UNIQUE (id, user_skill_profile_id),
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
            REFERENCES analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (experience_requirement_id, industry_profile_id)
            REFERENCES industry_profile_experience(id, industry_profile_id) ON DELETE RESTRICT,
        CHECK ((required_months IS NULL OR required_months >= 0) AND (qualifying_months IS NULL OR qualifying_months >= 0))
    )
    """,
    """
    CREATE TABLE readiness.analysis_experience_evidence (
        id TEXT PRIMARY KEY,
        analysis_experience_result_id TEXT NOT NULL,
        user_skill_profile_id TEXT NOT NULL,
        user_experience_id TEXT NOT NULL,
        counted_months INTEGER NOT NULL DEFAULT 0 CHECK (counted_months >= 0),
        is_excluded BOOLEAN NOT NULL DEFAULT 0,
        exclusion_reason TEXT,
        relevance_notes TEXT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (analysis_experience_result_id, user_experience_id),
        FOREIGN KEY (analysis_experience_result_id, user_skill_profile_id)
            REFERENCES analysis_experience_results(id, user_skill_profile_id) ON DELETE RESTRICT,
        FOREIGN KEY (user_experience_id, user_skill_profile_id)
            REFERENCES user_profile_experience(id, user_skill_profile_id) ON DELETE RESTRICT,
        CHECK (NOT is_excluded OR (counted_months = 0 AND exclusion_reason IS NOT NULL))
    )
    """,
    """
    CREATE TABLE readiness.engine_settings (
        setting_key TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        description TEXT NOT NULL,
        category TEXT NOT NULL CHECK (category IN ('SCORING', 'DISCOVERY')),
        value_text TEXT NOT NULL,
        value_type TEXT NOT NULL CHECK (value_type IN ('STRING', 'INTEGER', 'DECIMAL', 'BOOLEAN')),
        min_value NUMERIC(12,6),
        max_value NUMERIC(12,6),
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_by TEXT
    )
    """,
    """
    CREATE TABLE readiness.scoring_config_snapshots (
        config_version TEXT PRIMARY KEY,
        config_payload JSON NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        created_by TEXT
    )
    """,
    """
    CREATE TRIGGER readiness.trg_immutable_scoring_config_snapshots_upd
    BEFORE UPDATE ON scoring_config_snapshots
    BEGIN
        SELECT RAISE(ABORT, 'Immutable readiness.scoring_config_snapshots row cannot be modified');
    END
    """,
    """
    CREATE TRIGGER readiness.trg_immutable_scoring_config_snapshots_del
    BEFORE DELETE ON scoring_config_snapshots
    BEGIN
        SELECT RAISE(ABORT, 'Immutable readiness.scoring_config_snapshots row cannot be deleted');
    END
    """,
    """
    CREATE TABLE readiness.sync_status (
        sync_key TEXT PRIMARY KEY,
        last_successful_sync_at TIMESTAMP,
        last_successful_sync_by TEXT,
        last_active_catalogue_count INTEGER CHECK (last_active_catalogue_count IS NULL OR last_active_catalogue_count >= 0),
        updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    # --- Audit table & Triggers mirroring 002_v1_2_triggers_and_integrity.sql ---
    """
    CREATE TABLE readiness.lifecycle_audit (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        analysis_id TEXT NOT NULL,
        status TEXT NOT NULL
    )
    """,
]

# Generate immutable snapshot triggers across all 10 snapshot tables
for _snap_tbl in (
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
):
    SQLITE_DDL_STATEMENTS.append(
        f"""
        CREATE TRIGGER readiness.trg_immutable_{_snap_tbl}_upd
        BEFORE UPDATE ON {_snap_tbl}
        BEGIN
            SELECT RAISE(ABORT, 'Immutable readiness snapshot table readiness.{_snap_tbl} cannot be modified (UPDATE)');
        END
        """
    )
    SQLITE_DDL_STATEMENTS.append(
        f"""
        CREATE TRIGGER readiness.trg_immutable_{_snap_tbl}_del
        BEFORE DELETE ON {_snap_tbl}
        BEGIN
            SELECT RAISE(ABORT, 'Immutable readiness snapshot table readiness.{_snap_tbl} cannot be modified (DELETE)');
        END
        """
    )

# Industry requirement policy trigger + analysis lifecycle + child immutability triggers
SQLITE_DDL_STATEMENTS.extend(
    [
        """
        CREATE TRIGGER readiness.trg_validate_industry_requirement_policy
        BEFORE INSERT ON industry_profile_requirements
        BEGIN
            SELECT CASE
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) IS NULL THEN
                    RAISE(ABORT, 'Parent industry_profile not found')
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) = 'ROLE'
                     AND NEW.importance IS NOT NULL THEN
                    RAISE(ABORT, 'ROLE requirement must have NULL importance')
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) = 'ROLE'
                     AND (NEW.demand_frequency IS NULL OR ABS(NEW.demand_weight - NEW.demand_frequency) > 0.00001) THEN
                    RAISE(ABORT, 'ROLE requirement demand_weight must equal demand_frequency')
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) = 'VACANCY'
                     AND (NEW.importance IS NULL OR NEW.importance NOT IN ('REQUIRED', 'PREFERRED')) THEN
                    RAISE(ABORT, 'VACANCY requirement must have importance REQUIRED or PREFERRED')
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) = 'VACANCY'
                     AND NEW.importance = 'REQUIRED' AND ABS(NEW.demand_weight - 1.0) > 0.00001 THEN
                    RAISE(ABORT, 'VACANCY REQUIRED requirement must have demand_weight 1.0000')
                WHEN (SELECT profile_type FROM industry_profiles WHERE id = NEW.industry_profile_id) = 'VACANCY'
                     AND NEW.importance = 'PREFERRED' AND ABS(NEW.demand_weight - 0.5) > 0.00001 THEN
                    RAISE(ABORT, 'VACANCY PREFERRED requirement must have demand_weight 0.5000')
            END;
        END
        """,
        """
        CREATE TRIGGER readiness.trg_audit_analysis_insert
        AFTER INSERT ON analyses
        BEGIN
            INSERT INTO lifecycle_audit(analysis_id, status) VALUES (NEW.analysis_id, NEW.status);
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_analysis_delete
        BEFORE DELETE ON analyses
        BEGIN
            SELECT RAISE(ABORT, 'Historical readiness.analyses record cannot be deleted');
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_analysis_update
        BEFORE UPDATE ON analyses
        BEGIN
            SELECT CASE
                WHEN OLD.status IN ('COMPLETED', 'FAILED') THEN
                    RAISE(ABORT, 'Finalized readiness.analyses record is immutable')
                WHEN NEW.analysis_id IS NOT OLD.analysis_id
                     OR NEW.user_id IS NOT OLD.user_id
                     OR NEW.user_skill_profile_id IS NOT OLD.user_skill_profile_id
                     OR NEW.industry_profile_id IS NOT OLD.industry_profile_id
                     OR NEW.ssks_knowledge_version IS NOT OLD.ssks_knowledge_version
                     OR NEW.matching_method IS NOT OLD.matching_method
                     OR NEW.scoring_config_version IS NOT OLD.scoring_config_version THEN
                    RAISE(ABORT, 'Immutable provenance fields on readiness.analyses cannot be modified')
                WHEN OLD.status = 'PENDING' AND NEW.status NOT IN ('PENDING', 'PROCESSING', 'FAILED') THEN
                    RAISE(ABORT, 'Invalid analysis status transition from PENDING')
                WHEN OLD.status = 'PROCESSING' AND NEW.status NOT IN ('PROCESSING', 'COMPLETED', 'FAILED') THEN
                    RAISE(ABORT, 'Invalid analysis status transition from PROCESSING')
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
        CREATE TRIGGER readiness.trg_guard_analysis_reports_upd
        BEFORE UPDATE ON analysis_reports
        BEGIN
            SELECT CASE
                WHEN (SELECT status FROM analyses WHERE analysis_id = OLD.analysis_id) IN ('COMPLETED', 'FAILED') THEN
                    RAISE(ABORT, 'Analysis reports cannot be modified once finalized')
            END;
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_analysis_reports_del
        BEFORE DELETE ON analysis_reports
        BEGIN
            SELECT RAISE(ABORT, 'Analysis reports cannot be deleted');
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_candidate_discovery_upd
        BEFORE UPDATE ON candidate_discovery_runs
        BEGIN
            SELECT CASE
                WHEN OLD.status IN ('COMPLETED', 'PARTIAL', 'FAILED') THEN
                    RAISE(ABORT, 'Finalized candidate_discovery_runs record is immutable')
            END;
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_candidate_discovery_del
        BEFORE DELETE ON candidate_discovery_runs
        BEGIN
            SELECT RAISE(ABORT, 'candidate_discovery_runs record cannot be deleted');
        END
        """,
    ]
)

for _child_tbl in (
    "analysis_skill_results",
    "analysis_priority_skills",
    "analysis_education_results",
    "analysis_experience_results",
):
    SQLITE_DDL_STATEMENTS.extend(
        [
            f"""
            CREATE TRIGGER readiness.trg_guard_{_child_tbl}_ins
            BEFORE INSERT ON {_child_tbl}
            BEGIN
                SELECT CASE
                    WHEN (SELECT status FROM analyses WHERE analysis_id = NEW.analysis_id) IN ('COMPLETED', 'FAILED') THEN
                        RAISE(ABORT, 'Cannot insert child row into finalized analysis')
                END;
            END
            """,
            f"""
            CREATE TRIGGER readiness.trg_guard_{_child_tbl}_upd
            BEFORE UPDATE ON {_child_tbl}
            BEGIN
                SELECT CASE
                    WHEN (SELECT status FROM analyses WHERE analysis_id = OLD.analysis_id) IN ('COMPLETED', 'FAILED') THEN
                        RAISE(ABORT, 'Cannot update child row of finalized analysis')
                END;
            END
            """,
            f"""
            CREATE TRIGGER readiness.trg_guard_{_child_tbl}_del
            BEFORE DELETE ON {_child_tbl}
            BEGIN
                SELECT RAISE(ABORT, 'Cannot delete analysis child row');
            END
            """,
        ]
    )

SQLITE_DDL_STATEMENTS.extend(
    [
        """
        CREATE TRIGGER readiness.trg_guard_analysis_experience_evidence_ins
        BEFORE INSERT ON analysis_experience_evidence
        BEGIN
            SELECT CASE
                WHEN (
                    SELECT a.status FROM analyses a
                    JOIN analysis_experience_results aer ON aer.analysis_id = a.analysis_id
                    WHERE aer.id = NEW.analysis_experience_result_id
                ) IN ('COMPLETED', 'FAILED') THEN
                    RAISE(ABORT, 'Cannot insert experience evidence into finalized analysis')
            END;
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_analysis_experience_evidence_upd
        BEFORE UPDATE ON analysis_experience_evidence
        BEGIN
            SELECT CASE
                WHEN (
                    SELECT a.status FROM analyses a
                    JOIN analysis_experience_results aer ON aer.analysis_id = a.analysis_id
                    WHERE aer.id = OLD.analysis_experience_result_id
                ) IN ('COMPLETED', 'FAILED') THEN
                    RAISE(ABORT, 'Cannot update experience evidence of finalized analysis')
            END;
        END
        """,
        """
        CREATE TRIGGER readiness.trg_guard_analysis_experience_evidence_del
        BEFORE DELETE ON analysis_experience_evidence
        BEGIN
            SELECT RAISE(ABORT, 'Cannot delete analysis_experience_evidence row');
        END
        """,
    ]
)


class _AsyncTxWrapper:
    """Async context manager adapter over a synchronous SQLAlchemy transaction."""

    def __init__(self, sync_tx: Any) -> None:
        self._tx = sync_tx

    async def __aenter__(self) -> Any:
        return self._tx.__enter__()

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Any:
        return self._tx.__exit__(exc_type, exc_val, exc_tb)


class SyncSqliteAsyncSession:
    """AsyncSession-compatible adapter delegating to a synchronous SQLite Session."""

    def __init__(self, sync_session: Session) -> None:
        self._sync = sync_session

    async def execute(self, *args: Any, **kwargs: Any) -> Any:
        return self._sync.execute(*args, **kwargs)

    async def scalar(self, *args: Any, **kwargs: Any) -> Any:
        return self._sync.scalar(*args, **kwargs)

    async def scalars(self, *args: Any, **kwargs: Any) -> Any:
        return self._sync.scalars(*args, **kwargs)

    def add(self, instance: Any) -> None:
        self._sync.add(instance)

    def add_all(self, instances: list[Any]) -> None:
        self._sync.add_all(instances)

    async def flush(self) -> None:
        self._sync.flush()

    async def commit(self) -> None:
        self._sync.commit()

    async def rollback(self) -> None:
        self._sync.rollback()

    async def close(self) -> None:
        self._sync.close()

    def in_transaction(self) -> bool:
        return self._sync.in_transaction()

    def begin(self) -> _AsyncTxWrapper:
        return _AsyncTxWrapper(self._sync.begin())

    def begin_nested(self) -> _AsyncTxWrapper:
        return _AsyncTxWrapper(self._sync.begin_nested())

    async def __aenter__(self) -> "SyncSqliteAsyncSession":
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        await self.close()


class SqliteAsyncSessionMaker:
    """Async session factory returning per-call SyncSqliteAsyncSession bound to one SQLite engine."""

    def __init__(self, sync_factory: sessionmaker) -> None:
        self._sync_factory = sync_factory

    def __call__(self) -> SyncSqliteAsyncSession:
        return SyncSqliteAsyncSession(self._sync_factory())

    @property
    def sync_factory(self) -> sessionmaker:
        return self._sync_factory


def run_coro(coro: Any) -> Any:
    """Drive a coroutine backed by synchronous SQLite operations without event-loop socketpairs."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise RuntimeError("Coroutine unexpectedly yielded an unawaited future during sync SQLite test")


def make_sqlite_session_factory() -> sessionmaker:
    """Create an isolated in-memory SQLite engine with attached v1.2 schemas and triggers."""
    verify_active_orm_metadata()
    engine = create_engine("sqlite:///:memory:", future=True)

    @event.listens_for(engine, "connect")
    def _attach_schemas(dbapi_connection: Any, _connection_record: Any) -> None:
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


def seed_default_v1_2_data(sync_session: Session) -> dict[str, Any]:
    """Populate deterministic SSKS, C01 job_market, and C02 skill_profile baseline test records."""
    now = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    c01_testing_id = uuid.uuid4()
    c01_backend_id = uuid.uuid4()
    c02_default_id = uuid.uuid4()

    sync_session.execute(
        domains_table.insert().values(
            domain_id="DOM-IT",
            name="Information Technology",
            code="IT",
            description="Information Technology",
            status="ACTIVE",
        )
    )
    for role_id, role_name in [
        ("RL-000003", "Software Testing Intern"),
        ("RL-000001", "Backend Developer"),
    ]:
        sync_session.execute(
            roles_table.insert().values(
                role_id=role_id,
                preferred_name=role_name,
                description=role_name,
                domain_id="DOM-IT",
                status="ACTIVE",
                created_at=now,
                updated_at=now,
            )
        )

    base_skills = [
        ("SK-000001", "Python"),
        ("SK-000002", "Docker"),
        ("SK-000010", "Relational Databases"),
        ("SK-000020", "PostgreSQL"),
        ("SK-000100", "Python Programming"),
        ("SK-000200", "SQL"),
        ("SK-000263", "Test Planning"),
        ("SK-000300", "API Testing"),
        ("SK-000400", "Unit Testing"),
        ("SK-000458", "JavaScript"),
        ("SK-000499", "Defect Tracking"),
        ("SK-000500", "Selenium"),
        ("SK-000700", "Node.js"),
        ("SK-000800", "React"),
        ("SK-000878", "MySQL"),
        ("SK-000900", "Kubernetes"),
    ]
    for sid, sname in base_skills:
        sync_session.execute(
            skills_table.insert().values(
                skill_id=sid,
                preferred_name=sname,
                description=sname,
                skill_type="TECHNICAL",
                skill_nature="CORE",
                status="ACTIVE",
                created_at=now,
                updated_at=now,
            )
        )
        sync_session.execute(
            skill_embeddings_table.insert().values(
                skill_id=sid,
                embedding_model="sentence-transformers/all-MiniLM-L6-v2",
                embedding_dimension=384,
                embedding_text_hash=f"hash-{sid}".ljust(64, "0")[:64],
                embedding=json_mod.dumps([0.5] * 384),
                generated_at=now,
            )
        )

    for aid, sid, atext, norm in [
        (uuid.uuid4(), "SK-000458", "JS", "js"),
        (uuid.uuid4(), "SK-000100", "Python3", "python3"),
        (uuid.uuid4(), "SK-000878", "MySQL DB", "mysql db"),
    ]:
        sync_session.execute(
            skill_aliases_table.insert().values(
                alias_id=aid,
                skill_id=sid,
                alias_text=atext,
                normalized_alias=norm,
                verification_status="VERIFIED",
            )
        )

    for rid, src, dst, rtype in [
        (uuid.uuid4(), "SK-000800", "SK-000458", "NARROWER_THAN"),
        (uuid.uuid4(), "SK-000020", "SK-000010", "NARROWER_THAN"),
        (uuid.uuid4(), "SK-000878", "SK-000200", "NARROWER_THAN"),
        (uuid.uuid4(), "SK-000500", "SK-000300", "RELATED_TO"),
    ]:
        sync_session.execute(
            skill_relationships_table.insert().values(
                relationship_id=rid,
                source_skill_id=src,
                target_skill_id=dst,
                relationship_type=rtype,
                verification_status="VERIFIED",
                created_at=now,
                updated_at=now,
            )
        )

    # C01 published industry role profile: RL-000003 Software Testing Intern (5 requirements)
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_testing_id,
            profile_type="ROLE",
            role_id="RL-000003",
            primary_observed_title="Software Testing Intern",
            observed_titles=["Software Testing Intern", "QA Intern"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="1.0",
            career_level="INTERN",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=20,
            ads_with_text=18,
            published_at=now,
            created_at=now,
        )
    )
    rl3_reqs = [
        ("SK-000263", "Test Planning", Decimal("0.9000"), "INTERMEDIATE", Decimal("0.7000")),
        ("SK-000300", "API Testing", Decimal("0.8000"), "INTERMEDIATE", Decimal("0.7000")),
        ("SK-000400", "Unit Testing", Decimal("0.8500"), "INTERMEDIATE", Decimal("0.7000")),
        ("SK-000499", "Defect Tracking", Decimal("0.7500"), "BEGINNER", Decimal("0.4000")),
        ("SK-000200", "SQL", Decimal("0.7000"), "INTERMEDIATE", Decimal("0.7000")),
    ]
    for sid, sname, weight, level, pscore in rl3_reqs:
        req_id = uuid.uuid4()
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=req_id,
                profile_id=c01_testing_id,
                skill_id=sid,
                standard_name=sname,
                primary_observed_term=sname,
                observed_terms=[sname],
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                importance=None,
                demand_weight=weight,
                demand_frequency=weight,
                job_ads_containing_skill=10,
                required_proficiency_level=level,
                required_proficiency_score=pscore,
            )
        )
        sync_session.execute(
            requirement_evidence_table.insert().values(
                requirement_id=req_id,
                site="JobStreet",
                job_id=f"JOB-{sid}",
                text_excerpt=f"Looking for strong {sname} experience.",
            )
        )

    # C01 second published role: RL-000001 Backend Developer
    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_backend_id,
            profile_type="ROLE",
            role_id="RL-000001",
            primary_observed_title="Backend Developer",
            observed_titles=["Backend Developer"],
            mapping_status="VERIFIED",
            profile_status="PUBLISHED",
            profile_version="1.0",
            career_level="JUNIOR",
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=15,
            ads_with_text=14,
            published_at=now,
            created_at=now,
        )
    )
    for sid, sname, weight in [
        ("SK-000100", "Python Programming", Decimal("0.9000")),
        ("SK-000200", "SQL", Decimal("0.8000")),
    ]:
        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=uuid.uuid4(),
                profile_id=c01_backend_id,
                skill_id=sid,
                standard_name=sname,
                primary_observed_term=sname,
                observed_terms=[sname],
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                importance=None,
                demand_weight=weight,
                demand_frequency=weight,
                required_proficiency_level="INTERMEDIATE",
                required_proficiency_score=Decimal("0.7000"),
            )
        )

    # C02 structured student profile for DEFAULT_TEST_USER_ID
    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=c02_default_id,
            user_id=DEFAULT_TEST_USER_ID,
            profile_version="1.0",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.9000"),
            created_at=now,
        )
    )
    stu_skills = [
        ("SK-000263", "Test Planning", Decimal("0.9000"), Decimal("0.7000"), "INTERMEDIATE"),
        ("SK-000400", "Unit Testing", Decimal("0.8000"), Decimal("0.5000"), "INTERMEDIATE"),
        ("SK-000878", "MySQL", Decimal("0.8500"), Decimal("0.6000"), "INTERMEDIATE"),
    ]
    for sid, sname, conf, pscore, plevel in stu_skills:
        ps_id = uuid.uuid4()
        sync_session.execute(
            profile_skills_table.insert().values(
                profile_skill_id=ps_id,
                student_profile_id=c02_default_id,
                skill_id=sid,
                standard_name=sname,
                primary_observed_term=sname,
                observed_terms=[sname],
                mapping_status="VERIFIED",
                skill_type="TECHNICAL",
                evidence_confidence=conf,
                proficiency_score=pscore,
                proficiency_level=plevel,
                proficiency_source="ASSESSMENT",
                created_at=now,
            )
        )
        sync_session.execute(
            profile_evidence_table.insert().values(
                evidence_id=uuid.uuid4(),
                profile_skill_id=ps_id,
                source_type="ASSESSMENT",
                source_name="Lab",
                evidence_type="PROJECT",
                excerpt=f"Completed {sname} module",
                verified=True,
            )
        )

    sync_session.commit()
    return {
        "user_id": DEFAULT_TEST_USER_ID,
        "c01_testing_id": c01_testing_id,
        "c01_backend_id": c01_backend_id,
        "c02_default_id": c02_default_id,
    }


def create_v1_2_industry_profile(
    sync_session: Session,
    *,
    role_id: str | None = None,
    role_title: str = "Target Role",
    career_level: str = "JUNIOR",
    profile_status: str = "PUBLISHED",
    profile_type: str = "ROLE",
    requirements: list[dict[str, Any]],
) -> IndustryProfile:
    """Persist a C01 role profile and ingest it into readiness.industry_profiles."""
    now = datetime.now(UTC)
    c01_id = uuid.uuid4()
    resolved_role_id = role_id if role_id is not None else f"RL-{uuid.uuid4().int % 900000 + 100000}"

    sync_session.execute(
        role_profiles_table.insert().values(
            profile_id=c01_id,
            profile_type=profile_type,
            vacancy_id=uuid.uuid4() if profile_type == "VACANCY" else None,
            role_id=resolved_role_id,
            primary_observed_title=role_title,
            observed_titles=[role_title],
            mapping_status="VERIFIED",
            profile_status=profile_status,
            profile_version=f"v-{uuid.uuid4().hex[:8]}",
            career_level=career_level,
            domain_id="DOM-IT",
            sector="Information Technology",
            job_posting_count=10,
            ads_with_text=10,
            published_at=now if profile_status == "PUBLISHED" else None,
            created_at=now,
        )
    )

    for idx, req in enumerate(requirements):
        mapping = str(req.get("mapping_status", "VERIFIED")).upper()
        sid = req.get("skill_id")
        cand_id = req.get("candidate_skill_id")
        if mapping == "VERIFIED" and not sid:
            sid = f"SK-{100000 + idx:06d}"
        if mapping == "CANDIDATE":
            sid = None
            if not cand_id:
                cand_id = uuid.uuid4()
        if mapping == "UNMAPPED":
            sid = None
            cand_id = None

        weight = Decimal(str(req.get("demand_weight", "1.0000")))
        importance = req.get("importance")
        if profile_type == "ROLE":
            importance = None
            freq = weight
        else:
            importance = importance or "REQUIRED"
            freq = req.get("demand_frequency")

        req_prof_score = req.get("required_proficiency_score", 0.7)
        req_prof_level = req.get("required_proficiency_level", "INTERMEDIATE" if req_prof_score is not None else None)
        if req_prof_score is not None:
            req_prof_score = Decimal(str(req_prof_score))

        sync_session.execute(
            role_profile_requirements_table.insert().values(
                requirement_id=uuid.uuid4(),
                profile_id=c01_id,
                skill_id=sid,
                candidate_skill_id=cand_id,
                standard_name=req["standard_name"],
                primary_observed_term=req.get("primary_observed_term", req["standard_name"]),
                observed_terms=req.get("observed_terms", [req["standard_name"]]),
                mapping_status=mapping,
                skill_type=req.get("skill_type", "TECHNICAL"),
                importance=importance,
                demand_weight=weight,
                demand_frequency=freq,
                required_proficiency_level=req_prof_level,
                required_proficiency_score=req_prof_score,
            )
        )

    sync_session.commit()

    async_session = SyncSqliteAsyncSession(sync_session)
    bundle = run_coro(
        UpstreamC01Repository().get_profile_bundle_by_id(
            async_session, c01_id, published_only=False
        )
    )
    assert bundle is not None
    # Directly insert readiness snapshot when tests create invalid or unpublished edge cases
    ingestion = run_coro(
        ReadinessSnapshotRepository().ingest_industry_profile_snapshot(async_session, bundle)
    )
    sync_session.commit()
    assert ingestion.snapshot is not None
    return ingestion.snapshot


def create_v1_2_user_profile(
    sync_session: Session,
    *,
    user_id: uuid.UUID,
    skills: list[dict[str, Any]],
) -> UserSkillProfile:
    """Persist a C02 student profile and ingest it into readiness.user_skill_profiles."""
    now = datetime.now(UTC)
    c02_id = uuid.uuid4()

    sync_session.execute(
        student_profiles_table.insert().values(
            profile_id=c02_id,
            user_id=user_id,
            profile_version=f"v-{uuid.uuid4().hex[:8]}",
            domain_id="DOM-IT",
            completeness_score=Decimal("0.9000"),
            created_at=now,
        )
    )

    for idx, sk in enumerate(skills):
        mapping = str(sk.get("mapping_status", "VERIFIED")).upper()
        sid = sk.get("skill_id")
        cand_id = sk.get("candidate_skill_id")
        if mapping == "VERIFIED" and not sid:
            sid = f"SK-{100000 + idx:06d}"
        if mapping == "CANDIDATE":
            sid = None
            if not cand_id:
                cand_id = uuid.uuid4()
        if mapping == "UNMAPPED":
            sid = None
            cand_id = None

        pscore = sk.get("proficiency_score", 0.7)
        plevel = sk.get("proficiency_level", "INTERMEDIATE" if pscore is not None else None)
        if pscore is not None:
            pscore = Decimal(str(pscore))

        sync_session.execute(
            profile_skills_table.insert().values(
                profile_skill_id=uuid.uuid4(),
                student_profile_id=c02_id,
                skill_id=sid,
                candidate_skill_id=cand_id,
                standard_name=sk["standard_name"],
                primary_observed_term=sk.get("primary_observed_term", sk["standard_name"]),
                observed_terms=sk.get("observed_terms", [sk["standard_name"]]),
                mapping_status=mapping,
                skill_type=sk.get("skill_type", "TECHNICAL"),
                evidence_confidence=(
                    Decimal(str(sk["evidence_confidence"]))
                    if "evidence_confidence" in sk and sk["evidence_confidence"] is not None
                    else (None if "evidence_confidence" in sk else Decimal("1.0000"))
                ),
                proficiency_score=pscore,
                proficiency_level=plevel,
                proficiency_source=sk.get("proficiency_source", "ASSESSMENT" if pscore is not None else "NOT_ASSESSED"),
                created_at=now,
            )
        )

    sync_session.commit()

    async_session = SyncSqliteAsyncSession(sync_session)
    lookup = run_coro(UpstreamC02Repository().get_profile_by_id(async_session, c02_id))
    assert lookup.profile is not None
    ingestion = run_coro(
        ReadinessSnapshotRepository().ingest_student_profile_snapshot(async_session, lookup)
    )
    sync_session.commit()
    assert ingestion.snapshot is not None
    return ingestion.snapshot
