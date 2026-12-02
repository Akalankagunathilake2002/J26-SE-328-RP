# Phase 0 — SSKS Candidate Entity Pipeline: Existing Implementation Audit

**Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)  
**Branch:** `Salma-SSKS/candidate-entity-pipeline`  
**Audit Scope:** Strictly Read-Only Audit (zero code, schema, migration, test, or database changes)  
**Target Artifact:** `services/shared-skill-knowledge/docs/SSKS_CANDIDATE_ENTITY_PHASE_0_AUDIT.md`

---

## 1. Executive Summary

The Shared Skill Knowledge Service (SSKS) already contains a foundational `candidate_entities` database table, ORM model, Pydantic schemas, repository/service layer, and five HTTP endpoints under `/ssks/candidates/entities`. This existing baseline supports basic candidate submission (`SKILL` and `ROLE`), listing/detail retrieval, binary `APPROVE`/`REJECT` review (promoting approved candidates to new `SK-*` / `RL-*` canonical records), and an admin-only `merge-as-alias` endpoint that turns a `PENDING` or `APPROVED` candidate into an alias on an existing canonical entity.

However, the existing implementation is **incomplete for an independent, production-grade Candidate Entity pipeline** serving C01 (`job-market-intelligence-engine`), C02 (`evidence-based-skill-profile`), and SSKS administrators:

1. **No Reviewer Refinement or Domain Persistence:** Reviewers cannot edit the submitted name, description, or domain associations before approving a candidate into canonical taxonomy, and `candidate_entities` has no domain proposal column or domain-linking transaction step.
2. **Ambiguous Outcome & Missing Lifecycle Metadata:** Both new-canonical promotion and merge-as-alias set `review_status = "APPROVED"` and populate `matched_entity_id`, with no explicit resolution outcome field (e.g., `NEW_CANONICAL` vs `MERGED_AS_ALIAS` / `MAPPED_EXISTING`), no `alias_id` link, and no `submitted_by` or `updated_at` tracking.
3. **Downstream Reconciliation Blocked by RBAC:** C01 and C02 already have `candidate_skill_id` / `candidate_role_id` (`uuid`) and `mapping_status` columns in Neon (`infrastructure/neon/setup.sql`), and C01 can submit via `X-Internal-Service-Key`, **but internal service credentials are rejected with `403 Forbidden` on `GET /ssks/candidates/entities/{id}` and `GET /ssks/candidates/entities`**, preventing automated downstream polling/reconciliation.
4. **Schema & DDL Drift:** `infrastructure/neon/setup.sql` omits all five `CHECK` constraints and indexes declared on `CandidateEntity` in `app/models/candidates.py`, while legacy `migrations/002_create_candidate_entities.sql` still reflects the pre-v2 `VARCHAR(50)` primary key without `reviewed_by`.
5. **Frontend "Coming Soon" & Auth Forwarding Gap:** The Admin Portal (`/admin/candidates`) displays an `"Entity Candidates"` tab marked `"Coming Soon"` with zero entity-candidate client functions in `frontend/src/lib/ssksApi.ts`. Furthermore, `ssksApi.ts` does not attach `Authorization: Bearer <jwt>` headers (because the Next.js auth session cookie is `httpOnly`), meaning any new admin UI must follow the server-action / server-side token-forwarding pattern used by `frontend/src/lib/jobs.ts`.

---

## 2. Existing Candidate Entity Database Structure

### 2.1 Verified ORM Model (`app/models/candidates.py`)

Table name: `candidate_entities` (`CandidateEntity` class in `app/models/candidates.py`, lines 9–51).

| Column | ORM Type (`app/models/candidates.py`) | Neon v2 DDL (`infrastructure/neon/setup.sql`) | Nullable | Default / Server Default | Constraints / Indexes |
|---|---|---|---|---|---|
| `candidate_entity_id` | `Uuid(as_uuid=True)` | `uuid` | `False` | `default=uuid.uuid4` | Primary Key (`pk_candidate_entities`) |
| `entity_type` | `String(20)` | `varchar(20)` | `False` | — | ORM `CheckConstraint`: `entity_type IN ('SKILL', 'ROLE')` |
| `submitted_name` | `String(255)` | `varchar(255)` | `False` | — | — |
| `normalized_name` | `String(255)` | `varchar(255)` | `False` | — | ORM `index=True` (`ix_candidate_entities_normalized_name`) |
| `description` | `Text` | `text` | `True` | — | — |
| `proposed_skill_type` | `String(100)` | `varchar(100)` | `True` | — | ORM `CheckConstraint`: `'PROGRAMMING_LANGUAGE'`, `'PROGRAMMING_SKILL'`, `'PROGRAMMING_PARADIGM'`, `'SOFTWARE_OR_TOOL'`, `'KNOWLEDGE'`, `'OTHER_SKILL'`, or `NULL` |
| `proposed_skill_nature` | `String(50)` | `varchar(50)` | `True` | — | ORM `CheckConstraint`: `'TECHNICAL'`, `'BEHAVIOURAL'`, `'OTHER'`, or `NULL` |
| `source_component` | `String(50)` | `varchar(50)` | `True` | — | — |
| `source_reference` | `String(255)` | `varchar(255)` | `True` | — | — |
| `review_status` | `String(50)` | `varchar(50)` | `False` | `default="PENDING"` (no server default in Neon DDL) | ORM `CheckConstraint`: `review_status IN ('PENDING', 'APPROVED', 'REJECTED')` |
| `review_note` | `Text` | `text` | `True` | — | — |
| `matched_entity_id` | `String(50)` | `varchar(50)` | `True` | — | No FK constraint (polymorphic `SK-*` or `RL-*`) |
| `created_at` | `DateTime(timezone=True)` | `timestamptz` | `False` | `server_default=func.now()` / `now()` | — |
| `reviewed_at` | `DateTime(timezone=True)` | `timestamptz` | `True` | — | — |
| `reviewed_by` | `Uuid(as_uuid=True)` | `uuid` | `True` | — | No FK constraint to `auth.users` |

### 2.2 Check Constraints & Indexes

- **ORM `CheckConstraint`s (`app/models/candidates.py`, lines 30–50):**
  1. `check_valid_candidate_entity_type`: `entity_type IN ('SKILL', 'ROLE')`
  2. `check_valid_candidate_review_status`: `review_status IN ('PENDING', 'APPROVED', 'REJECTED')`
  3. `check_valid_proposed_skill_type`: `proposed_skill_type IN ('PROGRAMMING_LANGUAGE', 'PROGRAMMING_SKILL', 'PROGRAMMING_PARADIGM', 'SOFTWARE_OR_TOOL', 'KNOWLEDGE', 'OTHER_SKILL') OR proposed_skill_type IS NULL`
  4. `check_valid_proposed_skill_nature`: `proposed_skill_nature IN ('TECHNICAL', 'BEHAVIOURAL', 'OTHER') OR proposed_skill_nature IS NULL`
  5. `check_candidate_role_no_skill_fields`: `(entity_type = 'SKILL') OR (proposed_skill_type IS NULL AND proposed_skill_nature IS NULL)`
