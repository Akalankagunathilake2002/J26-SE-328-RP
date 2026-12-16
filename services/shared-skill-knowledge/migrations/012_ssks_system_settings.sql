-- Migration 012: Persistent SSKS system settings for AI provider and candidate analysis pipelines.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

CREATE TABLE IF NOT EXISTS system_settings (
    setting_key VARCHAR(80) PRIMARY KEY,
    display_name VARCHAR(160) NOT NULL,
    description TEXT NOT NULL,
    category VARCHAR(40) NOT NULL,
    value_text TEXT NOT NULL,
    value_type VARCHAR(20) NOT NULL,
    min_value NUMERIC(12, 6),
    max_value NUMERIC(12, 6),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by VARCHAR(100),
    CONSTRAINT chk_ssks_system_setting_key
        CHECK (setting_key ~ '^[A-Z][A-Z0-9_]*$'),
    CONSTRAINT chk_ssks_system_setting_category
        CHECK (category IN ('AI_PROVIDER', 'ENTITY_ANALYSIS', 'RELATIONSHIP_ANALYSIS')),
    CONSTRAINT chk_ssks_system_setting_value_type
        CHECK (value_type IN ('STRING', 'INTEGER', 'DECIMAL', 'BOOLEAN'))
);

CREATE INDEX IF NOT EXISTS ix_ssks_system_settings_category
    ON system_settings (category, setting_key);

INSERT INTO system_settings (
    setting_key,
    display_name,
    description,
    category,
    value_text,
    value_type,
    min_value,
    max_value,
    updated_by
)
VALUES
    (
        'AI_PROVIDER_MODEL',
        'Gemini Model',
        'Shared Gemini model identifier used by SSKS advisory candidate analysis pipelines.',
        'AI_PROVIDER',
        'gemini-3.5-flash-lite',
        'STRING',
        NULL,
        NULL,
        'system'
    ),
    (
        'AI_PROVIDER_TIMEOUT_SECONDS',
        'Request Timeout (Seconds)',
        'Maximum wait time per Gemini API call before timing out and triggering bounded retry.',
        'AI_PROVIDER',
        '20',
        'INTEGER',
        5.000000,
        120.000000,
        'system'
    ),
    (
        'AI_PROVIDER_MAX_RETRIES',
        'Maximum Retries',
        'Maximum number of transient retry attempts per Gemini API call after timeout or network error.',
        'AI_PROVIDER',
        '2',
        'INTEGER',
        0.000000,
        5.000000,
        'system'
    ),
    (
        'ENTITY_ANALYSIS_MAX_BATCH_SIZE',
        'Entity Batch Size',
        'Maximum number of pending candidate entities processed in a single advisory AI batch request.',
        'ENTITY_ANALYSIS',
        '5',
        'INTEGER',
        1.000000,
        20.000000,
        'system'
    ),
    (
        'ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS',
        'Max Input Characters',
        'Maximum character budget for sanitized candidate entity prompt fields sent to Gemini.',
        'ENTITY_ANALYSIS',
        '2000',
        'INTEGER',
        200.000000,
        10000.000000,
        'system'
    ),
    (
        'ENTITY_ANALYSIS_TOP_K_CONTEXT',
        'Context Retrieval Top-K',
        'Number of nearest canonical skills or roles retrieved as grounding context for entity analysis.',
        'ENTITY_ANALYSIS',
        '5',
        'INTEGER',
        1.000000,
        15.000000,
        'system'
    ),
    (
        'RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE',
        'Relationship Batch Size',
        'Maximum number of pending candidate relationships processed in a single advisory AI batch request.',
        'RELATIONSHIP_ANALYSIS',
        '5',
        'INTEGER',
        1.000000,
        20.000000,
        'system'
    ),
    (
        'RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS',
        'Max Input Characters',
        'Maximum character budget for sanitized candidate relationship prompt fields sent to Gemini.',
        'RELATIONSHIP_ANALYSIS',
        '2000',
        'INTEGER',
        200.000000,
        10000.000000,
        'system'
    ),
    (
        'RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT',
        'Context Retrieval Top-K',
        'Number of existing canonical relationships and domain context items retrieved for relationship analysis.',
        'RELATIONSHIP_ANALYSIS',
        '5',
        'INTEGER',
        1.000000,
        15.000000,
        'system'
    )
ON CONFLICT (setting_key) DO NOTHING;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON system_settings TO ssks_svc;
    END IF;
END $$;

COMMIT;
