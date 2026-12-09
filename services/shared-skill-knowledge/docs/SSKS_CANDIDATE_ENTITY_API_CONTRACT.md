# Phase 1 — SSKS Candidate Entity Pipeline: API Contract & Implementation Specification

**Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)  
**Prerequisite Audit:** [`SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md`](SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md)  
**Design Mode:** Specification Only (zero code, schema, migration, or database edits)  
**Target Document:** `services/shared-skill-knowledge/docs/SSKS_CANDIDATE_ENTITY_API_CONTRACT.md`

---

## 1. Purpose and Architectural Boundaries

The Candidate Entity pipeline provides a governed intake, manual admin curation, and resolution-tracking workflow for unknown `SKILL` and `ROLE` concepts discovered by Skillaro services (C01, C02) or authorized staff.

### Architectural Boundaries
1. **Strict Separation from Normalization:**
   - `POST /ssks/normalize/skills` and `POST /ssks/normalize/roles` (`app/api/routers/normalization.py`) remain 100% read-only.
   - Normalization never auto-creates `candidate_entities` or `skill_aliases` / `role_aliases`, and candidate submission is never implemented as an extension of `/ssks/normalize/*`.
   - Only `status == "MATCHED"` with non-null `canonical_id` is authoritative; `SUGGESTED` items must never be auto-mapped or auto-approved.
2. **Strict Separation from Candidate Relationships:**
   - Candidate entities (`candidate_entities`) and candidate relationships (`candidate_skill_relationships`, `/ssks/candidates/relationships`) remain separate pipelines, tables, services, and queues.
3. **Downstream Ownership Independence (C01 & C02):**
   - SSKS owns `ssks.candidate_entities`, canonical `skills`/`roles`, aliases, domains, and external IDs.
   - C01 (`job_market.*`) and C02 (`skill_profile.*`) independently submit candidates, retain their own `candidate_skill_id` / `candidate_role_id` UUID references, and reconcile their own tables after querying SSKS resolution outcomes.
   - SSKS never reads or updates C01- or C02-owned tables.
4. **Deferred Scope:**
   - No LLM integration, auto-approval, confidence-based auto-mapping, RabbitMQ event publishing, background polling jobs, or consumer reconciliation code is implemented in this phase.
   - No changes to Auth service, API Gateway, or `SK-xxxxxx` / `RL-xxxxxx` canonical ID conventions.

---

## 2. Candidate Submission Request and Response Schemas

### 2.1 Field Evaluation Against Phase 0 Baseline

| Field | Status in Phase 0 | Phase 1 Specification | Purpose & Rationale |
|---|---|---|---|
| `entity_type` | Exists (`"SKILL" \| "ROLE"`) | **Required** (`"SKILL" \| "ROLE"`) | Separates skill and role namespaces, validation, and canonical target tables. |
| `submitted_name` | Exists (`Name255`) | **Required** (`str`, stripped, `1..255` chars + name-shape validation) | Original surface form discovered by submitter; rejects empty/prose/sentence inputs. |
| `description` | Exists (`Text`, nullable) | **Optional** (`str \| None`, max `2000` chars) | Human/service-provided definition to assist admin review. |
| `proposed_skill_type` | Exists (`SkillType \| None`) | **Optional** for `SKILL`, **forbidden** for `ROLE` | Hint for canonical `skills.skill_type`; admin may override on approval. |
| `proposed_skill_nature` | Exists (`SkillNature \| None`) | **Optional** for `SKILL`, **forbidden** for `ROLE` | Hint for canonical `skills.skill_nature`; admin may override on approval. |
| `proposed_domain_ids` | **Missing** | **Optional** (`list[Id50]`, default `[]`, max `20`, deduplicated) | Lets submitters (e.g., C02) propose existing active `DOM-*` IDs for reviewer consideration. |
| `source_component` | Exists (`str \| None`, unbounded) | **Required** (recommended) or Optional with server default (`1..50` chars, matches DB `String(50)`) | Identifies submitting system (`C01`, `C02`, `ADMIN_UI`, etc.). Prevents oversized DB errors. See Decision Register **DR-04**. |
| `source_reference` | Exists (`str \| None`, unbounded) | **Optional** (`str \| None`, max `255` chars, matches DB `String(255)`) | Traceable reference in the source system (e.g., `"5 job ads, e.g. topjobs:12345"`, `"C02-000011"`). |
| `submission_context` | **Missing** | **Optional** (`str \| None`, max `1000` chars) | Explains *why/where* the candidate was discovered (e.g., extraction context or frequency). |
| `normalization_context` | **Missing** | **Optional** (`CandidateNormalizationContext \| None`) | Optional normalization output (`status` in `SUGGESTED`/`UNMATCHED`, `matching_method`, `suggestions`) attached purely as admin review context. |
| `suggested_aliases` | **Deferred** (seen in C02 CSV) | **Deferred** (or optional review hint) | Deferred from core submission to avoid implying auto-aliases; admins add verified aliases during review. See Decision Register **DR-06**. |
| `submission_method` | **Missing** | **Optional** (`"MANUAL" \| "SERVICE" \| "LLM_PROPOSAL"`, default derived from auth if omitted) | Future-ready provenance classification (human vs automated pipeline vs future LLM). |
| `confidence_score` | **Missing** | **Optional** (`float \| None`, `0.0 <= x <= 1.0`) | Optional extractor/future-LLM confidence; informational only, never triggers auto-approval. |
| `model_name` | **Missing** | **Optional** (`str \| None`, max `150` chars) | Optional extractor/future-LLM model identifier for audit provenance. |
| `evidence_reference` | **Missing** | **Optional** (`str \| None`, max `500` chars) | Optional link/citation/excerpt supporting the proposal (future LLM / evidence provenance). |

### 2.2 Name Hygiene & Validation Rules (`submitted_name`)

`CandidateEntityCreate` (`app/schemas/candidates.py`) must reject empty strings, descriptions, and sentence-like prose before normalization or DB lookup:
1. Strip leading/trailing whitespace; require `1 <= len(submitted_name) <= 255`.
2. Reject control characters and line breaks (`\r`, `\n`, `\t`).
3. Reject sentence-like inputs:
   - Word-count cap: reject if `len(submitted_name.split()) > 12` (covers multi-word canonicals like `"Structured query language SQL"` while blocking job descriptions/sentences).
   - Sentence punctuation: reject trailing sentence terminators (`?`, `!`, or trailing `.` when not part of a known suffix/initialism, e.g., reject `"Must know Python."` while allowing `".NET"`, `"Node.js"`, `"ASP.NET"`), and reject internal sentence breaks matching `r"\.\s+[A-Za-z]"` or semicolons separating clauses (`;`).
4. Require at least one alphanumeric character (`any(ch.isalnum() for ch in submitted_name)`), rejecting pure punctuation/bullets.
5. Exact word-count and punctuation heuristics are flagged in **DR-05** for owner sign-off.

