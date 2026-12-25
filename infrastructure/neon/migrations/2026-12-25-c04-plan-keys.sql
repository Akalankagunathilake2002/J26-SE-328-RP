-- C04 improvement plan keys (25 Dec 2026), from the C03-C04 integration audit:
--   * one improvement plan per student and analysis (a unique index, so concurrent starts can't duplicate it);
--   * progress per plan: a plan's skill rows are unique per student, analysis and skill, and the old
--     student + topic + role key now covers only progress outside plans.
-- Duplicate plans, if any, are merged into the newest one. Owner: C04 (learning_svc).
--
-- setup.sql runs this file. To add it to an existing database, run it as the Neon owner:
--   psql "$NEON_OWNER_URL" -X -f infrastructure/neon/migrations/2026-12-25-c04-plan-keys.sql
-- Safe to run again. The learning service also applies it at startup.

\set ON_ERROR_STOP on
SET ROLE learning_svc;
SET search_path = learning;
\ir ../../../services/learning-service/app/core/plan_keys.sql
RESET search_path;
RESET ROLE;
