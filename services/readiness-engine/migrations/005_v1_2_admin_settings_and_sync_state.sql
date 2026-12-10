-- C03 Readiness Engine Database Schema Migration 005
-- Phase 7 Stage 7: Adds persistent Readiness Engine settings, immutable scoring
-- configuration snapshots, and last successful synchronisation checkpoint state.
-- Additive, non-destructive forward migration. Preserves all existing v1.2 tables,
-- immutability triggers, and historical analysis records.

BEGIN;

CREATE TABLE IF NOT EXISTS readiness.engine_settings (
    setting_key VARCHAR(80) PRIMARY KEY,
    display_name VARCHAR(150) NOT NULL,
    description TEXT NOT NULL,
    category VARCHAR(30) NOT NULL,
    value_text TEXT NOT NULL,
    value_type VARCHAR(20) NOT NULL,
    min_value NUMERIC(12,6),
    max_value NUMERIC(12,6),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by VARCHAR(255),
    CONSTRAINT chk_engine_setting_key CHECK (setting_key ~ '^[A-Z][A-Z0-9_]*$'),
    CONSTRAINT chk_engine_setting_category CHECK (category IN ('SCORING', 'DISCOVERY')),
    CONSTRAINT chk_engine_setting_value_type CHECK (value_type IN ('STRING', 'INTEGER', 'DECIMAL', 'BOOLEAN'))
);

CREATE TABLE IF NOT EXISTS readiness.scoring_config_snapshots (
    config_version VARCHAR(40) PRIMARY KEY,
    config_payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by VARCHAR(255),
    CONSTRAINT chk_scoring_config_payload_object CHECK (jsonb_typeof(config_payload) = 'object')
);

CREATE OR REPLACE FUNCTION readiness.prevent_scoring_config_snapshot_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Immutable readiness.scoring_config_snapshots row (%) cannot be modified or deleted (%)',
        OLD.config_version, TG_OP;
END;
$$;

DROP TRIGGER IF EXISTS trg_immutable_scoring_config_snapshots ON readiness.scoring_config_snapshots;
CREATE TRIGGER trg_immutable_scoring_config_snapshots
    BEFORE UPDATE OR DELETE ON readiness.scoring_config_snapshots
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_scoring_config_snapshot_mutation();

CREATE TABLE IF NOT EXISTS readiness.sync_status (
    sync_key VARCHAR(40) PRIMARY KEY,
    last_successful_sync_at TIMESTAMPTZ,
    last_successful_sync_by VARCHAR(255),
    last_active_catalogue_count INTEGER,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_sync_status_catalogue_count CHECK (
        last_active_catalogue_count IS NULL OR last_active_catalogue_count >= 0
    )
);

-- Seed default scoring and candidate discovery parameters matching established C03 defaults.
INSERT INTO readiness.engine_settings (
    setting_key, display_name, description, category, value_text, value_type, min_value, max_value, updated_by
)
VALUES
    (
        'EXACT_MATCH_CREDIT',
        'Exact Match Credit',
        'Coverage credit applied when a verified student skill directly matches or resolves by alias to a required skill.',
        'SCORING',
        '1.0',
        'DECIMAL',
        0.000100,
        1.000000,
        'system-default'
    ),
    (
        'EQUIVALENT_RELATIONSHIP_CREDIT',
        'Equivalent Relationship Credit',
        'Coverage credit applied when a verified student skill is semantically equivalent to an industry-required skill.',
        'SCORING',
        '1.0',
        'DECIMAL',
        0.000100,
        1.000000,
        'system-default'
    ),
    (
        'NARROWER_THAN_CREDIT',
        'Narrower Than Credit',
        'Coverage credit applied when a verified student skill is narrower than an industry-required skill.',
        'SCORING',
        '0.75',
        'DECIMAL',
        0.010000,
        0.990000,
        'system-default'
    ),
    (
        'BROADER_THAN_CREDIT',
        'Broader Than Credit',
        'Coverage credit applied when an industry-required skill is broader than a verified student skill.',
        'SCORING',
        '0.75',
        'DECIMAL',
        0.010000,
        0.990000,
        'system-default'
    ),
    (
        'PART_OF_TARGET_CREDIT',
        'Part-Of Composite Credit',
        'Coverage credit applied when a student holds a composite skill that includes the required component skill.',
        'SCORING',
        '0.75',
        'DECIMAL',
        0.010000,
        0.990000,
        'system-default'
    ),
    (
        'PART_OF_SOURCE_CREDIT',
        'Part-Of Component Credit',
        'Coverage credit applied when a student holds a component skill that forms part of a composite skill requirement.',
        'SCORING',
        '0.5',
        'DECIMAL',
        0.010000,
        0.990000,
        'system-default'
    ),
    (
        'CANDIDATE_SIMILARITY_THRESHOLD',
        'Embedding Similarity Threshold',
        'Minimum cosine similarity score required before an unmatched skill pair is proposed for relationship review.',
        'DISCOVERY',
        '0.6',
        'DECIMAL',
        0.000000,
        1.000000,
        'system-default'
    ),
    (
        'CANDIDATE_MAX_SUBMISSIONS_PER_RUN',
        'Maximum Candidate Submissions',
        'Maximum number of candidate skill relationships submitted per readiness analysis discovery run.',
        'DISCOVERY',
        '10',
        'INTEGER',
        0.000000,
        100.000000,
        'system-default'
    ),
    (
        'CANDIDATE_DISCOVERY_TIMEOUT_SECONDS',
        'Discovery Request Timeout Seconds',
        'HTTP timeout in seconds when submitting candidate skill relationship proposals to the Shared Skill Knowledge Service.',
        'DISCOVERY',
        '10.0',
        'DECIMAL',
        1.000000,
        120.000000,
        'system-default'
    ),
    (
        'CANDIDATE_DISCOVERY_MAX_RETRIES',
        'Discovery Maximum Retries',
        'Maximum number of retry attempts when submitting candidate relationship proposals encounters transient errors.',
        'DISCOVERY',
        '3',
        'INTEGER',
        0.000000,
        10.000000,
        'system-default'
    )
ON CONFLICT (setting_key) DO NOTHING;

INSERT INTO readiness.scoring_config_snapshots (config_version, config_payload, created_by)
VALUES (
    '1.0',
    '{
        "EXACT_MATCH_CREDIT": 1.0,
        "EQUIVALENT_RELATIONSHIP_CREDIT": 1.0,
        "NARROWER_THAN_CREDIT": 0.75,
        "BROADER_THAN_CREDIT": 0.75,
        "PART_OF_TARGET_CREDIT": 0.75,
        "PART_OF_SOURCE_CREDIT": 0.5,
        "CANDIDATE_SIMILARITY_THRESHOLD": 0.6,
        "CANDIDATE_MAX_SUBMISSIONS_PER_RUN": 10,
        "CANDIDATE_DISCOVERY_TIMEOUT_SECONDS": 10.0,
        "CANDIDATE_DISCOVERY_MAX_RETRIES": 3
    }'::jsonb,
    'system-default'
)
ON CONFLICT (config_version) DO NOTHING;

INSERT INTO readiness.sync_status (sync_key, last_successful_sync_at, last_successful_sync_by, last_active_catalogue_count)
VALUES ('industry_profiles', NULL, NULL, NULL)
ON CONFLICT (sync_key) DO NOTHING;

INSERT INTO readiness.schema_migrations (version, description)
VALUES (
    '005_v1_2_admin_settings_and_sync_state',
    'Add persistent readiness.engine_settings, immutable scoring_config_snapshots, and sync_status'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
