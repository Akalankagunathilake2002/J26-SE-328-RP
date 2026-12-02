# SSKS Candidate Entity Pipeline — Phase 2 Implementation Guide

- **Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)
- **Branch:** `Salma-SSKS/candidate-entity-pipeline`
- **Prerequisite Contracts:**
  - [SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md](./SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md)
  - [SSKS_CANDIDATE_ENTITY_API_CONTRACT.md](./SSKS_CANDIDATE_ENTITY_API_CONTRACT.md)
  - [SSKS_CANDIDATE_ENTITY_LIFECYCLE.md](./SSKS_CANDIDATE_ENTITY_LIFECYCLE.md)
- **Status:** Implemented (Backend Submission, Multi-Service Provenance, Retrieval, Filtering, Batch Status Reconciliation, Schema & Migration Parity). Live Neon database was **not** modified or migrated.

---

## 1. Scope Implemented in Phase 2

Phase 2 implements the backend submission and retrieval half of the independent Candidate Entity pipeline:

1. **Schema & Migration Parity:**
   - Extended `candidate_entities` with Phase 2 provenance, context, and resolution-metadata columns, constraints, indexes, and partial pending uniqueness (`uq_candidate_entities_pending_type_norm`).
   - Added `candidate_entity_submissions` child provenance table with foreign key cascade on `candidate_entity_id`.
   - Added idempotent PostgreSQL migration [`004_candidate_entity_pipeline_phase2.sql`](../migrations/004_candidate_entity_pipeline_phase2.sql) and synchronized [`infrastructure/neon/setup.sql`](../../../infrastructure/neon/setup.sql), [`scripts/migration/common.py`](../scripts/migration/common.py), [`scripts/migration/generate_uuid_mapping.py`](../scripts/migration/generate_uuid_mapping.py), and [`scripts/migration/import_ssks_neon.py`](../scripts/migration/import_ssks_neon.py).
2. **Candidate Entity Submission (`POST /ssks/candidates/entities`):**
   - Conservative name-hygiene validation accepting technical terms (`.NET`, `Node.js`, `ASP.NET`, `C++`, `C#`, `CI/CD`, `R&D`) and multi-word role titles while rejecting empty strings, control characters/newlines/tabs, punctuation-only values, semicolons, trailing sentence punctuation, internal sentence breaks, and >12-word prose.
   - Format validation and order-preserving deduplication for `proposed_domain_ids` (`^DOM-[A-Za-z0-9_-]{1,46}$`, max 20 items).
   - Caller-aware `source_component` and `submission_method` enforcement (`source_component` required for service callers; defaults to `"ADMIN_UI"` and `"MANUAL"` for human JWT callers unless supplied; defaults to `"SERVICE"` for internal service callers).
   - Active-only canonical (`SK-*`/`RL-*`) and active-parent `VERIFIED` alias conflict detection (`409 Conflict`).
   - Non-blocking `RETIRED` canonical match preservation inside `normalization_context.retired_canonical_match`.
   - Re-submission support after `REJECTED` (creates a new `PENDING` record) and `409 Conflict` guard when an `APPROVED` candidate already maps that name to an `ACTIVE` canonical entity.
   - Multi-service duplicate `PENDING` reuse: appends provenance to `candidate_entity_submissions` (idempotently per `(source_component, source_reference)` when `source_reference` is non-null), increments `submission_count`, updates `updated_at`, and returns structured `409 Conflict` (`PENDING_CANDIDATE_EXISTS`).
3. **Retrieval, Filtering & Service Isolation (`GET /ssks/candidates/entities`, `GET /ssks/candidates/entities/{candidate_entity_id}`):**
   - Expanded list filters: `entity_type`, `review_status`, `resolution_outcome`, `source_component`, `search`, `reviewed_after`, plus pagination (`limit` `1..500`, `offset` `>=0`).
   - Dual-mode response serialization: human `hr`/`admin` JWT callers receive full `CandidateEntityOut` (including provenance `submissions`, `reviewed_by`, `review_note`); internal service callers (`X-Internal-Service-Key`) receive `CandidateServiceReadOut` with reconciliation-only fields and no reviewer UUIDs, private `review_note`, or private submission/provenance metadata.
