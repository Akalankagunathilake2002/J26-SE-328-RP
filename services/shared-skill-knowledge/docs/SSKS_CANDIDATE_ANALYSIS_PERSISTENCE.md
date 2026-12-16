# SSKS Candidate Entity Analysis Persistence (Phase 2)

## Purpose of `candidate_entity_analyses`

`candidate_entity_analyses` stores advisory AI classification recommendations (`MAP_EXISTING`, `NEW_ENTITY`, `REJECT`, `NEEDS_REVIEW`) for unresolved `candidate_entities` records. It is strictly separated from `candidate_entities`, canonical `skills`/`roles`, aliases, and relationships.

## Relationship with `candidate_entities`

- `candidate_entity_id` references `candidate_entities.candidate_entity_id` with `ON DELETE RESTRICT`.
- Unlike `candidate_entity_submissions` (which uses `ON DELETE CASCADE` for submission provenance), `RESTRICT` prevents accidental hard-deletion of candidate rows that carry AI audit history. Normal candidate lifecycle transitions (`PENDING` -> `APPROVED` / `REJECTED`, or `is_quarantined = true`) never delete rows.
- `suggested_canonical_id` is stored without a polymorphic foreign key; the application service validates that any suggested `SK-*` or `RL-*` ID refers to an active canonical entity of the matching `entity_type`.

## Analysis History & Idempotency

- Each analysis run inserts a row with `analysis_status = 'PENDING'` (a partial unique index `uq_candidate_entity_analyses_pending` prevents concurrent duplicate `PENDING` runs for the same candidate).
- Transitions from `PENDING` to `COMPLETED` or `FAILED` use conditional updates (`WHERE analysis_id = :id AND analysis_status = 'PENDING'`), ensuring failures never overwrite earlier completed analyses.
- `content_hash` is a SHA-256 digest of the candidate's analysis-relevant fields (`entity_type`, `submitted_name`, `description`, `proposed_skill_type`, `proposed_skill_nature`, `proposed_domain_ids`, `submission_context`), excluding mutable review metadata.
- `find_reusable_completed(candidate_entity_id, content_hash, prompt_version)` allows later phases to skip redundant LLM calls when neither candidate content nor prompt version has changed, while failed attempts never block retries.

## AI Recommendations vs. Human Review Decisions

- AI recommendations (`recommended_outcome`) are **advisory only**.
- Creating, completing, or failing rows in `candidate_entity_analyses` never modifies `candidate_entities.review_status`, `candidate_entities.resolution_outcome`, canonical entities, aliases, or skill relationships.
- Human administrator approval via `PATCH /ssks/candidates/entities/{id}/review` remains mandatory.

## Migration & Test Coverage

- SSKS uses numbered SQL migrations rather than Alembic; `migrations/011_candidate_entity_analyses.sql` (and `011_candidate_entity_analyses_down.sql`) defines the PostgreSQL DDL for schema `ssks` and has **not** been applied to the shared Neon database.
- Persistence, constraint, repository, and governance-isolation tests run against isolated temporary SQLite in `tests/test_candidate_entity_analyses_persistence.py`.
