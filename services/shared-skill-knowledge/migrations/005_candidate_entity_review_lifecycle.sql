-- Migration: 005_candidate_entity_review_lifecycle.sql
-- Description: Enforce Phase 3 candidate entity lifecycle state invariants across review_status,
--              resolution_outcome, matched_entity_id, resolved_name, and created_alias_id.
-- Target schema: ssks (ensure search_path is set to ssks, public before running).

BEGIN;

-- Backfill legacy rows cleanly so the lifecycle invariant check applies safely.
UPDATE candidate_entities
SET resolution_outcome = NULL,
    matched_entity_id = NULL,
    resolved_name = NULL,
    created_alias_id = NULL
WHERE review_status = 'PENDING';

UPDATE candidate_entities
SET resolution_outcome = 'REJECTED',
    matched_entity_id = NULL,
    resolved_name = NULL,
    created_alias_id = NULL
WHERE review_status = 'REJECTED';

UPDATE candidate_entities
SET resolution_outcome = COALESCE(resolution_outcome, 'NEW_CANONICAL'),
    resolved_name = COALESCE(resolved_name, submitted_name)
WHERE review_status = 'APPROVED'
  AND matched_entity_id IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_candidate_lifecycle_consistency'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_candidate_lifecycle_consistency
            CHECK (
                (
                    review_status = 'PENDING'
                    AND resolution_outcome IS NULL
                    AND matched_entity_id IS NULL
                    AND resolved_name IS NULL
                    AND created_alias_id IS NULL
                )
                OR (
                    review_status = 'APPROVED'
                    AND matched_entity_id IS NOT NULL
                    AND resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING')
                    AND resolved_name IS NOT NULL
                )
                OR (
                    review_status = 'REJECTED'
                    AND resolution_outcome = 'REJECTED'
                    AND matched_entity_id IS NULL
                    AND resolved_name IS NULL
                    AND created_alias_id IS NULL
                )
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_candidate_entities_matched_entity_id
    ON candidate_entities (matched_entity_id);

COMMIT;