4. **Batch Resolution Status Lookup (`POST /ssks/candidates/entities/status`):**
   - Accepts `1..500` `candidate_entity_ids`, deduplicates internally, resolves `canonical_preferred_name` in bulk without N+1 queries, and returns `CandidateBatchStatusResponse` (`results` + `not_found_ids`).
5. **Unchanged / Preserved Boundaries:**
   - Normalization endpoints and matching logic (`/ssks/normalize/*`), Candidate Relationship endpoints (`/ssks/candidates/relationships*`), C01–C04 services, Gateway, Auth service, and Admin UI were not modified.
   - Legacy `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` and `POST /ssks/candidates/entities/{candidate_entity_id}/merge-as-alias` behavior and RBAC remain unchanged pending Phase 3, while repository review/merge methods stamp `updated_at` and reload `submissions`.

---

## 2. Database Changes & Migration Files

### 2.1 Altered Table: `candidate_entities`

Modified in [`app/models/candidates.py`](../app/models/candidates.py), [`migrations/004_candidate_entity_pipeline_phase2.sql`](../migrations/004_candidate_entity_pipeline_phase2.sql), and [`infrastructure/neon/setup.sql`](../../../infrastructure/neon/setup.sql):

| Column | Type | Nullable / Default | Purpose |
|---|---|---|---|
| `proposed_domain_ids` | `JSONB` (PG) / `JSON` | Nullable | Deduplicated list of proposed domain IDs (e.g. `["DOM-IT"]`). |
| `submission_context` | `TEXT` | Nullable | Short rationale explaining why the entity was discovered/submitted. |
| `normalization_context` | `JSONB` (PG) / `JSON` | Nullable | Optional review context from normalization (`status`, `matching_method`, `suggestions`, `retired_canonical_match`). |
| `resolution_outcome` | `VARCHAR(50)` | Nullable | Taxonomy resolution outcome (`NEW_CANONICAL`, `MAPPED_EXISTING`, `REJECTED`). |
| `resolved_name` | `VARCHAR(255)` | Nullable | Admin-edited canonical preferred name (keeps `submitted_name` immutable). |
| `created_alias_id` | `UUID` | Nullable | Alias ID created when mapping an approved candidate. |
| `submission_count` | `INTEGER` | `NOT NULL DEFAULT 1` | Count of provenance submissions linked to this candidate record. |
| `submitted_by` | `UUID` | Nullable | Authenticated user UUID (`sub`) for JWT callers; `NULL` for service key callers. |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Timestamp of initial creation or latest provenance/review update. |

**Constraints & Indexes Added/Aligned on `candidate_entities`:**
- `check_valid_candidate_entity_type`: `entity_type IN ('SKILL', 'ROLE')`
- `check_valid_candidate_review_status`: `review_status IN ('PENDING', 'APPROVED', 'REJECTED')`
- `check_valid_proposed_skill_type`: valid `SkillType` values or `NULL`
- `check_valid_proposed_skill_nature`: `'TECHNICAL'`, `'BEHAVIOURAL'`, `'OTHER'`, or `NULL`
- `check_candidate_role_no_skill_fields`: `(entity_type = 'SKILL') OR (proposed_skill_type IS NULL AND proposed_skill_nature IS NULL)`
- `check_valid_candidate_resolution_outcome`: `'NEW_CANONICAL'`, `'MAPPED_EXISTING'`, `'REJECTED'`, or `NULL`
- `check_candidate_submission_count_positive`: `submission_count >= 1`
- Indexes: `ix_candidate_entities_normalized_name`, `ix_candidate_entities_review_status`, `ix_candidate_entities_source_component`
- Partial Unique Index: `uq_candidate_entities_pending_type_norm` on `(entity_type, normalized_name) WHERE review_status = 'PENDING'`

