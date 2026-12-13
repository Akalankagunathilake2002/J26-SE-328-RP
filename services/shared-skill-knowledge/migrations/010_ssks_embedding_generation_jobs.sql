-- Migration 010: Persisted manual embedding generation jobs for admin-triggered batch runs.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

CREATE TABLE IF NOT EXISTS skill_embedding_jobs (
    job_id UUID PRIMARY KEY,
    embedding_model VARCHAR(150) NOT NULL,
    model_revision VARCHAR(64) NOT NULL,
    trigger_type VARCHAR(30) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'QUEUED',
    batch_size INTEGER NOT NULL DEFAULT 32,
    total_eligible INTEGER NOT NULL DEFAULT 0,
    processed_count INTEGER NOT NULL DEFAULT 0,
    success_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    triggered_by UUID,
    error_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_skill_embedding_job_status
        CHECK (status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'PARTIAL', 'FAILED')),
    CONSTRAINT chk_skill_embedding_job_trigger_type
        CHECK (trigger_type IN ('PENDING_STALE', 'RETRY_FAILED', 'SINGLE_RETRY'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_skill_embedding_jobs_active
    ON skill_embedding_jobs (embedding_model)
    WHERE status IN ('QUEUED', 'RUNNING');

CREATE INDEX IF NOT EXISTS idx_skill_embedding_jobs_created_at
    ON skill_embedding_jobs (created_at);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON skill_embedding_jobs TO ssks_svc;
    END IF;
END $$;

COMMIT;
