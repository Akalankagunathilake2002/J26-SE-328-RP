# SSKS Candidate Entity Pipeline — Phase 3 Implementation Guide

- **Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)
- **Branch:** `Salma-SSKS/candidate-entity-pipeline`
- **Prerequisite Contracts:**
  - [SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md](./SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md)
  - [SSKS_CANDIDATE_ENTITY_API_CONTRACT.md](./SSKS_CANDIDATE_ENTITY_API_CONTRACT.md)
  - [SSKS_CANDIDATE_ENTITY_LIFECYCLE.md](./SSKS_CANDIDATE_ENTITY_LIFECYCLE.md)
  - [SSKS_CANDIDATE_ENTITY_PHASE_2_IMPLEMENTATION.md](./SSKS_CANDIDATE_ENTITY_PHASE_2_IMPLEMENTATION.md)
- **Status:** Implemented (Admin Review & Three-Outcome Canonical Resolution, Atomic Unit-of-Work Transactions, Row Locking & Concurrency Guards, Lifecycle Check Constraint & Migration Parity). Live Neon database was **not** modified or migrated.

---

## 1. Phase 3 Objective & Scope

Phase 3 implements the administrator review and canonical resolution workflow for `PENDING` candidate entities via:

`PATCH /ssks/candidates/entities/{candidate_entity_id}/review`

An authorised administrator (`admin` JWT only) can resolve a pending candidate into one of three explicit outcomes:
1. **`APPROVE_NEW`** — atomically create a new `SK-*` canonical skill or `RL-*` canonical role, optional `ACTIVE` domain links, optional explicit aliases (and optional explicit opt-in for `submitted_name`), and optional external identifiers.
2. **`MAP_EXISTING`** — atomically map a candidate to an existing `ACTIVE` canonical skill or role of matching entity type without modifying the canonical entity's identity/name/description, optionally adding an explicit alias (`create_alias=true` + required `alias_name`/`alias_text`) and/or additive domain links.
3. **`REJECT`** — record `review_status="REJECTED"`, `resolution_outcome="REJECTED"`, mandatory auditable `review_note`, reviewer UUID, and timestamp without creating canonical entities or aliases and while preserving all `candidate_entity_submissions` provenance.

**Out-of-Scope Boundaries Respected:** No modifications to C01–C04, Gateway, Auth service, Admin UI, candidate relationship endpoints, or normalization behavior; no RabbitMQ/event workers; no snapshot endpoints; no execution against live Neon.

---

## 2. Existing Architecture & Phase 2 Dependencies Built Upon

Phase 3 builds directly on Phase 2's extensions in:
- `candidate_entities` (`resolution_outcome`, `resolved_name`, `created_alias_id`, `matched_entity_id`, `reviewed_by`, `reviewed_at`, `updated_at`, partial pending unique index `uq_candidate_entities_pending_type_norm`).
- `candidate_entity_submissions` child provenance rows (`submission_id`, `source_component`, `source_reference`, `submission_context`, `normalization_context`, `submission_method`, `submitted_by`, `created_at`).
- Dual-mode retrieval separation (`CandidateEntityOut` for `hr`/`admin` JWT vs `CandidateServiceReadOut` / `CandidateBatchStatusItem` for `X-Internal-Service-Key` reconciliation polling).
- Shared taxonomy helpers (`generate_prefixed_sequence_id`, `normalize_name`, `TaxonomyCache` per-slot invalidation).

---

## 3. Review API Contract & Request/Response Examples