### 2.3 Submission Request Schema (`CandidateEntityCreate`)

```json
// Example 1: SKILL submission by C01 (with normalization SUGGESTED context)
{
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "description": "Stateful orchestration framework for multi-actor LLM workflows",
  "proposed_skill_type": "SOFTWARE_OR_TOOL",
  "proposed_skill_nature": "TECHNICAL",
  "proposed_domain_ids": ["DOM-IT"],
  "source_component": "C01",
  "source_reference": "14 job ads, e.g. topjobs:TJ-99412",
  "submission_context": "Extracted by JobBERT NER across 14 backend/AI engineering postings; not matched in SSKS.",
  "normalization_context": {
    "status": "SUGGESTED",
    "matching_method": "FUZZY_SUGGESTION",
    "suggestions": [
      {
        "canonical_id": "SK-001445",
        "preferred_name": "LangChain",
        "score": 0.8421
      }
    ]
  },
  "submission_method": "SERVICE",
  "confidence_score": 0.91,
  "model_name": "c01-skill-ner-v2",
  "evidence_reference": "job_market:role_profile_requirements:topjobs:TJ-99412"
}
```

```json
// Example 2: ROLE submission by C02 (UNMATCHED)
{
  "entity_type": "ROLE",
  "submitted_name": "AI Platform Engineer",
  "description": "Designs and operates internal ML/LLM inference and agent platforms.",
  "proposed_domain_ids": ["DOM-IT"],
  "source_component": "C02",
  "source_reference": "exp-rec-88219",
  "submission_context": "Candidate role from student experience record returned UNMATCHED by POST /ssks/normalize/roles.",
  "normalization_context": {
    "status": "UNMATCHED",
    "matching_method": null,
    "suggestions": []
  },
  "submission_method": "SERVICE"
}
```

**Note on `ROLE` validation:** Existing `CandidateEntityCreate.validate_role_fields` (`app/schemas/candidates.py`, lines 24–31) must continue rejecting `proposed_skill_type` or `proposed_skill_nature` on `ROLE` submissions with `422 Unprocessable Entity`.

### 2.4 Submission Response Schema (`CandidateEntityOut`)

```json
{
  "candidate_entity_id": "7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11",
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "normalized_name": "langgraph",
  "description": "Stateful orchestration framework for multi-actor LLM workflows",
  "proposed_skill_type": "SOFTWARE_OR_TOOL",
  "proposed_skill_nature": "TECHNICAL",
  "proposed_domain_ids": ["DOM-IT"],
  "source_component": "C01",
  "source_reference": "14 job ads, e.g. topjobs:TJ-99412",
  "submission_context": "Extracted by JobBERT NER across 14 backend/AI engineering postings; not matched in SSKS.",
  "normalization_context": {
    "status": "SUGGESTED",
    "matching_method": "FUZZY_SUGGESTION",
    "suggestions": [
      {
        "canonical_id": "SK-001445",
        "preferred_name": "LangChain",
        "score": 0.8421
      }
    ]
  },
  "submission_method": "SERVICE",
  "confidence_score": 0.91,
  "model_name": "c01-skill-ner-v2",
  "evidence_reference": "job_market:role_profile_requirements:topjobs:TJ-99412",
  "review_status": "PENDING",
  "resolution_outcome": null,
  "canonical_id": null,
  "matched_entity_id": null,
  "canonical_preferred_name": null,
  "created_alias_id": null,
  "review_note": null,
  "submission_count": 1,
  "submitted_by": null,
  "created_at": "2026-12-02T10:30:00Z",
  "updated_at": "2026-12-02T10:30:00Z",
  "reviewed_at": null,
  "reviewed_by": null,
  "submissions": [
    {
      "submission_id": "0a9a2e9c-2a4a-40e0-9f5c-11aa22bb33cc",
      "source_component": "C01",
      "source_reference": "14 job ads, e.g. topjobs:TJ-99412",
      "submission_context": "Extracted by JobBERT NER across 14 backend/AI engineering postings; not matched in SSKS.",
      "submission_method": "SERVICE",
      "confidence_score": 0.91,
      "model_name": "c01-skill-ner-v2",
      "evidence_reference": "job_market:role_profile_requirements:topjobs:TJ-99412",
      "submitted_by": null,
      "created_at": "2026-12-02T10:30:00Z"
    }
  ]
}
```

*Backward-compatibility note:* Retaining `matched_entity_id` alongside `canonical_id` (populated identically on resolution) preserves compatibility with existing Phase 0 clients/tests while providing clearer naming.

---

## 3. Candidate Duplicate Handling & Normalization Scenarios

### 3.1 Behavior by Normalization Outcome

| Normalization Outcome | Consumer Responsibility | SSKS Candidate Submission Behavior |
|---|---|---|
| **A. `MATCHED` (`canonical_id != null`)** | Use `canonical_id` directly; do **not** submit a candidate. | If submitted anyway, SSKS detects the active canonical name or verified alias and rejects with `409 Conflict` (returning the existing `canonical_id` in the conflict response). |
| **B. `SUGGESTED` (`canonical_id == null`)** | Never auto-map or auto-create an alias. Optionally pass `suggestions` inside `normalization_context` and submit as a candidate. | SSKS creates (or reuses) a `PENDING` candidate, persists `normalization_context` for admin visibility, and never auto-maps or creates aliases. |
| **C. `UNMATCHED` (`canonical_id == null`)** | Submit `submitted_name` as a candidate; retain `candidate_entity_id` locally as `CANDIDATE`. | SSKS creates (or reuses) a `PENDING` candidate without creating any canonical entity or alias. |

### 3.2 Duplicate Candidate Submission Rules

1. **Canonical / Verified-Alias Pre-Check (`ACTIVE` Scope):**
   - Compute `norm = normalize_name(data.submitted_name)`.
   - Fix Phase 0 gap (**G8**): check `list_id_name_pairs(active_only=True)` for canonical names and `find_verified_by_normalized(norm)` joined with `ACTIVE` canonical entities. If an `ACTIVE` canonical entity or `VERIFIED` alias matches `norm`, return `409 Conflict` with structured metadata (`canonical_id`, `canonical_preferred_name`, `match_source`).
   - A `RETIRED` canonical name must not silently block a new candidate submission unless explicitly mapped/aliased (see **DR-07**).