- **Schema Contract Verification (`tests/test_postgres_neon_compatibility.py` & `scripts/migration/common.py`):**
  - `EXPECTED_NEON_V2_SCHEMA["candidate_entities"]` (`scripts/migration/common.py`, lines 184–200) matches all 15 columns, types, lengths, and nullability of `CandidateEntity` in `app/models/candidates.py`.
- **Verified DDL Drift & Legacy Artifacts:**
  1. **Neon `setup.sql` omits CHECK constraints and secondary indexes:** `infrastructure/neon/setup.sql` (lines 122–139) only creates `CONSTRAINT pk_candidate_entities PRIMARY KEY (candidate_entity_id)`. None of the 5 `CHECK` constraints nor `ix_candidate_entities_normalized_name` / `ix_candidate_entities_review_status` appear in `infrastructure/neon/setup.sql`.
  2. **Legacy `migrations/002_create_candidate_entities.sql` is stale:** Defines `candidate_entity_id VARCHAR(50) PRIMARY KEY`, omits `reviewed_by`, and creates `ix_candidate_entities_review_status` (which is absent from both `CandidateEntity` and `setup.sql`).
  3. **No partial unique index for pending duplicates:** Uniqueness of `(entity_type, normalized_name)` while `review_status = 'PENDING'` is enforced only in application Python code (`CandidateService.create_candidate`), not at the database level.

### 2.3 Canonical Association & New-vs-Existing Support

- **Association mechanism:** `matched_entity_id` (`varchar(50)`, nullable) stores the resulting `SK-*` or `RL-*` ID upon approval. There is no foreign key because it references either `skills.skill_id` or `roles.role_id` depending on `entity_type`.
- **New canonical vs mapping to existing:** Both paths are supported at the schema level only by overloading `review_status = 'APPROVED'` + `matched_entity_id`:
  - `approve_skill` / `approve_role` (`app/repositories/candidates.py`, lines 66–132) create a new `Skill`/`Role` and set `matched_entity_id` to the newly generated `SK-*`/`RL-*`.
  - `merge_as_alias` (`app/repositories/candidates.py`, lines 146–174) creates a `SkillAlias`/`RoleAlias` pointing to `target_entity_id` and sets `matched_entity_id = target_entity_id` and `review_status = 'APPROVED'`.
  - **Gap:** There is no column recording *which* resolution occurred (`NEW_CANONICAL` vs `MERGED_AS_ALIAS` vs `MAPPED_EXISTING`), nor any `alias_id` / `merged_alias_id` column.
- **Missing fields verified absent:** No `proposed_domain_id` / domain list, no `source_id` (`knowledge_sources` FK), no `submitted_by`, no `updated_at`, no `resolved_name` / edited canonical name, and no `external_identifier` provenance fields.

---

## 3. Existing Candidate Entity API

All routes are defined in `app/api/routers/candidates.py` (`router = APIRouter(prefix="/candidates", tags=["candidates"])`) and mounted under `/ssks` in `app/main.py` (line 60).

### 3.1 Endpoint Inventory

| Method & Path | Handler (`app/api/routers/candidates.py`) | Auth Dependency (`app/api/dependencies.py`) | Request Schema | Response Schema (Status) |
|---|---|---|---|---|
| `POST /ssks/candidates/entities` | `submit_candidate_entity` | `require_hr_admin_or_service` (`hr`, `admin`, or `X-Internal-Service-Key` / `X-Service-Key`) | `CandidateEntityCreate` | `CandidateEntityOut` (`201 Created`) |
| `GET /ssks/candidates/entities` | `list_candidate_entities` | `require_hr_or_admin` (`hr` or `admin` JWT only; rejects service key with `403`) | Query: `limit` (`1..500`, default `100`), `offset` (`>=0`, default `0`), `entity_type`, `review_status` | `list[CandidateEntityOut]` (`200 OK`) |
| `GET /ssks/candidates/entities/{candidate_entity_id}` | `get_candidate_entity` | `require_hr_or_admin` (`hr` or `admin` JWT only; rejects service key with `403`) | Path: `candidate_entity_id: uuid.UUID` | `CandidateEntityOut` (`200 OK`) |
| `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` | `review_candidate_entity` | `require_hr_or_admin` (`hr` or `admin` JWT; sets `reviewer_id = reviewer.user_id`) | `CandidateEntityReview` | `CandidateEntityOut` (`200 OK`) |
| `POST /ssks/candidates/entities/{candidate_entity_id}/merge-as-alias` | `merge_candidate_as_alias` | `require_admin` (`admin` JWT only; sets `reviewer_id = admin.user_id`) | `CandidateMergeAsAliasRequest` | `CandidateMergeAsAliasResponse` (`200 OK`) |

### 3.2 Schemas, Validation Rules & Error Responses

- **Submission (`CandidateEntityCreate` in `app/schemas/candidates.py`, lines 15–31):**
  - `entity_type`: `"SKILL" | "ROLE"`
  - `submitted_name`: `StringConstraints(strip_whitespace=True, min_length=1, max_length=255)`
  - `description`: `str | None`
  - `proposed_skill_type`: `SkillType | None` (forbidden if `entity_type == "ROLE"` via `@model_validator`)
  - `proposed_skill_nature`: `SkillNature | None` (forbidden if `entity_type == "ROLE"`)
  - `source_component`: `str | None` (**no Pydantic `max_length`**, despite DB `String(50)`)
  - `source_reference`: `str | None` (**no Pydantic `max_length`**, despite DB `String(255)`)
  - Duplicate checks in `CandidateService.create_candidate` (`app/services/candidates.py`, lines 69–112):
    - `409 Conflict` if `skill_repo.find_by_normalized_name(norm)` or `role_repo.find_by_normalized_name(norm)` matches (**note:** `list_id_name_pairs()` defaults to `active_only=False`, so even `RETIRED` canonical entities block candidate submission!).
    - `409 Conflict` if `skill_alias_repo.find_verified_by_normalized(norm)` or `role_alias_repo.find_verified_by_normalized(norm)` matches.
    - `409 Conflict` if `candidate_repo.get_pending_by_normalized_name(entity_type, norm)` matches.
    - Does **not** check `lexical_lookup_variants` or `UNVERIFIED` aliases.
- **Listing & Detail:**
  - Ordered by `(created_at DESC, candidate_entity_id ASC)` (`CandidateRepository.get_all`, line 44).
  - `404 Not Found` if `candidate_entity_id` does not exist; `422` if path param is not a valid UUID.
