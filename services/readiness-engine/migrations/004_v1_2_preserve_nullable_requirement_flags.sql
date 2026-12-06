-- C03 Readiness Engine Database Schema Migration 004
-- Preserves nullable upstream flags and optional evidence_confidence across C01/C02 snapshots:
--   1. readiness.industry_profile_education.is_mandatory (TRUE / FALSE / NULL unspecified)
--   2. readiness.industry_profile_experience.relevant_experience_required (TRUE / FALSE / NULL unspecified)
--   3. readiness.user_skill_profile_skills.evidence_confidence (NULL unavailable vs explicit 0.0..1.0)
--
-- Additive, non-destructive forward migration. Preserves all existing snapshot data,
-- foreign keys, immutability triggers, and lifecycle/reconciliation guards.

BEGIN;

ALTER TABLE readiness.industry_profile_education
    ALTER COLUMN is_mandatory DROP NOT NULL;

ALTER TABLE readiness.industry_profile_experience
    ALTER COLUMN relevant_experience_required DROP NOT NULL;

ALTER TABLE readiness.user_skill_profile_skills
    ALTER COLUMN evidence_confidence DROP NOT NULL;

ALTER TABLE readiness.user_skill_profile_skills
    DROP CONSTRAINT IF EXISTS chk_user_skill_confidence;

ALTER TABLE readiness.user_skill_profile_skills
    ADD CONSTRAINT chk_user_skill_confidence
    CHECK (evidence_confidence IS NULL OR evidence_confidence BETWEEN 0 AND 1);

INSERT INTO readiness.schema_migrations (version, description)
VALUES (
    '004_v1_2_preserve_nullable_requirement_flags',
    'Preserve nullable is_mandatory, relevant_experience_required, and evidence_confidence in C03 snapshots'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
