-- Down Migration 010: Drop persisted manual embedding generation jobs table.

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP TABLE IF EXISTS skill_embedding_jobs;

COMMIT;
