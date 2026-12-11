-- Migration 006: Add PARTIAL discovery status and structured skill-level / pair-level
-- diagnostic telemetry columns to readiness.candidate_discovery_runs.
-- Preserves all historical readiness analyses and snapshot immutability triggers.

BEGIN;

ALTER TABLE readiness.candidate_discovery_runs
    DROP CONSTRAINT IF EXISTS chk_discovery_status,
    ADD CONSTRAINT chk_discovery_status
        CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'PARTIAL', 'FAILED'));

ALTER TABLE readiness.candidate_discovery_runs
    ADD COLUMN IF NOT EXISTS skills_requested_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS skills_missing_embedding_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS skills_unready_embedding_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS pairs_evaluated_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS pairs_above_threshold_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS already_exists_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS failed_submissions_count INTEGER NOT NULL DEFAULT 0;

ALTER TABLE readiness.candidate_discovery_runs
    DROP CONSTRAINT IF EXISTS chk_discovery_telemetry_counts,
    ADD CONSTRAINT chk_discovery_telemetry_counts CHECK (
        skills_requested_count >= 0
        AND skills_missing_embedding_count >= 0
        AND skills_unready_embedding_count >= 0
        AND pairs_evaluated_count >= 0
        AND pairs_above_threshold_count >= 0
        AND already_exists_count >= 0
        AND failed_submissions_count >= 0
    );

-- Ensure PARTIAL finalized runs are immutable alongside COMPLETED and FAILED runs.
CREATE OR REPLACE FUNCTION readiness.guard_candidate_discovery_run()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'readiness.candidate_discovery_runs record % cannot be deleted', OLD.id;
    END IF;

    IF OLD.status IN ('COMPLETED', 'PARTIAL', 'FAILED') THEN
        RAISE EXCEPTION 'Finalized candidate_discovery_runs record % (status=%) is immutable', OLD.id, OLD.status;
    END IF;

    RETURN NEW;
END;
$$;

INSERT INTO readiness.schema_migrations (version, description)
VALUES (
    '006_v1_2_discovery_telemetry_and_partial_status',
    'Add PARTIAL discovery status and structured skill/pair telemetry counters to readiness.candidate_discovery_runs'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
