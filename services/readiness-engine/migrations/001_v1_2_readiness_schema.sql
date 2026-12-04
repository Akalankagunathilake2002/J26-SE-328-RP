-- C03 Readiness Engine Database Schema Migration 001
-- Authoritative baseline: NEW-C03_Readiness_Database_Schema_Specification_v1.2
-- Target: PostgreSQL 18 (Neon database `skillaro`, schema `readiness`, role `readiness_svc`)
--
-- Non-destructive script: creates the migration history table, the 18 v1.2 tables,
-- constraints, and supporting indexes if absent. Do not run over conflicting pre-v1.2
-- tables without an explicitly approved conflict-resolution step.

BEGIN;

CREATE TABLE IF NOT EXISTS readiness.schema_migrations (
    version VARCHAR(80) PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 1. Immutable C02 student-profile version snapshot
CREATE TABLE IF NOT EXISTS readiness.user_skill_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_profile_id UUID NOT NULL,
    user_id UUID NOT NULL,
    profile_version VARCHAR(40) NOT NULL,
    domain_id VARCHAR(50),
    completeness_score NUMERIC(5,4),
    source_message_id VARCHAR(100),
    raw_payload JSONB,
    source_created_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_skill_profiles_user_version UNIQUE (user_id, profile_version),
    CONSTRAINT uq_user_skill_profiles_source_profile UNIQUE (source_profile_id),
    CONSTRAINT uq_user_skill_profiles_source_message UNIQUE (source_message_id),
    CONSTRAINT chk_user_profile_completeness
        CHECK (completeness_score IS NULL OR completeness_score BETWEEN 0 AND 1)
);