### Endpoint
`PATCH /ssks/candidates/entities/{candidate_entity_id}/review`
- **Auth:** `require_admin` (`admin` Bearer JWT only).
- **Success:** `200 OK` returning `CandidateEntityOut` (`candidate_entity_id`, `entity_type`, `submitted_name`, `normalized_name`, `review_status`, `resolution_outcome`, `canonical_id`, `matched_entity_id`, `resolved_name`, `canonical_preferred_name`, `created_alias_id`, `created_alias_ids`, `assigned_domain_ids`, `review_note`, `submission_count`, `submissions`, `reviewed_by`, `reviewed_at`, `created_at`, `updated_at`).
- **Errors:**
  - `401 Unauthorized`: Missing, malformed, or invalid/expired Bearer JWT.
  - `403 Forbidden`: `user` JWT, `hr` JWT, or internal service key (`X-Internal-Service-Key` / `X-Service-Key`).
  - `404 Not Found`: Missing `candidate_entity_id`, missing `target_entity_id`/`canonical_id`, missing `domain_ids[*]`, or missing `source_id`.
  - `409 Conflict`: Candidate already reviewed (`review_status != "PENDING"`), concurrent review race conflict, canonical name collision, verified/same-entity alias collision, or external ID uniqueness conflict.
  - `422 Unprocessable Entity`: Invalid action or schema field combination, control characters in names/aliases, missing `skill_type` for new `SKILL`, skill fields on `ROLE`, inactive domain/target, cross-type mapping, missing `alias_name`/`alias_text` when `create_alias=true`, or blank/missing `review_note` on `REJECT`.

### Request Field Matrix (`CandidateEntityReview`)

| Field | `APPROVE_NEW` (and `"APPROVE"`) | `MAP_EXISTING` | `REJECT` |
|---|---|---|---|
| `action` | `"APPROVE_NEW"` (or deprecated `"APPROVE"`) | `"MAP_EXISTING"` | `"REJECT"` |
| `preferred_name` | Optional override (`Name255`, defaults to `submitted_name`) | Forbidden (`null`) | Forbidden (`null`) |
| `description` | Optional override (defaults to `candidate.description`) | Forbidden (`null`) | Forbidden (`null`) |
| `skill_type` | Required for `SKILL` (override or `proposed_skill_type`); forbidden for `ROLE` | Forbidden (`null`) | Forbidden (`null`) |
| `skill_nature` | Optional for `SKILL`; forbidden for `ROLE` | Forbidden (`null`) | Forbidden (`null`) |
| `domain_ids` | Optional `list[Id50]` (max 20) | Optional additive `list[Id50]` (max 20) | Forbidden (`null`) |
| `aliases` | Optional `list[CandidateReviewAliasItem]` (max 20) | Forbidden (`[]`) | Forbidden (`[]`) |
| `add_submitted_name_as_alias` | Optional `bool` (default `false`) | Forbidden (`false`) | Forbidden (`false`) |
| `external_ids` | Optional `list[CandidateReviewExternalIdItem]` (max 20) | Optional additive `list[CandidateReviewExternalIdItem]` | Forbidden (`[]`) |
| `target_entity_id` / `canonical_id` | Forbidden (`null`) | Required (`Id50`: `SK-*` / `RL-*`) | Forbidden (`null`) |
| `create_alias` | Forbidden (`false`) | Optional `bool` (default `false`) | Forbidden (`false`) |
| `alias_name` / `alias_text` | Forbidden (`null`) | Required when `create_alias=true`; forbidden when `create_alias=false` | Forbidden (`null`) |
| `alias_verification_status` | Not applicable | `"VERIFIED" \| "UNVERIFIED"` (default `"VERIFIED"`) | Not applicable |
| `source_id` | Optional `uuid.UUID` | Optional `uuid.UUID` | Forbidden (`null`) |
| `review_note` | Optional | Optional | **Required** (non-empty) |

### Example A — `APPROVE_NEW` (`SKILL`)

**Request:**
```json
{
  "action": "APPROVE_NEW",
  "preferred_name": "LangGraph",
  "description": "Stateful multi-actor LLM workflow library",
  "skill_type": "SOFTWARE_OR_TOOL",
  "skill_nature": "TECHNICAL",
  "domain_ids": ["DOM-IT"],
  "aliases": [
    {
      "alias_text": "LangGraph.js",
      "verification_status": "VERIFIED",
      "source_id": "aaaaaaaa-1111-4000-8000-000000000001"
    }
  ],
  "external_ids": [
    {
      "source_id": "aaaaaaaa-1111-4000-8000-000000000001",
      "external_identifier": "esco:skill:langgraph"
    }
  ],
  "review_note": "Distinct orchestration framework approved"
}
```

