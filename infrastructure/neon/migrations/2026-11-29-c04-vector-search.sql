-- C04 vector search and indexes (29 Nov 2026): the learning and interview embeddings get a fixed size,
-- vector(384) (the fine-tuned bge-small embedder), so pgvector can build the HNSW index that semantic search
-- uses, and the indexes the services' models declare are added (lookups by student, the unique keys for topic
-- progress and the lesson cache). Owner: C04 (learning_svc, interview_svc). No data changes.
--
-- setup.sql runs this file. To add it to a database made before 29 Nov 2026, run it as the Neon owner:
--   psql "$NEON_OWNER_URL" -X -f infrastructure/neon/migrations/2026-11-29-c04-vector-search.sql
-- Safe to run again: the type change is a no-op once applied, and the indexes are IF NOT EXISTS.

\set ON_ERROR_STOP on
SET ROLE learning_svc;
ALTER TABLE learning.learning_chunks ALTER COLUMN embedding TYPE vector(384);
CREATE UNIQUE INDEX IF NOT EXISTS idx_edu_lesson_cache_key ON learning.edu_lesson_cache (target_role, topic, level);
CREATE INDEX IF NOT EXISTS ix_edu_mastery_student_id ON learning.edu_mastery (student_id);
CREATE INDEX IF NOT EXISTS ix_edu_review_items_student_id ON learning.edu_review_items (student_id);
CREATE INDEX IF NOT EXISTS idx_learning_docs_role_topic ON learning.learning_documents (target_role, topic);
CREATE INDEX IF NOT EXISTS ix_student_learning_sessions_student_id ON learning.student_learning_sessions (student_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_student_topic_unique ON learning.student_topic_progress (student_id, topic, target_role);
CREATE INDEX IF NOT EXISTS idx_learning_chunks_hnsw ON learning.learning_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS ix_student_learning_queries_student_id ON learning.student_learning_queries (student_id);
RESET ROLE;

SET ROLE interview_svc;
ALTER TABLE interview.interview_chunks ALTER COLUMN embedding TYPE vector(384);
CREATE INDEX IF NOT EXISTS idx_interview_docs_role_diff ON interview.interview_documents (role, difficulty);
CREATE INDEX IF NOT EXISTS ix_interview_documents_role ON interview.interview_documents (role);
CREATE INDEX IF NOT EXISTS ix_interview_sessions_student_id ON interview.interview_sessions (student_id);
CREATE INDEX IF NOT EXISTS idx_interview_chunks_hnsw ON interview.interview_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
RESET ROLE;