### 2.2 New Table: `candidate_entity_submissions`

| Column | Type | Nullable / Default | Purpose |
|---|---|---|---|
| `submission_id` | `UUID` | Primary Key | Unique provenance row identifier. |
| `candidate_entity_id` | `UUID` | `NOT NULL`, FK -> `candidate_entities.candidate_entity_id` (`ON DELETE CASCADE`) | Parent candidate record. |
| `source_component` | `VARCHAR(50)` | `NOT NULL` | Submitting system/component (e.g. `C01`, `C02`, `ADMIN_UI`). |
| `source_reference` | `VARCHAR(255)` | Nullable | Upstream source reference (e.g. job ID, export ID). |
| `submission_context` | `TEXT` | Nullable | Short submission context. |
| `normalization_context` | `JSONB` (PG) / `JSON` | Nullable | Optional normalization suggestions or retired-match context for that submission. |
| `submission_method` | `VARCHAR(30)` | `NOT NULL DEFAULT 'SERVICE'` | `'MANUAL'`, `'SERVICE'`, or `'LLM_PROPOSAL'`. |
| `confidence_score` | `DOUBLE PRECISION` | Nullable | Optional finite confidence in `[0.0, 1.0]`. |
| `model_name` | `VARCHAR(150)` | Nullable | Optional generator model name. |
| `evidence_reference` | `VARCHAR(500)` | Nullable | Optional short evidence pointer (trimmed). |
| `submitted_by` | `UUID` | Nullable | Submitting user UUID when submitted via human JWT. |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT CURRENT_TIMESTAMP` | Submission timestamp. |

**Constraints & Indexes on `candidate_entity_submissions`:**
- `check_valid_submission_method`: `submission_method IN ('MANUAL', 'SERVICE', 'LLM_PROPOSAL')`
- `check_valid_submission_confidence_score`: `confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)`
- Indexes: `ix_candidate_entity_submissions_candidate_entity_id`, `ix_candidate_entity_submissions_source_component`

### 2.3 Migration Script Compatibility Updates

- [`scripts/migration/common.py`](../scripts/migration/common.py): Updated `TABLE_PRIMARY_KEYS` and `EXPECTED_NEON_V2_SCHEMA` for both `candidate_entities` (24 columns) and `candidate_entity_submissions` (12 columns).
- [`scripts/migration/generate_uuid_mapping.py`](../scripts/migration/generate_uuid_mapping.py): Populates safe defaults for missing Phase 2 columns when mapping pre-Phase-2 `candidate_entities.csv` exports.
- [`scripts/migration/import_ssks_neon.py`](../scripts/migration/import_ssks_neon.py): Supports importing pre-Phase-2 empty `candidate_entities.csv` snapshots (`15`-column legacy header) alongside full `24`-column datasets and coerces `submission_count`, `proposed_domain_ids`, and `normalization_context`.

---

## 3. API Endpoints & Request/Response Behavior

Router: [`app/api/routers/candidates.py`](../app/api/routers/candidates.py) (`/ssks/candidates`)

| Method & Path | Auth Dependency | Status | Summary |
|---|---|---|---|
| `POST /ssks/candidates/entities` | `require_hr_admin_or_service` | `201` / `409` / `422` | Submit candidate `SKILL` or `ROLE`; validates hygiene, checks active canonicals/aliases, creates candidate + initial provenance row, or records duplicate provenance and returns structured `409`. |
| `GET /ssks/candidates/entities` | `require_hr_admin_or_service` | `200` | Filter & paginate candidates (`entity_type`, `review_status`, `resolution_outcome`, `source_component`, `search`, `reviewed_after`). Returns `list[CandidateEntityOut]` for JWT `hr`/`admin` or `list[CandidateServiceReadOut]` for `X-Internal-Service-Key`. |
| `GET /ssks/candidates/entities/{candidate_entity_id}` | `require_hr_admin_or_service` | `200` / `404` | Retrieve candidate by UUID. Returns `CandidateEntityOut` for JWT `hr`/`admin` or `CandidateServiceReadOut` for `X-Internal-Service-Key`. |
| `POST /ssks/candidates/entities/status` | `require_hr_admin_or_service` | `200` / `422` | Batch resolution-status lookup for `1..500` UUIDs. Returns `CandidateBatchStatusResponse` (`results` + `not_found_ids`) without reviewer UUIDs or private notes. |
| `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` | `require_hr_or_admin` | `200` / `404` / `409` / `422` | Legacy Phase 0 review workflow preserved unchanged (deferred to Phase 3). |
| `POST /ssks/candidates/entities/{candidate_entity_id}/merge-as-alias` | `require_admin` | `200` / `404` / `409` / `422` | Legacy post-approval alias merge workflow preserved unchanged (deferred to Phase 3). |

### 3.1 Conservative Name Hygiene Validation

Implemented in `validate_candidate_submitted_name` ([`app/schemas/candidates.py`](../app/schemas/candidates.py)):
1. Rejects control characters (`unicodedata.category(ch) == "Cc"`, including `\n`, `\r`, `\t`).
2. Trims leading/trailing whitespace and rejects empty strings or lengths > `255`.
3. Rejects values containing no alphanumeric characters (e.g. `"..."`, `"---"`).
4. Rejects names exceeding `12` whitespace-delimited words.
5. Rejects semicolons (`;`), trailing sentence punctuation (`.`, `?`, `!`), and internal sentence breaks matching `\.\s+[A-Za-z]`.
6. **Preserves valid technical terms & roles:** `.NET`, `Node.js`, `ASP.NET`, `C++`, `C#`, `CI/CD`, `R&D`, and multi-word job titles such as `"Human Resources Information System Analyst"` or `"Senior Cloud Solutions Architect"`.

