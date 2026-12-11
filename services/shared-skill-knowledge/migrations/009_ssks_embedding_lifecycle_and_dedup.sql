-- Migration 009: SSKS embedding lifecycle hardening, worker queue fields, model revision tracking,
-- and candidate relationship deduplication/traceability.
-- Target schema: ssks (sets LOCAL search_path so direct and PgBouncer -pooler endpoints behave identically).

BEGIN;
SET LOCAL search_path TO ssks, public;

-- 1. Add model_revision to skill_embeddings
ALTER TABLE skill_embeddings
    ADD COLUMN IF NOT EXISTS model_revision VARCHAR(64) NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41';

-- 2. Preflight check before aligning skill_embedding_status PK to (skill_id, embedding_model)
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM skill_embedding_status
        GROUP BY skill_id, embedding_model
        HAVING count(*) > 1
    ) THEN
        RAISE EXCEPTION 'Cannot align skill_embedding_status PK: duplicate (skill_id, embedding_model) rows exist';
    END IF;
END $$;

-- 3. Align skill_embedding_status PK to (skill_id, embedding_model), add FAILED status, and worker queue fields
ALTER TABLE skill_embedding_status
    ADD COLUMN IF NOT EXISTS model_revision VARCHAR(64) NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41',
    ADD COLUMN IF NOT EXISTS retry_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS locked_until TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS locked_by VARCHAR(100);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'pk_skill_embedding_status') THEN
        ALTER TABLE skill_embedding_status DROP CONSTRAINT pk_skill_embedding_status;
    ELSIF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'skill_embedding_status_pkey') THEN
        ALTER TABLE skill_embedding_status DROP CONSTRAINT skill_embedding_status_pkey;
    END IF;
    ALTER TABLE skill_embedding_status
        ADD CONSTRAINT pk_skill_embedding_status PRIMARY KEY (skill_id, embedding_model);
END $$;

ALTER TABLE skill_embedding_status
    DROP CONSTRAINT IF EXISTS chk_skill_embedding_sync_status,
    ADD CONSTRAINT chk_skill_embedding_sync_status
        CHECK (sync_status IN ('PENDING', 'STALE', 'READY', 'FAILED', 'NOT_REQUIRED')),
    DROP CONSTRAINT IF EXISTS chk_skill_embedding_retry_count,
    ADD CONSTRAINT chk_skill_embedding_retry_count
        CHECK (retry_count >= 0);

CREATE INDEX IF NOT EXISTS idx_skill_embedding_status_due
    ON skill_embedding_status (next_retry_at, requested_at)
    WHERE sync_status IN ('PENDING', 'STALE');

-- 4. Backfill skill_embedding_status consistency from skill_embeddings and skills
UPDATE skill_embedding_status AS st
SET expected_text_hash = se.embedding_text_hash,
    model_revision = se.model_revision,
    synced_at = COALESCE(st.synced_at, se.generated_at)
FROM skill_embeddings AS se
WHERE se.skill_id = st.skill_id
  AND se.embedding_model = st.embedding_model
  AND st.expected_text_hash IS NULL;

UPDATE skill_embedding_status AS st
SET sync_status = 'PENDING',
    synced_at = NULL,
    requested_at = now()
FROM skills AS s
WHERE s.skill_id = st.skill_id
  AND s.status = 'ACTIVE'
  AND st.sync_status = 'READY'
  AND NOT EXISTS (
      SELECT 1
      FROM skill_embeddings AS se
      WHERE se.skill_id = st.skill_id
        AND se.embedding_model = st.embedding_model
  );

INSERT INTO skill_embedding_status (
    skill_id,
    embedding_model,
    model_revision,
    sync_status,
    expected_text_hash,
    requested_at,
    synced_at
)
SELECT
    s.skill_id,
    COALESCE(se.embedding_model, 'sentence-transformers/all-MiniLM-L6-v2'),
    COALESCE(se.model_revision, '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'),
    CASE
        WHEN s.status = 'RETIRED' THEN 'NOT_REQUIRED'
        WHEN se.skill_id IS NOT NULL THEN 'READY'
        ELSE 'PENDING'
    END,
    se.embedding_text_hash,
    now(),
    se.generated_at
FROM skills AS s
LEFT JOIN skill_embeddings AS se
  ON se.skill_id = s.skill_id
 AND se.embedding_model = 'sentence-transformers/all-MiniLM-L6-v2'
ON CONFLICT (skill_id, embedding_model) DO NOTHING;

-- 5. Candidate skill relationship traceability and PENDING concurrency-safe deduplication
ALTER TABLE candidate_skill_relationships
    ADD COLUMN IF NOT EXISTS source_component VARCHAR(50),
    ADD COLUMN IF NOT EXISTS source_reference VARCHAR(255);

CREATE INDEX IF NOT EXISTS ix_candidate_skill_relationships_source_ref
    ON candidate_skill_relationships (source_reference)
    WHERE source_reference IS NOT NULL;

-- Remove duplicate PENDING symmetric rows (keeping oldest) before creating unique partial index
WITH ranked_sym AS (
    SELECT
        candidate_relationship_id,
        ROW_NUMBER() OVER (
            PARTITION BY
                LEAST(source_skill_id, target_skill_id),
                GREATEST(source_skill_id, target_skill_id),
                proposed_relationship_type
            ORDER BY created_at ASC, candidate_relationship_id ASC
        ) AS rn
    FROM candidate_skill_relationships
    WHERE review_status = 'PENDING'
      AND proposed_relationship_type IN ('RELATED_TO', 'EQUIVALENT_TO')
)
DELETE FROM candidate_skill_relationships
WHERE candidate_relationship_id IN (SELECT candidate_relationship_id FROM ranked_sym WHERE rn > 1);

WITH ranked_dir AS (
    SELECT
        candidate_relationship_id,
        ROW_NUMBER() OVER (
            PARTITION BY source_skill_id, target_skill_id, proposed_relationship_type
            ORDER BY created_at ASC, candidate_relationship_id ASC
        ) AS rn
    FROM candidate_skill_relationships
    WHERE review_status = 'PENDING'
      AND proposed_relationship_type NOT IN ('RELATED_TO', 'EQUIVALENT_TO')
)
DELETE FROM candidate_skill_relationships
WHERE candidate_relationship_id IN (SELECT candidate_relationship_id FROM ranked_dir WHERE rn > 1);

CREATE UNIQUE INDEX IF NOT EXISTS uq_cand_rel_pending_symmetric
    ON candidate_skill_relationships (
        LEAST(source_skill_id, target_skill_id),
        GREATEST(source_skill_id, target_skill_id),
        proposed_relationship_type
    )
    WHERE review_status = 'PENDING'
      AND proposed_relationship_type IN ('RELATED_TO', 'EQUIVALENT_TO');

CREATE UNIQUE INDEX IF NOT EXISTS uq_cand_rel_pending_directional
    ON candidate_skill_relationships (
        source_skill_id,
        target_skill_id,
        proposed_relationship_type
    )
    WHERE review_status = 'PENDING'
      AND proposed_relationship_type NOT IN ('RELATED_TO', 'EQUIVALENT_TO');

-- 6. Preserve role grants
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'readiness_svc') THEN
        GRANT SELECT ON skill_embeddings, skill_embedding_status TO readiness_svc;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ssks_svc') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON skill_embeddings, skill_embedding_status, candidate_skill_relationships TO ssks_svc;
    END IF;
END $$;

COMMIT;
