# Phase 1 — SSKS Candidate Entity Lifecycle Specification

**Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)  
**Companion Contract:** [`SSKS_CANDIDATE_ENTITY_API_CONTRACT.md`](SSKS_CANDIDATE_ENTITY_API_CONTRACT.md)  
**Prerequisite Audit:** [`SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md`](SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md)  
**Target Document:** `services/shared-skill-knowledge/docs/SSKS_CANDIDATE_ENTITY_LIFECYCLE.md`

---

## 1. Lifecycle State Model

Every candidate record in `ssks.candidate_entities` tracks three distinct lifecycle dimensions so workflow stage, curation decision, and canonical identifier linkage never collide:

| Field | Column | Values | Invariant |
|---|---|---|---|
| **Review Status** | `review_status` | `PENDING`, `APPROVED`, `REJECTED` | Preserves existing Phase 0 status enum. |
| **Resolution Outcome** | `resolution_outcome` | `null` (when `PENDING`), `NEW_CANONICAL`, `MAPPED_EXISTING`, `REJECTED` | Distinguishes creating a new canonical concept from mapping to an existing one. |
| **Canonical ID** | `matched_entity_id` (exposed as `canonical_id` + `matched_entity_id`) | `SK-xxxxxx` / `RL-xxxxxx` when `APPROVED`; `null` when `PENDING` or `REJECTED` | Never populated on `PENDING` or `REJECTED`. |

---

## 2. Lifecycle State Diagram

```mermaid
stateDiagram-v2
    [*] --> PRECHECK : POST /ssks/candidates/entities

    PRECHECK --> REJECT_SUBMISSION : Invalid name / ROLE skill fields (422)
    PRECHECK --> EXISTING_CANONICAL_CONFLICT : Active canonical or VERIFIED alias matches (409)
    PRECHECK --> PENDING : No active match & no PENDING duplicate (201 Created)
    PRECHECK --> PENDING_DUPLICATE : Existing PENDING record for (entity_type, normalized_name)

    state PENDING_DUPLICATE {
        [*] --> APPEND_PROVENANCE : Insert candidate_entity_submissions row & increment submission_count
    }
    PENDING_DUPLICATE --> PENDING : Reuse original candidate_entity_id

    state PENDING {
        [*] --> AWAITING_ADMIN_REVIEW
    }

    PENDING --> APPROVED_NEW_CANONICAL : PATCH /review (action=APPROVE_NEW)
    PENDING --> APPROVED_MAPPED_EXISTING : PATCH /review (action=MAP_EXISTING)
    PENDING --> REJECTED : PATCH /review (action=REJECT)

    state APPROVED_NEW_CANONICAL {
        [*] --> CANONICAL_CREATED
        note right of CANONICAL_CREATED
            review_status = APPROVED
            resolution_outcome = NEW_CANONICAL
            matched_entity_id = new SK-xxxxxx / RL-xxxxxx
            Atomic: Skill/Role + Domains + Approved Aliases
        end note
    }

    state APPROVED_MAPPED_EXISTING {
        [*] --> CANONICAL_LINKED
        note right of CANONICAL_LINKED
            review_status = APPROVED
            resolution_outcome = MAPPED_EXISTING
            matched_entity_id = existing SK-xxxxxx / RL-xxxxxx
            created_alias_id = UUID only if create_alias=true
        end note
    }

    state REJECTED {
        [*] --> ARCHIVED_REJECTION
        note right of ARCHIVED_REJECTION
            review_status = REJECTED
            resolution_outcome = REJECTED
            matched_entity_id = null
            Audit history & submissions preserved permanently
        end note
    }

    APPROVED_NEW_CANONICAL --> [*] : Retained for C01/C02 reconciliation & audit
    APPROVED_MAPPED_EXISTING --> [*] : Retained for C01/C02 reconciliation & audit
    REJECTED --> [*] : Terminal; future evidence creates a new PENDING candidate
```

---

## 3. Permitted Transitions and Guard Conditions

### T1: `[*] -> PENDING` (New Candidate Submission)
- **Trigger:** `POST /ssks/candidates/entities` (Caller: `hr`, `admin`, or `X-Internal-Service-Key`).
- **Preconditions / Guards:**
  1. `entity_type` is `SKILL` or `ROLE`; `submitted_name` passes name-hygiene validation (non-empty, `<= 255` chars, no newlines/control chars, not a sentence/description).
  2. If `entity_type == "ROLE"`, `proposed_skill_type` and `proposed_skill_nature` must be `null` (`422` otherwise).
  3. `norm = normalize_name(submitted_name)` does **not** match any `ACTIVE` canonical `preferred_name` or `VERIFIED` alias (`409` otherwise), nor an already `APPROVED` (`MAPPED_EXISTING`) candidate for `(entity_type, norm)`.
  4. No existing `PENDING` candidate exists for `(entity_type, norm)` (enforced by query + partial unique index `uq_candidate_entities_pending_type_norm`).
