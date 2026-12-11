-- Rollback for Migration 009: Revert embedding lifecycle queue columns, PK alignment,
-- and candidate relationship deduplication indexes.

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP INDEX IF EXISTS uq_cand_rel_pending_directional;
DROP INDEX IF EXISTS uq_cand_rel_pending_symmetric;
DROP INDEX IF EXISTS ix_candidate_skill_relationships_source_ref;

ALTER TABLE candidate_skill_relationships
    DROP COLUMN IF EXISTS source_reference,
    DROP COLUMN IF EXISTS source_component;

DROP INDEX IF EXISTS idx_skill_embedding_status_due;

-- Collapse any multi-model status rows before restoring single-column (skill_id) PK
DELETE FROM skill_embedding_status
WHERE embedding_model <> 'sentence-transformers/all-MiniLM-L6-v2';

DELETE FROM skill_embedding_status
WHERE sync_status = 'FAILED';

ALTER TABLE skill_embedding_status
    DROP CONSTRAINT IF EXISTS chk_skill_embedding_retry_count,
    DROP CONSTRAINT IF EXISTS chk_skill_embedding_sync_status,
    ADD CONSTRAINT chk_skill_embedding_sync_status
        CHECK (sync_status IN ('PENDING', 'STALE', 'READY', 'NOT_REQUIRED'));

ALTER TABLE skill_embedding_status
    DROP CONSTRAINT IF EXISTS pk_skill_embedding_status,
    ADD CONSTRAINT pk_skill_embedding_status PRIMARY KEY (skill_id);

ALTER TABLE skill_embedding_status
    DROP COLUMN IF EXISTS locked_by,
    DROP COLUMN IF EXISTS locked_until,
    DROP COLUMN IF EXISTS next_retry_at,
    DROP COLUMN IF EXISTS retry_count,
    DROP COLUMN IF EXISTS model_revision;

ALTER TABLE skill_embeddings
    DROP COLUMN IF EXISTS model_revision;

COMMIT;