-- 2. Student skill assertions for one immutable profile version
CREATE TABLE IF NOT EXISTS readiness.user_skill_profile_skills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_skill_profile_id UUID NOT NULL,
    skill_id VARCHAR(50),
    candidate_skill_id UUID,
    standard_name VARCHAR(255) NOT NULL,
    primary_observed_term TEXT,
    observed_terms TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    mapping_status VARCHAR(20) NOT NULL,
    skill_type VARCHAR(20) NOT NULL,
    evidence_confidence NUMERIC(5,4) NOT NULL,
    proficiency_score NUMERIC(5,4),
    proficiency_level VARCHAR(20),
    proficiency_source VARCHAR(30),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_user_skill_parent FOREIGN KEY (user_skill_profile_id)
        REFERENCES readiness.user_skill_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_user_skill_id_profile UNIQUE (id, user_skill_profile_id),
    CONSTRAINT chk_user_skill_mapping CHECK (
        (mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR
        (mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR
        (mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)
    ),
    CONSTRAINT chk_user_skill_mapping_status CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
    CONSTRAINT chk_user_skill_type CHECK (skill_type IN ('TECHNICAL','BEHAVIOURAL')),
    CONSTRAINT chk_user_skill_confidence CHECK (evidence_confidence BETWEEN 0 AND 1),
    CONSTRAINT chk_user_skill_proficiency CHECK (proficiency_score IS NULL OR proficiency_score BETWEEN 0 AND 1),
    CONSTRAINT chk_user_skill_level CHECK (
        proficiency_level IS NULL OR proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')
    ),
    CONSTRAINT chk_user_skill_proficiency_source CHECK (
        proficiency_source IS NULL OR proficiency_source IN ('SELF_REPORTED','ASSESSMENT','INFERRED','NOT_ASSESSED')
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_user_skill_canonical_per_profile
    ON readiness.user_skill_profile_skills(user_skill_profile_id, skill_id)
    WHERE skill_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_user_skill_candidate_per_profile
    ON readiness.user_skill_profile_skills(user_skill_profile_id, candidate_skill_id)
    WHERE candidate_skill_id IS NOT NULL;

-- 3. C02 evidence rows; verification belongs to each evidence row, not the skill row
CREATE TABLE IF NOT EXISTS readiness.skill_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_skill_profile_skill_id UUID NOT NULL,
    evidence_id UUID NOT NULL,
    source_type VARCHAR(30),
    source_name TEXT,
    evidence_type VARCHAR(40),
    excerpt TEXT,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_skill_evidence_skill FOREIGN KEY (user_skill_profile_skill_id)
        REFERENCES readiness.user_skill_profile_skills(id) ON DELETE RESTRICT,
    CONSTRAINT uq_skill_evidence_source UNIQUE (user_skill_profile_skill_id, evidence_id)
);

-- 4. Student education records copied from C02
CREATE TABLE IF NOT EXISTS readiness.user_profile_education (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_skill_profile_id UUID NOT NULL,
    source_education_id UUID NOT NULL,
    qualification_level VARCHAR(40) NOT NULL,
    field_of_study TEXT,
    completion_status VARCHAR(20) NOT NULL,
    institution TEXT,
    start_date DATE,
    end_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_user_education_profile FOREIGN KEY (user_skill_profile_id)
        REFERENCES readiness.user_skill_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_user_education_source UNIQUE (user_skill_profile_id, source_education_id),
    CONSTRAINT uq_user_education_id_profile UNIQUE (id, user_skill_profile_id),
    CONSTRAINT chk_user_education_completion
        CHECK (completion_status IN ('COMPLETED','IN_PROGRESS','NOT_COMPLETED')),
    CONSTRAINT chk_user_education_dates
        CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date)
);

-- 5. Student experience records copied from C02
CREATE TABLE IF NOT EXISTS readiness.user_profile_experience (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_skill_profile_id UUID NOT NULL,
    source_experience_id UUID NOT NULL,
    position TEXT NOT NULL,
    role_id VARCHAR(50),
    candidate_role_id UUID,
    mapping_status VARCHAR(20) NOT NULL,
    experience_type VARCHAR(40) NOT NULL,
    organisation TEXT,
    start_date DATE,
    end_date DATE,
    is_current BOOLEAN NOT NULL DEFAULT FALSE,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_user_experience_profile FOREIGN KEY (user_skill_profile_id)
        REFERENCES readiness.user_skill_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_user_experience_source UNIQUE (user_skill_profile_id, source_experience_id),
    CONSTRAINT uq_user_experience_id_profile UNIQUE (id, user_skill_profile_id),
    CONSTRAINT chk_user_experience_mapping CHECK (
        (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
        (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR
        (mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL)
    ),
    CONSTRAINT chk_user_experience_mapping_status CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
    CONSTRAINT chk_user_experience_dates
        CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date),
    CONSTRAINT chk_current_experience_end CHECK (NOT is_current OR end_date IS NULL)
);

-- 6. Immutable C01 ROLE or VACANCY profile snapshot
CREATE TABLE IF NOT EXISTS readiness.industry_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_profile_id UUID NOT NULL,
    source_message_id VARCHAR(100),
    raw_payload JSONB,
    profile_type VARCHAR(10) NOT NULL,
    vacancy_id UUID,
    role_id VARCHAR(50),
    candidate_role_id UUID,
    primary_observed_title TEXT,
    observed_titles TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    mapping_status VARCHAR(20) NOT NULL,
    profile_status VARCHAR(20) NOT NULL,
    profile_version VARCHAR(40) NOT NULL,
    career_level VARCHAR(30),
    domain_id VARCHAR(50),
    sector VARCHAR(50),
    job_posting_count INTEGER,
    ads_with_text INTEGER,
    observation_period_from DATE,
    observation_period_to DATE,
    published_at TIMESTAMPTZ,
    source_created_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_industry_source_profile UNIQUE (source_profile_id),
    CONSTRAINT uq_industry_source_message UNIQUE (source_message_id),
    CONSTRAINT chk_industry_profile_type CHECK (profile_type IN ('ROLE','VACANCY')),
    CONSTRAINT chk_industry_profile_status CHECK (profile_status IN ('DRAFT','PUBLISHED','ARCHIVED')),
    CONSTRAINT chk_industry_career_level CHECK (
        career_level IS NULL OR career_level IN ('INTERN','TRAINEE','JUNIOR','MID_LEVEL','SENIOR','LEAD','PRINCIPAL','EXECUTIVE')
    ),
    CONSTRAINT chk_industry_role_mapping_status CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
    CONSTRAINT chk_industry_role_vacancy_mapping CHECK (
        (
            profile_type = 'ROLE' AND vacancy_id IS NULL AND career_level IS NOT NULL AND
            (
                (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
                (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL)
            )
        )
        OR
        (
            profile_type = 'VACANCY' AND vacancy_id IS NOT NULL AND
            (
                (mapping_status = 'VERIFIED' AND role_id IS NOT NULL AND candidate_role_id IS NULL) OR
                (mapping_status = 'CANDIDATE' AND role_id IS NULL AND candidate_role_id IS NOT NULL) OR
                (mapping_status = 'UNMAPPED' AND role_id IS NULL AND candidate_role_id IS NULL)
            )
        )
    ),
    CONSTRAINT chk_industry_profile_counts CHECK (
        (job_posting_count IS NULL OR job_posting_count >= 0) AND
        (ads_with_text IS NULL OR ads_with_text >= 0)
    ),
    CONSTRAINT chk_industry_observation_dates CHECK (
        observation_period_from IS NULL OR observation_period_to IS NULL OR
        observation_period_to >= observation_period_from
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_industry_role_version
    ON readiness.industry_profiles(role_id, career_level, profile_version)
    WHERE profile_type = 'ROLE' AND role_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_industry_candidate_role_version
    ON readiness.industry_profiles(candidate_role_id, career_level, profile_version)
    WHERE profile_type = 'ROLE' AND candidate_role_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_industry_vacancy_version
    ON readiness.industry_profiles(vacancy_id, profile_version)
    WHERE profile_type = 'VACANCY';

-- 7. Skill requirements copied from C01 role_profile_requirements
CREATE TABLE IF NOT EXISTS readiness.industry_profile_requirements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    industry_profile_id UUID NOT NULL,
    source_requirement_id UUID NOT NULL,
    skill_id VARCHAR(50),
    candidate_skill_id UUID,
    standard_name TEXT NOT NULL,
    primary_observed_term TEXT,
    observed_terms TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    mapping_status VARCHAR(20) NOT NULL,
    skill_type VARCHAR(20) NOT NULL,
    importance VARCHAR(20),
    demand_weight NUMERIC(5,4) NOT NULL,
    demand_frequency NUMERIC(5,4),
    job_ads_containing_skill INTEGER,
    required_proficiency_level VARCHAR(20),
    required_proficiency_score NUMERIC(5,4),
    required_count INTEGER,
    preferred_count INTEGER,
    mentioned_count INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_industry_requirement_profile FOREIGN KEY (industry_profile_id)
        REFERENCES readiness.industry_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_industry_requirement_source UNIQUE (industry_profile_id, source_requirement_id),
    CONSTRAINT uq_industry_requirement_id_profile UNIQUE (id, industry_profile_id),
    CONSTRAINT chk_industry_requirement_mapping CHECK (
        (mapping_status = 'VERIFIED' AND skill_id IS NOT NULL AND candidate_skill_id IS NULL) OR
        (mapping_status = 'CANDIDATE' AND skill_id IS NULL AND candidate_skill_id IS NOT NULL) OR
        (mapping_status = 'UNMAPPED' AND skill_id IS NULL AND candidate_skill_id IS NULL)
    ),
    CONSTRAINT chk_industry_requirement_mapping_status CHECK (mapping_status IN ('VERIFIED','CANDIDATE','UNMAPPED')),
    CONSTRAINT chk_industry_requirement_type CHECK (skill_type IN ('TECHNICAL','BEHAVIOURAL')),
    CONSTRAINT chk_industry_demand_weight CHECK (demand_weight BETWEEN 0 AND 1),
    CONSTRAINT chk_industry_demand_frequency CHECK (demand_frequency IS NULL OR demand_frequency BETWEEN 0 AND 1),
    CONSTRAINT chk_required_proficiency_level CHECK (
        required_proficiency_level IS NULL OR required_proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')
    ),
    CONSTRAINT chk_required_proficiency_score CHECK (
        required_proficiency_score IS NULL OR required_proficiency_score BETWEEN 0 AND 1
    ),
    CONSTRAINT chk_requirement_importance CHECK (importance IS NULL OR importance IN ('REQUIRED','PREFERRED')),
    CONSTRAINT chk_requirement_counts CHECK (
        (job_ads_containing_skill IS NULL OR job_ads_containing_skill >= 0) AND
        (required_count IS NULL OR required_count >= 0) AND
        (preferred_count IS NULL OR preferred_count >= 0) AND
        (mentioned_count IS NULL OR mentioned_count >= 0)
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_industry_requirement_skill
    ON readiness.industry_profile_requirements(industry_profile_id, skill_id)
    WHERE skill_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_industry_requirement_candidate
    ON readiness.industry_profile_requirements(industry_profile_id, candidate_skill_id)
    WHERE candidate_skill_id IS NOT NULL;

-- 8. Job-ad evidence rows keyed by C01 requirement/site/job identity
CREATE TABLE IF NOT EXISTS readiness.industry_skill_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    requirement_id UUID NOT NULL,
    site VARCHAR(50) NOT NULL,
    job_id VARCHAR(50) NOT NULL,
    company TEXT,
    job_title TEXT,
    source_date DATE,
    text_excerpt TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_industry_evidence_requirement FOREIGN KEY (requirement_id)
        REFERENCES readiness.industry_profile_requirements(id) ON DELETE RESTRICT,
    CONSTRAINT uq_industry_evidence_source UNIQUE (requirement_id, site, job_id)
);

-- 9. Education requirements copied from C01; excluded from skill readiness score
CREATE TABLE IF NOT EXISTS readiness.industry_profile_education (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    industry_profile_id UUID NOT NULL,
    source_education_req_id UUID NOT NULL,
    qualification_level VARCHAR(40) NOT NULL,
    accepted_fields TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    completion_requirement VARCHAR(30) NOT NULL,
    is_mandatory BOOLEAN NOT NULL,
    job_ads_count INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_industry_education_profile FOREIGN KEY (industry_profile_id)
        REFERENCES readiness.industry_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_industry_education_source UNIQUE (industry_profile_id, source_education_req_id),
    CONSTRAINT uq_industry_education_id_profile UNIQUE (id, industry_profile_id),
    CONSTRAINT chk_industry_education_completion CHECK (
        completion_requirement IN ('COMPLETED','IN_PROGRESS','EITHER')
    ),
    CONSTRAINT chk_industry_education_count CHECK (job_ads_count IS NULL OR job_ads_count >= 0)
);

-- 10. Experience requirements copied from C01; excluded from skill readiness score
CREATE TABLE IF NOT EXISTS readiness.industry_profile_experience (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    industry_profile_id UUID NOT NULL,
    source_experience_req_id UUID NOT NULL,
    minimum_years NUMERIC(4,1),
    relevant_experience_required BOOLEAN NOT NULL,
    accepted_experience_types TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    job_ads_count INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_industry_experience_profile FOREIGN KEY (industry_profile_id)
        REFERENCES readiness.industry_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_industry_experience_source UNIQUE (industry_profile_id, source_experience_req_id),
    CONSTRAINT uq_industry_experience_id_profile UNIQUE (id, industry_profile_id),
    CONSTRAINT chk_industry_minimum_years CHECK (minimum_years IS NULL OR minimum_years >= 0),
    CONSTRAINT chk_industry_experience_count CHECK (job_ads_count IS NULL OR job_ads_count >= 0)
);

-- 11. One analysis against a fixed pair of input snapshots
CREATE TABLE IF NOT EXISTS readiness.analyses (
    analysis_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL,
    user_skill_profile_id UUID NOT NULL,
    industry_profile_id UUID NOT NULL,
    ssks_knowledge_version VARCHAR(100) NOT NULL,
    matching_method VARCHAR(30) NOT NULL,
    scoring_config_version VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    readiness_percentage NUMERIC(6,2),
    total_demand_weight NUMERIC(8,4),
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    failure_code VARCHAR(80),
    failure_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_analysis_student_profile FOREIGN KEY (user_skill_profile_id)
        REFERENCES readiness.user_skill_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT fk_analysis_industry_profile FOREIGN KEY (industry_profile_id)
        REFERENCES readiness.industry_profiles(id) ON DELETE RESTRICT,
    CONSTRAINT uq_analysis_profile_pair UNIQUE (analysis_id, user_skill_profile_id, industry_profile_id),
    CONSTRAINT chk_analysis_matching_method CHECK (matching_method IN ('EXACT_BASELINE','RELATIONSHIP_AWARE')),
    CONSTRAINT chk_analysis_status CHECK (status IN ('PENDING','PROCESSING','COMPLETED','FAILED')),
    CONSTRAINT chk_analysis_score CHECK (
        readiness_percentage IS NULL OR readiness_percentage BETWEEN 0 AND 100
    ),
    CONSTRAINT chk_analysis_weight_total CHECK (total_demand_weight IS NULL OR total_demand_weight >= 0),
    CONSTRAINT chk_analysis_timestamps CHECK (completed_at IS NULL OR completed_at >= started_at),
    CONSTRAINT chk_analysis_completed_fields CHECK (
        status <> 'COMPLETED' OR (readiness_percentage IS NOT NULL AND completed_at IS NOT NULL)
    )
);

-- 12. One result per assessed industry skill requirement
CREATE TABLE IF NOT EXISTS readiness.analysis_skill_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    user_skill_profile_id UUID NOT NULL,
    industry_profile_id UUID NOT NULL,
    industry_requirement_id UUID NOT NULL,
    user_skill_profile_skill_id UUID,
    match_type VARCHAR(30) NOT NULL,
    relationship_id UUID,
    relationship_type VARCHAR(40),
    relationship_direction VARCHAR(30),
    relationship_coefficient NUMERIC(5,4),
    industry_weight NUMERIC(5,4) NOT NULL,
    required_proficiency_score NUMERIC(5,4),
    user_proficiency_score NUMERIC(5,4),
    coverage_coefficient NUMERIC(5,4),
    proficiency_alignment NUMERIC(5,4),
    evidence_confidence NUMERIC(5,4),
    capability_coverage NUMERIC(5,4),
    readiness_satisfaction NUMERIC(5,4),
    gap NUMERIC(5,4),
    weighted_contribution NUMERIC(8,4),
    result_status VARCHAR(30) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_skill_result_analysis_pair
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
        REFERENCES readiness.analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_result_requirement_pair
        FOREIGN KEY (industry_requirement_id, industry_profile_id)
        REFERENCES readiness.industry_profile_requirements(id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_skill_result_student_skill_pair
        FOREIGN KEY (user_skill_profile_skill_id, user_skill_profile_id)
        REFERENCES readiness.user_skill_profile_skills(id, user_skill_profile_id) ON DELETE RESTRICT,
    CONSTRAINT uq_analysis_requirement_result UNIQUE (analysis_id, industry_requirement_id),
    CONSTRAINT chk_skill_result_match_type CHECK (
        match_type IN ('EXACT','EQUIVALENT','PARTIAL_RELATIONSHIP','NONE')
    ),
    CONSTRAINT chk_skill_result_status CHECK (
        result_status IN ('MATCHED','PARTIALLY_COVERED','MISSING','UNASSESSED')
    ),
    CONSTRAINT chk_skill_result_numeric_ranges CHECK (
        (relationship_coefficient IS NULL OR relationship_coefficient BETWEEN 0 AND 1) AND
        (industry_weight BETWEEN 0 AND 1) AND
        (required_proficiency_score IS NULL OR required_proficiency_score BETWEEN 0 AND 1) AND
        (user_proficiency_score IS NULL OR user_proficiency_score BETWEEN 0 AND 1) AND
        (coverage_coefficient IS NULL OR coverage_coefficient BETWEEN 0 AND 1) AND
        (proficiency_alignment IS NULL OR proficiency_alignment BETWEEN 0 AND 1) AND
        (evidence_confidence IS NULL OR evidence_confidence BETWEEN 0 AND 1) AND
        (capability_coverage IS NULL OR capability_coverage BETWEEN 0 AND 1) AND
        (readiness_satisfaction IS NULL OR readiness_satisfaction BETWEEN 0 AND 1) AND
        (gap IS NULL OR gap BETWEEN 0 AND 1) AND
        (weighted_contribution IS NULL OR weighted_contribution >= 0)
    )
);

-- 13. Ranked learning priorities serialized to C04
CREATE TABLE IF NOT EXISTS readiness.analysis_priority_skills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    skill_id VARCHAR(50) NOT NULL,
    skill_name VARCHAR(255) NOT NULL,
    priority_rank INTEGER NOT NULL,
    learning_priority NUMERIC(5,4) NOT NULL,
    gap NUMERIC(5,4) NOT NULL,
    required_proficiency_level VARCHAR(20),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_priority_analysis FOREIGN KEY (analysis_id)
        REFERENCES readiness.analyses(analysis_id) ON DELETE RESTRICT,
    CONSTRAINT uq_priority_rank UNIQUE (analysis_id, priority_rank),
    CONSTRAINT uq_priority_skill UNIQUE (analysis_id, skill_id),
    CONSTRAINT chk_priority_rank CHECK (priority_rank > 0),
    CONSTRAINT chk_priority_learning_value CHECK (learning_priority BETWEEN 0 AND 1),
    CONSTRAINT chk_priority_gap CHECK (gap BETWEEN 0 AND 1),
    CONSTRAINT chk_priority_proficiency_level CHECK (
        required_proficiency_level IS NULL OR required_proficiency_level IN ('BEGINNER','INTERMEDIATE','ADVANCED')
    )
);

-- 14. Versioned report / serialized payload generated from an analysis
CREATE TABLE IF NOT EXISTS readiness.analysis_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    generation_method VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'GENERATED',
    report_type VARCHAR(30) NOT NULL,
    report_version VARCHAR(30) NOT NULL,
    report_payload JSONB NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_report_analysis FOREIGN KEY (analysis_id)
        REFERENCES readiness.analyses(analysis_id) ON DELETE RESTRICT,
    CONSTRAINT uq_analysis_report_version UNIQUE (analysis_id, report_type, report_version),
    CONSTRAINT chk_report_type CHECK (report_type IN ('BASELINE','EXPLANATION','C04_PAYLOAD')),
    CONSTRAINT chk_report_generation_method CHECK (
        generation_method IN ('RULE_BASED','TEMPLATE','SERIALIZED_PAYLOAD')
    ),
    CONSTRAINT chk_report_status CHECK (status IN ('GENERATED','FAILED')),
    CONSTRAINT chk_report_payload_object CHECK (jsonb_typeof(report_payload) = 'object')
);

-- 15. Optional candidate-discovery run; similarity never contributes readiness credit
CREATE TABLE IF NOT EXISTS readiness.candidate_discovery_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    embedding_model VARCHAR(150) NOT NULL,
    similarity_threshold NUMERIC(6,5) NOT NULL,
    max_submissions INTEGER NOT NULL,
    candidates_submitted_count INTEGER NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_discovery_analysis FOREIGN KEY (analysis_id)
        REFERENCES readiness.analyses(analysis_id) ON DELETE RESTRICT,
    CONSTRAINT chk_discovery_status CHECK (status IN ('PENDING','PROCESSING','COMPLETED','FAILED')),
    CONSTRAINT chk_discovery_threshold CHECK (similarity_threshold BETWEEN -1 AND 1),
    CONSTRAINT chk_discovery_counts CHECK (
        max_submissions >= 0 AND candidates_submitted_count >= 0
    ),
    CONSTRAINT chk_discovery_timestamps CHECK (completed_at IS NULL OR completed_at >= started_at)
);

-- 16. Education assessment results; not included in skill readiness score
CREATE TABLE IF NOT EXISTS readiness.analysis_education_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    user_skill_profile_id UUID NOT NULL,
    industry_profile_id UUID NOT NULL,
    education_requirement_id UUID NOT NULL,
    matched_user_education_id UUID,
    assessment_status VARCHAR(35) NOT NULL,
    qualification_match BOOLEAN,
    field_match BOOLEAN,
    completion_match BOOLEAN,
    assessment_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_education_result_analysis_pair
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
        REFERENCES readiness.analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_education_result_requirement_pair
        FOREIGN KEY (education_requirement_id, industry_profile_id)
        REFERENCES readiness.industry_profile_education(id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_education_result_student_record_pair
        FOREIGN KEY (matched_user_education_id, user_skill_profile_id)
        REFERENCES readiness.user_profile_education(id, user_skill_profile_id) ON DELETE RESTRICT,
    CONSTRAINT uq_analysis_education_requirement UNIQUE (analysis_id, education_requirement_id),
    CONSTRAINT chk_education_assessment_status CHECK (
        assessment_status IN ('MET','PARTIAL_OR_IN_PROGRESS','NOT_MET','STUDENT_DATA_UNAVAILABLE')
    )
);

-- 17. Experience assessment results; not included in skill readiness score
CREATE TABLE IF NOT EXISTS readiness.analysis_experience_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_id UUID NOT NULL,
    user_skill_profile_id UUID NOT NULL,
    industry_profile_id UUID NOT NULL,
    experience_requirement_id UUID NOT NULL,
    assessment_status VARCHAR(35) NOT NULL,
    required_months INTEGER,
    qualifying_months INTEGER,
    experience_type_match BOOLEAN,
    relevance_match BOOLEAN,
    assessment_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_experience_result_analysis_pair
        FOREIGN KEY (analysis_id, user_skill_profile_id, industry_profile_id)
        REFERENCES readiness.analyses(analysis_id, user_skill_profile_id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_experience_result_requirement_pair
        FOREIGN KEY (experience_requirement_id, industry_profile_id)
        REFERENCES readiness.industry_profile_experience(id, industry_profile_id) ON DELETE RESTRICT,
    CONSTRAINT uq_analysis_experience_requirement UNIQUE (analysis_id, experience_requirement_id),
    CONSTRAINT uq_experience_result_id_profile UNIQUE (id, user_skill_profile_id),
    CONSTRAINT chk_experience_assessment_status CHECK (
        assessment_status IN ('MET','PARTIAL','NOT_MET','STUDENT_DATA_UNAVAILABLE')
    ),
    CONSTRAINT chk_experience_months CHECK (
        (required_months IS NULL OR required_months >= 0) AND
        (qualifying_months IS NULL OR qualifying_months >= 0)
    )
);

-- 18. Per-record experience evidence explaining counted and excluded months
CREATE TABLE IF NOT EXISTS readiness.analysis_experience_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    analysis_experience_result_id UUID NOT NULL,
    user_skill_profile_id UUID NOT NULL,
    user_experience_id UUID NOT NULL,
    counted_months INTEGER NOT NULL DEFAULT 0,
    is_excluded BOOLEAN NOT NULL DEFAULT FALSE,
    exclusion_reason TEXT,
    relevance_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_experience_evidence_result_pair
        FOREIGN KEY (analysis_experience_result_id, user_skill_profile_id)
        REFERENCES readiness.analysis_experience_results(id, user_skill_profile_id) ON DELETE RESTRICT,
    CONSTRAINT fk_experience_evidence_student_record_pair
        FOREIGN KEY (user_experience_id, user_skill_profile_id)
        REFERENCES readiness.user_profile_experience(id, user_skill_profile_id) ON DELETE RESTRICT,
    CONSTRAINT uq_experience_evidence_record
        UNIQUE (analysis_experience_result_id, user_experience_id),
    CONSTRAINT chk_experience_evidence_months CHECK (counted_months >= 0),
    CONSTRAINT chk_experience_evidence_exclusion CHECK (
        NOT is_excluded OR (counted_months = 0 AND exclusion_reason IS NOT NULL)
    )
);