2. **Existing `PENDING` Candidate Match (`(entity_type, normalized_name)`):**
   - When a `PENDING` candidate already exists for `(entity_type, norm)`:
     - **Reuse the existing `candidate_entity_id`** so admins review a single consolidated queue item instead of duplicates.
     - **Preserve multi-service provenance:** Insert a new row in `candidate_entity_submissions` recording the new caller's `source_component`, `source_reference`, `submission_context`, `normalization_context`, `submission_method`, `confidence_score`, `model_name`, `evidence_reference`, and `submitted_by` (deduplicating exact identical `(candidate_entity_id, source_component, source_reference)` retries).
     - Increment `submission_count` and update `updated_at` on `candidate_entities`.
     - **HTTP Status Compatibility:** Recommend returning `200 OK` with `CandidateEntityOut` (so C01/C02 receive the reused `candidate_entity_id` cleanly) — **note conflict:** C01's current `SSKSClient.submit_candidate` (`services/job-market-intelligence-engine/app/integrations/ssks.py`) only accepts `201` and `409`, and `tests/test_normalization_and_candidates.py` asserts `409`. See **DR-01** for the choice between `200 OK` (coordinated C01 update) vs `409 Conflict` with provenance-recorded body.
3. **Previously `APPROVED` Candidate Match:**
   - If a prior candidate was `APPROVED` as `NEW_CANONICAL` or `MAPPED_EXISTING` with a `VERIFIED` alias, Step 1 catches it via canonical/verified-alias lookup (`409 Conflict`).
   - If a prior candidate was `APPROVED` as `MAPPED_EXISTING` **without** creating a verified alias (because the admin judged the submitted term non-synonymous), an identical `(entity_type, norm)` resubmission should check prior `APPROVED` (`MAPPED_EXISTING`) candidates and return `409 Conflict` referencing the resolved `canonical_id` and `existing_candidate_entity_id` (unless an admin overrides directly).
4. **Previously `REJECTED` Candidate Match:**
   - Rejected records are preserved permanently in `candidate_entities`.
   - Because the partial unique index enforces uniqueness only `WHERE review_status = 'PENDING'`, a new submission for a previously `REJECTED` `(entity_type, norm)` may create a **new** `PENDING` candidate record (with a new `candidate_entity_id`) while surfacing `prior_rejections_count` / history to the admin reviewer (see **DR-08**).

---

## 4. Candidate Lifecycle and Status Transitions

*(See [`SSKS_CANDIDATE_ENTITY_LIFECYCLE.md`](SSKS_CANDIDATE_ENTITY_LIFECYCLE.md) for the full state diagram and transition matrix.)*

### 4.1 Separation of Status, Outcome, and Canonical ID

To preserve backward compatibility with existing `review_status` and `matched_entity_id` columns while removing Phase 0 ambiguity (**G2**), SSKS separates three concepts on `candidate_entities`:

| Concept | Column / Field | Allowed Values | Meaning |
|---|---|---|---|
| **Review Status** | `review_status` (existing) | `"PENDING"`, `"APPROVED"`, `"REJECTED"` | Workflow stage of the candidate queue item. |
| **Resolution Outcome** | `resolution_outcome` (new) | `null` (when `PENDING`), `"NEW_CANONICAL"`, `"MAPPED_EXISTING"`, `"REJECTED"` | Exact final disposition chosen by the admin. |
| **Final Canonical ID** | `matched_entity_id` (existing, aliased/exposed also as `canonical_id`) | `SK-*` / `RL-*` when `APPROVED`; strictly `null` when `PENDING` or `REJECTED` | Authoritative SSKS canonical identifier for downstream reconciliation. |

### 4.2 Permitted Transitions

- `NULL -> PENDING` (`POST /ssks/candidates/entities`)
- `PENDING -> PENDING` (duplicate pending submission appends provenance to `candidate_entity_submissions`)
- `PENDING -> APPROVED` (`resolution_outcome = "NEW_CANONICAL"`, sets `matched_entity_id`, `reviewed_by`, `reviewed_at`)
- `PENDING -> APPROVED` (`resolution_outcome = "MAPPED_EXISTING"`, sets `matched_entity_id`, optional `created_alias_id`, `reviewed_by`, `reviewed_at`)
- `PENDING -> REJECTED` (`resolution_outcome = "REJECTED"`, `matched_entity_id = null`, `reviewed_by`, `reviewed_at`)
- **Terminal invariants:**
  - `REJECTED` is strictly terminal (`409 Conflict` on any review/merge attempt).
  - `APPROVED` (`NEW_CANONICAL` or `MAPPED_EXISTING`) cannot be re-reviewed via `/review` (`409 Conflict`). Any post-approval alias consolidation (existing `/merge-as-alias`) is governed by **DR-03**.

---

## 5. Admin Review Request and Response Contracts

### 5.1 Unified Review Endpoint (`PATCH /ssks/candidates/entities/{candidate_entity_id}/review`)

Replaces binary `APPROVE`/`REJECT` with an explicit three-outcome discriminated payload (matching the Refine & Verify pattern from `CandidateRelationshipReview`, while keeping entity-specific semantics clean).

#### Request Schema (`CandidateEntityReview`)

```python
ReviewOutcomeAction = Literal["APPROVE_NEW", "MAP_EXISTING", "REJECT"]
```

| Field | `APPROVE_NEW` | `MAP_EXISTING` | `REJECT` | Notes |
|---|---|---|---|---|
| `action` | `"APPROVE_NEW"` (req) | `"MAP_EXISTING"` (req) | `"REJECT"` (req) | Discriminator. (See **DR-09** on legacy `"APPROVE"` deprecation/alias). |
| `preferred_name` | Optional override (`Name255`), defaults to `candidate.submitted_name` | Forbidden (`null`) | Forbidden (`null`) | Lets admin clean casing/typos/wording before creating canonical entity. |
| `description` | Optional override (`str \| None`), defaults to `candidate.description` | Forbidden (`null`) | Forbidden (`null`) | Never overwrites existing canonical description on `MAP_EXISTING`. |
| `skill_type` | Required for `SKILL` (override or `candidate.proposed_skill_type`); forbidden for `ROLE` | Forbidden | Forbidden | Validated against `SkillType`. |
| `skill_nature` | Optional for `SKILL` (override or `candidate.proposed_skill_nature`); forbidden for `ROLE` | Forbidden | Forbidden | Validated against `SkillNature`. |
| `domain_ids` | Optional `list[Id50]` (default `[]`) | Optional `list[Id50]` (default `[]`, additive only) | Forbidden | Must reference existing `ACTIVE` domains in `domains`. |
| `aliases` | Optional `list[AliasCreate]` (max `20`) | Forbidden (use `create_alias`/`alias_text`) | Forbidden | Explicitly approved `VERIFIED` (or `UNVERIFIED`) aliases created with the new canonical entity. |
| `add_submitted_name_as_alias` | Optional `bool` (default `false`) | Forbidden | Forbidden | If admin edited `preferred_name` so it differs from `submitted_name`, explicitly opts into adding `submitted_name` as a `VERIFIED` alias. |
| `external_ids` | Optional `list[ExternalIdCreate]` (`source_id`, `external_identifier`) | Optional `list[ExternalIdCreate]` | Forbidden | Persisted only when `source_id` exists in `knowledge_sources` and `(source_id, external_identifier)` is unique. |
| `target_entity_id` | Forbidden | **Required** (`Id50`: `SK-*` or `RL-*`) | Forbidden | Must exist and have `status == "ACTIVE"`. |
| `create_alias` | Forbidden | Optional `bool` (default `false`) | Forbidden | **Explicit opt-in required.** Never auto-creates an alias unless admin sets `true`. |
| `alias_text` | Forbidden | Optional `Name255` (defaults to `candidate.submitted_name` when `create_alias=true`) | Forbidden | Ignored/forbidden when `create_alias=false`. |
| `alias_verification_status` | Forbidden | Optional `"VERIFIED" \| "UNVERIFIED"` (default `"VERIFIED"`) | Forbidden | Only `VERIFIED` aliases affect normalization. |
| `source_id` | Optional `uuid.UUID \| None` | Optional `uuid.UUID \| None` | Forbidden | Optional FK to `knowledge_sources` for created aliases. |
| `review_note` | Optional `str \| None` | Optional `str \| None` | **Required** (`min_length=1`) | Audit rationale (requiring reason on rejection is flagged in **DR-10**). |