### 3.2 Authentication & Dual-Mode Service Isolation

- **Service submissions (`X-Internal-Service-Key`):**
  - `source_component` is **required** (missing/blank raises `422`).
  - `submission_method` defaults to `"SERVICE"` when omitted.
  - `submitted_by` is stored as `None`.
- **Human submissions (`Bearer JWT` with `hr` or `admin` role):**
  - `source_component` defaults to `"ADMIN_UI"` if omitted.
  - `submission_method` defaults to `"MANUAL"` if omitted.
  - `submitted_by` records the caller's UUID (`sub`).
- **Service read isolation (`X-Internal-Service-Key` on `GET /entities`, `GET /entities/{id}`, `POST /entities/status`):**
  - `GET /entities` and `GET /entities/{id}` use `response_model=None` in FastAPI so Python return types determine exact JSON serialization without Pydantic union coercion into `CandidateEntityOut`.
  - `CandidateServiceReadOut` contains only: `candidate_entity_id`, `entity_type`, `submitted_name`, `normalized_name`, `review_status`, `resolution_outcome`, `canonical_id`, `matched_entity_id`, `canonical_preferred_name`, `created_at`, `updated_at`, `reviewed_at`.
  - Reviewer identity (`reviewed_by`), private `review_note`, `submissions`, `submitted_by`, `source_reference`, `submission_context`, and `evidence_reference` are **never** exposed to internal service callers.

### 3.3 Duplicate Detection, Retired Matches & Provenance Recording

Evaluation order in `CandidateService.create_candidate` ([`app/services/candidates.py`](../app/services/candidates.py)):

1. **Validate `proposed_domain_ids` schema:** Format-validated (`^DOM-[A-Za-z0-9_-]{1,46}$`, max 20) and deduplicated in `CandidateEntityCreate`.
2. **Check `ACTIVE` canonical `skills` / `roles` (`find_by_normalized_name(..., active_only=True)`):**
   - If matched, raise `StructuredHTTPException(409, ...)` with `error_code="CANONICAL_ENTITY_EXISTS"`, `entity_type`, `canonical_id`, `canonical_preferred_name`.
