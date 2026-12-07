-- Company job form (7 Dec 2026): the company picks the job's field and role from SSKS's lists (or types a role
-- that isn't there yet), so C01 keeps what the company chose instead of guessing the role from the job title.
-- Owner: C01 (job_market_svc). The code is services/job-market-intelligence-engine/app/companies/.
--
-- setup.sql runs this file. To add it to a database made before 7 Dec 2026, run it as the Neon owner:
--   psql "$NEON_OWNER_URL" -X -f infrastructure/neon/migrations/2026-12-07-c01-job-form-role.sql
-- Safe to run again: everything is IF NOT EXISTS. No data changes: jobs posted before have NULL in both
-- columns, and C01 keeps reading their role from the title and their field from the company's sector.

\set ON_ERROR_STOP on
SET ROLE job_market_svc;

-- role_name: the role the company picked from SSKS's list (SSKS's name) or typed (sent to SSKS for review once
--            the company is verified and the job is live). C01 looks up its SSKS id (role_id) or candidate id
--            (candidate_role_id) from this name.
-- domain_id: the field (SSKS domain id) the company picked. Used when the role has no domain in SSKS yet.
ALTER TABLE job_market.company_vacancies
    ADD COLUMN IF NOT EXISTS role_name text,
    ADD COLUMN IF NOT EXISTS domain_id varchar(50);

RESET ROLE;
