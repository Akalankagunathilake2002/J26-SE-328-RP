-- Migration: 004_candidate_entity_pipeline_phase2.sql
-- Description: Extend candidate_entities with Phase 2 pipeline columns, constraints, indexes,
--              and create candidate_entity_submissions provenance table.
-- Target schema: ssks (ensure search_path is set to ssks, public before running).

BEGIN;

ALTER TABLE candidate_entities
    ADD COLUMN IF NOT EXISTS proposed_domain_ids JSONB,
    ADD COLUMN IF NOT EXISTS submission_context TEXT,
    ADD COLUMN IF NOT EXISTS normalization_context JSONB,
    ADD COLUMN IF NOT EXISTS resolution_outcome VARCHAR(50),
    ADD COLUMN IF NOT EXISTS resolved_name VARCHAR(255),
    ADD COLUMN IF NOT EXISTS created_alias_id UUID,
    ADD COLUMN IF NOT EXISTS submission_count INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS submitted_by UUID,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP;

UPDATE candidate_entities
SET updated_at = COALESCE(reviewed_at, created_at, CURRENT_TIMESTAMP)
WHERE updated_at IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_valid_candidate_entity_type'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_valid_candidate_entity_type
            CHECK (entity_type IN ('SKILL', 'ROLE'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_valid_candidate_review_status'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_valid_candidate_review_status
            CHECK (review_status IN ('PENDING', 'APPROVED', 'REJECTED'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_valid_proposed_skill_type'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_valid_proposed_skill_type
            CHECK (
                proposed_skill_type IN (
                    'PROGRAMMING_LANGUAGE',
                    'PROGRAMMING_SKILL',
                    'PROGRAMMING_PARADIGM',
                    'SOFTWARE_OR_TOOL',
                    'KNOWLEDGE',
                    'OTHER_SKILL'
                ) OR proposed_skill_type IS NULL
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_valid_proposed_skill_nature'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_valid_proposed_skill_nature
            CHECK (
                proposed_skill_nature IN ('TECHNICAL', 'BEHAVIOURAL', 'OTHER')
                OR proposed_skill_nature IS NULL
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_candidate_role_no_skill_fields'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_candidate_role_no_skill_fields
            CHECK (
                (entity_type = 'SKILL')
                OR (proposed_skill_type IS NULL AND proposed_skill_nature IS NULL)
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_valid_candidate_resolution_outcome'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_valid_candidate_resolution_outcome
            CHECK (
                resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING', 'REJECTED')
                OR resolution_outcome IS NULL
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'check_candidate_submission_count_positive'
          AND conrelid = 'candidate_entities'::regclass
    ) THEN
        ALTER TABLE candidate_entities
            ADD CONSTRAINT check_candidate_submission_count_positive
            CHECK (submission_count >= 1);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_candidate_entities_normalized_name
    ON candidate_entities (normalized_name);

CREATE INDEX IF NOT EXISTS ix_candidate_entities_review_status
    ON candidate_entities (review_status);

CREATE INDEX IF NOT EXISTS ix_candidate_entities_source_component
    ON candidate_entities (source_component);

CREATE UNIQUE INDEX IF NOT EXISTS uq_candidate_entities_pending_type_norm
    ON candidate_entities (entity_type, normalized_name)
    WHERE review_status = 'PENDING';

CREATE TABLE IF NOT EXISTS candidate_entity_submissions (
    submission_id UUID PRIMARY KEY,
    candidate_entity_id UUID NOT NULL REFERENCES candidate_entities (candidate_entity_id) ON DELETE CASCADE,
    source_component VARCHAR(50) NOT NULL,
    source_reference VARCHAR(255),
    submission_context TEXT,
    normalization_context JSONB,
    submission_method VARCHAR(30) NOT NULL DEFAULT 'SERVICE',
    confidence_score DOUBLE PRECISION,
    model_name VARCHAR(150),
    evidence_reference VARCHAR(500),
    submitted_by UUID,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_valid_submission_method
        CHECK (submission_method IN ('MANUAL', 'SERVICE', 'LLM_PROPOSAL')),
    CONSTRAINT check_valid_submission_confidence_score
        CHECK (confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0))
);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_submissions_candidate_entity_id
    ON candidate_entity_submissions (candidate_entity_id);

CREATE INDEX IF NOT EXISTS ix_candidate_entity_submissions_source_component
    ON candidate_entity_submissions (source_component);

COMMIT;
