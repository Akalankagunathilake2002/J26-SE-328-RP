-- Rollback Migration 008 (re-activates merged rows, clears merge mappings, removes added skills)
BEGIN;
DELETE FROM skill_relationships WHERE created_at >= '2026-12-11 12:00:00+00'::timestamptz OR source_skill_id >= 'SK-001887' OR target_skill_id >= 'SK-001887';
DELETE FROM skill_domains WHERE skill_id >= 'SK-001887';
DELETE FROM skill_aliases WHERE skill_id >= 'SK-001887';
DELETE FROM skill_external_ids WHERE skill_id >= 'SK-001887';
DELETE FROM skill_embedding_status WHERE skill_id >= 'SK-001887';
DELETE FROM skills WHERE skill_id >= 'SK-001887';
UPDATE skills SET status = 'ACTIVE' WHERE skill_id IN (SELECT retired_skill_id FROM skill_merge_mappings);
DELETE FROM skill_merge_mappings;
UPDATE roles SET status = 'ACTIVE' WHERE role_id = 'RL-000095' OR role_id IN (SELECT retired_role_id FROM role_merge_mappings);
DELETE FROM role_merge_mappings;
UPDATE candidate_entities SET is_quarantined = FALSE, quarantine_reason = NULL WHERE candidate_entity_id IN ('8e6b02a5-7389-4b1c-be1a-af9adcaead58'::uuid, '5d77b5c8-b08a-4bf3-8efe-ccc25d89e9c5'::uuid);
COMMIT;