3. **Check `VERIFIED` aliases (`_check_active_alias_conflict` via `find_all_verified_by_normalized`):**
   - If any verified alias belongs to an `ACTIVE` parent `Skill`/`Role`, raise `StructuredHTTPException(409, ...)` with `error_code="VERIFIED_ALIAS_EXISTS"`, `entity_type`, `canonical_id`, `canonical_preferred_name`.
4. **Capture non-blocking `RETIRED` canonical context:**
   - Checks `find_by_normalized_name(norm, active_only=False)`. If a non-`ACTIVE` canonical match exists, captures `{"canonical_id": ..., "preferred_name": ..., "status": ...}` into `normalization_context["retired_canonical_match"]` and proceeds without blocking. (Verified aliases linked only to retired parents do not block either.)
5. **Check `APPROVED` mapped candidate (`get_approved_by_normalized_name`):**
   - If a prior `APPROVED` candidate of the same `(entity_type, normalized_name)` has an `ACTIVE` `matched_entity_id`, raise `StructuredHTTPException(409, ...)` with `error_code="APPROVED_CANDIDATE_EXISTS"`, `candidate_entity_id`, `canonical_id`, `canonical_preferred_name`, `review_status="APPROVED"`, `resolution_outcome`.
6. **Check existing `PENDING` candidate (`get_pending_by_normalized_name`):**
   - If found (or if a concurrent insert raises `ConflictError` on `uq_candidate_entities_pending_type_norm`):
     - Appends a provenance row in `candidate_entity_submissions` only if `(source_component, source_reference)` is not already recorded when `source_reference` is non-null (making retry calls with the same non-null `source_reference` idempotent).
     - When a new provenance row is inserted, increments `submission_count` and updates `updated_at`.
     - If `retired_canonical_match` context was discovered and not yet saved on `normalization_context`, attaches it.
     - Raises `StructuredHTTPException(409, ..., extra={...})` containing `error_code="PENDING_CANDIDATE_EXISTS"`, `candidate_entity_id`, `entity_type`, `review_status`, `submission_count`, `provenance_recorded`.
7. **Prior `REJECTED` candidates:**
   - Not blocked by step 6 and permitted by partial unique index `uq_candidate_entities_pending_type_norm`; creates a new `PENDING` candidate record while preserving old `REJECTED` rows untouched.

### 3.4 Batch Resolution Status Lookup (`POST /ssks/candidates/entities/status`)

- Accepts `{ "candidate_entity_ids": [<uuid>, ...] }` (`min_length=1`, `max_length=500`).
- Deduplicates IDs for querying and resolves `canonical_preferred_name` via bulk `WHERE id IN (...)` queries (`SkillRepository.get_preferred_names_by_ids` and `RoleRepository.get_preferred_names_by_ids`), verified via SQLAlchemy query counting to execute in `<= 3` SELECT statements regardless of batch size (no N+1).
- Returns `CandidateBatchStatusResponse(results=[...], not_found_ids=[...])` preserving order of found items and listing missing UUIDs in `not_found_ids`, without exposing `reviewed_by` or `review_note`.

---

## 4. JSON Examples

### 4.1 Service Submission (`POST /ssks/candidates/entities`, `201 Created`)

**Request (`X-Internal-Service-Key`):**
```json
{
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "description": "Stateful multi-actor LLM workflow library",
  "proposed_skill_type": "SOFTWARE_OR_TOOL",
  "proposed_skill_nature": "TECHNICAL",
  "proposed_domain_ids": ["DOM-IT"],
  "source_component": "C01",
  "source_reference": "topjobs:TJ-1001",
  "submission_context": "Seen in 8 AI engineering job postings",
  "normalization_context": {
    "status": "SUGGESTED",
    "matching_method": "FUZZY_SUGGESTION",
    "suggestions": [
      {
        "canonical_id": "SK-000001",
        "preferred_name": "Python",
        "confidence": 0.62,
        "matching_method": "FUZZY_SUGGESTION"
      }
    ]
  }
}
```