- **Review (`CandidateEntityReview` in `app/schemas/candidates.py`, lines 34–38 & `CandidateService.review_candidate`, lines 114–181):**
  - Payload: `action` (`"APPROVE" | "REJECT"`), `review_note`, `skill_type`, `skill_nature`.
  - `409 Conflict` if `candidate.review_status != "PENDING"`.
  - `REJECT`: marks `REJECTED`, sets `review_note`, `reviewed_at`, `reviewed_by`.
  - `APPROVE` (`SKILL`): re-checks `skill_repo.find_by_normalized_name(candidate.normalized_name)` (`409` if exists); requires `skill_type = review_data.skill_type or candidate.proposed_skill_type` (`422` if missing); calls `approve_skill` and invalidates `TaxonomyCache` skill slot (`_invalidate("SKILL")`).
  - `APPROVE` (`ROLE`): re-checks `role_repo.find_by_normalized_name(candidate.normalized_name)` (`409` if exists); calls `approve_role` and invalidates `TaxonomyCache` role slot (`_invalidate("ROLE")`).
  - **Gap:** `approve_skill` / `approve_role` do **not** check `find_verified_by_normalized(candidate.normalized_name)` before inserting a new canonical entity, meaning an alias added/verified after submission could cause a canonical-vs-verified-alias collision upon approval.
  - **Gap:** `APPROVE` ignores `skill_type`/`skill_nature` if `entity_type == "ROLE"` silently, and offers no fields to edit `preferred_name`, `description`, or `domain_ids`, nor any way to map to an existing entity.
- **Merge as Alias (`CandidateMergeAsAliasRequest` in `app/schemas/candidates.py`, lines 61–67 & `CandidateService.merge_candidate_as_alias`, lines 183–319):**
  - `target_entity_id: Id50`, `alias_text: Name255 | None = None`, `verification_status: "VERIFIED" | "UNVERIFIED" = "VERIFIED"`, `source_id: uuid.UUID | None = None`, `review_note: str | None = None`, `retire_previous_canonical: bool = True`.
  - `409 Conflict` if `candidate.review_status == "REJECTED"`.
  - `404 Not Found` if `source_id` or `target_entity_id` does not exist.
  - `409 Conflict` if alias already exists for `target_entity_id`, or if `verification_status == "VERIFIED"` and another entity already owns that verified alias or active canonical preferred name.
  - If candidate was previously `APPROVED` (`candidate.matched_entity_id != data.target_entity_id`) and `retire_previous_canonical` is `True`, sets the previous canonical entity's `status = "RETIRED"` in the same transaction (`CandidateRepository.merge_as_alias`, lines 164–167).
  - **Gap:** Retiring the previous canonical entity does **not** migrate or clean up any aliases, `skill_domains`/`role_domains`, `skill_external_ids`/`role_external_ids`, `skill_relationships`, or `skill_embeddings` pointing to the retired ID. Also, there is no check preventing `target_entity_id` itself from being `INACTIVE` or `RETIRED`!
- **Authentication Error Behavior (`app/core/security.py` & `app/api/dependencies.py`):**
  - `401 Unauthorized`: missing/invalid/expired JWT, unsupported role, invalid `X-Internal-Service-Key`.
  - `403 Forbidden`: insufficient human role, or internal service key calling human-only endpoints (`GET /candidates/entities`, `PATCH /review`, `POST /merge-as-alias`).
  - `503 Service Unavailable`: fail-closed when `JWT_SECRET` (<32 chars), `AUTH_URL` (when JWT lacks `role`), or `INTERNAL_SERVICE_KEY` (<32 chars) is unconfigured.
- **Transaction Boundaries:**
  - `CandidateRepository` calls `commit_or_conflict(self.session, ...)` (`app/repositories/base.py`, lines 10–25) inside every write method. Repositories own `commit()`/`rollback()`, which blocks composing multi-step service workflows (e.g., create canonical skill + associate domains + create aliases + update candidate) in a single atomic transaction unless refactored to `flush()` + service/UoW commit.

---

## 4. Canonical Skills, Roles, Aliases, and Domain Persistence

### 4.1 Verified Models, Repositories & Services

| Concept | Model (`app/models/`) | Repository (`app/repositories/`) | Service (`app/services/`) | ID Convention |
|---|---|---|---|---|
| Canonical Skill | `core.py:Skill` (`skills`) | `core.py:SkillRepository` | `core.py:CoreService` | `SK-000001` (`generate_prefixed_sequence_id`) |
| Canonical Role | `core.py:Role` (`roles`) | `core.py:RoleRepository` | `core.py:CoreService` | `RL-000001` (`generate_prefixed_sequence_id`) |
| Domain | `core.py:Domain` (`domains`) | `core.py:DomainRepository` | `core.py:CoreService` | `DOM-{CODE}` (or explicit `domain_id`) |
| Skill Alias | `aliases.py:SkillAlias` (`skill_aliases`) | `aliases.py:SkillAliasRepository` | `aliases.py:AliasService` | `uuid.uuid4()` |
| Role Alias | `aliases.py:RoleAlias` (`role_aliases`) | `aliases.py:RoleAliasRepository` | `aliases.py:AliasService` | `uuid.uuid4()` |
| Skill–Domain Link | `relationships.py:SkillDomain` (`skill_domains`) | `relationships.py:DomainAssociationRepository` | `relationships.py:DomainAssociationService` | Composite PK `(skill_id, domain_id)` |
| Role–Domain Link | `relationships.py:RoleDomain` (`role_domains`) | `relationships.py:DomainAssociationRepository` | `relationships.py:DomainAssociationService` | Composite PK `(role_id, domain_id)` |
| Knowledge Source | `sources.py:KnowledgeSource` (`knowledge_sources`) | `sources.py:KnowledgeSourceRepository` | `sources.py:SourceService` | `uuid.uuid4()` |
| Skill External ID | `sources.py:SkillExternalId` (`skill_external_ids`) | `sources.py:SkillExternalIdRepository` | `sources.py:SourceService` (read-only) | `uuid.uuid4()` |
| Role External ID | `sources.py:RoleExternalId` (`role_external_ids`) | `sources.py:RoleExternalIdRepository` | `sources.py:SourceService` (read-only) | `uuid.uuid4()` |

### 4.2 Key Persistence & ID-Generation Observations

1. **ID Generation (`app/repositories/base.py`, lines 41–53):**
   - `generate_prefixed_sequence_id(session, column, prefix, offset=0)` queries all existing IDs matching `f"{prefix}%"`, parses numeric suffixes in Python, and returns `f"{prefix}{max_num + 1 + offset:06d}"`.
   - `SkillRepository.create`, `RoleRepository.create`, `CandidateRepository.approve_skill`, and `CandidateRepository.approve_role` each wrap this in a 10-attempt retry loop catching `ConflictError` on PK collision.
   - This mechanism **must be preserved** per SSKS canonical ID conventions (`SK-*`, `RL-*`), though note that duplicating the 10-retry loop in `CandidateRepository` instead of sharing a flush-capable helper on `SkillRepository` / `RoleRepository` creates maintenance duplication.
2. **Duplicate Canonical Name Detection:**
   - `SkillRepository.find_by_normalized_name` and `RoleRepository.find_by_normalized_name` (`app/repositories/core.py`, lines 94–102, 176–184) fetch `list_id_name_pairs()` (all statuses, `active_only=False`) and compare `normalize_name(preferred_name)`.
3. **Alias Verification & Collision Guards:**
   - `AliasService._ensure_no_canonical_collision` (`app/services/aliases.py`, lines 89–101) rejects creating or verifying an alias if its `normalized_alias` matches any other `ACTIVE` canonical entity's `normalize_name(preferred_name)`.
   - `AliasService._create` / `_update` (`app/services/aliases.py`, lines 110–172) enforce one normalized alias per entity and global uniqueness of `VERIFIED` `normalized_alias` across all entities of that type.
