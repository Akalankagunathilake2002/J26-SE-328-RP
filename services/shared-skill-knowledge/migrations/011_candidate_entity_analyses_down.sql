-- Down Migration 011: Drop advisory AI analysis records table for candidate entities.

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP TABLE IF EXISTS candidate_entity_analyses;

COMMIT;
