-- Rollback Migration 012: Remove ssks.system_settings table.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP INDEX IF EXISTS ix_ssks_system_settings_category;
DROP TABLE IF EXISTS system_settings;

COMMIT;