### 5.2 Realistic JSON Examples for All Three Outcomes

#### Outcome A Example — `SKILL` Approved as New Canonical (`APPROVE_NEW`)
Request (`PATCH /ssks/candidates/entities/7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11/review`):
```json
{
  "action": "APPROVE_NEW",
  "preferred_name": "LangGraph",
  "description": "Stateful multi-actor orchestration framework built on LangChain.",
  "skill_type": "SOFTWARE_OR_TOOL",
  "skill_nature": "TECHNICAL",
  "domain_ids": ["DOM-IT"],
  "aliases": [
    { "alias_text": "LangGraph.js", "verification_status": "VERIFIED" }
  ],
  "review_note": "Verified industry framework with distinct graph-state execution model."
}
```
Response (`200 OK`):
```json
{
  "candidate_entity_id": "7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11",
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "normalized_name": "langgraph",
  "review_status": "APPROVED",
  "resolution_outcome": "NEW_CANONICAL",
  "canonical_id": "SK-001885",
  "matched_entity_id": "SK-001885",
  "canonical_preferred_name": "LangGraph",
  "created_alias_id": null,
  "assigned_domain_ids": ["DOM-IT"],
  "review_note": "Verified industry framework with distinct graph-state execution model.",
  "reviewed_at": "2026-12-02T11:15:00Z",
  "reviewed_by": "11111111-1111-1111-1111-111111111111"
}
```

#### Outcome B Example — `ROLE` Mapped to Existing Canonical with Explicit Alias (`MAP_EXISTING`)
Request (`PATCH /ssks/candidates/entities/a1b2c3d4-1111-4222-8333-444455556666/review`):
```json
{
  "action": "MAP_EXISTING",
  "target_entity_id": "RL-000047",
  "create_alias": true,
  "alias_text": "AI Platform Engineer",
  "alias_verification_status": "VERIFIED",
  "domain_ids": [],
  "review_note": "Maps to canonical AI Engineer (RL-000047) with explicit verified alias."
}
```
Response (`200 OK`):
```json
{
  "candidate_entity_id": "a1b2c3d4-1111-4222-8333-444455556666",
  "entity_type": "ROLE",
  "submitted_name": "AI Platform Engineer",
  "normalized_name": "ai platform engineer",
  "review_status": "APPROVED",
  "resolution_outcome": "MAPPED_EXISTING",
  "canonical_id": "RL-000047",
  "matched_entity_id": "RL-000047",
  "canonical_preferred_name": "AI Engineer",
  "created_alias_id": "9c21d111-3a45-4c67-9a89-0123456789ab",
  "assigned_domain_ids": [],
  "review_note": "Maps to canonical AI Engineer (RL-000047) with explicit verified alias.",
  "reviewed_at": "2026-12-02T11:20:00Z",
  "reviewed_by": "11111111-1111-1111-1111-111111111111"
}
```

#### Outcome C Example — `SKILL` Rejected (`REJECT`)
Request (`PATCH /ssks/candidates/entities/b2c3d4e5-2222-4333-8444-555566667777/review`):
```json
{
  "action": "REJECT",
  "review_note": "Submitted token 'Fast-paced environment' is a workplace trait, not a technical or behavioural skill."
}
```
Response (`200 OK`):
```json
{
  "candidate_entity_id": "b2c3d4e5-2222-4333-8444-555566667777",
  "entity_type": "SKILL",
  "submitted_name": "Fast-paced environment",
  "normalized_name": "fast-paced environment",
  "review_status": "REJECTED",
  "resolution_outcome": "REJECTED",
  "canonical_id": null,
  "matched_entity_id": null,
  "canonical_preferred_name": null,
  "created_alias_id": null,
  "assigned_domain_ids": [],
  "review_note": "Submitted token 'Fast-paced environment' is a workplace trait, not a technical or behavioural skill.",
  "reviewed_at": "2026-12-02T11:25:00Z",
  "reviewed_by": "11111111-1111-1111-1111-111111111111"
}
```

---

## 6. New Canonical Approval Behavior (`APPROVE_NEW`)

1. Verify `candidate.review_status == "PENDING"` (`409` otherwise).
2. Resolve `effective_name = (review.preferred_name or candidate.submitted_name).strip()` and `norm_name = normalize_name(effective_name)`.
3. Validate `skill_type` (required for `SKILL`) and `skill_nature` (`SKILL` only), and verify no `SKILL`/`ROLE` canonical or `VERIFIED` alias collides with `norm_name` (`409` on collision).
4. Validate domain assignments: for `SKILL`, validate all `domain_ids` exist and have `status == "ACTIVE"` (`404` if missing, `422` if `RETIRED`/`INACTIVE`); for `ROLE`, allow at most one `ACTIVE` domain (`domain_id` or `domain_ids` of length ≤ 1).
5. Validate all requested `aliases` (and `submitted_name` if `add_submitted_name_as_alias=True`) against alias collision rules (Section 9) and external IDs against `knowledge_sources`.
6. Within one atomic transaction:
   - Generate canonical `SK-xxxxxx` or `RL-xxxxxx` via `generate_prefixed_sequence_id` with collision retry.
   - Insert `Skill` or `Role` (`status="ACTIVE"`).
   - Flush canonical record before inserting child FKs.
   - Insert `SkillDomain` / `RoleDomain` rows, `SkillAlias` / `RoleAlias` rows, and any `SkillExternalId` / `RoleExternalId` rows.
   - Update `candidate_entities`: `review_status="APPROVED"`, `resolution_outcome="NEW_CANONICAL"`, `matched_entity_id=<canonical_id>`, `resolved_name=effective_name`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