- **Effects:**
  - Creates `candidate_entities` row (`review_status="PENDING"`, `resolution_outcome=null`, `matched_entity_id=null`, `submission_count=1`).
  - Creates initial `candidate_entity_submissions` provenance row.
  - Does **not** create any canonical entity, alias, or domain association, and does **not** invalidate `TaxonomyCache`.

### T2: `PENDING -> PENDING` (Duplicate Pending Submission / Provenance Merge)
- **Trigger:** `POST /ssks/candidates/entities` when a `PENDING` candidate already exists for `(entity_type, normalize_name(submitted_name))`.
- **Preconditions / Guards:**
  1. Payload passes schema and name-hygiene validation (`422` otherwise).
  2. Existing row has `review_status == "PENDING"`.
- **Effects:**
  - Reuses the existing `candidate_entity_id` (no duplicate queue row created).
  - Appends a new `candidate_entity_submissions` row preserving the additional service's `source_component`, `source_reference`, `submission_context`, `normalization_context`, and optional LLM metadata (deduplicating exact identical retries).
  - Increments `submission_count` and updates `updated_at` on `candidate_entities`.
  - *(See Contract **DR-01** for `200 OK` vs `409 Conflict` response status.)*

### T3: `PENDING -> APPROVED` with `resolution_outcome = "NEW_CANONICAL"`
- **Trigger:** `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` with `action = "APPROVE_NEW"` (Caller: `admin` JWT — see **DR-02**).
- **Preconditions / Guards:**
  1. Row locked (`SELECT ... FOR UPDATE` on PostgreSQL); `review_status == "PENDING"` (`409` if already reviewed).
  2. Effective `preferred_name` (`review.preferred_name` or `candidate.submitted_name`) normalized name does not collide with any existing canonical entity or `VERIFIED` alias (`409`).
  3. For `SKILL`: `skill_type` is present (`422` if missing). For `ROLE`: skill fields are absent (`422`).
  4. Every ID in `domain_ids` exists in `domains` (`404`) and has `status == "ACTIVE"` (`422`).
  5. Every requested alias (and `submitted_name` if `add_submitted_name_as_alias=true`) passes alias uniqueness and canonical-collision rules (`409` / `422`).
- **Atomic Effects (Single Transaction):**
  - Generate `SK-xxxxxx` or `RL-xxxxxx` via `generate_prefixed_sequence_id`.
  - Insert `Skill` or `Role` (`status="ACTIVE"`) and `flush()`.
  - Insert `SkillDomain`/`RoleDomain`, approved `SkillAlias`/`RoleAlias`, and optional `SkillExternalId`/`RoleExternalId` rows.
  - Update `candidate_entities`: `review_status="APPROVED"`, `resolution_outcome="NEW_CANONICAL"`, `matched_entity_id=<new_id>`, `resolved_name=<effective_name>`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
- **Post-Commit:** Invalidate only the matching `TaxonomyCache` slot (`invalidate_skills()` or `invalidate_roles()`).

### T4: `PENDING -> APPROVED` with `resolution_outcome = "MAPPED_EXISTING"`
- **Trigger:** `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` with `action = "MAP_EXISTING"` (Caller: `admin` JWT).
- **Preconditions / Guards:**
  1. Row locked; `review_status == "PENDING"` (`409` if already reviewed).
  2. `target_entity_id` exists in `skills`/`roles` (`404`) and has `status == "ACTIVE"` (`422`).
  3. If `create_alias == true`: `alias_text` passes alias duplicate and canonical-collision validation (`409`).
  4. If `domain_ids` non-empty: every domain exists (`404`) and is `ACTIVE` (`422`).
- **Atomic Effects (Single Transaction):**
  - **Does not** create a new canonical entity and **does not** alter `target.preferred_name` or `target.description`.
  - If `create_alias == true`, inserts `SkillAlias` or `RoleAlias` (`verification_status="VERIFIED"` by default) and sets `created_alias_id`.
  - Idempotently adds any new `(target_entity_id, domain_id)` links to `skill_domains` / `role_domains`.
  - Update `candidate_entities`: `review_status="APPROVED"`, `resolution_outcome="MAPPED_EXISTING"`, `matched_entity_id=target_entity_id`, `created_alias_id=<uuid or null>`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
- **Post-Commit:** If an alias was created (`created_alias_id != null`), invalidate only the matching `TaxonomyCache` slot.

