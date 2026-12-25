-- Improvement plan keys (learning service). Run by the service at startup (app/main.py) and, for the shared
-- Neon database, by infrastructure/neon/migrations/2026-12-25-c04-plan-keys.sql. Safe to run again.
-- Tables are unqualified: the caller's search_path picks the schema (learning on Neon, public locally).

-- 1. One plan per student and analysis. Older databases may hold duplicates from requests that raced:
--    keep the newest (the one the API already returned), move any queries onto it, delete the rest.
WITH ranked AS (
    SELECT id, first_value(id) OVER w AS keep, row_number() OVER w AS n
    FROM student_learning_sessions WHERE analysis_id IS NOT NULL
    WINDOW w AS (PARTITION BY student_id, analysis_id ORDER BY created_at DESC NULLS LAST, id))
UPDATE student_learning_queries q SET session_id = r.keep FROM ranked r WHERE q.session_id = r.id AND r.n > 1;
WITH ranked AS (
    SELECT id, row_number() OVER (PARTITION BY student_id, analysis_id ORDER BY created_at DESC NULLS LAST, id) AS n
    FROM student_learning_sessions WHERE analysis_id IS NOT NULL)
DELETE FROM student_learning_sessions s USING ranked r WHERE s.id = r.id AND r.n > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_learning_session_plan
    ON student_learning_sessions (student_id, analysis_id) WHERE analysis_id IS NOT NULL;

-- 2. Progress per plan: a plan's skill rows are keyed by student, analysis and skill; general learning keeps
--    its student, topic and role key, for rows outside any plan only.
WITH ranked AS (
    SELECT id, row_number() OVER (PARTITION BY student_id, analysis_id, skill_id
                                  ORDER BY last_studied_at DESC NULLS LAST, id) AS n
    FROM student_topic_progress WHERE analysis_id IS NOT NULL AND skill_id IS NOT NULL)
DELETE FROM student_topic_progress p USING ranked r WHERE p.id = r.id AND r.n > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_topic_progress_plan_skill
    ON student_topic_progress (student_id, analysis_id, skill_id) WHERE analysis_id IS NOT NULL;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname = current_schema() AND indexname = 'idx_student_topic_unique'
               AND indexdef NOT LIKE '%WHERE%') THEN
        DROP INDEX idx_student_topic_unique;
    END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS idx_student_topic_unique
    ON student_topic_progress (student_id, topic, target_role) WHERE analysis_id IS NULL;