**Response (`200 OK`):**
```json
{
  "candidate_entity_id": "7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11",
  "entity_type": "SKILL",
  "submitted_name": "langgraph",
  "normalized_name": "langgraph",
  "review_status": "APPROVED",
  "resolution_outcome": "NEW_CANONICAL",
  "canonical_id": "SK-000100",
  "matched_entity_id": "SK-000100",
  "canonical_preferred_name": "LangGraph",
  "resolved_name": "LangGraph",
  "created_alias_id": "9c21d111-3a45-4c67-9a89-0123456789ab",
  "created_alias_ids": ["9c21d111-3a45-4c67-9a89-0123456789ab"],
  "assigned_domain_ids": ["DOM-IT"],
  "review_note": "Distinct orchestration framework approved",
  "reviewed_by": "11111111-1111-1111-1111-111111111111",
  "reviewed_at": "2026-12-02T12:05:00Z"
}
```

### Example B — `MAP_EXISTING` (`ROLE` with `create_alias=true`)

**Request:**
```json
{
  "action": "MAP_EXISTING",
  "canonical_id": "RL-000001",
  "create_alias": true,
  "alias_name": "Backend API Developer",
  "alias_verification_status": "VERIFIED",
  "review_note": "True synonym verified"
}
```

### Example C — `REJECT`

**Request:**
```json
{
  "action": "REJECT",
  "review_note": "Workplace descriptor, not a skill"
}
```

---

## 4. APPROVE_NEW Lifecycle

1. Lock the candidate row (`get_by_id_for_update`) and verify `review_status == "PENDING"`.
2. Enforce `ROLE` cannot set `skill_type`/`skill_nature`; ensure `SKILL` resolves a valid `skill_type`.
3. Resolve `effective_name = (preferred_name or candidate.submitted_name).strip()` and `norm_name = normalize_name(effective_name)`.
4. Reject `409` if `norm_name` collides with any `ACTIVE` canonical entity or `VERIFIED` alias belonging to an `ACTIVE` entity of the same `entity_type`.
5. Validate all `domain_ids` exist (`404`) and have `status == "ACTIVE"` (`422`), plus all `external_ids` (`source_id` existence `404`, uniqueness `409`, request dedup `422`).
6. Validate explicit `aliases` (and optional `submitted_name` only when `add_submitted_name_as_alias=true` and its normalized form differs from `norm_name`) against intra-payload duplicates (`422`), canonical preferred names (`409`), and active verified aliases (`409`).
7. Within one transaction: stage new `SK-*` / `RL-*` entity (`SkillRepository.stage_create` / `RoleRepository.stage_create`), stage domain links, stage external IDs, stage aliases, stage `CandidateEntity` conditional update (`review_status="APPROVED"`, `resolution_outcome="NEW_CANONICAL"`, `matched_entity_id`, `resolved_name`, `created_alias_id`, `reviewed_by`, `reviewed_at`, `updated_at`), then commit once.
8. Invalidate only the affected `TaxonomyCache` slot after commit.

---

## 5. MAP_EXISTING Lifecycle

1. Lock candidate row and verify `review_status == "PENDING"`.
2. Resolve `target_entity_id` (`target_entity_id` or `canonical_id`); return `422` if ID exists in the opposite entity table (`SKILL` vs `ROLE`), `404` if missing everywhere, `422` if `target.status != "ACTIVE"`.
3. Never modify `target.preferred_name`, `target.description`, `target.status`, or existing domain links.
4. Create an alias **only** when `create_alias=true` (with explicitly provided `alias_name`/`alias_text`). Default `create_alias=false` performs pure canonical mapping (`created_alias_id=null`) without promoting `submitted_name` or normalization suggestions into synonyms.
5. Validate optional additive `domain_ids` and `external_ids`, stage all writes cleanly, transition candidate (`review_status="APPROVED"`, `resolution_outcome="MAPPED_EXISTING"`, `matched_entity_id=target_id`, `resolved_name=target.preferred_name`, `created_alias_id`, `reviewed_by`, `reviewed_at`, `updated_at`), and commit once.
6. Invalidate the matching `TaxonomyCache` slot only when a `VERIFIED` alias was created.

---

## 6. REJECT Lifecycle