**Response (`201 Created`, `CandidateEntityOut`):**
```json
{
  "candidate_entity_id": "b1f2c3d4-0001-4000-8000-000000000001",
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "normalized_name": "langgraph",
  "description": "Stateful multi-actor LLM workflow library",
  "proposed_skill_type": "SOFTWARE_OR_TOOL",
  "proposed_skill_nature": "TECHNICAL",
  "proposed_domain_ids": ["DOM-IT"],
  "source_component": "C01",
  "source_reference": "topjobs:TJ-1001",
  "submission_context": "Seen in 8 AI engineering job postings",
  "normalization_context": {
    "status": "SUGGESTED",
    "matching_method": "FUZZY_SUGGESTION",
    "suggestions": [
      {
        "canonical_id": "SK-000001",
        "preferred_name": "Python",
        "confidence": 0.62,
        "matching_method": "FUZZY_SUGGESTION"
      }
    ]
  },
  "review_status": "PENDING",
  "resolution_outcome": null,
  "canonical_id": null,
  "matched_entity_id": null,
  "canonical_preferred_name": null,
  "resolved_name": null,
  "created_alias_id": null,
  "review_note": null,
  "submission_count": 1,
  "submitted_by": null,
  "created_at": "2026-12-02T11:50:00Z",
  "updated_at": "2026-12-02T11:50:00Z",
  "reviewed_at": null,
  "reviewed_by": null,
  "submissions": [
    {
      "submission_id": "a1b2c3d4-0001-4000-8000-000000000001",
      "source_component": "C01",
      "source_reference": "topjobs:TJ-1001",
      "submission_context": "Seen in 8 AI engineering job postings",
      "normalization_context": {
        "status": "SUGGESTED",
        "matching_method": "FUZZY_SUGGESTION",
        "suggestions": [
          {
            "canonical_id": "SK-000001",
            "preferred_name": "Python",
            "confidence": 0.62,
            "matching_method": "FUZZY_SUGGESTION"
          }
        ]
      },
      "submission_method": "SERVICE",
      "confidence_score": null,
      "model_name": null,
      "evidence_reference": null,
      "submitted_by": null,
      "created_at": "2026-12-02T11:50:00Z"
    }
  ]
}
```

### 4.2 Duplicate `PENDING` Submission (`409 Conflict` + Provenance Recorded)

When `C02` submits `"langgraph"` while `b1f2c3d4-0001-4000-8000-000000000001` is still `PENDING`:

```json
{
  "detail": "A pending candidate already exists for 'langgraph' (Candidate ID: b1f2c3d4-0001-4000-8000-000000000001)",
  "error_code": "PENDING_CANDIDATE_EXISTS",
  "candidate_entity_id": "b1f2c3d4-0001-4000-8000-000000000001",
  "entity_type": "SKILL",
  "review_status": "PENDING",
  "submission_count": 2,
  "provenance_recorded": true
}
```

### 4.3 Service Read (`GET /ssks/candidates/entities/{id}` with `X-Internal-Service-Key`)

```json
{
  "candidate_entity_id": "b1f2c3d4-0001-4000-8000-000000000001",
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "normalized_name": "langgraph",
  "review_status": "PENDING",
  "resolution_outcome": null,
  "canonical_id": null,
  "matched_entity_id": null,
  "canonical_preferred_name": null,
  "created_at": "2026-12-02T11:50:00Z",
  "updated_at": "2026-12-02T11:51:00Z",
  "reviewed_at": null
}
```

### 4.4 Batch Status Lookup (`POST /ssks/candidates/entities/status`, `200 OK`)

**Request:**
```json
{
  "candidate_entity_ids": [
    "b1f2c3d4-0001-4000-8000-000000000001",
    "00000000-0000-0000-0000-000000000999"
  ]
}
```

