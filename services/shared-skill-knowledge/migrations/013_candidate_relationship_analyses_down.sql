-- Rollback Migration 013: Remove candidate_relationship_analyses table.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP INDEX IF EXISTS uq_candidate_rel_analyses_pending;
DROP INDEX IF EXISTS ix_candidate_rel_analyses_status;
DROP INDEX IF EXISTS ix_candidate_rel_analyses_candidate_latest;
DROP INDEX IF EXISTS ix_candidate_rel_analyses_candidate_hash_prompt;
DROP INDEX IF EXISTS ix_candidate_rel_analyses_candidate_id;
DROP TABLE IF EXISTS candidate_relationship_analyses;

COMMIT;
