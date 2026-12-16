-- Migration 013: Advisory AI analysis records for candidate skill relationships.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

CREATE TABLE IF NOT EXISTS candidate_relationship_analyses (
    analysis_id UUID PRIMARY KEY,
    candidate_relationship_id UUID NOT NULL
        REFERENCES candidate_skill_relationships(candidate_relationship_id) ON DELETE RESTRICT,
    content_hash CHAR(64) NOT NULL,
    prompt_version VARCHAR(50) NOT NULL,
    model_id VARCHAR(100) NOT NULL,
    analysis_status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    assessment_outcome VARCHAR(30),
    suggested_relationship_type VARCHAR(50),
    confidence_score DOUBLE PRECISION,
    explanation TEXT,
    supporting_evidence JSONB,
    retrieved_context JSONB,
    error_message TEXT,
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT check_candidate_rel_analysis_status
        CHECK (analysis_status IN ('PENDING', 'COMPLETED', 'FAILED')),
    CONSTRAINT check_candidate_rel_analysis_outcome
        CHECK (
            assessment_outcome IN ('PROPOSE_RELATIONSHIP', 'NO_RELATION', 'INSUFFICIENT_EVIDENCE', 'NEEDS_REVIEW')
            OR assessment_outcome IS NULL
        ),
    CONSTRAINT check_candidate_rel_analysis_type
        CHECK (
            suggested_relationship_type IN (
                'EQUIVALENT_TO',
                'BROADER_THAN',
                'NARROWER_THAN',
                'PART_OF',
                'PREREQUISITE_OF',
                'RELATED_TO'
            )
            OR suggested_relationship_type IS NULL
        ),
    CONSTRAINT check_candidate_rel_analysis_confidence
        CHECK (
            confidence_score IS NULL
            OR (confidence_score >= 0.0 AND confidence_score <= 1.0)
        ),
    CONSTRAINT check_candidate_rel_analysis_status_consistency
        CHECK (
            (
                analysis_status = 'PENDING'
                AND assessment_outcome IS NULL
                AND suggested_relationship_type IS NULL
                AND confidence_score IS NULL
                AND error_message IS NULL
                AND completed_at IS NULL
            )
            OR (
                analysis_status = 'COMPLETED'
                AND assessment_outcome IS NOT NULL
                AND error_message IS NULL
                AND completed_at IS NOT NULL
                AND (
                    (assessment_outcome = 'PROPOSE_RELATIONSHIP' AND suggested_relationship_type IS NOT NULL)
                    OR (assessment_outcome <> 'PROPOSE_RELATIONSHIP' AND suggested_relationship_type IS NULL)
                )
            )
            OR (
                analysis_status = 'FAILED'
                AND assessment_outcome IS NULL
                AND suggested_relationship_type IS NULL
                AND confidence_score IS NULL
                AND completed_at IS NOT NULL
            )
        )
);

CREATE INDEX IF NOT EXISTS ix_candidate_rel_analyses_candidate_id
    ON candidate_relationship_analyses (candidate_relationship_id);

CREATE INDEX IF NOT EXISTS ix_candidate_rel_analyses_candidate_hash_prompt
    ON candidate_relationship_analyses (candidate_relationship_id, content_hash, prompt_version);

CREATE INDEX IF NOT EXISTS ix_candidate_rel_analyses_candidate_latest
    ON candidate_relationship_analyses (candidate_relationship_id, analyzed_at, analysis_id);

CREATE INDEX IF NOT EXISTS ix_candidate_rel_analyses_status
    ON candidate_relationship_analyses (analysis_status);

CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_rel_analyses_pending
    ON candidate_relationship_analyses (candidate_relationship_id)
    WHERE analysis_status = 'PENDING';

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON candidate_relationship_analyses TO ssks_svc;
    END IF;
END $$;

COMMIT;
