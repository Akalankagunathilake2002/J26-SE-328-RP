-- Migration 011: Advisory AI analysis records for candidate entities.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

CREATE TABLE IF NOT EXISTS candidate_entity_analyses (
    analysis_id UUID PRIMARY KEY,
    candidate_entity_id UUID NOT NULL REFERENCES candidate_entities(candidate_entity_id) ON DELETE RESTRICT,
    entity_type VARCHAR(20) NOT NULL,
    content_hash CHAR(64) NOT NULL,
    prompt_version VARCHAR(50) NOT NULL,
    model_id VARCHAR(100) NOT NULL,
    analysis_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    recommended_outcome VARCHAR(30),
    suggested_canonical_id VARCHAR(50),
    confidence_score DOUBLE PRECISION,
    explanation TEXT,
    supporting_evidence JSONB,
    retrieved_candidates JSONB,
    error_message TEXT,
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT check_candidate_analysis_entity_type
        CHECK (entity_type IN ('SKILL', 'ROLE')),
    CONSTRAINT check_candidate_analysis_status
        CHECK (analysis_status IN ('PENDING', 'COMPLETED', 'FAILED')),
    CONSTRAINT check_candidate_analysis_outcome
        CHECK (
            recommended_outcome IN ('MAP_EXISTING', 'NEW_ENTITY', 'REJECT', 'NEEDS_REVIEW')
            OR recommended_outcome IS NULL
        ),
    CONSTRAINT check_candidate_analysis_confidence
        CHECK (
            confidence_score IS NULL
            OR (confidence_score >= 0.0 AND confidence_score <= 1.0)
        ),
    CONSTRAINT check_candidate_analysis_status_consistency
        CHECK (
            (
                analysis_status = 'PENDING'
                AND recommended_outcome IS NULL
                AND suggested_canonical_id IS NULL
                AND confidence_score IS NULL
                AND error_message IS NULL
                AND completed_at IS NULL
            )
            OR (
                analysis_status = 'COMPLETED'
                AND recommended_outcome IS NOT NULL
                AND error_message IS NULL
                AND completed_at IS NOT NULL
            )
            OR (
                analysis_status = 'FAILED'
                AND recommended_outcome IS NULL
                AND suggested_canonical_id IS NULL
                AND confidence_score IS NULL
                AND completed_at IS NOT NULL
            )
        )
);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_analyses_candidate_id
    ON candidate_entity_analyses (candidate_entity_id);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_analyses_candidate_hash_prompt
    ON candidate_entity_analyses (candidate_entity_id, content_hash, prompt_version);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_analyses_candidate_latest
    ON candidate_entity_analyses (candidate_entity_id, analyzed_at, analysis_id);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_analyses_status
    ON candidate_entity_analyses (analysis_status);

CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_entity_analyses_pending
    ON candidate_entity_analyses (candidate_entity_id)
    WHERE analysis_status = 'PENDING';

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON candidate_entity_analyses TO ssks_svc;
    END IF;
END $$;

COMMIT;
