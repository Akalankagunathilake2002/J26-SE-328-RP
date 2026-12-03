-- C01's SSKS candidates (3 Dec 2026): the skills and roles C01 proposed to SSKS (the Shared Skill Knowledge
-- Service) and what SSKS's admins decided. C01 keeps SSKS's candidate id while a name waits for review, and the
-- canonical SK-/RL- id once it is approved (the candidate id stays, for reference). Rejected names get no id.
-- Owner: C01 (job_market_svc). The code is services/job-market-intelligence-engine/app/database/candidates.py
-- and app/processing/ssks_candidates.py.
--
-- setup.sql runs this file. To add it to a database made before 3 Dec 2026, run it as the Neon owner:
--   psql "$NEON_OWNER_URL" -X -f infrastructure/neon/migrations/2026-12-03-c01-ssks-candidates.sql
-- Safe to run again: everything is IF NOT EXISTS.

\set ON_ERROR_STOP on
SET ROLE job_market_svc;

-- One row per (entity type, name as SSKS normalizes it).
--   UNSENT     not sent yet (SSKS couldn't be reached): sent by the next reconciliation
--   PENDING    waiting for review in SSKS (candidate_entity_id is SSKS's id)
--   APPROVED   approved, mapped to an existing entry, or already known to SSKS (canonical_id is set)
--   REJECTED   rejected by an SSKS admin: no canonical id, never proposed again
--   INVALID    SSKS refused the name (its naming rules): never sent again
--   NOT_FOUND  SSKS no longer knows the candidate: proposed again
CREATE TABLE IF NOT EXISTS job_market.ssks_candidates (
    entity_type varchar(10) NOT NULL,
    normalized_name varchar(255) NOT NULL,
    submitted_name varchar(255) NOT NULL,
    status varchar(20) NOT NULL,
    candidate_entity_id uuid,
    resolution_outcome varchar(20),
    canonical_id varchar(50),
    canonical_name varchar(255),
    payload jsonb,
    last_error text,
    first_seen_at timestamptz DEFAULT now() NOT NULL,
    submitted_at timestamptz,
    checked_at timestamptz,
    resolved_at timestamptz,
    updated_at timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_ssks_candidates PRIMARY KEY (entity_type, normalized_name),
    CONSTRAINT chk_ssks_candidates_entity_type CHECK (entity_type IN ('SKILL', 'ROLE')),
    CONSTRAINT chk_ssks_candidates_status
        CHECK (status IN ('UNSENT', 'PENDING', 'APPROVED', 'REJECTED', 'INVALID', 'NOT_FOUND')),
    CONSTRAINT chk_ssks_candidates_outcome CHECK (resolution_outcome IS NULL
        OR resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING', 'REJECTED', 'ALREADY_IN_SSKS')),
    CONSTRAINT chk_ssks_candidates_ids CHECK (
        (status = 'PENDING' AND candidate_entity_id IS NOT NULL AND canonical_id IS NULL)
        OR (status = 'APPROVED' AND canonical_id IS NOT NULL)
        OR (status = 'REJECTED' AND candidate_entity_id IS NOT NULL AND canonical_id IS NULL)
        OR (status IN ('UNSENT', 'INVALID', 'NOT_FOUND') AND canonical_id IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_ssks_candidates_status ON job_market.ssks_candidates (status);
CREATE INDEX IF NOT EXISTS idx_ssks_candidates_candidate ON job_market.ssks_candidates (candidate_entity_id);

RESET ROLE;
