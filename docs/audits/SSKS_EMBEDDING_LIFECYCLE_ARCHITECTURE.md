# SSKS Embedding Lifecycle & C03 Discovery Hardening — Stage 1 Architecture & Contract Design

**Workstream:** SSKS Embedding Lifecycle & C03 Candidate Discovery Hardening  
**Stage:** 1.1 — Architecture Investigation, Design & Review Corrections  
**Status:** Ready for Final Approval before Stage 2 Implementation  
**Date:** 2026-12-11  

---

## 1. Verified Current-State Findings

### 1.1 Repository & Branch Verification
- **Active branch:** `Salma-Readiness-engine/ssks-embedding-discovery-hardening`
- **Working tree:** Clean (`nothing to commit, working tree clean`)
- **Latest commit:** `4bdc8e0 Merge pull request #106 from Akalankagunathilake2002/Salma-SSKS/ssks-knowledge-quality` (preceded by `e8776e9 fix(ssks): align migration ownership and service grants`, `1123157`, `a63414b`).
- **Changes since previous audit:** None — the repository is at the exact commit state inspected in the prior embedding lifecycle audit.

### 1.2 Verified SSKS & C03 Behaviour
1. **No automated embedding generation exists in SSKS:**
   - `services/shared-skill-knowledge/requirements.txt` contains no `sentence-transformers` or ML runtime dependency.
   - `services/shared-skill-knowledge/app/main.py` registers no background worker, startup hook, or scheduler.
   - `CoreService.create_skill` (`services/shared-skill-knowledge/app/services/core.py`) calls `SkillRepository.create` (`services/shared-skill-knowledge/app/repositories/core.py`), which inserts `SkillEmbeddingStatus(sync_status="PENDING")` (or `"NOT_REQUIRED"` if created `"RETIRED"`) without generating a vector.
   - `CandidateService.review_candidate` (`services/shared-skill-knowledge/app/services/candidates.py`) with `action="APPROVE_NEW"` calls `SkillRepository.stage_create`, which also inserts `SkillEmbeddingStatus(sync_status="PENDING")` without generating a vector.
2. **Skill updates mark `STALE` without invalidating vectors or updating `expected_text_hash`:**
   - `SkillRepository.update` (`services/shared-skill-knowledge/app/repositories/core.py`) checks `text_changed` on `preferred_name` and `description`. When true, it sets `SkillEmbeddingStatus.sync_status = "STALE"` and `requested_at = now()`, but leaves the stale vector intact in `ssks.skill_embeddings`, leaves `expected_text_hash` stale/unset, and does not clear `last_error`.
   - `SkillRepository.retire` sets `Skill.status = "RETIRED"` and `SkillEmbeddingStatus.sync_status = "NOT_REQUIRED"`, leaving any existing `ssks.skill_embeddings` row in place.