7. Commit transaction, then invalidate only the affected `TaxonomyCache` slot (`invalidate_skills()` or `invalidate_roles()`).

---

## 7. Map-to-Existing Behavior (`MAP_EXISTING`)

1. Verify `candidate.review_status == "PENDING"` (`409` otherwise).
2. Fetch `target_entity_id` from `skills` (if `SKILL`) or `roles` (if `ROLE`). Reject with `404` if missing, or `422` if `target.status != "ACTIVE"`.
3. **Never** create a new canonical entity and **never** overwrite `target.preferred_name` or `target.description`.
4. **Explicit Alias Creation Only:**
   - If `create_alias == False` (default): do **not** create any alias row; `created_alias_id = null`.
   - If `create_alias == True`: compute `alias_text = (review.alias_text or candidate.submitted_name).strip()` and run full alias validation & collision checks (Section 9). Insert `SkillAlias` or `RoleAlias` with `verification_status = review.alias_verification_status` (default `"VERIFIED"`).
5. **Domain Associations:** For `SKILL`, verify `ACTIVE` domains exist and add missing `SkillDomain` links idempotently without removing existing domains. For `ROLE`, if a single `domain_id` (or single-item `domain_ids`) is provided, update `roles.domain_id` (`0..1` cardinality).
6. Update `candidate_entities`: `review_status="APPROVED"`, `resolution_outcome="MAPPED_EXISTING"`, `matched_entity_id=target_entity_id`, `created_alias_id=<alias_id or null>`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
7. Commit atomically and invalidate only the affected `TaxonomyCache` slot if an alias was added/verified.

---

## 8. Rejection Behavior (`REJECT`)

1. Verify `candidate.review_status == "PENDING"` (`409` otherwise).
2. Require non-empty `review_note` (audit reason; see **DR-10**).
3. Update `candidate_entities`: `review_status="REJECTED"`, `resolution_outcome="REJECTED"`, `matched_entity_id=null`, `created_alias_id=null`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
4. Preserve all `candidate_entity_submissions` provenance rows and original submission fields intact.
5. Create zero canonical entities, zero aliases, zero domain associations, and perform no cache invalidation.

---

## 9. Alias Validation and Collision Rules

Reuses and tightens `AliasService` (`app/services/aliases.py`) and `CandidateService.merge_candidate_as_alias`:
1. **Same-Entity Duplicate Alias (`409 Conflict`):** Reject if `(entity_id, normalized_alias)` already exists in `skill_aliases` / `role_aliases` (regardless of `verification_status`).
2. **No Silent Alias Reassignment (`409 Conflict`):** If `normalized_alias` already exists as a `VERIFIED` alias on a *different* canonical entity, reject with `409` identifying the owning `canonical_id`. Reassignment must remain an explicit admin operation on `/ssks/aliases/*`, never an implicit side effect of candidate review.
3. **Canonical Name Collision (`409 Conflict`):**
   - Reject creating a `VERIFIED` alias if `normalized_alias == normalize_name(other.preferred_name)` for any `ACTIVE` canonical entity `other.id != target_entity_id` (and reject if `normalized_alias == normalize_name(target.preferred_name)` to avoid redundant self-aliases).
   - Conversely, on `APPROVE_NEW`, reject creating a new canonical entity if `normalize_name(effective_name)` collides with any existing `VERIFIED` alias (`find_verified_by_normalized`), closing Phase 0 gap **G7**.
4. **Intra-Payload Duplicate Guard (`422 Unprocessable Entity`):** Reject `APPROVE_NEW` if `aliases` in the same request contain duplicate `normalized_alias` values or match `norm_name`.
5. **Non-Synonym Guardrail:** Candidate submission never creates an alias; `MAP_EXISTING` defaults `create_alias = false`, requiring explicit admin confirmation that the term is a true synonym rather than a broader/narrower/related concept (related concepts belong in `skill_relationships` / `candidate_skill_relationships`, not `skill_aliases`).

---

## 10. Domain Association Rules

Uses `domains`, `skill_domains` (`Skill → 0..N domains`), and `roles.domain_id` (`Role → 0..1 domain`) (`app/models/core.py`, `app/models/relationships.py`) without auto-creating domains.

| Scenario | Domain Validation & Persistence Rule |
|---|---|
| **New Canonical Skill (`APPROVE_NEW`)** | Admin selects 0 or more existing `ACTIVE` domains (`domain_ids`). SSKS verifies each domain exists (`404` if absent) and `status == "ACTIVE"` (`422` if inactive/retired), then inserts `(skill_id, domain_id)` rows in `skill_domains` atomically. |
| **New Canonical Role (`APPROVE_NEW`)** | Admin selects 0 or 1 existing `ACTIVE` domain (`domain_id` or single-item `domain_ids`). SSKS verifies the domain is `ACTIVE` and persists `roles.domain_id` atomically (`NULL` if unassigned; > 1 domain rejected with `422`). |
| **Existing Canonical Skill (`MAP_EXISTING`)** | Optional additive association: inserts any `domain_ids` not already in `skill_domains` idempotently; **never deletes** existing domain associations on the target skill. |
| **Existing Canonical Role (`MAP_EXISTING`)** | Optional single-domain update: if `domain_id` (or single-item `domain_ids`) is provided, sets/updates `roles.domain_id`; if omitted, preserves the target role's existing `domain_id`. |
| **Missing Domain Needed** | Admin must create the domain separately via `POST /ssks/domains/` (`require_admin`) outside the candidate approval transaction. |

---

## 11. Transaction and Concurrency Requirements

1. **Single Atomic Unit of Work:**
   - Refactor `CandidateRepository` write paths (and reusable `DomainAssociationRepository` / alias / external-ID helpers) to support `flush()` without premature `commit()`, following `CandidateRelationshipRepository.approve_and_create_canonical` (`app/repositories/relationships.py`, lines 190–240).
   - Either all artifacts (canonical `Skill`/`Role`, aliases, domain links, external IDs, `CandidateEntity` resolution) commit together, or the entire transaction rolls back leaving `CandidateEntity` in `PENDING`.
2. **Concurrent Approval of the Same Candidate:**
   - Under PostgreSQL, lock the candidate row with `SELECT ... FOR UPDATE` (`with_for_update()` when dialect is `postgresql`) inside the review transaction and re-verify `review_status == "PENDING"`. The second concurrent reviewer receives `409 Conflict`.