4. **Domain Associations:**
   - `DomainAssociationRepository.add_skill_domain` and `add_role_domain` (`app/repositories/relationships.py`, lines 265–296) are already idempotent (checking `get_skill_domain` / `get_role_domain` before inserting), but they call `commit_or_conflict` directly rather than supporting shared transactions.
5. **External Identifiers:**
   - `SkillExternalId` and `RoleExternalId` have `UniqueConstraint("source_id", "external_identifier", ...)` (`app/models/sources.py`, lines 27–42) and read endpoints (`GET /ssks/skills/{skill_id}/external-ids`, `GET /ssks/roles/{role_id}/external-ids`, `GET /ssks/external-ids/skills`, `GET /ssks/external-ids/roles` in `app/api/routers/sources.py`), but **no write/creation methods** exist in `SourceService` or `sources.py` repositories.
6. **Cache Synchronization (`app/core/cache.py`):**
   - `TaxonomyCache` maintains isolated `_skill_slot` and `_role_slot` (`TaxonomySnapshot`) with TTL `300.0`s (`Settings.taxonomy_cache_ttl_seconds`).
   - All canonical and alias mutations (`CoreService`, `AliasService`, `CandidateService.review_candidate`, `CandidateService.merge_candidate_as_alias`) call `invalidate_skills()` or `invalidate_roles()`.

---

## 5. Normalization API Contract & Candidate Submission Implications

### 5.1 Contract Summary (`app/api/routers/normalization.py`, `app/schemas/normalization.py`, `app/services/normalization.py`)

- **Endpoints:** `POST /ssks/normalize/skills` and `POST /ssks/normalize/roles`
- **Auth:** `require_authenticated_user_or_service` (any `user`/`hr`/`admin` JWT or `X-Internal-Service-Key` / `X-Service-Key`).
- **Request (`BulkNormalizeRequest`):** `items: list[str]` (`min_length=1`, `max_length=500`). Preserves input order, length, and duplicates in `BulkNormalizeResponse.results`.
- **Response (`NormalizeResultItem`):** `input_name`, `status`, `canonical_id`, `preferred_name`, `matching_method`, `suggestions: list[SuggestedMatch]` (`canonical_id`, `preferred_name`, `score`).

| `status` | `matching_method` | `canonical_id` / `preferred_name` | `suggestions` | Meaning & Consumer Rule |
|---|---|---|---|---|
| `"MATCHED"` | `"CANONICAL_NAME"` | Non-null `SK-*`/`RL-*` & canonical `preferred_name` | `[]` | Exact match (or conservative `lexical_lookup_variants` match) against an `ACTIVE` canonical entity without collision. **Authoritative match.** |
| `"MATCHED"` | `"VERIFIED_ALIAS"` | Non-null `SK-*`/`RL-*` & canonical `preferred_name` | `[]` | Exact match (or conservative `lexical_lookup_variants` match) against a `VERIFIED` alias pointing to an `ACTIVE` canonical entity without collision. **Authoritative match.** |
| `"SUGGESTED"` | `"FUZZY_SUGGESTION"` | `None` / `None` | 1–3 `SuggestedMatch` items | Either a RapidFuzz `DamerauLevenshtein.normalized_similarity >= 0.82` match (for `len(query) >= 4`, up to `3` suggestions when top-2 gap `< 0.05`) **or** an exact canonical/verified-alias collision (`score = 1.0`, sorted by `canonical_id`). **Never authoritative; never auto-map or auto-approve.** |
| `"UNMATCHED"` | `None` | `None` / `None` | `[]` | No exact, safe-variant, or qualifying fuzzy match (including inputs with `len < 4` that have no exact/verified-alias match, and empty/whitespace strings). **Not matched.** |

### 5.2 Implications for Candidate Submission

1. **Strict Separation from Normalization:** `NormalizationService._normalize_entities` is purely read-only (`test_cache_and_lexical_preprocessing.py`, lines 551–554 explicitly assert normalization never creates `candidate_entities`). Candidate submission **must remain** on dedicated `/ssks/candidates/entities*` endpoints, never as a side effect or extension of `/ssks/normalize/*`.
2. **Authoritative Gate for Consumers:** Consumers (C01, C02) must treat **only** `status == "MATCHED"` with `canonical_id != None` as canonical. `SUGGESTED` items must not be auto-mapped to `canonical_id`, and submitted candidate names must **never** automatically become `VERIFIED` (or `UNVERIFIED`) aliases on submission.
3. **Submitting `SUGGESTED` or `UNMATCHED` Names:** An unknown or unverified name (whether `UNMATCHED` or `SUGGESTED`) may be submitted as a candidate independently of normalization. Note that if a consumer submits a raw variant that was `UNMATCHED` because of formatting (e.g., `"Python 3.10"` or `"React-based"`), `CandidateService.create_candidate` only checks exact `normalize_name`, so the candidate can still be submitted and reviewed by an admin (who can merge it as an alias or reject it).

---

## 6. Candidate Relationship Workflow — Reusable Patterns Only

Inspected `app/models/relationships.py` (`CandidateSkillRelationship`), `app/schemas/relationships.py`, `app/repositories/relationships.py` (`CandidateRelationshipRepository`), `app/services/relationships.py` (`CandidateRelationshipService`), and `app/api/routers/candidate_relationships.py`.

### 6.1 Reusable Patterns

1. **Refine-Before-Approve Review Schema (`CandidateRelationshipReview`):**
   - Instead of binary `APPROVE`/`REJECT`, `CandidateRelationshipReview` lets the reviewer override proposed attributes (`source_skill_id`, `target_skill_id`, `relationship_type`, `evidence_description`, `evidence_url`, `review_note`), falling back to the candidate's proposed values when omitted (`CandidateRelationshipService.review_candidate`, lines 260–299).
   - **Application to Candidate Entities:** `CandidateEntityReview` (or a dedicated refine-and-approve payload) can similarly allow overriding `preferred_name`, `description`, `skill_type`, `skill_nature`, `domain_ids`, and optionally `alias_texts` while falling back to the candidate's submitted values.
2. **Atomic Flush-Before-Link Repository Pattern (`CandidateRelationshipRepository.approve_and_create_canonical`, lines 190–240):**
   - Inserts and `await self.session.flush()`es the new canonical entity first, then updates `candidate` fields (`review_status`, `reviewed_by`, `reviewed_at`, canonical FK), and executes a single `await self.session.commit()` with rollback on `IntegrityError`/exception.
   - This avoids partial commits and satisfies foreign-key checks in both SQLite and PostgreSQL.
3. **Strict Pending-Only State Guard & Conflict Handling:**
   - Rejects reviewing any candidate where `review_status != "PENDING"` with `409 Conflict`, and keeps candidate `PENDING` on any validation or conflict failure (`test_candidate_refine_and_verify.py`, lines 296–338).
4. **URL Validation & Structured Evidence Helpers (`validate_evidence_url` in `app/schemas/relationships.py`, lines 23–33):**
   - Reusable HTTP/HTTPS validator if candidate entities ever support evidence URLs.