1. Lock candidate row and verify `review_status == "PENDING"`.
2. Require non-empty `review_note` (`422` otherwise).
3. Stage conditional transition (`review_status="REJECTED"`, `resolution_outcome="REJECTED"`, `matched_entity_id=null`, `resolved_name=null`, `created_alias_id=null`, `review_note`, `reviewed_by`, `reviewed_at`, `updated_at`) and commit.
4. Zero canonical/alias/domain/external-ID mutations; all `candidate_entity_submissions` provenance remains intact. Service reads continue returning `resolution_outcome="REJECTED"` without exposing `reviewed_by` or `review_note`.

---

## 7. Reviewer Authentication & RBAC

- `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` uses `Depends(require_admin)`.
- `reviewer_id` is taken exclusively from `principal.user_id` (`sub` of the verified JWT + Auth `/me` principal resolution). Client headers (`X-Reviewer-Id`) or JSON fields (`reviewed_by`, `reviewer_id`) are never trusted or used.
- `hr`, `user`, and `X-Internal-Service-Key` / `X-Service-Key` callers receive `403 Forbidden`; missing or invalid JWTs receive `401 Unauthorized`.

---

## 8. Transaction & Concurrency Design

1. **No Nested Commits:** Added flush-only staging methods:
   - `SkillRepository.stage_create`, `RoleRepository.stage_create` (with PostgreSQL `pg_advisory_xact_lock` on sequence allocation).
   - `DomainAssociationRepository.stage_skill_domain`, `stage_role_domain`.
   - `SkillAliasRepository.stage_create`, `RoleAliasRepository.stage_create`.
   - `SkillExternalIdRepository.stage_add`, `RoleExternalIdRepository.stage_add`.
   - `CandidateRepository.stage_pending_resolution` (conditional SQL `UPDATE ... WHERE candidate_entity_id = :id AND review_status = 'PENDING'` asserting `rowcount == 1`).
2. **Row Locking & Compare-And-Swap Guard:**
   - `CandidateRepository.get_by_id_for_update` issues `SELECT ... FOR UPDATE` with `populate_existing=True` on PostgreSQL dialects so a second concurrent reviewer waits and immediately observes the resolved state.
   - The conditional `UPDATE ... WHERE review_status = 'PENDING'` provides an additional dialect-independent CAS guard across both PostgreSQL and SQLite test runs, rolling back any staged canonical/alias/domain writes on conflict (`409`).
3. **Full Rollback Guarantee:** `CandidateService.review_candidate` and `merge_candidate_as_alias` wrap all writes in a single `await session.commit()` with `await session.rollback()` on any error (`ConflictError`, `IntegrityError`, or runtime exception).

---

## 9. Database Migration & Schema Changes

- **ORM Model ([candidates.py](../app/models/candidates.py)):**
  - Added `check_candidate_lifecycle_consistency` enforcing exact alignment of `review_status`, `resolution_outcome`, `matched_entity_id`, `resolved_name`, and `created_alias_id` across `PENDING`, `APPROVED`, and `REJECTED` rows.
  - Added index `ix_candidate_entities_matched_entity_id`.
- **Additive Migration ([005_candidate_entity_review_lifecycle.sql](../migrations/005_candidate_entity_review_lifecycle.sql)):**
  - Did **not** modify `004_candidate_entity_pipeline_phase2.sql`.
  - Safely backfills any legacy `PENDING`/`APPROVED`/`REJECTED` rows before idempotently adding `check_candidate_lifecycle_consistency` and `ix_candidate_entities_matched_entity_id`.
- **Neon Setup Parity ([setup.sql](../../../infrastructure/neon/setup.sql)):**
  - Synchronized `ssks.candidate_entities` DDL with `check_candidate_lifecycle_consistency` and `ix_candidate_entities_matched_entity_id`.

---

## 10. Legacy Endpoint Compatibility Decisions