-- Supporting indexes (do not duplicate PK/UNIQUE indexes)
CREATE INDEX IF NOT EXISTS idx_user_profiles_history
    ON readiness.user_skill_profiles(user_id, received_at DESC);
CREATE INDEX IF NOT EXISTS idx_user_education_profile
    ON readiness.user_profile_education(user_skill_profile_id);
CREATE INDEX IF NOT EXISTS idx_user_experience_profile
    ON readiness.user_profile_experience(user_skill_profile_id);
CREATE INDEX IF NOT EXISTS idx_industry_role_history
    ON readiness.industry_profiles(role_id, received_at DESC)
    WHERE role_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_industry_requirements_profile
    ON readiness.industry_profile_requirements(industry_profile_id);
CREATE INDEX IF NOT EXISTS idx_industry_evidence_requirement
    ON readiness.industry_skill_evidence(requirement_id);
CREATE INDEX IF NOT EXISTS idx_industry_education_profile
    ON readiness.industry_profile_education(industry_profile_id);
CREATE INDEX IF NOT EXISTS idx_industry_experience_profile
    ON readiness.industry_profile_experience(industry_profile_id);
CREATE INDEX IF NOT EXISTS idx_analyses_user_history
    ON readiness.analyses(user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_analyses_status_history
    ON readiness.analyses(status, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_skill_results_analysis
    ON readiness.analysis_skill_results(analysis_id);
CREATE INDEX IF NOT EXISTS idx_reports_analysis_type
    ON readiness.analysis_reports(analysis_id, report_type);
CREATE INDEX IF NOT EXISTS idx_candidate_runs_history
    ON readiness.candidate_discovery_runs(analysis_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_education_results_analysis
    ON readiness.analysis_education_results(analysis_id);
CREATE INDEX IF NOT EXISTS idx_experience_results_analysis
    ON readiness.analysis_experience_results(analysis_id);
CREATE INDEX IF NOT EXISTS idx_experience_evidence_result
    ON readiness.analysis_experience_evidence(analysis_experience_result_id);

INSERT INTO readiness.schema_migrations (version, description)
VALUES ('001_v1_2_readiness_schema', 'Create 18 C03 v1.2 readiness tables, constraints, and indexes')
ON CONFLICT (version) DO NOTHING;

COMMIT;