3. **Concurrent Approval of Duplicate / Colliding Candidates & Canonical Creation:**
   - Enforce a **database partial unique index** on `candidate_entities (entity_type, normalized_name) WHERE review_status = 'PENDING'` (PostgreSQL) so concurrent duplicate submissions cannot create two `PENDING` rows.
   - Enforce **database uniqueness** on canonical active normalized names (or functional unique index `LOWER(TRIM(preferred_name))` if compatible, plus application-level `normalize_name` check under lock) and unique index on `(normalized_alias)` `WHERE verification_status = 'VERIFIED'` for `skill_aliases` and `role_aliases` (see **DR-11**).
   - Preserve `generate_prefixed_sequence_id` (`SK-xxxxxx`, `RL-xxxxxx`) with retry on `ConflictError`; optionally serialize `SK-`/`RL-` allocation in PostgreSQL using `pg_advisory_xact_lock` inside the retry loop to eliminate concurrent ID collisions without changing ID format.
4. **Targeted Cache Invalidation:**
   - Only after `commit()` succeeds: call `taxonomy_cache.invalidate_skills()` for `entity_type == "SKILL"` or `taxonomy_cache.invalidate_roles()` for `entity_type == "ROLE"`. Never call `invalidate_all()` for a single-type candidate review, and never invalidate on `REJECT` or `MAP_EXISTING` when `create_alias=false`.

---

## 12. Authentication and Reviewer Identity

Follows `app/core/security.py` and `app/api/dependencies.py` without modifying Auth or Gateway:

| Operation | Allowed Callers | Auth Dependency | Identity / Audit Rule |
|---|---|---|---|
| **Submit candidate** (`POST /entities`) | `hr`, `admin` JWT or `X-Internal-Service-Key` / `X-Service-Key` | `require_hr_admin_or_service` | If human JWT, record `submitted_by = principal.user_id`. If internal service key, `submitted_by = null` and `source_component` identifies service. |
| **Read / poll candidate status** (`GET /entities`, `GET /entities/{id}`, `POST /entities/status`) | `hr`, `admin` JWT or `X-Internal-Service-Key` / `X-Service-Key` | `require_hr_admin_or_service` | Fixes Phase 0 gap **G10**: enables C01/C02 reconciliation while blocking regular end-users (`role == "user"`) with `403`. |
| **Admin review** (`PATCH /entities/{id}/review`, `POST /entities/{id}/merge-as-alias`) | `admin` JWT only (recommended) | `require_admin` (see **DR-02**) | `reviewed_by = principal.user_id` strictly from verified JWT; `X-Reviewer-Id` header is ignored; service keys receive `403`. |
| **Unauthenticated / unconfigured** | — | Fail-closed (`401` / `503`) | Missing/invalid/expired JWT or service key returns `401`; missing `JWT_SECRET`/`AUTH_URL`/`INTERNAL_SERVICE_KEY` returns `503`. |

*Frontend implication:* Next.js admin UI routes (`/admin/candidates`) must proxy SSKS requests through Next.js Server Actions / Route Handlers reading the `httpOnly` `session` cookie (`frontend/src/lib/auth.ts`) and attaching `Authorization: Bearer <jwt>`.

---

## 13. Candidate Retrieval / Status Contract for Consumers

### 13.1 Single Candidate Retrieval (`GET /ssks/candidates/entities/{candidate_entity_id}`)

Accessible via `X-Internal-Service-Key` or `hr`/`admin` JWT. Exposes all fields needed by C01/C02 to reconcile their `candidate_skill_id` / `candidate_role_id` columns independently:

```json
{
  "candidate_entity_id": "7f3d4f8a-8f0a-4a53-b0b7-6b0b6b289c11",
  "entity_type": "SKILL",
  "submitted_name": "LangGraph",
  "normalized_name": "langgraph",
  "review_status": "APPROVED",
  "resolution_outcome": "NEW_CANONICAL",
  "canonical_id": "SK-001885",
  "matched_entity_id": "SK-001885",
  "canonical_preferred_name": "LangGraph",
  "created_alias_id": null,
  "review_note": "Verified industry framework with distinct graph-state execution model.",
  "submission_count": 1,
  "created_at": "2026-12-02T10:30:00Z",
  "updated_at": "2026-12-02T11:15:00Z",
  "reviewed_at": "2026-12-02T11:15:00Z",
  "reviewed_by": "11111111-1111-1111-1111-111111111111"
}
```

### 13.2 Queue Filtering (`GET /ssks/candidates/entities`)

Extend existing filters (`limit`, `offset`, `entity_type`, `review_status`) with:
- `resolution_outcome`: `"NEW_CANONICAL" | "MAPPED_EXISTING" | "REJECTED"`
- `source_component`: `str`
- `search`: `str` (case-insensitive match on `submitted_name`, `normalized_name`, `matched_entity_id`, or `candidate_entity_id`)
- `reviewed_after`: `datetime` (supports incremental reconciliation polling)

### 13.3 Batch Status Lookup (`POST /ssks/candidates/entities/status`)

Allows C01/C02 to reconcile up to 500 `candidate_entity_id` UUIDs in a single request without N+1 HTTP calls:
- **Request:** `{"candidate_entity_ids": ["7f3d4f8a-...", "a1b2c3d4-..."]}` (`min_length=1`, `max_length=500`)
- **Response:** `{"results": [<CandidateResolutionStatusItem>, ...], "not_found_ids": [...]}` containing `candidate_entity_id`, `entity_type`, `review_status`, `resolution_outcome`, `canonical_id`, `matched_entity_id`, `canonical_preferred_name`, `created_alias_id`, `reviewed_at`, `updated_at`.
- **Event / Polling Readiness:** The deterministic `resolution_outcome` + `canonical_id` + `updated_at` payload maps 1:1 to a future webhook/RabbitMQ event envelope without changing consumer reconciliation logic.

---

## 14. Future LLM Compatibility

- **Schema Support:** `submission_method` (`"MANUAL" | "SERVICE" | "LLM_PROPOSAL"`), `confidence_score` (`0.0..1.0`), `model_name`, `evidence_reference` stored on `candidate_entity_submissions` (and surfaced in `CandidateEntityOut`).
- **Governance Guarantee:** LLM-sourced candidates follow the exact same `PENDING` queue, duplicate checks, name-hygiene validation, and mandatory human admin review. Confidence scores are informational only and never bypass manual approval.

---

## 15. Error Responses and Validation Rules

| HTTP Status | Trigger Condition |
|---|---|
| `401 Unauthorized` | Missing/malformed/expired Bearer JWT, invalid `X-Internal-Service-Key`. |
| `403 Forbidden` | `user` role accessing any candidate endpoint; `hr` or service key calling admin review/merge; invalid role claim. |
| `404 Not Found` | `candidate_entity_id`, `target_entity_id`, `domain_ids[*]`, or `source_id` does not exist. |
| `409 Conflict` | `submitted_name` matches active canonical name or verified alias; candidate already reviewed (`review_status != "PENDING"`); target alias/canonical collision; post-approval alias conflict; duplicate pending concurrency conflict. |
| `422 Unprocessable Entity` | Empty/prose/sentence `submitted_name`; `ROLE` with skill fields; missing `skill_type` on `APPROVE_NEW` skill; invalid `SkillType`/`SkillNature`; missing `review_note` on `REJECT`; inactive/retired `target_entity_id` or `domain_id`; `> 500` items in batch lookup. |
| `503 Service Unavailable` | Unconfigured `JWT_SECRET`, `AUTH_URL`, or `INTERNAL_SERVICE_KEY` (fail closed). |

