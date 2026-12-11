-- Migration 007: Reconcile Neon/PostgreSQL DDL with ORM models, add merge-mapping history tables,
-- explicit skill embedding status tracking, candidate quarantine, relationship assessment outcomes,
-- and concurrency-safe canonical sequences.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

-- 1. Sequence objects for concurrency-safe SK-* and RL-* ID allocation
CREATE SEQUENCE IF NOT EXISTS seq_skill_id AS BIGINT START WITH 1;
CREATE SEQUENCE IF NOT EXISTS seq_role_id AS BIGINT START WITH 1;

SELECT setval(
    'seq_skill_id',
    GREATEST(
        COALESCE((SELECT MAX(SUBSTRING(skill_id FROM 4)::BIGINT) FROM skills WHERE skill_id ~ '^SK-[0-9]+$'), 0),
        1
    ),
    true
);

SELECT setval(
    'seq_role_id',
    GREATEST(
        COALESCE((SELECT MAX(SUBSTRING(role_id FROM 4)::BIGINT) FROM roles WHERE role_id ~ '^RL-[0-9]+$'), 0),
        1
    ),
    true
);

-- 2. Status and domain/skill/role CHECK constraints
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_skill_type') THEN
        ALTER TABLE skills ADD CONSTRAINT check_valid_skill_type
            CHECK (skill_type IN ('PROGRAMMING_LANGUAGE', 'PROGRAMMING_SKILL', 'PROGRAMMING_PARADIGM', 'SOFTWARE_OR_TOOL', 'KNOWLEDGE', 'OTHER_SKILL'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_skill_nature') THEN
        ALTER TABLE skills ADD CONSTRAINT check_valid_skill_nature
            CHECK (skill_nature IN ('TECHNICAL', 'BEHAVIOURAL', 'OTHER') OR skill_nature IS NULL);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_skill_status') THEN
        ALTER TABLE skills ADD CONSTRAINT check_valid_skill_status
            CHECK (status IN ('ACTIVE', 'INACTIVE', 'RETIRED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_role_status') THEN
        ALTER TABLE roles ADD CONSTRAINT check_valid_role_status
            CHECK (status IN ('ACTIVE', 'INACTIVE', 'RETIRED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_domain_status') THEN
        ALTER TABLE domains ADD CONSTRAINT check_valid_domain_status
            CHECK (status IN ('ACTIVE', 'INACTIVE', 'RETIRED'));
    END IF;
END $$;

-- 3. Historical merge mapping tables for retired duplicate canonical entities
CREATE TABLE IF NOT EXISTS role_merge_mappings (
    mapping_id UUID PRIMARY KEY,
    retired_role_id VARCHAR(50) NOT NULL UNIQUE REFERENCES roles(role_id) ON DELETE RESTRICT,
    surviving_role_id VARCHAR(50) NOT NULL REFERENCES roles(role_id) ON DELETE RESTRICT,
    merge_reason TEXT,
    merged_by UUID,
    merged_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_role_merge_no_self CHECK (retired_role_id <> surviving_role_id)
);
CREATE INDEX IF NOT EXISTS ix_role_merge_mappings_surviving ON role_merge_mappings (surviving_role_id);

CREATE TABLE IF NOT EXISTS skill_merge_mappings (
    mapping_id UUID PRIMARY KEY,
    retired_skill_id VARCHAR(50) NOT NULL UNIQUE REFERENCES skills(skill_id) ON DELETE RESTRICT,
    surviving_skill_id VARCHAR(50) NOT NULL REFERENCES skills(skill_id) ON DELETE RESTRICT,
    merge_reason TEXT,
    merged_by UUID,
    merged_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_skill_merge_no_self CHECK (retired_skill_id <> surviving_skill_id)
);
CREATE INDEX IF NOT EXISTS ix_skill_merge_mappings_surviving ON skill_merge_mappings (surviving_skill_id);

-- 4. Explicit synchronous embedding sync status tracking
CREATE TABLE IF NOT EXISTS skill_embedding_status (
    skill_id VARCHAR(50) PRIMARY KEY REFERENCES skills(skill_id) ON DELETE CASCADE,
    embedding_model VARCHAR(150) NOT NULL DEFAULT 'sentence-transformers/all-MiniLM-L6-v2',
    sync_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    expected_text_hash CHAR(64),
    last_error TEXT,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    synced_at TIMESTAMPTZ,
    CONSTRAINT chk_skill_embedding_sync_status CHECK (sync_status IN ('PENDING', 'STALE', 'READY', 'NOT_REQUIRED'))
);
CREATE INDEX IF NOT EXISTS idx_skill_embedding_status_sync_status ON skill_embedding_status (sync_status);

INSERT INTO skill_embedding_status (skill_id, embedding_model, sync_status, expected_text_hash, requested_at, synced_at)
SELECT
    s.skill_id,
    COALESCE(se.embedding_model, 'sentence-transformers/all-MiniLM-L6-v2'),
    CASE
        WHEN s.status = 'RETIRED' THEN 'NOT_REQUIRED'
        WHEN se.skill_id IS NOT NULL THEN 'READY'
        ELSE 'PENDING'
    END,
    se.embedding_text_hash,
    now(),
    se.generated_at
FROM skills s
LEFT JOIN skill_embeddings se
  ON se.skill_id = s.skill_id
 AND se.embedding_model = 'sentence-transformers/all-MiniLM-L6-v2'
ON CONFLICT (skill_id) DO NOTHING;

-- 5. Candidate entity quarantine columns
ALTER TABLE candidate_entities
    ADD COLUMN IF NOT EXISTS is_quarantined BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS quarantine_reason TEXT;
CREATE INDEX IF NOT EXISTS ix_candidate_entities_is_quarantined ON candidate_entities (is_quarantined);

-- 6. Alias CHECK and UNIQUE constraints
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_skill_alias_verification_status') THEN
        ALTER TABLE skill_aliases ADD CONSTRAINT check_valid_skill_alias_verification_status
            CHECK (verification_status IN ('VERIFIED', 'UNVERIFIED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_role_alias_verification_status') THEN
        ALTER TABLE role_aliases ADD CONSTRAINT check_valid_role_alias_verification_status
            CHECK (verification_status IN ('VERIFIED', 'UNVERIFIED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_skill_aliases_entity_norm') THEN
        ALTER TABLE skill_aliases ADD CONSTRAINT uq_skill_aliases_entity_norm
            UNIQUE (skill_id, normalized_alias);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_role_aliases_entity_norm') THEN
        ALTER TABLE role_aliases ADD CONSTRAINT uq_role_aliases_entity_norm
            UNIQUE (role_id, normalized_alias);
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_skill_aliases_verified_norm
    ON skill_aliases (normalized_alias) WHERE verification_status = 'VERIFIED';
CREATE UNIQUE INDEX IF NOT EXISTS uq_role_aliases_verified_norm
    ON role_aliases (normalized_alias) WHERE verification_status = 'VERIFIED';

-- 7. External ID uniqueness constraints
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_skill_ext_id_source') THEN
        ALTER TABLE skill_external_ids ADD CONSTRAINT uq_skill_ext_id_source
            UNIQUE (source_id, external_identifier);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_role_ext_id_source') THEN
        ALTER TABLE role_external_ids ADD CONSTRAINT uq_role_ext_id_source
            UNIQUE (source_id, external_identifier);
    END IF;
END $$;

-- 8. Candidate relationship assessment_outcome, reviewed_by UUID parity, and CHECK constraints
ALTER TABLE candidate_skill_relationships
    ADD COLUMN IF NOT EXISTS assessment_outcome VARCHAR(50);

DO $$
DECLARE
    col_type TEXT;
BEGIN
    SELECT data_type INTO col_type
    FROM information_schema.columns
    WHERE table_schema = current_schema()
      AND table_name = 'candidate_skill_relationships'
      AND column_name = 'reviewed_by';

    IF col_type IS NOT NULL AND col_type <> 'uuid' THEN
        ALTER TABLE candidate_skill_relationships
            ALTER COLUMN reviewed_by TYPE UUID USING NULLIF(TRIM(reviewed_by), '')::UUID;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_candidate_no_self_reference') THEN
        ALTER TABLE candidate_skill_relationships ADD CONSTRAINT check_candidate_no_self_reference
            CHECK (source_skill_id <> target_skill_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_candidate_relationship_type') THEN
        ALTER TABLE candidate_skill_relationships ADD CONSTRAINT check_valid_candidate_relationship_type
            CHECK (proposed_relationship_type IN ('EQUIVALENT_TO', 'BROADER_THAN', 'NARROWER_THAN', 'PART_OF', 'PREREQUISITE_OF', 'RELATED_TO'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_review_status') THEN
        ALTER TABLE candidate_skill_relationships ADD CONSTRAINT check_valid_review_status
            CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED', 'ASSESSED'));
    ELSE
        ALTER TABLE candidate_skill_relationships DROP CONSTRAINT check_valid_review_status;
        ALTER TABLE candidate_skill_relationships ADD CONSTRAINT check_valid_review_status
            CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED', 'ASSESSED'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'check_valid_candidate_assessment_outcome') THEN
        ALTER TABLE candidate_skill_relationships ADD CONSTRAINT check_valid_candidate_assessment_outcome
            CHECK (assessment_outcome IN ('RELATED_TO', 'NO_RELATION', 'INSUFFICIENT_EVIDENCE') OR assessment_outcome IS NULL);
    END IF;
END $$;

-- 9. Reconcile FK cascade behaviors with ORM definitions
ALTER TABLE skill_domains
    DROP CONSTRAINT IF EXISTS fk_skill_domains_skill_id,
    ADD CONSTRAINT fk_skill_domains_skill_id FOREIGN KEY (skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_skill_domains_domain_id,
    ADD CONSTRAINT fk_skill_domains_domain_id FOREIGN KEY (domain_id) REFERENCES domains(domain_id) ON DELETE CASCADE;

ALTER TABLE skill_external_ids
    DROP CONSTRAINT IF EXISTS fk_skill_external_ids_skill_id,
    ADD CONSTRAINT fk_skill_external_ids_skill_id FOREIGN KEY (skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_skill_external_ids_source_id,
    ADD CONSTRAINT fk_skill_external_ids_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE CASCADE;

ALTER TABLE role_external_ids
    DROP CONSTRAINT IF EXISTS fk_role_external_ids_role_id,
    ADD CONSTRAINT fk_role_external_ids_role_id FOREIGN KEY (role_id) REFERENCES roles(role_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_role_external_ids_source_id,
    ADD CONSTRAINT fk_role_external_ids_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE CASCADE;

ALTER TABLE skill_aliases
    DROP CONSTRAINT IF EXISTS fk_skill_aliases_skill_id,
    ADD CONSTRAINT fk_skill_aliases_skill_id FOREIGN KEY (skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_skill_aliases_source_id,
    ADD CONSTRAINT fk_skill_aliases_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE SET NULL;

ALTER TABLE role_aliases
    DROP CONSTRAINT IF EXISTS fk_role_aliases_role_id,
    ADD CONSTRAINT fk_role_aliases_role_id FOREIGN KEY (role_id) REFERENCES roles(role_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_role_aliases_source_id,
    ADD CONSTRAINT fk_role_aliases_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE SET NULL;

ALTER TABLE skill_relationships
    DROP CONSTRAINT IF EXISTS fk_skill_relationships_source_skill_id,
    ADD CONSTRAINT fk_skill_relationships_source_skill_id FOREIGN KEY (source_skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_skill_relationships_target_skill_id,
    ADD CONSTRAINT fk_skill_relationships_target_skill_id FOREIGN KEY (target_skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_skill_relationships_source_id,
    ADD CONSTRAINT fk_skill_relationships_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE SET NULL;

ALTER TABLE candidate_skill_relationships
    DROP CONSTRAINT IF EXISTS fk_candidate_skill_relationships_source_skill_id,
    ADD CONSTRAINT fk_candidate_skill_relationships_source_skill_id FOREIGN KEY (source_skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_candidate_skill_relationships_target_skill_id,
    ADD CONSTRAINT fk_candidate_skill_relationships_target_skill_id FOREIGN KEY (target_skill_id) REFERENCES skills(skill_id) ON DELETE CASCADE,
    DROP CONSTRAINT IF EXISTS fk_candidate_skill_relationships_source_id,
    ADD CONSTRAINT fk_candidate_skill_relationships_source_id FOREIGN KEY (source_id) REFERENCES knowledge_sources(source_id) ON DELETE SET NULL,
    DROP CONSTRAINT IF EXISTS fk_candidate_skill_relationships_canonical_relationship_id,
    ADD CONSTRAINT fk_candidate_skill_relationships_canonical_relationship_id FOREIGN KEY (canonical_relationship_id) REFERENCES skill_relationships(relationship_id) ON DELETE SET NULL;

-- 10. Read-only grants for C03 readiness service if present
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'readiness_svc') THEN
        GRANT SELECT ON role_merge_mappings, skill_merge_mappings, skill_embedding_status TO readiness_svc;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        ALTER TABLE role_merge_mappings OWNER TO ssks_svc;
        ALTER TABLE skill_merge_mappings OWNER TO ssks_svc;
        ALTER TABLE skill_embedding_status OWNER TO ssks_svc;
        ALTER SEQUENCE seq_skill_id OWNER TO ssks_svc;
        ALTER SEQUENCE seq_role_id OWNER TO ssks_svc;
        GRANT SELECT, INSERT, UPDATE, DELETE ON role_merge_mappings, skill_merge_mappings, skill_embedding_status TO ssks_svc;
        GRANT USAGE, SELECT, UPDATE ON SEQUENCE seq_skill_id, seq_role_id TO ssks_svc;
    END IF;
END $$;

COMMIT;