**Response:**
```json
{
  "results": [
    {
      "candidate_entity_id": "b1f2c3d4-0001-4000-8000-000000000001",
      "entity_type": "SKILL",
      "submitted_name": "LangGraph",
      "review_status": "PENDING",
      "resolution_outcome": null,
      "canonical_id": null,
      "matched_entity_id": null,
      "canonical_preferred_name": null,
      "updated_at": "2026-12-02T11:51:00Z",
      "reviewed_at": null
    }
  ],
  "not_found_ids": [
    "00000000-0000-0000-0000-000000000999"
  ]
}
```

---

## 5. Deviations & Adjustments from Phase 1 Contract

| Area | Phase 1 Contract Reference | Phase 2 Implementation Choice | Rationale |
|---|---|---|---|
| Pending duplicate HTTP status | `DR-01` (Option A `200` vs Option B `409`) | **Option B (`409 Conflict` with structured JSON body)** + provenance recorded on existing record | Explicitly approved in Phase 2 Decision 1 to maintain backward compatibility with C01 `SSKSClient` (`201`/`409` handling) and existing tests while giving consumers `candidate_entity_id` and `submission_count`. |
| Retired canonical match storage | Discussed optional `retired_match` context | Stored inside `normalization_context.retired_canonical_match` JSONB | Preserves schema simplicity without adding an extra single-purpose column (Phase 2 Decision 5). |
| Legacy `PATCH /review` action & RBAC | `DR-02` / `DR-09` / `DR-10` (unified 3-outcome review, `admin`-only) | Preserved legacy `APPROVE` / `REJECT` behavior and `require_hr_or_admin` | Explicitly deferred to Phase 3 per Phase 2 Decision 7 (`updated_at` and `submissions` eager-load were added cleanly in repository methods). |
| `prior_rejections_count` | Mentioned for Admin UI review queue | Not added yet | Belongs with Phase 3 admin review queue enrichment. |

---

## 6. Test Execution Results

### 6.1 Targeted Phase 2, RBAC, Normalization & Candidate Suites

Command:
`services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests/test_candidate_entity_phase2.py services/shared-skill-knowledge/tests/test_auth_and_rbac.py services/shared-skill-knowledge/tests/test_normalization_and_candidates.py services/shared-skill-knowledge/tests/test_missing_apis_and_fixes.py -v`

- **Result:** **`57 passed` in `15.36s`** (`0 failed`, `0 skipped`).
- Covers in [`test_candidate_entity_phase2.py`](../tests/test_candidate_entity_phase2.py):
  - Skill & role submissions with domain format/dedup handling, defaults for JWT callers, `422` when service key omits `source_component`.
  - Accepted technical terms (`.NET`, `Node.js`, `ASP.NET`, `C++`, `C#`, `CI/CD`, `R&D`, multi-word role titles) and rejected empty, whitespace, `\n`, `\r\n`, `\t`, punctuation-only, >12-word prose, `;`, trailing `.`/`?`/`!`, and internal sentence break inputs.
  - Duplicate detection for `ACTIVE` canonical names (`409 CANONICAL_ENTITY_EXISTS`), `ACTIVE` verified aliases (`409 VERIFIED_ALIAS_EXISTS`), non-blocking `RETIRED` canonical context preservation (`normalization_context.retired_canonical_match`), `PENDING` duplicate provenance append + retry idempotency (`409 PENDING_CANDIDATE_EXISTS`), `APPROVED` mapped conflict (`409 APPROVED_CANDIDATE_EXISTS`), `REJECTED` re-submission creating a new `PENDING` record, and concurrent `PENDING` submissions creating a single candidate row with `submission_count=2`.
  - Filtering (`entity_type`, `review_status`, `resolution_outcome`, `source_component`, `search`, `reviewed_after`), dual-mode service read isolation (`reviewed_by`, `review_note`, `submissions`, `submitted_by`, `source_reference`, `submission_context`, `evidence_reference` omitted), and batch status lookup bounds (`1..500`, `422` for `0` or `501`, `not_found_ids`, `<= 3` SELECT queries / no N+1).

### 6.2 Full SSKS Regression Suite

Command:
`services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests -v`