5. **JWT-Derived Reviewer Identity:**
   - `CandidateRelationshipService.review_candidate` takes `reviewer_id: uuid.UUID` from `Principal.user_id`, ignoring spoofable `X-Reviewer-Id` headers (`test_candidate_refine_and_verify.py`, lines 154–177).

### 6.2 Anti-Patterns / Differences Not to Copy

- **Do not copy `reviewed_by` string typing:** `CandidateSkillRelationship.reviewed_by` is `String(100)` (legacy from pre-RBAC `X-Reviewer-Id`), whereas `CandidateEntity.reviewed_by` is already `Uuid(as_uuid=True)` (`uuid` in Neon). Keep `UUID`.
- **Do not copy submission auth restriction:** `POST /ssks/candidates/relationships` uses `require_hr_or_admin`, which blocks `X-Internal-Service-Key`. Candidate entities **must** retain `require_hr_admin_or_service` on `POST` so C01/C02 can submit.
- **Keep pipelines strictly decoupled:** Do not merge `candidate_skill_relationships` and `candidate_entities` tables, services, or endpoints.

---

## 7. Admin Frontend Assessment

Inspected `frontend/src/app/admin/layout.tsx`, `page.tsx`, `candidates/page.tsx`, `knowledge/page.tsx`, `frontend/src/components/admin/AdminCandidatesView.tsx`, `CandidateRefineModal.tsx`, `SharedKnowledgeView.tsx`, `AdminSidebar.tsx`, `AdminHeader.tsx`, `frontend/src/lib/ssksApi.ts`, `frontend/src/lib/auth.ts`, and `frontend/src/lib/jobs.ts`.

### 7.1 Current State of Candidate Entity UI

- **Explicitly "Coming Soon":** `AdminCandidatesView.tsx` (lines 319–330, 561–581) defines `type CandidateTab = "RELATIONSHIPS" | "ENTITIES"`, renders an `"Entity Candidates"` button with a yellow `"Coming Soon"` pill, and displays a placeholder card: `"Entity Candidates Workflow Coming Soon"`.
- **Zero Entity Candidate API Client Code:** `frontend/src/lib/ssksApi.ts` has types and fetchers only for `DomainItem`, `RoleItem`, `SkillItem`, `SkillRelationshipItem`, `CandidateRelationshipItem`, and `SnapshotMetadataItem`. There are no types or functions for `/ssks/candidates/entities*`, aliases, or external IDs.
- **Sidebar Pending Badge (`frontend/src/app/admin/layout.tsx`, lines 20–27):** Fetches only `fetchSsksCandidateRelationships({ review_status: "PENDING", limit: 100 })` for `pendingCount`.

### 7.2 Reusable UI & Architecture Patterns

- **Visual & Layout System:** Neo-brutalist card styling (`hard-shadow`, `hard-shadow-sm`, `border-2 border-ink`, `#fff9f2`, `#d0ffa4`, `#ffde4d`, `#ffbaba`, `#7df9ff`), status filter + search bar + pagination (`ITEMS_PER_PAGE = 10`), inline error/notification banners, and modal workbench separation (`AdminCandidatesView.tsx` + `CandidateRefineModal.tsx`).
- **Searchable Canonical Selector:** `SkillSearchSelect` (`SharedKnowledgeView.tsx`, lines 39–186) is a reusable searchable dropdown pattern (adaptable for selecting canonical skills or roles when mapping/merging a candidate entity).
- **Page & Auth Guard:** `requireAdmin("/admin/candidates")` in `frontend/src/lib/auth.ts` (lines 134–139) verifies the server-side `session` cookie against `/auth/me` and redirects non-admin users.

### 7.3 Critical Frontend Integration Defects Discovered

1. **Missing Bearer Authentication in `ssksApi.ts`:**
   - `frontend/src/lib/auth.ts` stores the JWT in an `httpOnly: true` cookie (`SESSION_COOKIE = "session"`), explicitly noting `"Only the Next.js server makes them; the browser never sees the token"`.
   - `ssksApi.ts` makes direct `fetch` calls to `API_BASE` (`http://localhost:8080`) **without** `Authorization: Bearer <token>` headers (only `reviewCandidateRelationship` sends a legacy `X-Reviewer-Id` header, which SSKS ignores and rejects with `401 Unauthorized` per `test_auth_and_rbac.py`).
   - By contrast, `frontend/src/lib/jobs.ts` (`import "server-only"`) reads `(await cookies()).get(SESSION_COOKIE)?.value` on the Next.js server and sends `Authorization: Bearer <token>` via server actions/server components. Any new Candidate Entity admin UI must use Next.js Server Actions or Route Handlers to attach the `session` JWT to SSKS calls.
2. **Stale Removed Endpoint Call in `ssksApi.ts`:**
   - `fetchSsksSnapshotMetadata` (`ssksApi.ts`, lines 531–542) calls `GET /ssks/snapshots/metadata`, which was removed from SSKS (`tests/test_missing_apis_and_fixes.py`, lines 441–446 verify it returns `404`). `AdminCandidatesView.tsx` catches and ignores this failure on mount.

---

## 8. Candidate Lifecycle & Downstream Ownership

Inspected `infrastructure/neon/setup.sql`, `services/job-market-intelligence-engine/app/integrations/ssks.py`, `services/job-market-intelligence-engine/app/database/role_profiles.py`, and `services/evidence-based-skill-profile/app/config/settings.py`.

### 8.1 Verified Downstream Ownership Model

- **C01 (`job_market` schema in `infrastructure/neon/setup.sql`, lines 355–432):**
  - `job_market.company_vacancies`: `role_id varchar(50)` and `candidate_role_id uuid` (`CHECK (role_id IS NULL OR candidate_role_id IS NULL)`).
  - `job_market.role_profiles`: `role_id varchar(50)`, `candidate_role_id uuid`, `mapping_status varchar(50)` (`VERIFIED` | `CANDIDATE` | `UNMAPPED`).
  - `job_market.role_profile_requirements`: `skill_id varchar(50)`, `candidate_skill_id uuid`, `mapping_status varchar(50)` (`VERIFIED` | `CANDIDATE` | `UNMAPPED`).
  - `SSKSClient.submit_candidate` (`services/job-market-intelligence-engine/app/integrations/ssks.py`, lines 130–137) currently posts to `/candidates/entities` and only parses `201` -> `"created"` or `409` -> `"exists"` (discarding `candidate_entity_id` and lacking `X-Internal-Service-Key` in that helper).
- **C02 (`skill_profile` schema in `infrastructure/neon/setup.sql`, lines 514–583):**
  - `skill_profile.profile_skills`: `skill_id varchar(50)`, `candidate_skill_id uuid`, `mapping_status varchar(50)` (`VERIFIED` | `CANDIDATE` | `UNMAPPED`).
  - `skill_profile.experience_records`: `role_id varchar(50)`, `candidate_role_id uuid`, `mapping_status varchar(50)` (`VERIFIED` | `CANDIDATE` | `UNMAPPED`).
- **Ownership Boundary:** SSKS has no database privileges on `job_market` or `skill_profile`, and `C01`/`C02` have no write privileges on `ssks` (`infrastructure/neon/setup.sql`). Therefore, SSKS must retain resolved `candidate_entities` records indefinitely and expose a read/reconciliation contract so C01 and C02 can reconcile their own `candidate_*_id` columns to canonical `SK-*`/`RL-*` IDs.