---

## 16. Database Changes Required

All DDL changes must be applied to `app/models/candidates.py`, an idempotent SQL migration under `services/shared-skill-knowledge/migrations/`, `infrastructure/neon/setup.sql`, and `EXPECTED_NEON_V2_SCHEMA` in `scripts/migration/common.py`.

1. **Alter `ssks.candidate_entities`:**
   - Add `proposed_domain_ids` (`jsonb` / JSON array of `varchar(50)`, nullable or default `'[]'`) — or normalized join/text array compatible with SQLite & Postgres (`JSON` SQLAlchemy type works in both SQLite and Postgres!).
   - Add `submission_context` (`text`, nullable).
   - Add `normalization_context` (`json` / `jsonb`, nullable).
   - Add `resolution_outcome` (`varchar(50)`, nullable; `CHECK (resolution_outcome IN ('NEW_CANONICAL', 'MAPPED_EXISTING', 'REJECTED') OR resolution_outcome IS NULL)`).
   - Add `resolved_name` (`varchar(255)`, nullable — stores admin-edited `preferred_name` while keeping `submitted_name` immutable).
   - Add `created_alias_id` (`uuid`, nullable — records alias created during `MAP_EXISTING` when `create_alias=true`).
   - Add `submission_count` (`integer`, NOT NULL, default `1`).
   - Add `submitted_by` (`uuid`, nullable).
   - Add `updated_at` (`timestamptz`, NOT NULL, default `now()`).
   - Reconcile missing Phase 0 `CHECK` constraints and indexes (`ix_candidate_entities_normalized_name`, `ix_candidate_entities_review_status`) in `infrastructure/neon/setup.sql`.
   - Add partial unique index `uq_candidate_entities_pending_type_norm ON candidate_entities (entity_type, normalized_name) WHERE review_status = 'PENDING'` (Postgres/SQLite both support partial unique indexes!).
2. **Create `ssks.candidate_entity_submissions` (Child Provenance Table):**
   - `submission_id` (`uuid`, PK)
   - `candidate_entity_id` (`uuid`, FK -> `candidate_entities.candidate_entity_id` `ON DELETE CASCADE`, indexed)
   - `source_component` (`varchar(50)`, NOT NULL)
   - `source_reference` (`varchar(255)`, nullable)
   - `submission_context` (`text`, nullable)
   - `normalization_context` (`json`/`jsonb`, nullable)
   - `submission_method` (`varchar(30)`, NOT NULL, default `'SERVICE'`)
   - `confidence_score` (`double precision`, nullable)
   - `model_name` (`varchar(150)`, nullable)
   - `evidence_reference` (`varchar(500)`, nullable)
   - `submitted_by` (`uuid`, nullable)
   - `created_at` (`timestamptz`, NOT NULL, default `now()`)
3. **Optional Alias Table Index Hardening (see DR-11):**
   - Verify/add partial unique index on `skill_aliases (normalized_alias) WHERE verification_status = 'VERIFIED'` and `role_aliases (normalized_alias) WHERE verification_status = 'VERIFIED'`.

---

## 17. Proposed Endpoint List

| Method & Path | Status | Auth | Purpose |
|---|---|---|---|
| `POST /ssks/candidates/entities` | **Update** | `require_hr_admin_or_service` | Submit candidate `SKILL` or `ROLE`; reuse & append provenance on `PENDING` duplicate. |
| `GET /ssks/candidates/entities` | **Update** | `require_hr_admin_or_service` | List/filter candidates (`entity_type`, `review_status`, `resolution_outcome`, `source_component`, `search`, `reviewed_after`). |
| `GET /ssks/candidates/entities/{candidate_entity_id}` | **Update** | `require_hr_admin_or_service` | Retrieve full candidate detail, provenance submissions, and resolution outcome (`canonical_id`). |
| `POST /ssks/candidates/entities/status` | **New** | `require_hr_admin_or_service` | Batch resolution-status lookup for up to 500 `candidate_entity_ids` (C01/C02 reconciliation). |
| `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` | **Update** | `require_admin` (see **DR-02**) | Unified 3-outcome review (`APPROVE_NEW`, `MAP_EXISTING`, `REJECT`) with atomic canonical/alias/domain writes. |
| `POST /ssks/candidates/entities/{candidate_entity_id}/merge-as-alias` | **Retain / Clarify** | `require_admin` | Existing post-approval consolidation endpoint (scope governed by **DR-03**). |

---

## 18. Acceptance Criteria for Implementation Phases

1. **Independence & Normalization Safety:** All existing normalization tests pass unchanged; submitting or fuzzily matching terms never auto-creates candidates or aliases.
2. **Strict Submission Validation:** Empty, multiline, >12-word prose, or sentence-like `submitted_name` values fail with `422`; `ROLE` submissions with skill fields fail with `422`; C01 and C02 payloads succeed independently.
3. **Multi-Service Duplicate Provenance:** Submitting an already-`PENDING` `(entity_type, normalized_name)` from C01 then C02 reuses the same `candidate_entity_id`, increments `submission_count = 2`, and retains both provenance rows in `submissions`.
4. **Atomic 3-Outcome Review:**
   - `APPROVE_NEW` atomically creates `SK-*`/`RL-*`, verified aliases (if provided), domain links, and sets `review_status="APPROVED"`, `resolution_outcome="NEW_CANONICAL"`, `matched_entity_id`, `reviewed_by` (from JWT), and invalidates only the matching cache slot. Any error rolls back all writes.
   - `MAP_EXISTING` links `matched_entity_id` to an `ACTIVE` canonical entity without creating a duplicate entity, creates an alias *only* when `create_alias=true`, adds optional domains, and rejects alias/canonical collisions with `409`.
   - `REJECT` sets `review_status="REJECTED"`, `resolution_outcome="REJECTED"`, `matched_entity_id=null`, requires `review_note`, and creates zero canonical/alias records.
5. **Consumer Reconciliation Read Path:** C01/C02 using `X-Internal-Service-Key` can retrieve candidate outcomes via `GET /ssks/candidates/entities/{id}` and `POST /ssks/candidates/entities/status`.
6. **Admin UI & Auth:** `/admin/candidates` `"Entity Candidates"` tab replaces `"Coming Soon"` with a working queue, detail/provenance drawer, and 3-outcome review modal using Next.js server-side Bearer JWT forwarding.
7. **Neon & SQLite Parity:** `test_postgres_neon_compatibility.py` passes with updated `EXPECTED_NEON_V2_SCHEMA` and idempotent Neon migration SQL.