1. **Legacy `{"action": "APPROVE"}` on `PATCH /review`:** Retained as a deprecated input alias mapped internally to `"APPROVE_NEW"`, routing through the full Phase 3 atomic transaction, canonical/alias collision checks, domain checks, and `NEW_CANONICAL` + `resolved_name` lifecycle state. Legacy approvals cannot bypass Phase 3 invariants.
2. **Hardened `POST /ssks/candidates/entities/{id}/merge-as-alias`:**
   - Remains restricted to `require_admin`.
   - `PENDING` candidates merged via `/merge-as-alias` now pass `get_by_id_for_update`, verify `target.status == "ACTIVE"`, and atomically transition cleanly (`review_status="APPROVED"`, `resolution_outcome="MAPPED_EXISTING"`, `matched_entity_id=target_entity_id`, `resolved_name=target.preferred_name`, `created_alias_id`).
   - Already-`APPROVED` candidates are **blocked (`409 Conflict`) from retiring or reassigning `matched_entity_id`** (`retire_previous_canonical=true` or mismatched `target_entity_id`) because downstream C01/C02 consumers may already reference the issued canonical ID. Admins must use explicit canonical retirement (`POST /ssks/skills/{id}/retire` or `/roles/{id}/retire`) and `/aliases/*` endpoints instead.
   - Pre-existing Phase 0/1 test files (`test_auth_and_rbac.py`, `test_normalization_and_candidates.py`, `test_missing_apis_and_fixes.py`) and Phase 2 synthetic fixtures (`test_candidate_entity_phase2.py`) were updated cleanly to match `admin`-only review RBAC, required `review_note` on `REJECT`, safe `/merge-as-alias`, and `resolved_name` parity.

---

## 11. Tests Executed & Exact Results

### Targeted Phase 3 + Candidate + RBAC + Neon Compatibility Run
Command:
`services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests/test_candidate_entity_review_phase3.py services/shared-skill-knowledge/tests/test_candidate_entity_phase2.py services/shared-skill-knowledge/tests/test_auth_and_rbac.py services/shared-skill-knowledge/tests/test_normalization_and_candidates.py services/shared-skill-knowledge/tests/test_missing_apis_and_fixes.py services/shared-skill-knowledge/tests/test_postgres_neon_compatibility.py -v`

- **Result:** **`69 passed, 2 skipped` in `15.26s`** (`0` failed).

### Full SSKS Regression Suite
Command:
`services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests -v`

- **Result:** **`221 passed, 15 skipped` in `45.70s`** (`0` failed).

### Skipped Tests & Reasons (All `15` Environmental / Artifact Gates)
1. **`test_candidate_entity_review_phase3.py::test_phase3_postgres_select_for_update_concurrency_if_configured`** (`1`): skipped because `SSKS_PG_TEST_URL` is not set in this environment.
2. **`test_postgres_neon_compatibility.py::test_postgres_live_readonly_compatibility_if_configured`** (`1`): skipped because `SSKS_PG_TEST_URL` is not set.
3. **`test_ssks_migration.py::ExternalIdMigrationPostgresTests`** (`2`): skipped because no local PostgreSQL instance is running.
4. **`test_import_core_seed.py::DatabaseTests`** (`6`): skipped because live PostgreSQL seed-import tests are disabled/unavailable.
5. **`test_final_import_ready.py`** (`5`): skipped due to retired one-time migration comparison/backup/review/validation artifacts not present in the finalized seed folder.

---

## 12. Known Limitations & Concurrency Testing Distinction

- **SQLite vs Live PostgreSQL Concurrency Coverage:** All in-suite API and asyncio concurrency tests (`test_phase3_concurrent_reviews_resolve_candidate_only_once` plus SQLAlchemy transaction-rollback tests) executed against SQLite (`aiosqlite`) with CAS row-claim protection, while PostgreSQL `SELECT ... FOR UPDATE` SQL compilation and `check_candidate_lifecycle_consistency` were verified via `postgresql.dialect()` compilation tests ([test_postgres_neon_compatibility.py](../tests/test_postgres_neon_compatibility.py)). Live PostgreSQL `SELECT ... FOR UPDATE` + `pg_advisory_xact_lock` multi-connection execution (`test_phase3_postgres_select_for_update_concurrency_if_configured`) skipped because `SSKS_PG_TEST_URL` was not configured.

---

## 13. Environmental & Scope Confirmations

- **Live Neon Database:** Confirmed **not** connected to, queried, or migrated. Apply [005_candidate_entity_review_lifecycle.sql](../migrations/005_candidate_entity_review_lifecycle.sql) after `004_candidate_entity_pipeline_phase2.sql` during scheduled Neon deployment.
- **Other Services:** Confirmed **no** files were modified in C01, C02, C03, C04, API Gateway, Auth service, Admin frontend/UI, candidate relationships, or role/skill normalization.