### 8.2 Can Existing Candidate Detail/Status Endpoints Support This?

**No — not without changes.** Specifically:

1. **Auth Block (`403 Forbidden`):** Both `GET /ssks/candidates/entities/{candidate_entity_id}` and `GET /ssks/candidates/entities` currently use `require_hr_or_admin`, which explicitly rejects `X-Internal-Service-Key` (`tests/test_auth_and_rbac.py`, lines 509–510). Automated C01/C02 reconciliation jobs cannot read candidate outcomes today.
2. **Missing Outcome Distinction:** `CandidateEntityOut` returns `review_status` (`PENDING` | `APPROVED` | `REJECTED`) and `matched_entity_id`, but does not tell consumers whether an `APPROVED` candidate created a brand-new canonical entity, was mapped to an existing canonical entity, or was merged as an alias (nor which `alias_id` was created, or whether a previously created canonical ID was later retired/merged into another canonical ID via `merge-as-alias`!).
3. **409 Conflict Payload on Duplicate Submission:** When C01/C02 submits a name that already exists as a canonical entity, verified alias, or `PENDING` candidate, `POST /ssks/candidates/entities` returns `409` with a human-readable `detail` string rather than structured machine-readable IDs (`canonical_id` / `existing_candidate_id`), forcing string parsing unless structured error/lookup metadata or a status endpoint is provided.
4. **No Batch Lookup / Incremental Sync:** Consumers with dozens or hundreds of `candidate_skill_id`/`candidate_role_id` UUIDs cannot query outcomes in bulk or filter by `source_component` / `reviewed_after`.

---

## 9. Existing Functionality That Can Be Reused

| Component | Exact Location & Symbol | How It Can Be Reused in Phase 1+ |
|---|---|---|
| Text normalization | `app/core/text.py:normalize_name` | Standardizes `submitted_name` -> `normalized_name` and `alias_text` -> `normalized_alias` identically to normalization. |
| Canonical ID generator | `app/repositories/base.py:generate_prefixed_sequence_id` | Generates `SK-000001` / `RL-000001` IDs without changing canonical ID format. |
| Conflict commit helper | `app/repositories/base.py:commit_or_conflict` | Standard `IntegrityError` -> `ConflictError` translation for single-commit writes (extend with flush-based UoW for multi-step approvals). |
| Taxonomy cache invalidation | `app/core/cache.py:TaxonomyCache.invalidate_skills` / `invalidate_roles` | Already wired into `CandidateService._invalidate`; ensures normalization sees newly approved canonicals/aliases immediately. |
| Internal service & RBAC dependencies | `app/api/dependencies.py:require_hr_admin_or_service`, `require_hr_or_admin`, `require_admin` | Reuse existing JWT + `X-Internal-Service-Key` validation; add a dedicated read-only service dependency (e.g., `require_hr_admin_or_service` on status/lookup endpoints). |
| Domain association logic | `app/repositories/relationships.py:DomainAssociationRepository` | `add_skill_domain` / `add_role_domain` idempotency pattern (refactoring to optional commit/flush allows atomic domain linking during approval). |
| Alias collision & creation rules | `app/services/aliases.py:AliasService._ensure_no_canonical_collision` & `app/services/candidates.py:CandidateService.merge_candidate_as_alias` | Collision checks against active canonicals and verified aliases; note `CandidateService` currently duplicates parts of `AliasService` logic and can be consolidated. |
| Relationship workbench UI patterns | `frontend/src/components/admin/AdminCandidatesView.tsx`, `CandidateRefineModal.tsx`, `SharedKnowledgeView.tsx:SkillSearchSelect` | Reuse card/badge/filter/pagination layout, modal refine pattern, and searchable canonical selector without coupling to relationship endpoints. |

---

## 10. Identified Gaps

### Database & Schema Gaps
- **G1 (DDL Drift):** `infrastructure/neon/setup.sql` lacks the 5 `CHECK` constraints and indexes defined in `app/models/candidates.py` (`CandidateEntity`), and `migrations/002_create_candidate_entities.sql` is outdated (`VARCHAR(50)` PK, missing `reviewed_by`).
- **G2 (No Resolution Outcome / Audit Columns):** `candidate_entities` lacks `resolution_type` (new canonical vs mapped/merged as alias vs rejected), `merged_alias_id`, `resolved_name` (if edited on approval), `submitted_by`, `updated_at`, and `source_id` (optional FK to `knowledge_sources`).
- **G3 (No Domain Proposal Field):** `candidate_entities` has no column to store proposed domain ID(s) from submitters.
- **G4 (No DB-Level Pending Uniqueness):** Duplicate `PENDING` candidates (`entity_type`, `normalized_name`) are only guarded in Python (`CandidateService.create_candidate`), not by a partial unique index.

### Backend API & Business Logic Gaps
- **G5 (No Reviewer Edit/Refine on Approval):** `PATCH /ssks/candidates/entities/{id}/review` cannot edit `preferred_name`, `description`, or attach `domain_ids`, and cannot map a candidate to an existing canonical entity.
- **G6 (Split Review vs Merge RBAC & Lifecycle):** `PATCH /review` allows `HR` or `Admin`, while `POST /merge-as-alias` requires `Admin` only and allows post-approval retirement of the previous canonical without migrating/checking dependent aliases, relationships, domains, external IDs, or embeddings.
- **G7 (Missing Verified-Alias Collision Guard on Approval):** `CandidateService.review_candidate` checks canonical name collisions on approval, but does not re-check `find_verified_by_normalized` before creating a new canonical skill/role.
- **G8 (Retired Canonical Blocks Submission):** `find_by_normalized_name` checks `list_id_name_pairs()` (`active_only=False`), blocking candidate submission if a `RETIRED` skill/role shares the normalized name.
- **G9 (Missing Pydantic Length Bounds):** `CandidateEntityCreate.source_component` (`String(50)`) and `source_reference` (`String(255)`) lack `max_length` constraints in Pydantic.
- **G10 (No Service Read/Reconciliation Contract):** C01/C02 cannot read `GET /ssks/candidates/entities/{id}` or batch-poll outcomes using `X-Internal-Service-Key` (`403 Forbidden`), and `POST /candidates/entities` `409` responses lack structured conflict IDs (`existing_candidate_id` / `canonical_id`).
- **G11 (No Bulk Submission / Filtering / Sorting Enhancements):** No `search`, `source_component`, or `reviewed_after` query filters on `GET /ssks/candidates/entities`, and no bulk status lookup endpoint.
- **G12 (External ID Write Path Missing):** `SkillExternalId` / `RoleExternalId` have no create/upsert repository or service methods if candidate provenance needs to persist external taxonomy IDs upon approval.

### Frontend Gaps
- **G13 ("Coming Soon" UI):** The `"ENTITIES"` tab in `AdminCandidatesView.tsx` is a static placeholder with no list, filters, review/edit modal, or merge-as-alias workflow.
- **G14 (Frontend Auth Forwarding Broken in `ssksApi.ts`):** `ssksApi.ts` lacks Bearer JWT forwarding from Next.js `httpOnly` `session` cookie and still references removed `/ssks/snapshots/metadata`.

