-- Rollback for Migration 008
-- Restores the complete pre-008 SSKS catalogue state captured in ssks_backup.pre008_*
-- and removes all additions introduced by 008. Fails loudly if no snapshot exists so
-- an operator never executes an incomplete rollback silently.

BEGIN;
SET LOCAL search_path TO ssks, public;

DO $$
BEGIN
    IF to_regclass('ssks_backup.pre008_skills') IS NULL
       OR to_regclass('ssks_backup.pre008_roles') IS NULL
       OR to_regclass('ssks_backup.pre008_skill_aliases') IS NULL
       OR to_regclass('ssks_backup.pre008_role_aliases') IS NULL
       OR to_regclass('ssks_backup.pre008_skill_domains') IS NULL THEN
        RAISE EXCEPTION 'Missing ssks_backup.pre008_* snapshot tables. Cannot perform lossless SQL rollback of Migration 008; restore from the pre-migration Neon branch/PITR checkpoint or pg_dump archive instead (see docs/SSKS_NEON_DEPLOYMENT_RUNBOOK.md).';
    END IF;
END $$;

-- 1. Detach candidate relationship canonical links and clear child tables before entity rollback
DELETE FROM ssks.candidate_skill_relationships csr
 WHERE NOT EXISTS (
     SELECT 1 FROM ssks_backup.pre008_candidate_skill_relationships b
     WHERE b.candidate_relationship_id = csr.candidate_relationship_id
 );
UPDATE ssks.candidate_skill_relationships csr
   SET source_skill_id = b.source_skill_id,
       target_skill_id = b.target_skill_id,
       proposed_relationship_type = b.proposed_relationship_type,
       confidence_score = b.confidence_score,
       review_status = b.review_status,
       assessment_outcome = b.assessment_outcome,
       source_id = b.source_id,
       review_note = b.review_note,
       evidence_description = b.evidence_description,
       evidence_url = b.evidence_url,
       reviewed_by = b.reviewed_by,
       canonical_relationship_id = NULL,
       created_at = b.created_at,
       reviewed_at = b.reviewed_at
  FROM ssks_backup.pre008_candidate_skill_relationships b
 WHERE csr.candidate_relationship_id = b.candidate_relationship_id;

DELETE FROM ssks.skill_relationships;
DELETE FROM ssks.skill_domains;
DELETE FROM ssks.skill_aliases;
DELETE FROM ssks.role_aliases;
DELETE FROM ssks.skill_external_ids;
DELETE FROM ssks.role_external_ids;
DELETE FROM ssks.skill_embedding_status;
DELETE FROM ssks.skill_merge_mappings;
DELETE FROM ssks.role_merge_mappings;

-- Drop any post-008 embeddings for skills introduced by 008
DELETE FROM ssks.skill_embeddings se
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_skills b WHERE b.skill_id = se.skill_id);

-- 2. Restore canonical domains, roles, skills, knowledge_sources, and candidate_entities
INSERT INTO ssks.domains (domain_id, name, code, description, status)
SELECT domain_id, name, code, description, status FROM ssks_backup.pre008_domains
ON CONFLICT (domain_id) DO UPDATE SET
    name = EXCLUDED.name,
    code = EXCLUDED.code,
    description = EXCLUDED.description,
    status = EXCLUDED.status;

INSERT INTO ssks.roles (role_id, preferred_name, description, domain_id, status, created_at, updated_at)
SELECT role_id, preferred_name, description, domain_id, status, created_at, updated_at FROM ssks_backup.pre008_roles
ON CONFLICT (role_id) DO UPDATE SET
    preferred_name = EXCLUDED.preferred_name,
    description = EXCLUDED.description,
    domain_id = EXCLUDED.domain_id,
    status = EXCLUDED.status,
    created_at = EXCLUDED.created_at,
    updated_at = EXCLUDED.updated_at;

INSERT INTO ssks.skills (skill_id, preferred_name, description, skill_type, skill_nature, status, created_at, updated_at)
SELECT skill_id, preferred_name, description, skill_type, skill_nature, status, created_at, updated_at FROM ssks_backup.pre008_skills
ON CONFLICT (skill_id) DO UPDATE SET
    preferred_name = EXCLUDED.preferred_name,
    description = EXCLUDED.description,
    skill_type = EXCLUDED.skill_type,
    skill_nature = EXCLUDED.skill_nature,
    status = EXCLUDED.status,
    created_at = EXCLUDED.created_at,
    updated_at = EXCLUDED.updated_at;

-- Remove entities added during or after 008 once pre-008 FKs are restored
DELETE FROM ssks.skills s
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_skills b WHERE b.skill_id = s.skill_id);
DELETE FROM ssks.roles r
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_roles b WHERE b.role_id = r.role_id);
DELETE FROM ssks.domains d
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_domains b WHERE b.domain_id = d.domain_id);

INSERT INTO ssks.knowledge_sources (source_id, source_code, source_name, source_version, last_synced_at)
SELECT source_id, source_code, source_name, source_version, last_synced_at FROM ssks_backup.pre008_knowledge_sources
ON CONFLICT (source_id) DO UPDATE SET
    source_code = EXCLUDED.source_code,
    source_name = EXCLUDED.source_name,
    source_version = EXCLUDED.source_version,
    last_synced_at = EXCLUDED.last_synced_at;
DELETE FROM ssks.knowledge_sources ks
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_knowledge_sources b WHERE b.source_id = ks.source_id);

DELETE FROM ssks.candidate_entities ce
 WHERE NOT EXISTS (SELECT 1 FROM ssks_backup.pre008_candidate_entities b WHERE b.candidate_entity_id = ce.candidate_entity_id);