---

## 19. Review and Decision Register

| ID | Decision | Recommended Approach | Reason | Existing Implementation Dependency | Owner Approval Required? |
|---|---|---|---|---|---|
| **DR-01** | HTTP status when submitting a duplicate `PENDING` candidate | **Option A (Recommended):** Return `200 OK` with reused `CandidateEntityOut` after appending provenance.<br>**Option B:** Return `409 Conflict` with provenance appended + structured `candidate_entity_id` in body. | `200 OK` cleanly conveys idempotent reuse + provenance append to C01/C02; `409` avoids breaking existing C01 `SSKSClient.submit_candidate` (`201`/`409` only) and `test_candidate_submission_duplicate_detection`. | `services/job-market-intelligence-engine/app/integrations/ssks.py` (`submit_candidate`); `tests/test_normalization_and_candidates.py` (line 272). | **Yes** |
| **DR-02** | Reviewer RBAC for candidate entity approval/mapping/rejection | Restrict `PATCH /candidates/entities/{id}/review` to **`require_admin` (`admin` only)** (matching `/skills`, `/roles`, `/aliases`, `/merge-as-alias`). | In Phase 0, `hr` is blocked (`403`) from creating skills/roles/aliases/domains directly, yet `PATCH /review` allowed `hr` to create canonical skills/roles. Unifying under `admin` prevents bypassing canonical RBAC. | `app/api/routers/candidates.py` (line 82: `require_hr_or_admin`); `tests/test_auth_and_rbac.py` (lines 438–443). | **Yes** |
| **DR-03** | Post-approval canonical retirement via `merge-as-alias` | Either **forbid** retiring an already-approved canonical via `/merge-as-alias` once downstream consumers may hold its `SK-*`/`RL-*` ID (use explicit `/retire` + migration), **or** keep it and add `superseded_by` on `skills`/`roles` + update `candidate_entities`. | Retiring a canonical entity silently leaves orphaned aliases/domains/relationships and breaks downstream cached IDs unless tracked. | `app/services/candidates.py:merge_candidate_as_alias` (lines 224–229, 269–274); `tests/test_missing_apis_and_fixes.py` (lines 247–274). | **Yes** |
| **DR-04** | Requirement of `source_component` on `POST /candidates/entities` | Make `source_component` **required** (`min_length=1, max_length=50`) when authenticated via `X-Internal-Service-Key`, and default to `"ADMIN_UI"` (or require explicitly) for human callers. | Prevents anonymous-source candidates from C01/C02 while keeping existing HR/Admin tests working if defaulted for JWT callers. | `app/schemas/candidates.py` (`source_component: str \| None = None`); `tests/test_normalization_and_candidates.py` (lines 303–312, 337–341). | **Yes** |
| **DR-05** | Name-hygiene thresholds for `submitted_name` | Reject control/newline chars, `> 12` words, trailing sentence periods/question/exclamation marks, and internal sentence breaks (`r"\.\s+[A-Za-z]"`), while allowing `.NET`, `Node.js`, `C++`, `C#`. | Prevents job descriptions/sentences from entering the taxonomy queue without blocking valid multi-word skills/roles. | `app/schemas/candidates.py` (`SubmittedName`). | **Yes** |
| **DR-06** | Supporting `suggested_aliases` on submission (C02 handover field) | **Defer** `suggested_aliases` from `POST /candidates/entities` in Phase 2, or accept as non-binding `submission_context` / hint text only. | C02's `export_for_ssks.py` includes `aliases`, which should never be auto-created; keeping submission lean avoids confusion over unverified aliases. | `services/evidence-based-skill-profile/scripts/export_for_ssks.py` (line 31). | **Yes** |
| **DR-07** | Handling submissions whose name matches a `RETIRED` canonical entity | Check `active_only=True` on canonical duplicate checks; surface `RETIRED` match as a warning/context rather than silently blocking with `409`. | Currently `find_by_normalized_name` checks all statuses, blocking legitimate re-proposals if an older skill/role was retired. | `app/repositories/core.py` (`find_by_normalized_name` calls `list_id_name_pairs()` with `active_only=False`). | **No** (recommended bugfix, confirm if retired names should stay permanently blocked) |
| **DR-08** | Re-submitting a previously `REJECTED` candidate name | Allow creating a new `PENDING` candidate record when prior records are `REJECTED` (enforced by partial unique index `WHERE review_status = 'PENDING'`), and expose `prior_rejections_count` in review UI. | Market trends change (e.g., an emerging framework rejected earlier may become standard later), while preserving prior rejection audit history. | `app/repositories/candidates.py:get_pending_by_normalized_name` already queries `review_status == "PENDING"`. | **Yes** |
| **DR-09** | Backward compatibility of `"APPROVE"` action in `CandidateEntityReview` | Replace `"APPROVE"` with `"APPROVE_NEW"` and `"MAP_EXISTING"` in v2 contract, OR temporarily accept `"APPROVE"` as an alias for `"APPROVE_NEW"` during transition. | Explicit `"APPROVE_NEW"` vs `"MAP_EXISTING"` removes ambiguity; temporary alias avoids breaking existing Phase 0 test payloads if desired. | `app/schemas/candidates.py` (`ReviewAction = Literal["APPROVE", "REJECT"]`); `tests/test_normalization_and_candidates.py`. | **Yes** |
| **DR-10** | Mandatory `review_note` on `REJECT` | Require non-empty `review_note` (`min_length=1`) when `action == "REJECT"` (optional on `APPROVE_NEW` / `MAP_EXISTING`). | Ensures every rejected submission has an auditable reason for C01/C02/staff inspection. | `app/schemas/candidates.py:CandidateEntityReview` (`review_note: str \| None = None`); `tests/test_missing_apis_and_fixes.py` (line 287 sends `REJECT` without `review_note`). | **Yes** |
| **DR-11** | DB-level unique indexes on `VERIFIED` `normalized_alias` | Add partial unique index `(normalized_alias) WHERE verification_status = 'VERIFIED'` on `skill_aliases` and `role_aliases` in Neon & ORM. | Eliminates race-condition duplicate verified aliases under concurrent approvals (`03_neon_post_sync_validation.sql` already asserts 0 duplicates). | `app/models/aliases.py`; `migrations/neon_sync/03_neon_post_sync_validation.sql` (line 288). | **No** (safe data-integrity hardening) |
| **DR-12** | Dual `matched_entity_id` vs `canonical_id` naming in response | Include both `matched_entity_id` (existing) and `canonical_id` (alias/mirrored) in `CandidateEntityOut`. | Preserves backward compatibility with Phase 0 schema while giving C01/C02 an explicit `canonical_id` field. | `app/schemas/candidates.py:CandidateEntityOut`. | **No** |