---

## 11. Technical Risks & Design Decisions Required

1. **Canonical Retirement & Re-Mapping Safety (`merge-as-alias`):**
   - Today, `merge-as-alias` on an already-`APPROVED` candidate sets the old canonical entity's `status = "RETIRED"` without updating `matched_entity_id` on any *other* candidates or migrating aliases/domains/relationships, and consumers (C01/C02) caching `SK-*`/`RL-*` IDs will not learn that an ID was retired/merged unless SSKS either forbids post-approval canonical retirement once referenced or tracks `superseded_by` / exposes updated `matched_entity_id` on `candidate_entities`.
2. **RBAC Alignment (`hr` vs `admin`):**
   - Currently `hr` can approve a candidate to create a **new** canonical skill/role (`PATCH /review`), even though `hr` is forbidden (`403`) from `POST /ssks/skills/`, `POST /ssks/roles/`, `PUT .../domains/...`, `POST .../aliases`, and `POST /merge-as-alias`. Phase 1 must decide whether `hr` retains candidate approval rights (creating canonical entities + domain links) or whether canonical creation/merging is restricted to `admin` (while `hr` can submit and perhaps recommend/reject).
3. **Name Editing During Review vs Duplicate/Alias Collisions:**
   - If a reviewer edits `submitted_name` -> `preferred_name` on approval, what happens to the original `submitted_name`? Should it optionally be recorded as an alias (e.g., `VERIFIED` or `UNVERIFIED`), and how must `normalized_name` duplicate checks and `matched_entity_id` work for C01/C02 reconciliation?
4. **Transaction Atomicity & Concurrent ID Generation:**
   - Approving a candidate with domain links (and optional alias creation) requires multiple table writes in a single transaction (`flush()` + single `commit()`), rather than per-repository `commit_or_conflict` calls.
   - `generate_prefixed_sequence_id` scans all `SK-*`/`RL-*` IDs and retries up to 10 times; under concurrent approvals in Postgres, a lightweight advisory lock or atomic sequence/retry helper should be evaluated (keeping `SK-000001` / `RL-000001` format intact).
5. **Dual-Database Parity (SQLite Tests vs Neon PostgreSQL):**
   - `tests/conftest.py` creates tables from `Base.metadata.create_all` on SQLite, while Neon uses `infrastructure/neon/setup.sql` (`ssks` schema) with no startup DDL (`app/main.py:lifespan`). Any Phase 1 column/constraint/index additions require both ORM updates and explicit idempotent Neon migration SQL (`migrations/`), plus updating `EXPECTED_NEON_V2_SCHEMA` in `scripts/migration/common.py` so `test_postgres_neon_compatibility.py` stays green.
6. **C01/C02 Duplicate Submission & Idempotency:**
   - When C01 or C02 submits an unknown skill/role repeatedly across runs, `409 Conflict` currently returns only a text `detail`. Returning structured IDs or an idempotent/lookup response prevents duplicate work without bypassing duplicate checks.

---

## 12. Recommended Phase 1 Contract Decisions

1. **Preserve Strict Boundaries:**
   - Keep `POST /ssks/normalize/skills` and `POST /ssks/normalize/roles` 100% read-only and unchanged.
   - Keep `candidate_entities` strictly separate from `candidate_skill_relationships`.
   - Keep `SK-000001` / `RL-000001` canonical ID formats and `UUID` `candidate_entity_id` primary keys.
2. **Adopt Explicit Resolution Outcomes on `candidate_entities`:**
   - Keep `review_status` (`PENDING`, `APPROVED`, `REJECTED`) for backward compatibility, and add an explicit `resolution_outcome` (or `resolution_action`) field, e.g., `NEW_CANONICAL`, `MAPPED_EXISTING`, `MERGED_AS_ALIAS`, `REJECTED`, alongside `created_alias_id` (nullable UUID) and `resolved_name` (or keep `submitted_name` immutable and track the approved `preferred_name`).
3. **Add Domain & Provenance Support to Submission & Review:**
   - Allow optional `proposed_domain_ids: list[str]` (or `proposed_domain_id: str | None`) on submission (validated against active `domains` or checked on review) and `domain_ids: list[str]` on approval, atomically persisting `SkillDomain` / `RoleDomain` rows in the same transaction as `Skill` / `Role` creation.
   - Add Pydantic `max_length` constraints matching DB columns (`source_component <= 50`, `source_reference <= 255`) and `updated_at` timestamp.
4. **Unify & Harden Review Workflows:**
   - Extend review (or add `PATCH /ssks/candidates/entities/{id}/review` modes) to support:
     1. **Approve as New Canonical** (with editable `preferred_name`, `description`, `skill_type`, `skill_nature`, `domain_ids`, and optional `add_submitted_name_as_alias: bool`).
     2. **Map / Merge to Existing Canonical** (link to active `target_entity_id`, optionally creating a `VERIFIED`/`UNVERIFIED` alias when `submitted_name` differs from `target.preferred_name`, without forcing alias creation if they only differ in case/formatting or if reviewer chooses map-only).
     3. **Reject** (with `review_note`).
   - Decide RBAC consistently (`admin`-only for canonical promotion/merge vs `hr`+`admin`, noting `hr` cannot directly create canonical skills/roles or aliases elsewhere in SSKS).
   - Guard approval against `VERIFIED` alias collisions and restrict target entities for mapping/merging to `status == "ACTIVE"`.
5. **Expose Service-Readable Candidate Reconciliation Endpoints:**
   - Permit `X-Internal-Service-Key` (`require_hr_admin_or_service`) on **read-only** candidate status retrieval:
     - `GET /ssks/candidates/entities/{candidate_entity_id}`
     - `GET /ssks/candidates/entities` (with filters: `entity_type`, `review_status`, `source_component`, `search`, `updated_after`, `limit`, `offset`)
     - Optionally a batch lookup endpoint `POST /ssks/candidates/entities/status` accepting `candidate_entity_ids: list[uuid.UUID]` so C01/C02 can reconcile batches in one HTTP call.
   - Return structured canonical linkage (`matched_entity_id`, `canonical_preferred_name`, `resolution_outcome`, `reviewed_at`) so C01 and C02 update their own `job_market` / `skill_profile` tables independently.
6. **Fix Frontend Auth Forwarding via Next.js Server Boundary:**
   - Implement Entity Candidate management in `/admin/candidates` (`ENTITIES` tab) using Next.js Server Actions or `/api/admin/ssks/...` Route Handlers that read the `httpOnly` `session` cookie and forward `Authorization: Bearer <jwt>` to SSKS, matching `frontend/src/lib/jobs.ts`.

---

## 13. Exact Files Inspected

