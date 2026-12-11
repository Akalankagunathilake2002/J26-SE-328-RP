-- Rollback for Migration 007

BEGIN;
SET LOCAL search_path TO ssks, public;

DROP INDEX IF EXISTS uq_skill_aliases_verified_norm;
DROP INDEX IF EXISTS uq_role_aliases_verified_norm;
DROP INDEX IF EXISTS ix_candidate_entities_is_quarantined;

ALTER TABLE candidate_skill_relationships
    DROP CONSTRAINT IF EXISTS check_valid_candidate_assessment_outcome,
    DROP CONSTRAINT IF EXISTS check_valid_review_status,
    DROP CONSTRAINT IF EXISTS check_valid_candidate_relationship_type,
    DROP CONSTRAINT IF EXISTS check_candidate_no_self_reference,
    DROP COLUMN IF EXISTS assessment_outcome;

ALTER TABLE candidate_skill_relationships
    ADD CONSTRAINT check_valid_review_status CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED'));

ALTER TABLE candidate_skill_relationships
    ALTER COLUMN reviewed_by TYPE VARCHAR(100) USING reviewed_by::TEXT;

ALTER TABLE skill_external_ids DROP CONSTRAINT IF EXISTS uq_skill_ext_id_source;
ALTER TABLE role_external_ids DROP CONSTRAINT IF EXISTS uq_role_ext_id_source;
ALTER TABLE skill_aliases DROP CONSTRAINT IF EXISTS uq_skill_aliases_entity_norm, DROP CONSTRAINT IF EXISTS check_valid_skill_alias_verification_status;
ALTER TABLE role_aliases DROP CONSTRAINT IF EXISTS uq_role_aliases_entity_norm, DROP CONSTRAINT IF EXISTS check_valid_role_alias_verification_status;

ALTER TABLE candidate_entities
    DROP COLUMN IF EXISTS is_quarantined,
    DROP COLUMN IF EXISTS quarantine_reason;

DROP TABLE IF EXISTS skill_embedding_status;
DROP TABLE IF EXISTS skill_merge_mappings;
DROP TABLE IF EXISTS role_merge_mappings;

ALTER TABLE domains DROP CONSTRAINT IF EXISTS check_valid_domain_status;
ALTER TABLE roles DROP CONSTRAINT IF EXISTS check_valid_role_status;
ALTER TABLE skills
    DROP CONSTRAINT IF EXISTS check_valid_skill_status,
    DROP CONSTRAINT IF EXISTS check_valid_skill_nature,
    DROP CONSTRAINT IF EXISTS check_valid_skill_type;

DROP SEQUENCE IF EXISTS seq_role_id;
DROP SEQUENCE IF EXISTS seq_skill_id;

COMMIT;