3. **Batch script & manual upsert are the only vector writers:**
   - `services/shared-skill-knowledge/scripts/migration/generate_skill_embeddings.py` (`generate_embeddings_into_neon`) is a manual CLI script that loads `sentence-transformers/all-MiniLM-L6-v2` (revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`) and upserts `ssks.skill_embeddings` + `ssks.skill_embedding_status` for `ACTIVE` skills.
   - `PUT /ssks/embeddings/skills/{skill_id}` (`services/shared-skill-knowledge/app/api/routers/embeddings.py` -> `EmbeddingService.upsert_skill_embedding`) accepts precomputed 384-dim vectors from an admin caller and rejects non-`ACTIVE` skills with HTTP `409`.
4. **C03 reads live Neon `ssks.skill_embeddings` but ignores readiness/staleness:**
   - `SSKSRepository.get_skill_embeddings` (`services/readiness-engine/app/repositories/ssks_repo.py`) joins `ssks.skill_embeddings` with `ssks.skills` filtering `skills.status == "ACTIVE"` and `embedding_model == model_id`. It does **not** join `ssks.skill_embedding_status` or verify `embedding_text_hash`.
   - `CandidateDiscoveryService.run_candidate_discovery` (`services/readiness-engine/app/services/candidate_discovery_service.py`) silently skips pairs when either skill lacks an embedding (`embedding_map.get(sid) is None`), without recording missing/stale counts in `readiness.candidate_discovery_runs`.
   - Legacy `CachedSkillEmbedding` (`services/readiness-engine/app/models/cache.py`) is isolated in `_LegacyCacheBase` and unused by C03 runtime code (though the obsolete script `services/readiness-engine/scripts/generate_embeddings.py` still exists on disk).
5. **Infrastructure constraints (`infrastructure/docker-compose.yml`, `infrastructure/docker-compose.neon.yml`):**
   - There is **no Redis, RabbitMQ, Celery, or message broker** in the stack.
   - All services share Neon PostgreSQL (`skillaro`), with `shared-skill-knowledge` connecting as `ssks_svc` (`DB_SCHEMA=ssks`) and `readiness-engine` connecting as `readiness_svc` (`DB_SCHEMA=readiness`, granted `SELECT` on `ssks.skills`, `ssks.skill_embeddings`, and `ssks.skill_embedding_status` in `infrastructure/neon/setup.sql`).

---

## 2. Embedding Input Contract

The canonical embedding input contract is standardized to match the existing C03/SSKS batch specification in `services/shared-skill-knowledge/scripts/migration/common.py` (`construct_embedding_text` and `compute_text_hash`):

```python
def construct_embedding_text(preferred_name: str, description: str | None) -> str:
    clean_name = (preferred_name or "").strip()
    clean_desc = (description or "").strip()
    if clean_desc:
        return f"{clean_name}. {clean_desc}"
    return clean_name

def compute_text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
```

### Contract Rules
1. **Descriptions are optional:** `SkillCreate.description` (`services/shared-skill-knowledge/app/schemas/core.py`) and `ssks.skills.description` are nullable.
2. **Empty/whitespace/null descriptions:** Stripped to `""`; input text is `clean_name` with no trailing `". "`.
3. **Whitespace & normalization:**
   - Leading/trailing whitespace on `preferred_name` and `description` is stripped (so outer whitespace changes do not alter the hash).
   - Internal whitespace, casing, punctuation, and Unicode characters are preserved verbatim (not passed through `normalize_name` casefolding), because transformer tokenizers use casing and technical symbols (e.g., `C#`, `Node.js`, `SQL`) for semantic precision.
   - Any non-trivial edit to `preferred_name` or `description` alters the SHA-256 `embedding_text_hash` and invalidates the current embedding.
4. **Aliases, domains, `skill_type`, `skill_nature`:** Excluded from canonical skill embedding input.
   - **Justification:** Aliases are resolved lexically/fuzzily by SSKS `NormalizationService` and C03 `matching.py`. Embedding aliases into the canonical vector would couple alias curation to vector regeneration and risk diluting semantic similarity with noisy/unverified alias strings. `skill_type`, `skill_nature`, and `domains` are taxonomic filters, not semantic definitions, and are not needed for `RELATED_TO` candidate pair scoring. Aliases will remain outside the canonical skill embedding contract.

---

## 3. Field-to-Invalidation Matrix

| Skill / Related Field | Source Table / Endpoint | Contributes to Embedding Text? | Triggers Invalidation (`STALE`)? | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `preferred_name` | `ssks.skills` (`PATCH /ssks/skills/{id}`) | **Yes** | **Yes** (if trimmed text changes) | Updates `expected_text_hash`; worker regenerates vector |
| `description` | `ssks.skills` (`PATCH /ssks/skills/{id}`) | **Yes** (when non-empty after `.strip()`) | **Yes** (if trimmed text changes) | Transitioning `None`/`""` ↔ non-empty also changes hash |
| `status` (`ACTIVE` → `RETIRED`) | `ssks.skills` (`POST .../retire` or `PATCH`) | No | Marks `NOT_REQUIRED` | Excluded from C03; not queued for generation |
| `status` (`INACTIVE` → `ACTIVE`) | `ssks.skills` (`PATCH /ssks/skills/{id}`) | No | **Conditional** | If `sync_status` is `PENDING`/`STALE` or no valid vector exists for `expected_text_hash`, queue/retain `PENDING`/`STALE`; if already `READY` with matching hash, no-op |
| `status` (`ACTIVE` → `INACTIVE`) | `ssks.skills` (`PATCH /ssks/skills/{id}`) | No | No (or `NOT_REQUIRED` until reactivated) | Excluded from C03 by `skills.status = 'ACTIVE'` |
| `skill_type` | `ssks.skills` | No | **No** | Taxonomic classification only |
| `skill_nature` | `ssks.skills` | No | **No** | Taxonomic classification only |
| `domain_ids` | `ssks.skill_domains` | No | **No** | Domain associations do not alter skill semantics |
| `skill_aliases` | `ssks.skill_aliases` | No | **No** | Handled by lexical/fuzzy normalization |
| `skill_relationships` | `ssks.skill_relationships` | No | **No** | Graph edges are downstream of skill definitions |

---

## 4. Embedding Lifecycle State Machine

### 4.1 States
Existing states (`PENDING`, `STALE`, `READY`, `NOT_REQUIRED`) are retained, with **one justified addition: `FAILED`** (representing retry-exhausted terminal failure).
- **Why `FAILED` is required:** Transient provider/network errors keep the row in `PENDING` or `STALE` with `retry_count > 0` and `next_retry_at` set. Once `retry_count >= max_retries`, transitioning to `FAILED` prevents infinite retry loops and makes permanently broken items directly queryable by admins without mixing them with healthy queued work.
- **Why `PROCESSING` is not added:** In-flight worker claims use `locked_until` + `locked_by` (`FOR UPDATE SKIP LOCKED`), so a worker crash automatically releases the claim upon lease expiry without leaving rows stranded in a `PROCESSING` state.

### 4.2 State Diagram

```mermaid
stateDiagram-v2
    [*] --> PENDING : Skill created ACTIVE / APPROVE_NEW
    [*] --> NOT_REQUIRED : Skill created RETIRED

    PENDING --> READY : Worker/Admin upsert (hash matches)
    PENDING --> PENDING : Transient error (retry_count < 5)
    PENDING --> FAILED : Retry exhausted (retry_count >= 5) or non-retryable error
    PENDING --> NOT_REQUIRED : Skill retired

    STALE --> READY : Worker/Admin upsert (hash & revision match)
    STALE --> STALE : Text updated again OR transient error (retry_count < 5)
    STALE --> FAILED : Retry exhausted (retry_count >= 5) or non-retryable error
    STALE --> NOT_REQUIRED : Skill retired

    READY --> STALE : preferred_name / description updated (hash changed)
    READY --> STALE : Model / revision upgraded
    READY --> PENDING : Admin DELETE embedding
    READY --> NOT_REQUIRED : Skill retired

    FAILED --> PENDING : Admin regenerate (no prior vector)
    FAILED --> STALE : Text updated OR Admin regenerate (prior vector exists)
    FAILED --> NOT_REQUIRED : Skill retired

    NOT_REQUIRED --> [*] : RETIRED is immutable
```

### 4.3 Explicit Transition Table

| Transition | Trigger | Prev State | New State | Database Changes | Consumable by C03? | Background Job Required? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **New canonical skill (`ACTIVE`/`INACTIVE`)** | `POST /ssks/skills/` | — | `PENDING` | Insert `skills`; insert `skill_embedding_status` (`sync_status='PENDING'`, `expected_text_hash`, `retry_count=0`) | **No** | **Yes** (if `ACTIVE`) |
| **Candidate `APPROVE_NEW`** | `PATCH /ssks/candidates/entities/{id}/review` | — | `PENDING` | Stage skill + domains + `skill_embedding_status` (`PENDING`, `expected_text_hash`) in same commit | **No** | **Yes** |
| **Skill text update** | `PATCH /ssks/skills/{id}` (`preferred_name` or `description` hash changed) | `READY` / `PENDING` / `STALE` / `FAILED` | `STALE` (or `PENDING` if no `skill_embeddings` row exists) | Update `skills`; update `skill_embedding_status` (`expected_text_hash=new_hash`, `retry_count=0`, `next_retry_at=NULL`, `last_error=NULL`, `requested_at=now()`) | **No** (old vector blocked by `sync_status != 'READY'` & hash mismatch) | **Yes** |
| **Non-text metadata update** | `PATCH /ssks/skills/{id}` (`skill_type`, `skill_nature`), aliases, domains | Any | Unchanged | Update metadata only | Unchanged | **No** |
| **Skill reactivation (`INACTIVE -> ACTIVE`)** | `PATCH /ssks/skills/{id}` | `PENDING` / `STALE` / `READY` | `PENDING` / `STALE` (if unready) or `READY` (if valid hash matches) | If `status_row` is `NOT_REQUIRED` or missing, set `PENDING` with `expected_text_hash` | Only if `READY` & hash matches | **Yes** unless `READY` |
| **Skill retirement** | `POST /ssks/skills/{id}/retire` or `PATCH` `status='RETIRED'` | Any | `NOT_REQUIRED` | Update `skills.status='RETIRED'`; update `skill_embedding_status` (`sync_status='NOT_REQUIRED'`, `next_retry_at=NULL`, `locked_until=NULL`) | **No** (`skills.status != 'ACTIVE'`) | **No** |
| **Generation success** | Worker finishes inference & CAS check passes | `PENDING` / `STALE` | `READY` | Upsert `ssks.skill_embeddings` + update `skill_embedding_status` (`sync_status='READY'`, `retry_count=0`, `last_error=NULL`, `locked_until=NULL`, `synced_at=now()`) | **Yes** | Completed |
| **Transient provider/DB failure** | Model timeout/error or DB transient error (`retry_count < 5`, where `max_retries = 5`) | `PENDING` / `STALE` | `PENDING` / `STALE` (unchanged) | Increment `retry_count` (`0→1→2→3→4→5`), set `next_retry_at = now() + backoff`, set `last_error`, clear `locked_until`/`locked_by` | **No** | **Yes** (scheduled at `next_retry_at`) |
| **Permanent failure / retry exhaustion** | Transient failure with `retry_count >= 5` (6th total attempt failed) OR non-retryable validation error | `PENDING` / `STALE` | `FAILED` | Set `sync_status='FAILED'`, keep `retry_count` (5 on exhaustion; unchanged on non-retryable), set `last_error`, `next_retry_at=NULL`, clear `locked_until`/`locked_by` | **No** | **No** (awaits admin/edit) |
| **Manual regeneration** | `POST /ssks/embeddings/skills/{id}/regenerate` | `FAILED` / `STALE` / `PENDING` / `READY` | `STALE` (if vector exists) or `PENDING` (if not) | Set `sync_status`, `retry_count=0`, `next_retry_at=NULL`, `last_error=NULL`, `requested_at=now()` | **No** until worker finishes | **Yes** |
| **Model / revision upgrade** | `SSKS_EMBEDDING_REVISION` or `SSKS_EMBEDDING_MODEL` change | `READY` / `PENDING` / `STALE` / `FAILED` | `STALE` or `PENDING` (see Section 6.3) | Update `model_revision=active_revision`, reset `retry_count=0`, `next_retry_at=NULL`, `last_error=NULL`, clear lease (`NOT_REQUIRED` untouched) | **No** until worker finishes | **Yes** |

---

## 5. Recommended Worker Architecture & Rationale

### Evaluation of Options Against Repository Infrastructure

| Criterion | A. FastAPI `BackgroundTasks` | B+D. Dedicated Worker + Persistent DB Queue (`skill_embedding_status`) | C. External Broker (Redis + Celery / RabbitMQ) |
| :--- | :--- | :--- | :--- |
| **Reliability after API restart** | **Poor** — in-memory tasks lost on restart | **High** — durable in Neon `ssks.skill_embedding_status` | High, but adds broker failure modes |
| **Retry handling** | Poor — lost on restart; blocks request worker thread | **High** — `retry_count` + `next_retry_at` persisted in DB | High |
| **Duplicate job prevention** | Poor — multiple rapid edits spawn redundant tasks | **High** — 1 row per `(skill_id, embedding_model)` coalesces edits | Requires external deduplication |
| **Concurrency control** | None across Uvicorn workers | **High** — PostgreSQL `FOR UPDATE SKIP LOCKED` + `locked_until` | Broker-managed |
| **Operational / Compose complexity** | Lowest | **Low** — reuses existing Neon PostgreSQL + 1 worker target in `shared-skill-knowledge` | **High** — adds Redis/RabbitMQ container, monitoring, new dependencies |
| **Memory footprint (SBERT model)** | Duplicated per Uvicorn worker | **Single model instance** in dedicated worker process | Separate worker container(s) |
| **Suitability for FYP scope** | Unsafe for production reliability | **Optimal** — zero new infra dependencies, production-grade durability | Unjustified infrastructure bloat |

### Recommendation: **Option B+D — Dedicated SSKS Worker Process Backed by `ssks.skill_embedding_status` in Neon**
1. **Zero new infrastructure:** `infrastructure/docker-compose.yml` has no Redis/RabbitMQ. Neon PostgreSQL is already the shared durable store.
2. **Transactional outbox guarantee:** API handlers (`create_skill`, `update_skill`, `review_candidate`) write `ssks.skills` and `ssks.skill_embedding_status` in the **same database transaction**, returning immediately without waiting for model inference.
3. **Pattern alignment:** Follows the exact Compose precedent established by `job-market-intelligence-engine` (`target: api` + `target: sync`) in `infrastructure/docker-compose.yml`—a second target `worker` in `services/shared-skill-knowledge/Dockerfile` running `python -m app.workers.embedding_worker`.
4. **Coalescing & crash safety:** Rapid edits to a skill update the single `skill_embedding_status` row's `expected_text_hash`; `FOR UPDATE SKIP LOCKED` + `locked_until` prevents duplicate work and self-heals after worker crashes.

---

## 6. Model & Version Strategy

### Current State
- Default model: `sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, unit-normalized (`normalize_embeddings=True`), pinned HuggingFace revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` in `common.py`.
- **Schema mismatch:** `ssks.skill_embeddings` is keyed by `(skill_id, embedding_model)` and stores **no `model_revision`**, whereas `ssks.skill_embedding_status` is keyed by `(skill_id)` only.

### Strategy
1. **Single active model at a time (FYP scope):** SSKS configures `SSKS_EMBEDDING_MODEL` (default `sentence-transformers/all-MiniLM-L6-v2`) and `SSKS_EMBEDDING_REVISION` (default `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`). Only one `(embedding_model, model_revision)` pair is active for generation and C03 discovery at any given time.
2. **Represent model revision explicitly:** Add `model_revision VARCHAR(64) NOT NULL` to both `ssks.skill_embeddings` and `ssks.skill_embedding_status`. Model name alone is insufficient if HuggingFace weights or tokenizer files change across revisions under the same repository ID.
3. **Strict revision consistency & complete state reconciliation:**
   - **DB & Consumption Rule:** C03's retrieval query MUST require `skill_embeddings.model_revision = skill_embedding_status.model_revision` alongside `sync_status = 'READY'` and `embedding_text_hash = expected_text_hash`.
   - **Revision Upgrade Behaviour (same `embedding_model`, new `SSKS_EMBEDDING_REVISION`):** On worker startup/reconciliation (and migration), all `skill_embedding_status` rows for the active `embedding_model` where `model_revision <> active_revision` are reconciled atomically across every state:
     - **`READY`:** Transition to `STALE`, set `model_revision = active_revision`, `retry_count = 0`, `next_retry_at = NULL`, `last_error = NULL`, `locked_until = NULL`, `locked_by = NULL`, `requested_at = now()`.
     - **`PENDING` / `STALE`:** Keep `sync_status` (`PENDING` or `STALE`), update `model_revision = active_revision`, reset `retry_count = 0`, `next_retry_at = NULL`, `last_error = NULL`, clear any active/expired lease (`locked_until = NULL`, `locked_by = NULL`), and set `requested_at = now()`. Any in-flight job from the prior revision will fail its CAS `st.model_revision == active_revision` check and be discarded.
     - **`FAILED`:** For `ACTIVE` skills, reset to `STALE` (if a `skill_embeddings` row exists for `embedding_model`) or `PENDING` (if none exists), set `model_revision = active_revision`, `retry_count = 0`, `next_retry_at = NULL`, `last_error = NULL`, `locked_until = NULL`, `locked_by = NULL`, `requested_at = now()`.
     - **`NOT_REQUIRED`:** Remain `NOT_REQUIRED` (never queued; `next_retry_at = NULL`, `locked_until = NULL`, `locked_by = NULL`).
   - **Different `embedding_model` Name vs. Revision Change:** A revision change under the same `embedding_model` reconciles existing `(skill_id, embedding_model)` rows in place, temporarily marking `ACTIVE` skills `STALE`/`PENDING` (excluded from C03) until regenerated. By contrast, changing `SSKS_EMBEDDING_MODEL` to a new model name inserts new `PENDING` rows under `(skill_id, new_model)` for `ACTIVE` skills (and `NOT_REQUIRED` for `RETIRED` skills), leaving existing `READY` rows for the old model intact until C03 switches `candidate_discovery_embedding_model`.
   - **Invariant:** No `ACTIVE` skill can remain stuck on an obsolete revision, and a revision mismatch can never be `READY` or consumed by C03.
4. **Align primary keys:** Key `ssks.skill_embedding_status` by `(skill_id, embedding_model)` (matching `ssks.skill_embeddings`). When upgrading to a different `embedding_model` name, new `PENDING` rows can be populated in parallel while existing `READY` rows for the old model remain intact until C03 switches its configured `candidate_discovery_embedding_model`.
5. **C03 model identification:** C03 reads `settings.candidate_discovery_embedding_model` (and optional `candidate_discovery_embedding_revision` if pinned) and filters `ssks.skill_embeddings` + `ssks.skill_embedding_status` accordingly.

---

## 7. Proposed Database Changes & Migration Outline

Prefer extending `ssks.skill_embeddings` and `ssks.skill_embedding_status` rather than adding a separate job table (1:1 status + queue state per `(skill_id, embedding_model)` avoids synchronization drift).

### 7.1 `ssks.skill_embeddings` Additions
- `model_revision VARCHAR(64) NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'`
- Existing PK `(skill_id, embedding_model)`, FK `skill_id -> ssks.skills(skill_id) ON DELETE CASCADE`, `CHECK (embedding_dimension = 384)`, `embedding vector(384) NOT NULL` remain unchanged.

### 7.2 `ssks.skill_embedding_status` Changes
- **Change PK** from `(skill_id)` to `(skill_id, embedding_model)` (keep FK `skill_id -> ssks.skills(skill_id) ON DELETE CASCADE`).
- **Update `CHECK` constraint** `chk_skill_embedding_sync_status`: `sync_status IN ('PENDING', 'STALE', 'READY', 'FAILED', 'NOT_REQUIRED')`.
- **Add columns:**
  - `model_revision VARCHAR(64) NOT NULL DEFAULT '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'`
  - `retry_count INTEGER NOT NULL DEFAULT 0 CHECK (retry_count >= 0)`
  - `next_retry_at TIMESTAMPTZ NULL`
  - `locked_until TIMESTAMPTZ NULL`
  - `locked_by VARCHAR(100) NULL`
- **Index for worker polling:** Partial index `idx_skill_embedding_status_due ON ssks.skill_embedding_status (next_retry_at, requested_at) WHERE sync_status IN ('PENDING', 'STALE')`.

### 7.3 `readiness.candidate_discovery_runs` Additions (C03 Telemetry)
- **Update `CHECK` constraint** `chk_discovery_status`: `status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'PARTIAL', 'FAILED')`.
- **Add skill-level diagnostic columns** (all `INTEGER NOT NULL DEFAULT 0 CHECK (... >= 0)`):
  - `skills_requested_count`
  - `skills_ready_count`
  - `skills_missing_embedding_count`
  - `skills_pending_count`
  - `skills_stale_count`
  - `skills_failed_count`
  - `skills_model_mismatch_count`
  - `skills_inactive_count`
- **Add pair-level diagnostic columns** (all `INTEGER NOT NULL DEFAULT 0 CHECK (... >= 0)`):
  - `pairs_generated_count`
  - `pairs_evaluated_count`
  - `pairs_above_threshold_count`
  - `already_exists_count`
  - `failed_submissions_count`

### 7.4 `ssks.candidate_skill_relationships` Deduplication & Traceability Additions
- **Add columns:** `source_component VARCHAR(50) NULL`, `source_reference VARCHAR(255) NULL` (storing e.g. `C03` and `analysis_id` for direct proposal traceability).
- **Add partial unique indexes for `PENDING` concurrency safety:**
  - Symmetric types (`RELATED_TO`, `EQUIVALENT_TO`): `UNIQUE (LEAST(source_skill_id, target_skill_id), GREATEST(source_skill_id, target_skill_id), proposed_relationship_type) WHERE review_status = 'PENDING' AND proposed_relationship_type IN ('RELATED_TO', 'EQUIVALENT_TO')`.
  - Directional/asymmetric types: `UNIQUE (source_skill_id, target_skill_id, proposed_relationship_type) WHERE review_status = 'PENDING' AND proposed_relationship_type NOT IN ('RELATED_TO', 'EQUIVALENT_TO')`.

---

## 8. Transaction, Concurrency & Stale-Overwrite Strategy

1. **API write transaction (fast, synchronous):**
   - On `create_skill`, `CandidateService.review_candidate(APPROVE_NEW)`, or `update_skill` (when `text_changed`):
     - Compute `expected_hash = compute_text_hash(construct_embedding_text(preferred_name, description))`.
     - Commit `ssks.skills` and `ssks.skill_embedding_status` (`expected_text_hash=expected_hash`, `model_revision=active_revision`, `sync_status='PENDING'|'STALE'`, `retry_count=0`, `next_retry_at=NULL`, `last_error=NULL`, `locked_until=NULL`, `locked_by=NULL`) atomically.
   - Return HTTP `201`/`200` immediately.
2. **Worker claim transaction (verified PostgreSQL CTE + `FOR UPDATE SKIP LOCKED`):**
   - PostgreSQL `UPDATE` does not support `LIMIT` directly; therefore, claiming uses a `WITH due AS (...)` CTE that orders, limits, and locks only `st` (`FOR UPDATE OF st SKIP LOCKED`), then atomically updates `locked_until` and `locked_by`:
     ```sql
     WITH due AS (
         SELECT st.skill_id, st.embedding_model
         FROM ssks.skill_embedding_status AS st
         JOIN ssks.skills AS s ON s.skill_id = st.skill_id
         WHERE st.embedding_model = :model
           AND s.status = 'ACTIVE'
           AND st.sync_status IN ('PENDING', 'STALE')
           AND (st.next_retry_at IS NULL OR st.next_retry_at <= now())
           AND (st.locked_until IS NULL OR st.locked_until < now())
         ORDER BY st.requested_at ASC, st.skill_id ASC
         LIMIT :batch_size
         FOR UPDATE OF st SKIP LOCKED
     )
     UPDATE ssks.skill_embedding_status AS st
     SET locked_until = now() + make_interval(secs => :lease_seconds),
         locked_by    = :worker_id
     FROM due
     WHERE st.skill_id = due.skill_id
       AND st.embedding_model = due.embedding_model
     RETURNING st.skill_id, st.embedding_model, st.model_revision,
               st.expected_text_hash, st.retry_count, st.sync_status;
     ```
   - `worker_id` is unique per worker process instance (`f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"`). Default `lease_seconds = 120`.
3. **Lease renewal / heartbeat during offloaded synchronous inference:**
   - `SentenceTransformer.encode(...)` is synchronous and CPU-bound. It **MUST be offloaded from the `asyncio` event loop via `await asyncio.to_thread(...)`** so the event loop remains unblocked to execute the heartbeat coroutine concurrently.
   - While `asyncio.to_thread(...)` runs, a background heartbeat task executes every `40` seconds (`lease_seconds / 3`) and renews **only rows still owned by this worker**:
     ```sql
     UPDATE ssks.skill_embedding_status
     SET locked_until = now() + make_interval(secs => :lease_seconds)
     WHERE skill_id = ANY(:claimed_skill_ids)
       AND embedding_model = :model
       AND locked_by = :worker_id
       AND sync_status IN ('PENDING', 'STALE');
     ```
   - **Heartbeat failure or ownership loss:**
     - If heartbeat renewal returns `rowcount < len(claimed_skill_ids)` (e.g., `rowcount == 0` because lease expired and was reclaimed, or a skill was retired/edited), the worker marks ownership as lost for missing items (or cancels/aborts the batch if `rowcount == 0`). Regardless, the CAS transaction below enforces `st.locked_by == worker_id` under `FOR UPDATE`, guaranteeing a worker **never** persists results after losing lease ownership.
     - If heartbeat renewal fails due to a transient DB error, the worker logs a warning and continues; the CAS `FOR UPDATE` check still prevents any write if another worker reclaimed the expired lease.
4. **Model inference (outside DB transaction):**
   - Recompute `text = construct_embedding_text(preferred_name, description)` and verify `compute_text_hash(text) == job_hash`.
   - Run `await asyncio.to_thread(model.encode, texts, normalize_embeddings=True, show_progress_bar=False)` and validate `len == 384` and `all(math.isfinite(x))`.
5. **Atomic Compare-and-Swap (CAS) persistence transaction (strict lease + version guard):**
   - Lock `st` (`FOR UPDATE`) and read `skills.status`.
   - **Guard:** Persist **only if ALL** of the following hold:
     1. `skills.status == 'ACTIVE'`
     2. `st.locked_by == worker_id` (and `st.locked_until > now()`, or row was not stolen by another worker)
     3. `st.expected_text_hash == job_hash`
     4. `st.model_revision == active_revision`
     5. `st.sync_status IN ('PENDING', 'STALE')`
   - **On guard failure:** Discard the computed vector without writing `skill_embeddings`. Only clear `locked_until = NULL, locked_by = NULL` if `st.locked_by == worker_id` (never clear another worker's lease).
   - **On guard pass:** Execute PostgreSQL `INSERT INTO ssks.skill_embeddings (...) VALUES (...) ON CONFLICT (skill_id, embedding_model) DO UPDATE SET ...` and update `st` (`sync_status='READY'`, `model_revision=active_revision`, `retry_count=0`, `next_retry_at=NULL`, `last_error=NULL`, `locked_until=NULL`, `locked_by=NULL`, `synced_at=now()`) in the **same transaction**.

---

## 9. Failure & Retry Policy

### Unambiguous Retry Definition
`max_retries = 5` means **five (5) retries after the initial attempt** (maximum **6 total execution attempts** per text/model version):
- **Initial attempt:** `retry_count == 0`.
- **Retries 1 through 5:** `retry_count` increments `0 -> 1 -> 2 -> 3 -> 4 -> 5`.
- **Exhaustion:** When an attempt fails while `retry_count >= max_retries` (i.e. `retry_count == 5`, the 6th total attempt), `sync_status` transitions to `'FAILED'` (keeping `retry_count = 5`).

### Recorded Failures vs. Crashes vs. Database Failures
- **`max_retries = 5` bounds both recorded failures and unrecorded lease-expiry reclaims** so repeated crashes or persistent DB errors cannot cause infinite retry loops:
  1. **Recorded provider/inference failures:** Worker catches the error, increments `retry_count` (or marks `FAILED` if `retry_count >= 5`), sets `next_retry_at` and `last_error`, and releases the lease (`WHERE locked_by = :worker_id`).
  2. **Database failures during claim or CAS persistence:**
     - *During claim:* Transaction rolls back; no lease is held, and the worker retries polling on the next cycle with backoff.
     - *During CAS persistence:* Transaction rolls back; the worker attempts a separate best-effort failure-recording transaction (`retry_count += 1` / `FAILED` if `>= 5`, `last_error`, release lease). If the DB is completely unreachable for that write as well, the 120s `locked_until` lease expires.
  3. **Worker crashes & expired-lease reclamation safeguard (zero extra columns):**
     - When a worker crashes mid-batch or fails to release a lease during a DB outage, `locked_until` remains non-null and expires after 120s.
     - On the next claim/reclaim cycle, any row with `locked_until IS NOT NULL AND locked_until < now()` is treated as an unrecorded prior attempt failure: a lightweight pre-claim sweep (or `CASE` in the claim `UPDATE`) increments `retry_count = retry_count + 1`, sets `last_error = COALESCE(last_error, 'Worker lease expired before completion (crash or DB failure)')`, and if `retry_count >= 5` transitions the row directly to `sync_status = 'FAILED'`, `next_retry_at = NULL`, `locked_until = NULL`, `locked_by = NULL` instead of reclaiming it.

### Failure & Backoff Matrix

| Failure Scenario | Classification | Detection | Exact Counter & State Transition |
| :--- | :--- | :--- | :--- |
| **Invalid vector / dimension / NaN / malformed input** | **Non-retryable** | `validate_vector(..., 384)` raises `ValueError`/`TypeError` | Transitions **directly to `sync_status = 'FAILED'`**, `next_retry_at = NULL`, `last_error` recorded, lease released (`WHERE locked_by = :worker_id`). Never writes to `skill_embeddings`. |
| **Model provider unavailable / inference timeout** | **Transient (retryable)** | `SentenceTransformer` load/encode error or `asyncio.wait_for(..., timeout=30s)` | If `retry_count < 5`: `new_retry = retry_count + 1`, `sync_status` stays `PENDING`/`STALE`, `next_retry_at = now() + min(3600, 30 * 2**(new_retry - 1))` (**30s, 60s, 120s, 240s, 480s**), `last_error` recorded, lease released. If `retry_count >= 5`: `sync_status = 'FAILED'`, `next_retry_at = NULL`, lease released. |
| **DB error during CAS persistence** | **Transient (retryable)** | `SQLAlchemyError` / `asyncpg` error | Rollback CAS; best-effort failure-record transaction increments `retry_count` (or `FAILED` if `>= 5`) and releases lease. If DB unreachable, lease expires in 120s and reclaim safeguard increments `retry_count`. |
| **Worker crash mid-batch** | **Crash recovery (bounded)** | `locked_until IS NOT NULL AND locked_until < now()` | After 120s lease expiry, reclaim safeguard increments `retry_count` (`0→1→…→5`), records lease-expiry `last_error`, and transitions to `FAILED` once `retry_count >= 5`. |
| **Lease lost / stolen before CAS** | **Ownership loss** | `st.locked_by != worker_id` | Worker aborts persistence, discards vector, does **not** mutate `retry_count` or clear the new owner's lease. |
| **Skill updated while generation running** | **Superseded** | `st.expected_text_hash != job_hash` | Old vector discarded; newer `STALE` row with updated `expected_text_hash` and `retry_count = 0` is picked up cleanly. |

---

## 10. C03 Embedding-Consumption & Deduplication Contract

### 10.1 C03 SQL Retrieval Contract
`SSKSRepository.get_skill_embeddings` (`services/readiness-engine/app/repositories/ssks_repo.py`) MUST enforce all readiness invariants in SQL:

1. **Active skill:** `ssks.skills.status = 'ACTIVE'`
2. **Matching model:** `ssks.skill_embeddings.embedding_model = :model_id`
3. **Explicit readiness:** `ssks.skill_embedding_status.sync_status = 'READY'` (joined on `e.skill_id = st.skill_id AND e.embedding_model = st.embedding_model`)
4. **Revision consistency:** `ssks.skill_embeddings.model_revision = st.model_revision` (and `= :expected_revision` if pinned in C03 settings)
5. **Hash consistency:** `ssks.skill_embeddings.embedding_text_hash = st.expected_text_hash`
6. **Dimension integrity:** `ssks.skill_embeddings.embedding_dimension = 384` (plus Python `len(vec) == 384` and `math.isfinite` check in `compute_cosine_similarity`)

### 10.2 Discovery Telemetry Definitions (Skill-Level vs. Pair-Level)

#### Skill-Level Counters (Mutually Exclusive Partition)
Measured over `all_needed_skills = sorted({sid for pair in pairs_generated for sid in pair})` (`skills_requested_count = len(all_needed_skills)`):
1. `skills_ready_count`: `ACTIVE` skill satisfies all 6 retrieval contract conditions above.
2. `skills_inactive_count`: Skill is `RETIRED`/`INACTIVE` or absent from `ssks.skills`.
3. `skills_missing_embedding_count`: `ACTIVE` skill has no `skill_embedding_status` row for `embedding_model` (or `sync_status = 'READY'` yet no matching `skill_embeddings` row).
4. `skills_model_mismatch_count`: `ACTIVE` skill has `skill_embeddings` for a different model/revision, or `sync_status = 'READY'` with `embedding_text_hash != expected_text_hash` or `e.model_revision != st.model_revision`.
5. `skills_pending_count`: `ACTIVE` skill has `sync_status = 'PENDING'`.
6. `skills_stale_count`: `ACTIVE` skill has `sync_status = 'STALE'`.
7. `skills_failed_count`: `ACTIVE` skill has `sync_status = 'FAILED'`.

**Mutual exclusivity invariant:** `skills_requested_count == skills_ready_count + skills_inactive_count + skills_missing_embedding_count + skills_model_mismatch_count + skills_pending_count + skills_stale_count + skills_failed_count`.

#### Pair-Level Counters
- `pairs_generated_count`: Unique candidate pairs after excluding self-pairs `(S, S)`, verified canonical relationships (`verified_relationship_pairs`), and symmetric duplicates `(min(a, b), max(a, b))` for `RELATED_TO`.
- `pairs_evaluated_count`: Subset of `pairs_generated_count` where both skills are in `skills_ready_count` and `compute_cosine_similarity` returns a valid float.
- `pairs_above_threshold_count`: Evaluated pairs with `similarity >= effective_threshold` (before `max_submissions` cap).
- `candidates_submitted_count`: Attempted submissions (capped at `max_submissions`) returning HTTP `201 CREATED`.
- `already_exists_count`: Attempted submissions returning HTTP `409 Conflict` (`ALREADY_EXISTS`).
- `failed_submissions_count`: Attempted submissions failing due to `401`/`403`, non-409 `4xx`, or `5xx`/network after retries.

#### Definitive Discovery Status Outcome Matrix

| Condition | Final Status | Rationale |
| :--- | :--- | :--- |
| `auth_blocked` (`401`/`403` from SSKS) **OR** unhandled exception | **`FAILED`** | Service credentials invalid or unexpected crash. |
| `failed_submissions_count > 0` **AND** `candidates_submitted_count == 0` | **`FAILED`** | Zero new proposals succeeded and at least one submission errored. |
| `candidates_submitted_count > 0` **AND** `failed_submissions_count > 0` | **`PARTIAL`** | Some proposals were created (`201`), while others failed. |
| `failed_submissions_count == 0` (regardless of `candidates_submitted_count == 0`, missing/unready embeddings, below-threshold pairs, `max_submissions == 0`, or `already_exists_count > 0`) | **`COMPLETED`** | No submission errors occurred; missing/unready embeddings are reported in skill-level telemetry and **never** force `PARTIAL` or `FAILED`. |

### 10.3 Candidate Relationship Deduplication Policy
1. **Within a C03 run:** `generate_candidate_skill_pairs` deduplicates `RELATED_TO` pairs symmetrically using unordered key `(min(clean_stu, clean_req), max(clean_stu, clean_req))`.
2. **Existing verified relationships (`ssks.skill_relationships`):** Excluded by C03 (`verified_relationship_pairs`) and rejected by SSKS with `409`.
3. **`PENDING` candidates (`ssks.candidate_skill_relationships`):** Rejected by SSKS with `409` (enforced by app check + partial unique index).
4. **`ASSESSED` with `assessment_outcome = 'NO_RELATION'`:** **Not automatically resubmitted** — `CandidateRelationshipService.submit_candidate` checks both directions for symmetric types (`RELATED_TO`, `EQUIVALENT_TO`) and inverse directions for `BROADER_THAN`/`NARROWER_THAN`, returning HTTP `409` (`PRIOR_NO_RELATION_ASSESSMENT`).
5. **`REJECTED` pairs:** **Not automatically resubmitted** — `CandidateRelationshipService.submit_candidate` checks prior `REJECTED` rows in both/inverse directions and returns HTTP `409` (`PRIOR_REJECTED_CANDIDATE`).

---

## 11. Admin Observability Requirements

### 11.1 SSKS Embedding Management Contract
1. **Summary (`GET /ssks/embeddings/skills/summary`, Admin JWT):**
   - `total_active_skills`, `ready_count`, `pending_count`, `stale_count`, `failed_count`, `not_required_count`, `missing_status_count`
   - Active `embedding_model`, `model_revision`, `embedding_dimension`
   - `last_synced_at`, `last_failure_at`
2. **Per-Skill Status List (`GET /ssks/embeddings/skills/status`, Admin JWT):**
   - Supports filtering by `sync_status` (`PENDING`, `STALE`, `READY`, `FAILED`, `NOT_REQUIRED`) and `skill_id`.
   - Returns `skill_id`, `embedding_model`, `model_revision`, `sync_status`, `expected_text_hash`, `retry_count`, `next_retry_at`, `last_error`, `requested_at`, `synced_at`.
3. **Manual Regeneration (`POST /ssks/embeddings/skills/{skill_id}/regenerate` and `POST /ssks/embeddings/skills/regenerate-failed`, Admin JWT):**
   - Resets `retry_count = 0`, `next_retry_at = NULL`, `last_error = NULL`, `sync_status = 'PENDING'|'STALE'`, `requested_at = now()` for immediate worker pickup.

### 11.2 C03 Discovery UI & API Contract
1. **Global paginated endpoint (`GET /readiness/candidate-discovery`, Admin JWT):** Eliminates the current 10+1 N+1 sampling pattern in `AdminReadinessDiscoveryPage` and `ReadinessDiscoveryView`.
2. **Accurate status badges & filters:** Expose `COMPLETED`, `PARTIAL` (warning tone), `FAILED` (danger tone), `PROCESSING`, and `PENDING`. Preserve `"Partial submission failures: X created, Y failed (...)"` in `sanitizeDiscoveryErrorSummary` rather than overwriting it with a generic timeout message.
3. **Separated skill vs. pair telemetry in drawer:** Display `skills_requested_count`, `skills_ready_count`, `skills_missing_embedding_count`, `skills_stale_count`, `skills_pending_count`, `skills_failed_count` alongside `pairs_evaluated_count`, `candidates_submitted_count`, `already_exists_count`, and `failed_submissions_count`.
4. **Proposal traceability:** Persist `source_component='C03'` and `source_reference=str(analysis_id)` on `ssks.candidate_skill_relationships` so the Discovery drawer can link directly to `/admin/candidates?source_reference=<analysis_id>` to inspect the exact proposals created by a run.

---

## 12. Test Plan

| # | Test Case | Layer & Environment |
| :--- | :--- | :--- |
| 1 | New canonical skill (`POST /ssks/skills/`) creates `PENDING` status with `expected_text_hash` and worker generates vector | Unit / Mocked Worker + **PG Integration** |
| 2 | Candidate `APPROVE_NEW` creates `PENDING` status with `expected_text_hash` and worker generates vector | Mocked Integration + **PG Integration** |
| 3 | `preferred_name` update sets `STALE`, updates `expected_text_hash`, and blocks old vector from C03 until refreshed | Unit + **PG Integration** |
| 4 | `description` update (including `None` ↔ text) sets `STALE` and refreshes vector | Unit + **PG Integration** |
| 5 | Non-embedding metadata changes (`skill_type`, `skill_nature`, aliases, domains) keep `READY` unchanged | Unit / Mocked Integration (SQLite/PG) |
| 6 | Successful worker generation stores 384-d vector, `embedding_text_hash`, `model_revision`, `generated_at`, and `READY` | **PG + pgvector Integration** |
| 7 | Provider failure increments `retry_count`, records `last_error`, sets `next_retry_at`, retries, and transitions to `FAILED` on exhaustion | Unit / Mocked `SentenceTransformer` |
| 8 | Concurrent workers (`FOR UPDATE SKIP LOCKED`) do not claim or duplicate work for the same `(skill_id, embedding_model)` | **PG Integration** (2 concurrent tasks) |
| 9 | CAS guard: skill updated mid-inference causes old job vector to be discarded without overwriting newer `STALE` state | Unit / **PG Integration** |
| 10 | Retired skills (`RETIRED`) are excluded from C03 `get_skill_embeddings` | **PG + pgvector Integration** |
| 11 | C03 excludes `PENDING`, `STALE`, `FAILED`, and hash-mismatched embeddings | **PG + pgvector Integration** |
| 12 | Missing/unready embeddings are counted in `CandidateDiscoveryRun` diagnostic fields without failing analysis | Mocked Integration + **PG Integration** |
| 13 | PostgreSQL/pgvector round-trip with actual `vector(384)` column and `CHECK (embedding_dimension = 384)` | **PG + pgvector Integration** |
| 14 | Model/revision change marks mismatched rows `STALE` and C03 filters strictly by configured model/revision | Unit + **PG Integration** |

---

## 13. Prioritized Stage 2 Implementation Plan

1. **Migration & Schema Hardening (SSKS + C03):**
   - SSKS migration `009`: add `model_revision` to `skill_embeddings`; update `skill_embedding_status` PK to `(skill_id, embedding_model)`, add `FAILED` to `chk_skill_embedding_sync_status`, add `model_revision`, `retry_count`, `next_retry_at`, `locked_until`, `locked_by`, and partial polling index; update `infrastructure/neon/setup.sql`.
   - C03 migration `006`: add `PARTIAL` to `chk_discovery_status` (and `guard_candidate_discovery_run` if needed) + diagnostic counters on `readiness.candidate_discovery_runs`.
2. **SSKS Shared Text/Hash Helper & Sync Status Population:**
   - Move `construct_embedding_text` and `compute_text_hash` into `services/shared-skill-knowledge/app/core/text.py` (re-exported by `common.py` for scripts).
   - Update `SkillRepository.create`, `stage_create`, `update`, and `retire` to compute/store `expected_text_hash` and reset retry fields on text change.
3. **SSKS Dedicated Embedding Worker (`app/workers/embedding_worker.py`):**
   - Implement `FOR UPDATE SKIP LOCKED` claim, `SentenceTransformer` inference, CAS persistence, bounded retries, and `Dockerfile` / `docker-compose.yml` `worker` target.
4. **SSKS Admin Observability Endpoints:**
   - Implement `GET /ssks/embeddings/skills/summary`, enhanced `/status`, and `POST .../regenerate`.
5. **C03 Consumption & Telemetry Hardening:**
   - Update `SSKSRepository.get_skill_embeddings` to enforce `READY` + `expected_text_hash` match + `ACTIVE` skill.
   - Update `CandidateDiscoveryService` to record `PARTIAL` status, diagnostic counts, and symmetric pair deduplication.
   - Update `ReadinessDiscoveryView.tsx` to display `PARTIAL` badges, diagnostic counts, and non-lossy error summaries.
6. **PostgreSQL/pgvector Integration & Unit Tests:**
   - Implement the 14 test cases above across SSKS and C03.

---

## 14. Stage 1.1 Review Corrections & Decisions Ready for Final Approval

### Stage 1.1 Corrections Applied
1. **Model revision consistency:** Enforced `skill_embeddings.model_revision = skill_embedding_status.model_revision` in C03 retrieval and automatic `STALE` invalidation on revision upgrades under the single-active-model strategy.
2. **Worker lease safety:** Added 40s heartbeat renewal (`WHERE locked_by = :worker_id`), strict lease-owner checks in CAS persistence, and verified PostgreSQL `WITH due AS (... ORDER BY ... LIMIT ... FOR UPDATE OF st SKIP LOCKED) UPDATE ... FROM due RETURNING ...` syntax.
3. **Retry semantics:** Clarified `max_retries = 5` as 5 retries after initial attempt (6 total attempts) with immediate `FAILED` for non-retryable validation errors and 30s→480s exponential backoff for transient errors.
4. **Discovery telemetry & outcome matrix:** Separated mutually exclusive skill-level counters from pair-level counters and established that missing/unready embeddings never force `PARTIAL` or `FAILED`.
5. **Candidate relationship deduplication:** Defined non-resubmission of `PENDING`, verified, `ASSESSED/NO_RELATION`, and `REJECTED` pairs, symmetric `(min, max)` deduplication for `RELATED_TO`, and supporting partial unique indexes + `source_component`/`source_reference` columns on `ssks.candidate_skill_relationships`.
6. **Admin observability:** Specified SSKS summary/status/regenerate endpoints alongside C03 global discovery history, `PARTIAL` UI support, and `source_reference` proposal traceability.

### Decisions Ready for Final Approval Before Stage 2
1. **Align `ssks.skill_embedding_status` PK to `(skill_id, embedding_model)`** and add `model_revision`, `retry_count`, `next_retry_at`, `locked_until`, `locked_by`, and `FAILED` state.
2. **Deploy `ssks-embedding-worker` as a dedicated Compose/Dockerfile target** backed by Neon `ssks.skill_embedding_status` (no Redis/RabbitMQ).
3. **Enforce `sync_status = 'READY'`, `e.model_revision = st.model_revision`, and `e.embedding_text_hash = st.expected_text_hash`** in `SSKSRepository.get_skill_embeddings`.
4. **Add `PARTIAL` status, mutually exclusive skill-level + pair-level counters, and global `GET /readiness/candidate-discovery`** to C03.
5. **Enforce `PENDING` / `REJECTED` / `ASSESSED(NO_RELATION)` deduplication + `source_reference` traceability** on `ssks.candidate_skill_relationships` (with partial unique indexes).