INSERT INTO ssks.candidate_entities (
    candidate_entity_id, entity_type, submitted_name, normalized_name, description,
    proposed_skill_type, proposed_skill_nature, source_component, source_reference,
    review_status, review_note, matched_entity_id, created_at, reviewed_at, reviewed_by,
    proposed_domain_ids, submission_context, normalization_context, resolution_outcome,
    resolved_name, created_alias_id, submission_count, submitted_by, updated_at,
    is_quarantined, quarantine_reason
)
SELECT
    candidate_entity_id, entity_type, submitted_name, normalized_name, description,
    proposed_skill_type, proposed_skill_nature, source_component, source_reference,
    review_status, review_note, matched_entity_id, created_at, reviewed_at, reviewed_by,
    proposed_domain_ids, submission_context, normalization_context, resolution_outcome,
    resolved_name, created_alias_id, submission_count, submitted_by, updated_at,
    is_quarantined, quarantine_reason
FROM ssks_backup.pre008_candidate_entities
ON CONFLICT (candidate_entity_id) DO UPDATE SET
    is_quarantined = EXCLUDED.is_quarantined,
    quarantine_reason = EXCLUDED.quarantine_reason,
    review_status = EXCLUDED.review_status,
    review_note = EXCLUDED.review_note,
    matched_entity_id = EXCLUDED.matched_entity_id,
    reviewed_at = EXCLUDED.reviewed_at,
    reviewed_by = EXCLUDED.reviewed_by,
    resolution_outcome = EXCLUDED.resolution_outcome,
    resolved_name = EXCLUDED.resolved_name,
    created_alias_id = EXCLUDED.created_alias_id,
    updated_at = EXCLUDED.updated_at;

-- 3. Re-populate child tables in FK-safe order
INSERT INTO ssks.role_external_ids (external_id, role_id, source_id, external_identifier)
SELECT external_id, role_id, source_id, external_identifier FROM ssks_backup.pre008_role_external_ids;

INSERT INTO ssks.skill_external_ids (external_id, skill_id, source_id, external_identifier)
SELECT external_id, skill_id, source_id, external_identifier FROM ssks_backup.pre008_skill_external_ids;

INSERT INTO ssks.role_aliases (alias_id, role_id, alias_text, normalized_alias, source_id, verification_status)
SELECT alias_id, role_id, alias_text, normalized_alias, source_id, verification_status FROM ssks_backup.pre008_role_aliases;

INSERT INTO ssks.skill_aliases (alias_id, skill_id, alias_text, normalized_alias, source_id, verification_status)
SELECT alias_id, skill_id, alias_text, normalized_alias, source_id, verification_status FROM ssks_backup.pre008_skill_aliases;

INSERT INTO ssks.skill_domains (skill_id, domain_id)
SELECT skill_id, domain_id FROM ssks_backup.pre008_skill_domains;

INSERT INTO ssks.skill_relationships (
    relationship_id, source_skill_id, target_skill_id, relationship_type, verification_status,
    source_id, evidence_note, evidence_description, evidence_url, reviewed_by, created_at, updated_at
)
SELECT
    relationship_id, source_skill_id, target_skill_id, relationship_type, verification_status,
    source_id, evidence_note, evidence_description, evidence_url, reviewed_by, created_at, updated_at
FROM ssks_backup.pre008_skill_relationships;

INSERT INTO ssks.candidate_skill_relationships (
    candidate_relationship_id, source_skill_id, target_skill_id, proposed_relationship_type,
    confidence_score, review_status, assessment_outcome, source_id, review_note,
    evidence_description, evidence_url, reviewed_by, canonical_relationship_id, created_at, reviewed_at
)
SELECT
    candidate_relationship_id, source_skill_id, target_skill_id, proposed_relationship_type,
    confidence_score, review_status, assessment_outcome, source_id, review_note,
    evidence_description, evidence_url, reviewed_by, canonical_relationship_id, created_at, reviewed_at
FROM ssks_backup.pre008_candidate_skill_relationships
ON CONFLICT (candidate_relationship_id) DO UPDATE SET
    canonical_relationship_id = EXCLUDED.canonical_relationship_id;

INSERT INTO ssks.skill_embedding_status (
    skill_id, embedding_model, sync_status, expected_text_hash, last_error, requested_at, synced_at
)
SELECT
    skill_id, embedding_model, sync_status, expected_text_hash, last_error, requested_at, synced_at
FROM ssks_backup.pre008_skill_embedding_status;

INSERT INTO ssks.role_merge_mappings (mapping_id, retired_role_id, surviving_role_id, merge_reason, merged_by, merged_at)
SELECT mapping_id, retired_role_id, surviving_role_id, merge_reason, merged_by, merged_at FROM ssks_backup.pre008_role_merge_mappings;

INSERT INTO ssks.skill_merge_mappings (mapping_id, retired_skill_id, surviving_skill_id, merge_reason, merged_by, merged_at)
SELECT mapping_id, retired_skill_id, surviving_skill_id, merge_reason, merged_by, merged_at FROM ssks_backup.pre008_skill_merge_mappings;

-- 4. Restore sequences and drop temporary backup schema
SELECT setval('ssks.seq_skill_id', (SELECT skill_last_value FROM ssks_backup.pre008_sequences LIMIT 1), (SELECT skill_is_called FROM ssks_backup.pre008_sequences LIMIT 1));
SELECT setval('ssks.seq_role_id', (SELECT role_last_value FROM ssks_backup.pre008_sequences LIMIT 1), (SELECT role_is_called FROM ssks_backup.pre008_sequences LIMIT 1));

DROP SCHEMA IF EXISTS ssks_backup CASCADE;

COMMIT;