### Backend (`services/shared-skill-knowledge/`)
- `app/main.py` — `create_app`, `lifespan`, router mounting under `/ssks`
- `app/config/settings.py` — `Settings`, `get_settings`
- `app/db/base.py` — `Base`
- `app/db/session.py` — `get_engine`, `get_sessionmaker`, `get_session`, `dispose_engine`
- `app/core/security.py` — `Principal`, `resolve_principal`, `verify_internal_service_key`, `ROLE_USER`, `ROLE_HR`, `ROLE_ADMIN`
- `app/core/text.py` — `normalize_name`, `strip_safe_wrappers`, `lexical_lookup_variants`
- `app/core/cache.py` — `TaxonomyCache`, `TaxonomySnapshot`, `build_fuzzy_index`, `get_taxonomy_cache`
- `app/api/dependencies.py` — `require_authenticated_user`, `require_hr_or_admin`, `require_admin`, `require_authenticated_user_or_service`, `require_hr_admin_or_service`, service factories (`get_candidate_service`, `get_normalization_service`, etc.)
- `app/models/__init__.py` — ORM model exports
- `app/models/candidates.py` — `CandidateEntity`
- `app/models/core.py` — `Skill`, `Role`, `Domain`
- `app/models/aliases.py` — `SkillAlias`, `RoleAlias`
- `app/models/sources.py` — `KnowledgeSource`, `SkillExternalId`, `RoleExternalId`
- `app/models/relationships.py` — `SkillDomain`, `RoleDomain`, `SkillRelationship`, `CandidateSkillRelationship`
- `app/models/embeddings.py` — `SkillEmbedding`, `VectorType`, `VectorPGType`
- `app/schemas/candidates.py` — `CandidateEntityCreate`, `CandidateEntityReview`, `CandidateEntityOut`, `CandidateMergeAsAliasRequest`, `CandidateMergeAsAliasResponse`
- `app/schemas/core.py` — `SkillType`, `SkillNature`, `EntityStatus`, `DomainCreate/Update/Out`, `SkillCreate/Update/Out`, `RoleCreate/Update/Out`
- `app/schemas/normalization.py` — `NormalizationStatus`, `MatchingMethod`, `SuggestedMatch`, `NormalizeResultItem`, `BulkNormalizeRequest`, `BulkNormalizeResponse`
- `app/schemas/aliases.py` — `AliasVerificationStatus`, `AliasCreate`, `AliasUpdate`, `AliasVerifyRequest`, `SkillAliasOut`, `RoleAliasOut`
- `app/schemas/sources.py` — `KnowledgeSourceOut`, `SkillExternalIdOut`, `RoleExternalIdOut`
- `app/schemas/relationships.py` — `SkillRelationship*`, `CandidateRelationship*`, `validate_evidence_url`, `SkillDomainAssociationOut`, `RoleDomainAssociationOut`
- `app/repositories/base.py` — `ConflictError`, `commit_or_conflict`, `delete_and_commit`, `generate_prefixed_sequence_id`
- `app/repositories/candidates.py` — `CandidateRepository` (`get_by_id`, `get_pending_by_normalized_name`, `get_all`, `create`, `approve_skill`, `approve_role`, `reject`, `merge_as_alias`)
- `app/repositories/core.py` — `DomainRepository`, `SkillRepository`, `RoleRepository`
- `app/repositories/aliases.py` — `_BaseAliasRepository`, `SkillAliasRepository`, `RoleAliasRepository`
- `app/repositories/relationships.py` — `SkillRelationshipRepository`, `CandidateRelationshipRepository`, `DomainAssociationRepository`
- `app/repositories/sources.py` — `KnowledgeSourceRepository`, `_BaseExternalIdRepository`, `SkillExternalIdRepository`, `RoleExternalIdRepository`
- `app/services/candidates.py` — `CandidateService` (`list_candidates`, `get_candidate`, `create_candidate`, `review_candidate`, `merge_candidate_as_alias`)
- `app/services/core.py` — `CoreService`
- `app/services/aliases.py` — `AliasService`
- `app/services/normalization.py` — `NormalizationService` (`normalize_skills`, `normalize_roles`, `_normalize_entities`, `_resolve_exact_key`, `_resolve_fuzzy`)
- `app/services/relationships.py` — `RelationshipService`, `CandidateRelationshipService`, `DomainAssociationService`
- `app/services/sources.py` — `SourceService`
- `app/api/routers/candidates.py` — `submit_candidate_entity`, `list_candidate_entities`, `get_candidate_entity`, `review_candidate_entity`, `merge_candidate_as_alias`
- `app/api/routers/normalization.py` — `normalize_skills`, `normalize_roles`
- `app/api/routers/candidate_relationships.py` — `submit_candidate_relationship`, `list_candidate_relationships`, `get_candidate_relationship`, `review_candidate_relationship`
- `app/api/routers/skills.py`, `roles.py`, `domains.py`, `aliases.py`, `skill_domains.py`, `role_domains.py`, `relationships.py`, `sources.py`, `embeddings.py`
- `migrations/002_create_candidate_entities.sql`
- `migrations/003_refine_and_verify_candidate_relationships.sql`
- `migrations/neon_sync/01_neon_preflight.sql`, `02_neon_taxonomy_sync.sql`, `03_neon_post_sync_validation.sql`, `05_neon_role_taxonomy_remediation.sql`
- `scripts/migration/common.py` (`EXPECTED_NEON_V2_SCHEMA`, `TABLE_PRIMARY_KEYS`, `UUID_PK_ENTITY_BY_TABLE`)
- `scripts/migration/import_ssks_neon.py`, `validate_ssks_migration.py`
- `scripts/db_import/import_core_seed.py`
- `README.md`, `docs/SSKS_ROLE_NORMALIZATION_CONTRACT.md`, `docs/SSKS_NORMALIZATION_AUDIT.md`, `docs/SSKS_ROLE_NORMALIZATION_HARDENING_REPORT.md`

### Tests (`services/shared-skill-knowledge/tests/`)
- `conftest.py`, `test_normalization_and_candidates.py`, `test_auth_and_rbac.py`, `test_missing_apis_and_fixes.py`, `test_candidate_refine_and_verify.py`, `test_postgres_neon_compatibility.py`, `test_ssks_api.py`, `test_relationships_and_domains.py`, `test_cache_and_lexical_preprocessing.py`, `test_rapidfuzz_and_ambiguity.py`, `test_ssks_migration.py`

### Infrastructure & Consumer Contracts (Read-Only)
- `infrastructure/neon/setup.sql` (`ssks`, `job_market`, `skill_profile` schemas and grants)
- `infrastructure/gateway/nginx.conf` (`/ssks/` proxy block and CORS headers)
- `services/job-market-intelligence-engine/app/integrations/ssks.py` (`SSKSClient`)
- `services/job-market-intelligence-engine/app/database/role_profiles.py`
- `services/evidence-based-skill-profile/app/config/settings.py`

### Admin Frontend (`frontend/src/`)
- `app/admin/layout.tsx`, `app/admin/page.tsx`, `app/admin/candidates/page.tsx`, `app/admin/knowledge/page.tsx`
- `components/admin/AdminCandidatesView.tsx`, `components/admin/CandidateRefineModal.tsx`, `components/admin/SharedKnowledgeView.tsx`, `components/admin/AdminSidebar.tsx`, `components/admin/AdminHeader.tsx`
- `lib/ssksApi.ts`, `lib/auth.ts`, `lib/jobs.ts`