- **Result:** **`211 passed, 14 skipped` in `45.63s`** (`0 failed`).
- **Skipped tests breakdown (all 14 are pre-existing environment/artifact gates):**
  - `5` in `test_final_import_ready.py`: `test_1_existing_canonical_ids_unchanged` (no `seed/backup_import_ready/`), `test_5_new_aliases_remain_unverified` (one-time alias comparison artifact), `test_8_review_records_schema_and_validity` (retired `review_required.csv`), `test_11_manifest_and_validation_report_pass` (retired `import_validation_report.txt`), `test_15_migration_script_validity` (retired `001_add_skill_nature_to_skills.sql`).
  - `6` in `test_import_core_seed.py::DatabaseTests`: skipped when local PostgreSQL throwaway DB tests are disabled/unavailable in the test environment.
  - `1` in `test_postgres_neon_compatibility.py::test_postgres_live_readonly_compatibility_if_configured`: skipped because `SSKS_PG_TEST_URL` is not configured.
  - `2` in `test_ssks_migration.py::ExternalIdMigrationPostgresTests`: skipped because local Postgres is unavailable for the external-ID rollback test.

---

## 7. Known Limitations & Deferred Phase 3 Work

1. **Unified Admin Review (`PATCH /ssks/candidates/entities/{id}/review`):** Still uses legacy `APPROVE` / `REJECT` semantics and allows `hr` role (`require_hr_or_admin`). Phase 3 will introduce atomic 3-outcome resolution (`APPROVE_NEW`, `MAP_EXISTING`, `REJECT`), canonical domain assignment (`proposed_domain_ids` validation & persistence on created/mapped canonicals), optional verified alias creation, `resolution_outcome` population, and final RBAC/audit alignment.
2. **Domain Existence Validation on Submission:** `proposed_domain_ids` validates syntax (`DOM-*`) and deduplicates at submission time; live `domains` FK/active-status check can be reinforced cleanly alongside Phase 3 domain assignment during admin review.
3. **`prior_rejections_count` Metadata:** Deferring surfacing historical rejection counts per `(entity_type, normalized_name)` to Phase 3 admin detail/queue endpoints.
4. **Alias Case-Insensitive / Partial Unique Index Parity (`DR-11`):** Deferred from Phase 2 scope.
5. **Upstream/UI Adoption:** Updating C01 `SSKSClient` / C02 export scripts to call `POST /ssks/candidates/entities/status` and parse structured `409` bodies, plus building the Admin UI `"Entity Candidates"` tab, belong to subsequent integration/UI phases.

---

## 8. Safe Neon Deployment Instructions (Not Executed)

Do **not** run automatically in this phase. When ready to promote Phase 2 to Neon:

1. **Take a snapshot / backup** of `ssks.candidate_entities` (and verify row counts / any existing `PENDING` duplicates):
   ```sql
   SELECT entity_type, normalized_name, COUNT(*)
   FROM ssks.candidate_entities
   WHERE review_status = 'PENDING'
   GROUP BY entity_type, normalized_name
   HAVING COUNT(*) > 1;
   ```
   *(Must return 0 rows before creating `uq_candidate_entities_pending_type_norm`.)*
2. **Apply the Phase 2 migration inside `ssks` schema:**
   ```sql
   SET search_path TO ssks, public;
   \i services/shared-skill-knowledge/migrations/004_candidate_entity_pipeline_phase2.sql
   ```
3. **Verify schema & constraints:**
   ```sql
   SELECT table_name, column_name, data_type
   FROM information_schema.columns
   WHERE table_schema = 'ssks'
     AND table_name IN ('candidate_entities', 'candidate_entity_submissions')
   ORDER BY table_name, ordinal_position;

   SELECT indexname, indexdef
   FROM pg_indexes
   WHERE schemaname = 'ssks'
     AND tablename IN ('candidate_entities', 'candidate_entity_submissions');
   ```
4. **Fresh environment parity:** `infrastructure/neon/setup.sql` already includes the Phase 2 DDL for clean database initialization.