### T5: `PENDING -> REJECTED` with `resolution_outcome = "REJECTED"`
- **Trigger:** `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` with `action = "REJECT"` (Caller: `admin` JWT).
- **Preconditions / Guards:**
  1. Row locked; `review_status == "PENDING"` (`409` if already reviewed).
  2. `review_note` is non-empty (`422`; see **DR-10**).
- **Atomic Effects:**
  - Update `candidate_entities`: `review_status="REJECTED"`, `resolution_outcome="REJECTED"`, `matched_entity_id=null`, `created_alias_id=null`, `review_note`, `reviewed_at=now()`, `reviewed_by=principal.user_id`, `updated_at=now()`.
  - Candidate record and all `candidate_entity_submissions` provenance rows are retained permanently.
  - Zero canonical, alias, or domain mutations; zero cache invalidation.

---

## 4. Forbidden Transitions & Error Guarantees

| Attempted Transition | Expected Result | Reason |
|---|---|---|
| `REJECTED -> APPROVED` (either outcome) | `409 Conflict` | Rejected candidates are terminal; re-proposal with new evidence creates a fresh `PENDING` record (`T1`). |
| `REJECTED -> merge-as-alias` | `409 Conflict` | Explicitly disallowed (`CandidateService.merge_candidate_as_alias`). |
| `APPROVED -> APPROVED` / `APPROVED -> REJECTED` (via `/review`) | `409 Conflict` | Prevents overwriting an issued canonical decision (`review_status != "PENDING"`). |
| `PENDING -> APPROVED` on `SUGGESTED` normalization without admin call | **Never exists** | Normalization is strictly read-only; no automated approval path exists. |
| `PENDING` deletion on approval/rejection | **Forbidden** | `candidate_entities` has no delete endpoint; records are retained for audit and C01/C02 reconciliation. |

*Note on existing `POST /ssks/candidates/entities/{id}/merge-as-alias`:* Currently permits `APPROVED (NEW_CANONICAL) -> retired canonical + alias on target`. Contract Decision **DR-03** tracks whether to restrict post-approval retirement once downstream C01/C02 records reference the issued `SK-*`/`RL-*` ID, or to add `superseded_by` tracking.

---

## 5. Downstream Consumer Reconciliation Lifecycle (C01 & C02)

```
C01 / C02 Pipeline                        SSKS Candidate Entity Pipeline
──────────────────                        ──────────────────────────────
1. Call POST /ssks/normalize/{skills|roles}
   ├─ MATCHED (canonical_id) ──────────► Use SK-*/RL-* directly (no candidate)
   └─ SUGGESTED / UNMATCHED  ──────────► 2. POST /ssks/candidates/entities
                                            └─ Returns candidate_entity_id (PENDING)
3. Store candidate_*_id locally
   with mapping_status = CANDIDATE

4. Later (manual/scheduled reconciliation):
   Poll GET /ssks/candidates/entities/{id}
   or POST /ssks/candidates/entities/status
   ├─ review_status == PENDING ────────► Keep mapping_status = CANDIDATE
   ├─ resolution_outcome == NEW_CANONICAL or MAPPED_EXISTING
   │    (canonical_id != null) ────────► C01/C02 updates its own table:
   │                                       skill_id/role_id = canonical_id
   │                                       candidate_*_id = null
   │                                       mapping_status = VERIFIED
   └─ resolution_outcome == REJECTED ──► C01/C02 updates its own table:
                                           candidate_*_id = null
                                           mapping_status = UNMAPPED
```

- SSKS never modifies `job_market.*` or `skill_profile.*`.
- SSKS retains resolved `candidate_entities` rows indefinitely so C01 and C02 can reconcile on their own schedules.

---

## 6. Phase 3 Implementation Clarifications (Preserving Phase 1 Baseline)

- **Explicit alias required on `MAP_EXISTING`:** When `create_alias = true`, the review request must explicitly provide `alias_name` (or `alias_text`); SSKS will not automatically promote `submitted_name` into an alias. Both `target_entity_id` and `canonical_id` are accepted as the target canonical selector.
- **Deprecated `APPROVE` compatibility:** `PATCH /ssks/candidates/entities/{id}/review` accepts `"APPROVE"` as a deprecated alias for `"APPROVE_NEW"` and routes it through the exact same atomic Phase 3 lifecycle under `require_admin`.
- **Safe `merge-as-alias` restriction (`DR-03` resolved):** `POST /ssks/candidates/entities/{id}/merge-as-alias` remains available for `PENDING` candidates (transitioning cleanly to `APPROVED / MAPPED_EXISTING`), but rejects retiring or reassigning an already-`APPROVED` canonical entity (`409 Conflict`) so downstream C01/C02 canonical references are never invalidated silently.
