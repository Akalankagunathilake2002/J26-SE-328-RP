# SSKS Knowledge Quality Audit Report

**Audit Date:** 2026-12-11 (Live Neon dump & test verification conducted read-only)  
**Git Branch:** `audit/ssks-knowledge-quality`  
**Starting Commit:** `1c94c3ac6df27574c6526c81c8c1b22593f7cadb` (`1c94c3a Merge pull request #105 from Akalankagunathilake2002/Yuhansi-Evidence-based-skill-profile/evidence-types`)  
**Audit Posture:** **Strictly Read-Only Assessment** — No code, schema, migration, seed CSV, test, frontend, C01–C04 integration, or live Neon database modifications were made.

---

## A. Executive Summary

### Overall SSKS Quality Assessment

The Shared Skill Knowledge Service (`services/shared-skill-knowledge`, SSKS) has a well-structured FastAPI/SQLAlchemy microservice foundation with clean exact normalization invariants (`normalize_name`, `lexical_lookup_variants`) and zero exact structural duplicates or orphaned aliases in the live Neon PostgreSQL database (`skillaro`, schema `ssks`).

However, the **knowledge catalogue itself and its runtime enforcement controls have significant quality, governance, semantic, and cross-service synchronization gaps**. While exact lexical collisions are currently prevented, semantic duplicates across ESCO and O*NET imports, non-canonical domains, a test role promoted into production canonical data, missing embeddings on newly approved records, widespread un-assigned skill domains (59.2%), and drift between live Neon, repo seeds, and C02 handover data undermine Skillaro's cross-component consistency.

### Major Strengths

1. **Zero exact structural integrity violations in live Neon:** 0 orphaned role aliases, 0 orphaned skill aliases, 0 `normalized_alias` mismatches, 0 multi-target exact alias collisions, 0 cross-type canonical/alias exact collisions, and 0 `skill_id`/`role_id` broken foreign keys across active/retired canonical records.
2. **Mature candidate staging model (`candidate_entities` & `candidate_entity_submissions`):** Supports deduplicated submission tracking, audit trails, and four resolution pathways (`NEW_CANONICAL`, `ALIAS_TO_EXISTING`, `EXISTING_CANONICAL`, `REJECTED`).
3. **Strong in-process test coverage for core taxonomy normalization:** 230 backend unit/integration tests pass locally on SQLite, alongside 33 frontend SSKS admin/proxy tests.
4. **Prior role remediation discipline:** `migrations/006_single_domain_per_role.sql` and `migrations/neon_sync/05_neon_role_taxonomy_remediation.sql` resolved earlier role multi-domain drift, bringing all 95 live roles to a single `ACTIVE` domain assignment.

### Critical Concerns

1. **Non-canonical domain (`DOM-AGR`) & un-embedded skill (`SK-001886`) in live Neon:** `DOM-AGR` (`Agriculture`) was added outside the agreed canonical catalogue (`DOM-IT`, `DOM-HR`, `DOM-BUS`) via the Admin UI, which actively suggests `"Agriculture"` / `"AGR"` as placeholder examples (`DomainsManagementView.tsx:155,180`). `SK-001886` (`Agronomy & crop management`) was approved into `DOM-AGR` on 2026-12-03 **without a row in `skill_embeddings`**, making it invisible to C03 embedding similarity and candidate discovery.
2. **Test record polluting canonical roles (`RL-000095`):** `AI Platform Engineer` in live Neon `ssks.roles` originated from an `ADMIN_UI` Postman test submission (`source_reference='postman-test-002'`, `review_note='this is for testing purposes'`).
3. **59.2% of canonical skills have zero domain assignments:** 1,094 of 1,848 skills (all 1,058 `ONET_SOFTWARE`, 31 of 46 `ONET`, and 5 of 6 un-sourced skills `SK-001881..SK-001885`) lack any row in `skill_domains`, breaking domain-scoped filtering and candidate/skill analytics.
4. **Heavy ESCO vs O*NET duplication & semantic alias contamination:** At least 5 exact singular/plural role duplicates (plus 1 3-way duplicate and multiple overlapping QA/Cyber/HR/AI/PM clusters), 27+ equivalent/overlapping skill pairs, 9 hidden parenthetical role alias collisions, and misplaced vendor/concept aliases (e.g., `Microcontrollers` aliased to `database development tools`) exist in Neon.
5. **Cross-service & database schema drift:** Live Neon lacks several ORM `CHECK` constraints, `UNIQUE` external ID constraints, and `ON DELETE CASCADE` definitions present in SQLAlchemy models; repo seed CSVs (`seed/ssks_neon_import/`) and legacy C02 CSVs (`seed/import_ready/`, `data/ssks_handover/`) are out of sync with Neon; C03 `readiness-engine` calls `/ssks/candidates/relationships` without JWT auth (`401/403` blocked) and uses divergent term normalization; C04 does not integrate with SSKS IDs at all.

### Safety for Continued Integration

**Conditionally safe for read-only canonical lookup (`C01`/`C02` normalization), NOT safe without remediation for automated candidate promotion, C03 relationship discovery, or domain-filtered analytics.** Before further cross-service rollout or automated ingestion, `RL-000095`, `DOM-AGR` policy, `SK-001886` embedding generation, missing C02 handover aliases, C03 JWT authentication, and API/DB validation gaps must be addressed.

---

## B. Architecture and Data-Flow Overview

### 1. Where Authoritative Knowledge Data Lives

| Store / Artifact | Purpose | Authority Status | Divergence Observed |
| :--- | :--- | :--- | :--- |
| **Neon PostgreSQL (`skillaro`, schema `ssks`)** | Live shared runtime database | **Authoritative runtime store** | Contains `DOM-AGR`, `SK-001886`, `RL-000095`, 88 `candidate_entities`, 12 `candidate_skill_relationships` not in seeds. |
| `services/shared-skill-knowledge/seed/ssks_neon_import/` | Latest structured CSV seed (`domains`, `roles`, `skills`, `aliases`, `relationships`, `knowledge_sources`) | **Seed / reference snapshot (stale)** | Has 3 domains (no `DOM-AGR`), 94 roles (no `RL-000095`, includes obsolete `role_domains.csv` dropped in Migration 006), 1,847 skills (no `SK-001886`), 3,380 skill aliases. |
| `services/shared-skill-knowledge/seed/import_ready/` | Legacy pre-004/005 normalized seed (`canonical_entities.csv`, `aliases_unlocked.csv`, `entity_domains.csv`, `external_ids.csv`) | **Legacy reference snapshot (stale)** | `import_manifest.json` (`lines 4-18`) claims `canonical_entities=1915`, `aliases=4333`, whereas actual CSVs contain `1877` canonical entities and `4328` aliases. |
| `services/evidence-based-skill-profile/data/` | C02 local dictionary & handover CSVs (`clean_skills.csv`, `ssks_handover/`) | **Component-local copy / pending handover** | `clean_skills.csv` has 1,842 `SK-*` + 11 `C02-*` custom skills (missing `SK-001881..SK-001886`); 15/76 handover `alias_additions` and 11/11 `new_skill_candidates` remain absent from Neon. |
| `services/job-market-intelligence-engine/config/` | C01 `role_taxonomy.yaml` & `sector_mapping.yaml` | **C01 extraction/sector config** | Defines sector classification (`sector_mapping.yaml`) and local role taxonomy alongside SSKS `ssks.py` candidate/normalization calls. |
| `services/shared-skill-knowledge/app/core/cache.py` | In-memory `TaxonomyCache` (`TTL=300s`) | **Runtime read cache** | Built from active canonical names + verified aliases (`TaxonomySnapshot`); must be invalidated on mutations. |

### 2. How Records Enter and Are Validated

1. **Batch Seed Import (`scripts/db_import/import_core_seed.py`):** Loads `seed/ssks_neon_import/*.csv` directly via SQLAlchemy/PostgreSQL.
2. **Direct Admin CRUD (`app/api/routers/{domains,roles,skills,aliases,relationships,skill_domains,sources,embeddings}.py`):** Protected by JWT RBAC (`require_hr_or_admin` / `require_admin`, `app/api/dependencies.py`). Validated by Pydantic schemas (`app/schemas/`) and service classes (`app/services/`). **Critical gaps** allow non-canonical domains, canonical names matching verified aliases, domain associations on inactive records, missing embeddings on skill creation, and missing DB-level `CHECK` constraints in Neon.
3. **Candidate Submission & Review Workflow (`app/api/routers/{candidates,candidate_relationships}.py`):**
   - **Entities (`POST /ssks/candidates/entities`):** Allows authenticated users or internal service key (`require_authenticated_user_or_service`). Normalized via `normalize_name`, deduplicated among `PENDING` candidates via `uq_candidate_entities_pending_type_norm`, tracked in `candidate_entity_submissions`. Reviewers approve via `NEW_CANONICAL`, `ALIAS_TO_EXISTING`, or `REJECT` (`app/services/candidates.py`).
   - **Relationships (`POST /ssks/candidates/relationships`):** Protected by `require_hr_or_admin` (JWT only — internal service key is **not** accepted via `require_hr_admin_or_service`). Reviews promote approved proposals into `skill_relationships`.
4. **Documentation vs Runtime Drift:** `services/shared-skill-knowledge/README.md:231-244` documents `/ssks/snapshots/export`, `/metadata`, and `/validate` endpoints and `snapshots.py` modules, plus an `X-Reviewer-Id` placeholder note (`line 158`), none of which exist in `app/main.py:8-70`.

### 3. How Knowledge Is Consumed Across Skillaro

- **C01 (`job-market-intelligence-engine`):** Calls SSKS HTTP normalization & candidate entity submission APIs (`app/integrations/ssks.py`, `app/processing/ssks_candidates.py`), submitting unmatched job-ad roles/skills (`86` of `88` candidates in Neon came from C01).
- **C02 (`evidence-based-skill-profile`):** Calls SSKS normalization HTTP APIs (`app/integrations/ssks.py`) and maintains a local fallback CSV dictionary (`data/dictionary/clean_skills.csv`, `custom_skills_supplement.csv`) plus unapplied handover diffs (`data/ssks_handover/`).
- **C03 (`readiness-engine`):** Bypasses SSKS HTTP APIs for reads by querying `ssks.*` directly over SQL (`app/repositories/ssks_repo.py:1-516`, granted read-only in `infrastructure/neon/setup.sql:291-292`), reads `skill_embeddings` (`vector(384)`) for candidate relationship discovery (`app/services/candidate_discovery_service.py`), and attempts to POST discovered relationships back to `/ssks/candidates/relationships` (`candidate_discovery_service.py:133-165`).
- **C04 (`learning-service`, `interview-service`):** Has no SSKS HTTP or DB integration; consumes/passes raw string skill names (`services/learning-service/app/schemas/learning.py:8,141`).

---

## C. Catalogue Inventory

All live counts below were observed via **read-only (`transaction_read_only=on`)** query dump from Neon PostgreSQL (`skillaro`, schema `ssks`). Repo seed counts were inspected directly from CSV/JSON files on `audit/ssks-knowledge-quality`.

| Entity / Table | Live Neon (`skillaro.ssks`) | Repo Seed (`seed/ssks_neon_import/`) | Legacy Seed (`seed/import_ready/`) | C02 Local (`data/`) | Notes / Breakdown (Live Neon) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Domains (`domains`)** | **4** | 3 | *(in `entity_domains.csv`)* | *(text names)* | `DOM-IT`, `DOM-HR`, `DOM-BUS`, `DOM-AGR` — all `4` `ACTIVE`, `0` retired. |
| **Knowledge Sources (`knowledge_sources`)** | **5** | 5 | N/A | N/A | `ESCO` v1.2.1, `ONET` v08/2023, `ONET_SOFTWARE` v08/2023, `C02_CUSTOM` v1.0, `SSKS_CURATION` v1.0; all `last_synced_at = None`. |
| **Canonical Roles (`roles`)** | **95** | 94 | 35 | N/A | All `95` `ACTIVE`, `0` retired. By domain: `DOM-IT=39`, `DOM-BUS=31`, `DOM-HR=25`, `DOM-AGR=0`, `NULL=0`. Includes test record `RL-000095`. |
| **Canonical Skills (`skills`)** | **1,848** | 1,847 | 1,842 | 1,853 (`1,842` `SK-*` + `11` `C02-*`) | All `1,848` `ACTIVE`, `0` retired. IDs `SK-000001`..`SK-001886` (38 gap IDs). Type: `SOFTWARE_OR_TOOL=1,087`, `OTHER_SKILL=466`, `KNOWLEDGE=249`, `PROGRAMMING_LANGUAGE=37`, `PROGRAMMING_PARADIGM=6`, `PROGRAMMING_SKILL=3`. Nature: `TECHNICAL=1,423`, `OTHER=361`, `BEHAVIOURAL=64`. |
| **Skill-Domain Mappings (`skill_domains`)** | **814** | 813 | 790 (`entity_domains.csv`) | N/A | `DOM-IT=362`, `DOM-BUS=300`, `DOM-HR=151`, `DOM-AGR=1` (`SK-001886`). Covers **754** distinct skills (60 multi-domain); **1,094 skills (59.2%) have 0 domains**. |
| **Role-Domain Table (`role_domains`)** | *(dropped)* | 94 (`role_domains.csv`) | *(in `entity_domains.csv`)* | N/A | Dropped in Migration 006 (`roles.domain_id` holds single domain); obsolete CSV still in `seed/ssks_neon_import/`. |
| **Role Aliases (`role_aliases`)** | **886** | 886 | *(combined in `aliases_unlocked.csv`)* | N/A | All `886` `VERIFIED`. Provenance: `source_id=None` for `844` (95.3%), `SSKS_CURATION=42`. |
| **Skill Aliases (`skill_aliases`)** | **3,384** | 3,380 | `4,328` total (`4,157` verified) | Handover: `+76` / `-43` | All `3,384` `VERIFIED`. Provenance: `source_id=None` for `3,318` (98.0%), `C02_CUSTOM=49`, `SSKS_CURATION=17`. |
| **Canonical Relationships (`skill_relationships`)** | **25** | 25 | N/A | N/A | All `25` `VERIFIED`: `PART_OF=20`, `NARROWER_THAN=3`, `RELATED_TO=2`, `EQUIVALENT_TO=0`, `BROADER_THAN=0`, `PREREQUISITE_OF=0`. |
| **Skill Embeddings (`skill_embeddings`)** | **1,847** | *(generated separately)* | N/A | N/A | `sentence-transformers/all-MiniLM-L6-v2` (384-d). **1 missing**: `SK-001886`; `0` stale hashes among present 1,847. |
| **Role External IDs (`role_external_ids`)** | **35** | *(in external CSVs)* | `1,915` total (`external_ids.csv`) | N/A | `ESCO=19`, `ONET=16`. **60 roles** have `0` external IDs. |
| **Skill External IDs (`skill_external_ids`)** | **1,842** | *(in external CSVs)* | *(combined above)* | N/A | `ONET_SOFTWARE=1,058`, `ESCO=727`, `ONET=46`, `C02_CUSTOM=11`. **6 skills** (`SK-001881..SK-001886`) have `0` external IDs. |
| **Candidate Entities (`candidate_entities`)** | **88** | N/A (runtime) | `import_manifest.json` claims `34` pending | 11 (`new_skill_candidates.csv`) | `PENDING=85` (`53` `SKILL`, `32` `ROLE` — all 85 from `C01`, all with `proposed_domain_ids=[]`); `APPROVED=2` (`SK-001886`, `RL-000095`); `REJECTED=1` (`LangGraph`). |
| **Candidate Submissions (`candidate_entity_submissions`)** | **89** | N/A (runtime) | N/A | N/A | `C01/SERVICE=87`, `ADMIN_UI/MANUAL=2`. |
| **Candidate Relationships (`candidate_skill_relationships`)** | **12** | 12 | N/A | N/A | `PENDING=8` (all `RELATED_TO`), `REJECTED=3` (`RELATED_TO=2`, `PART_OF=1`), `APPROVED=1` (`5228e815` -> `e6f458ee`). |

---

## D. Detailed Findings

### AUD-001 — Non-Canonical Domain `DOM-AGR` (`Agriculture`) in Live Neon and Admin UI Prompting
- **Severity:** Critical
- **Category:** Domain Integrity / Governance
- **Affected Entity / Record IDs:** Domain `DOM-AGR` (`name='Agriculture'`, `code='AGR'`, `description=None`, `status='ACTIVE'`), `skill_domains` row for `SK-001886` (`DOM-AGR`), pending candidate `b16b602f-cf83-4087-a083-9ac6144323a5` (`Agriculture / Plantation Officer`)
- **File Paths & Line References:**
  - `services/shared-skill-knowledge/app/services/core.py:41-64`
  - `frontend/src/components/admin/knowledge/DomainsManagementView.tsx:155,180`
  - `infrastructure/neon/setup.sql` (contains only `DOM-IT`, `DOM-HR`, `DOM-BUS`)
  - `services/job-market-intelligence-engine/config/sector_mapping.yaml:1-148`
- **Evidence:** Live Neon `ssks.domains` contains `DOM-AGR`, created outside `seed/ssks_neon_import/domains.csv` and `setup.sql`, with `description=None`. `CoreService.create_domain` permits arbitrary domain creation with no canonical domain policy guard, and `DomainsManagementView.tsx:155,180` literally uses `placeholder="e.g. Agriculture"` and `placeholder="e.g. AGR"` in the "New Domain" creation modal. `SK-001886` (`Agronomy & crop management`, from `C01` `job_market.job_ads`) was approved into `DOM-AGR` on `2026-12-03 18:23:13+00`.
- **Why It Is a Problem:** Conflates C01 industry sectors (`sector_mapping.yaml`) with SSKS's agreed 3-domain canonical catalogue (`DOM-IT`, `DOM-HR`, `DOM-BUS`).
- **Downstream Impact:** Fragments domain taxonomy across C01/C02/C03, encourages admins to create ad-hoc sector domains (`DOM-AGR`, potentially Healthcare, Construction, etc.), and breaks assumptions in components expecting the 3 agreed canonical domains.
- **Recommended Correction:** Confirm owner decision on whether `DOM-AGR` is retired/merged or formally accepted; remove arbitrary sector examples from `DomainsManagementView.tsx` and restrict unapproved domain creation in `CoreService.create_domain`.
- **Dependencies / Decisions Required:** Owner Decision #1 (status of `DOM-AGR` and policy on new domains vs C01 industry sectors).

### AUD-002 — Approved Skill `SK-001886` (`Agronomy & crop management`) Missing from `skill_embeddings`
- **Severity:** Critical
- **Category:** Data Integrity / Search & ML Pipeline
- **Affected Entity / Record IDs:** `SK-001886` (`Agronomy & crop management`, `created_at='2026-12-03 18:23:13.765379+00:00'`)
- **File Paths & Line References:**
  - `services/shared-skill-knowledge/app/services/core.py:75-116`
  - `services/shared-skill-knowledge/app/services/candidates.py` (candidate `NEW_CANONICAL` approval flow)
  - `services/shared-skill-knowledge/scripts/migration/generate_skill_embeddings.py:1-80`
  - `services/readiness-engine/app/services/candidate_discovery_service.py:133-165`
- **Evidence:** Live Neon `skills` has `1,848` rows, whereas `skill_embeddings` has `1,847` rows (`SK-001886` is missing; all present `1,847` rows have `0` stale content hashes). Neither `CoreService.create_skill`, `update_skill`, nor candidate approval triggers embedding generation or invalidation.
- **Why It Is a Problem:** Any canonical skill created or renamed through the API or Candidate Review UI silently lacks an up-to-date vector in `skill_embeddings`.
- **Downstream Impact:** C03 semantic readiness matching and `candidate_discovery_service.py` completely miss `SK-001886` (and future runtime-approved skills) until an out-of-band manual batch script (`generate_skill_embeddings.py`) is executed.
- **Recommended Correction:** Backfill `SK-001886` (if retained) and emit an async job/hook or automatic embedding generation/staleness marker on skill create/update/candidate approval.
- **Dependencies / Decisions Required:** Depends on Owner Decision #1 (`SK-001886` / `DOM-AGR` disposition) and architectural choice for embedding sync (inline/async worker vs scheduled job).

### AUD-003 — Test Submission `RL-000095` (`AI Platform Engineer`) Polluting Live Canonical Roles
- **Severity:** Critical
- **Category:** Data Integrity / Production Hygiene
- **Affected Entity / Record IDs:** Role `RL-000095` (`AI Platform Engineer`, `created_at='2026-12-02 16:17:59.075926+00:00'`), Candidate `5d77b5c8-b08a-4bf3-8efe-ccc25d89e9c5`, Rejected Candidate `8e6b02a5-7389-4b1c-be1a-af9adcaead58` (`LangGraph`, `source_reference='postman-test-001'`)
- **File Paths & Line References:**
  - Live Neon `ssks.roles` & `ssks.candidate_entities`
  - `services/shared-skill-knowledge/seed/ssks_neon_import/roles.csv` (`94` rows; lacks `RL-000095`)
- **Evidence:** Candidate `5d77b5c8-b08a-4bf3-8efe-ccc25d89e9c5` has `source_component='ADMIN_UI'`, `source_reference='postman-test-002'`, `review_note='this is for testing purposes'`, and `resolution_outcome='NEW_CANONICAL'` resolving to `RL-000095`. Similarly, `8e6b02a5` has `source_reference='postman-test-001'`, `review_note='Test cases'`.
- **Why It Is a Problem:** Manual Postman/QA test artifacts were executed directly against the shared Neon database and promoted into the canonical `roles` table. Note also `RL-000095` has `0` aliases and `0` external IDs, and diverges from `seed/ssks_neon_import/roles.csv`.
- **Downstream Impact:** Downstream consumers (`C01`, `C02`, `C03`) see test role `RL-000095` as an official canonical role; if deleted later without cascade/re-indexing or if IDs advance via `max + 1`, sequence gaps widen.
- **Recommended Correction:** Determine whether `RL-000095` should be retired/removed as a test artifact (or formally adopted and documented with aliases/provenance), and run Postman integration tests exclusively against isolated non-shared databases.
- **Dependencies / Decisions Required:** Owner Decision #2 (dispose vs retain `RL-000095`, and whether `postman-test-*` audit rows should be purged/archived).

### AUD-004 — 59.2% of Canonical Skills (1,094 / 1,848) Have Zero Domain Assignments
- **Severity:** High
- **Category:** Domain Integrity / Coverage
- **Affected Entity / Record IDs:** `1,094` skills in Neon `skills` lacking rows in `skill_domains` (`1,058/1,058` `ONET_SOFTWARE`, `31/46` `ONET`, and `5/6` un-sourced skills `SK-001881..SK-001885`)
- **File Paths & Line References:**
  - `services/shared-skill-knowledge/app/services/core.py:75-116`
  - `services/shared-skill-knowledge/app/services/relationships.py:343-351`
  - Live Neon `ssks.skills` vs `ssks.skill_domains`
- **Evidence:** Only `754` of `1,848` skills have a row in `skill_domains` (`814` total mappings, `60` multi-domain). Virtually all O*NET Software skills (`1,058`) and stack aggregates (`SK-001881` MERN, `SK-001882` MEAN, `SK-001883` PERN, `SK-001884` MEVN, `SK-001885` ROS 2 Navigation) have zero domain associations.
- **Why It Is a Problem:** Unlike roles (which require `domain_id` on create/update), skills can exist in Neon with zero domains (`skill_domains` is completely optional and unpopulated for O*NET imports).
- **Downstream Impact:** Domain-filtered skill searches (`?domain_id=DOM-IT`) omit core technologies like `Python` (`SK-000899`), `React` (`SK-001606`), `MongoDB` (`SK-001220`), `PostgreSQL` (`SK-001228`), `Node.js` (`SK-001222`), and `MERN Stack` (`SK-001881`), returning an incomplete taxonomy to C01, C02, C03, and Admin UI.
- **Recommended Correction:** Execute a domain backfill classification across all 1,094 domainless skills (especially the 1,058 `ONET_SOFTWARE` and `SK-001881..SK-001885` skills) and decide whether skills must require at least one domain assignment.
- **Dependencies / Decisions Required:** Owner Decision #5 (required minimum domain cardinality for skills vs intentionally domain-agnostic transversal skills).

### AUD-005 — Canonical Role Duplicates & Naming/Casing Inconsistency Across ESCO, O*NET, and Custom Records
- **Severity:** High
- **Category:** Canonical Roles / Deduplication
- **Affected Entity / Record IDs:** See **Section E.1 (Duplicate Roles Register)** — 5 exact singular/plural duplicate groups (including 1 three-way duplicate: `RL-000018`/`RL-000024`/`RL-000079`) plus 8 overlapping specialization/umbrella clusters (`QA`, `Compensation`, `Cybersecurity`, `AI/ML`, `Recruitment`, `Project Management`, `Software Developers`, `HR Specialists`). Plus `17` all-lowercase ESCO roles vs `16` plural O*NET Title Case roles vs `57` singular Title Case custom roles; `6` roles with `0` aliases (`RL-000015, RL-000071, RL-000078, RL-000091, RL-000094, RL-000095`); short 19-char description on `RL-000094` (`"Builds ROS packages"`).
- **File Paths & Line References:** Live Neon `ssks.roles`, `ssks.role_external_ids`, `ssks.role_aliases`.
- **Evidence:** Direct cross-source comparison shows unmerged ESCO singular lowercase (`data scientist` `RL-000006`, `marketing manager` `RL-000011`, `web developer` `RL-000015`, `human resources officer` `RL-000016`, `human resources manager` `RL-000018`) alongside O*NET plural Title Case (`Data Scientists` `RL-000034`, `Marketing Managers` `RL-000020`, `Web Developers` `RL-000032`, `Human Resources Managers` `RL-000024`) and custom singular acronyms (`HR Manager` `RL-000079`, `HR Officer` `RL-000078`). Additionally, O*NET catch-all syntax appears verbatim (`RL-000035` `Human Resources Assistants, Except Payroll and Timekeeping`).
- **Why It Is a Problem:** Split canonical targets dilute job-ad frequency matching in C01, create arbitrary ID selection depending on phrasing (`data scientist` vs `Data Scientists`), and force C03 readiness profiles to match against fragmented role IDs.
- **Downstream Impact:** C01 maps `"Data Scientists"` and `"Data Scientist"` to two different `RL-*` IDs; C02/C03 readiness scores split across redundant roles.
- **Recommended Correction:** Standardize canonical role naming rules (Title Case, singular, no O*NET `, Except ...` clauses) and merge/retire verified duplicates while migrating aliases and external IDs to surviving canonical targets.
- **Dependencies / Decisions Required:** Owner Decisions #3 & #4 (canonical role naming convention and survival targets for duplicate role pairs).

### AUD-006 — Canonical Skill Duplication, Punctuation Collapse, Type/Nature Misclassification, and Metadata Gaps
- **Severity:** High
- **Category:** Canonical Skills / Ontology & Normalization
- **Affected Entity / Record IDs:** See **Section E.2 (Duplicate Skills Register)** & **Section E.6 (Potentially Equivalent Concepts)**:
  - Punctuation-collapsed trio (`C#` `SK-000214`, `C++` `SK-000526`, `C` `SK-000804` — all collapse to `'c'` if punctuation is stripped).
  - 27+ ESCO vs O*NET equivalent/overlapping pairs (`Python (computer programming)` `SK-000591` vs `Python` `SK-000899`; `Ruby (computer programming)` `SK-000036` vs `Ruby` `SK-000903`; `Swift (computer programming)` `SK-000548` vs `Swift` `SK-000920`; `Visual Basic` `SK-000062` vs `Microsoft Visual Basic` `SK-000872`; `ASP.NET` `SK-000246` vs `Microsoft ASP.NET` `SK-001211`; `Java` `SK-000076` vs `Oracle Java` `SK-001225`; `Hadoop` `SK-000647` vs `Apache Hadoop` `SK-000792`; `SAP R3` `SK-000540` vs `SAP ERP` `SK-001618`; etc.).
  - Distinguishable homonym pair: `SK-000507` `SPARK` (`KNOWLEDGE`, Spark Java micro framework) vs `SK-001173` `Apache Spark` (`SOFTWARE_OR_TOOL`).
  - **Type/Nature misclassifications:** `C` (`SK-000804`), `Kotlin` (`SK-001567`), `Ada` (`SK-001409`), `AWK` (`SK-001499`), `J` (`SK-001564`), `Bash` (`SK-001179`), `Prolog` (`SK-001466`), `Pascal` (`SK-001599`), `Smalltalk` (`SK-001627`), `Swift` (`SK-000920`), `SAS` (`SK-000910`), `Structured query language SQL` (`SK-000919`), and `BERT` (`SK-001418`) are classified `SOFTWARE_OR_TOOL`; `ASP.NET` (`SK-000246`) and `SAP R3` (`SK-000540`) are classified `PROGRAMMING_LANGUAGE`; `SK-001886` (`Agronomy & crop management`) has `skill_nature='TECHNICAL'`; `6` `KNOWLEDGE` skills have `BEHAVIOURAL` nature.
  - **Missing description:** `SK-001885` (`ROS 2 Navigation`) has `description = ""` (`len=0`).
  - **Casing inconsistency:** `1,156` capitalized vs `615` all-lowercase ESCO skill names.
- **File Paths & Line References:** Live Neon `ssks.skills`, `ssks.skill_external_ids`; `app/models/core.py:26-35`.
- **Evidence:** Direct inspection of Neon `skills` JSON dump (`SK-000001`..`SK-001886`).
- **Why It Is a Problem:** Equivalent concepts split evidence counts and embeddings across two `SK-*` IDs (`SK-000591` vs `SK-000899`), while `SOFTWARE_OR_TOOL` misclassifications distort skill-type breakdowns (languages vs tools vs algorithms/models like `BERT`).
- **Downstream Impact:** C01/C02 match different IDs for `"Python"` depending on exact wording or embedding proximity; C03 computes fragmented skill gap matches unless `EQUIVALENT_TO` links or merges exist.
- **Recommended Correction:** Curate the duplicate/equivalent skill register (merge true equivalents or establish `EQUIVALENT_TO`/`NARROWER_THAN` relationships), reclassify mis-typed programming languages/frameworks, normalize casing policy, and populate `SK-001885`'s description.
- **Dependencies / Decisions Required:** Owner Decision #6 (merge vs `EQUIVALENT_TO` for ESCO+O*NET skill pairs) & canonical casing standard.

### AUD-007 — Hidden Parenthetical & Semantic Collisions and Contamination in Role Aliases (886 rows)
- **Severity:** High
- **Category:** Role Aliases
- **Affected Entity / Record IDs:** See **Section E.3 & E.5** — `9` hidden parenthetical/cross-role semantic collisions (`RL-000024`, `RL-000018`, `RL-000079`, `RL-000016`, `RL-000025`, `RL-000013`), `102` parenthetical aliases, `9` seniority-contaminated aliases (`HR VP`, `head of accounts`, 6 `* lead`, `project director`), `3` aliases `>100` characters, and misplaced O*NET aliases on `RL-000030` (`Software Developers` carries 7 `* Architect` aliases despite `RL-000070` `Software Architect`), `RL-000031` (`UI/UX Architect`), `RL-000025` (`Ethics Officer`, `Morale Officer`), and `RL-000035` (`Civil Service Clerk`, `Time Study Clerk`).
- **File Paths & Line References:** Live Neon `ssks.role_aliases`; `services/shared-skill-knowledge/app/core/text.py:1-110`.
- **Evidence:** Because O*NET imported aliases verbatim with parenthetical suffixes like `'HR Manager (Human Resources Manager)'` on `RL-000024`, exact string equality (`normalized_alias`) failed to detect that stripping the parenthetical collides directly with canonical `RL-000079` (`HR Manager`) and `RL-000018` (`human resources manager`). Even worse, `RL-000024` holds `'HR Director (Human Resources Director)'` while `RL-000016` (`human resources officer`) holds `'HR director'`.
- **Why It Is a Problem:** Normalization (`normalize_name`) matches full text only; parenthetical aliases rarely match real user/job-ad strings, while non-parenthetical collisions misroute roles across seniority levels or wrong occupations.
- **Downstream Impact:** C01 extracts `"HR director"` -> `RL-000016` (`human resources officer`), distorting role market trends; `"Software Architect"` vs `"Cloud Architect"` misalign across `RL-000030` and `RL-000070`.
- **Recommended Correction:** Decompose or strip O*NET parentheticals with collision detection, remove seniority-mismatched and misfiled aliases (`Ethics Officer`, `UI/UX Architect`, `* Architect`), and enforce alias length/collision validation.
- **Dependencies / Decisions Required:** Owner Decision #4 & #7 (seniority handling and canonical architect/officer target mapping).

### AUD-008 — Misplaced, Over-Broad, and Semantic-Collision Skill Aliases (3,384 rows)
- **Severity:** High
- **Category:** Skill Aliases
- **Affected Entity / Record IDs:** See **Section E.4 & E.5**:
  - Misplaced: `SK-000470` (`database development tools`) -> `'Microcontrollers'`; `SK-000549` (`ICT project management methodologies`) -> `'Scrum'`; `SK-000062` (`Visual Basic`) -> `'VB.NET'` (conflicts with `SK-001449` `Microsoft Visual Basic.NET`); `SK-000463` (`tools for software configuration management`) -> `'NixOS'`, `'source control'`, `'revision control'`; `SK-000708` (`operating systems`) -> `'Novell'`; `SK-000597` (`analyse external factors of companies`) -> `'scrutinize'`.
  - Over-broad taxonomy absorption: `SK-000499` (`database management systems`) absorbs 43 distinct DBMS products (`Sybase`, `Oracle 8I`, `Ingres ii`, etc.); generic ESCO skills `use spreadsheets software` / `word processing` / `presentation software` absorb ~28–32 specific apps (`LaTeX`, `LibreOffice Calc`, `LibreOffice Writer`, `Prezi`, etc.).
- **File Paths & Line References:** Live Neon `ssks.skill_aliases`.
- **Evidence:** Direct inspection of Neon `skill_aliases` joined with `skills`.
- **Why It Is a Problem:** Specific tools (`Scrum`, `VB.NET`, `LaTeX`, `Microcontrollers`) silently resolve to generic umbrella categories or unrelated skills, destroying precision in candidate skill profiles and readiness gaps.
- **Downstream Impact:** C02 CV parsing maps a user's `Scrum` or `VB.NET` or `Microcontrollers` claim to the wrong `SK-*` ID; C03 treats disparate products as identical skills.
- **Recommended Correction:** Remove invalid aliases (`Microcontrollers`, `scrutinize`, `Novell`, `NixOS`), split `VB.NET` to `SK-001449`, decide whether umbrella product aliases (`Oracle 8I`, `LaTeX`, `Prezi`, `Scrum`) should become canonical skills linked via `NARROWER_THAN`/`PART_OF`.
- **Dependencies / Decisions Required:** Owner Decision #7 (umbrella skill granularity vs promoting distinct tools/methodologies to canonical skills).

### AUD-009 — Weak Provenance: 95.3% of Role Aliases & 98.0% of Skill Aliases Lack `source_id`; 60/95 Roles Lack External IDs
- **Severity:** Medium
- **Category:** Provenance & Ontology Governance
- **Affected Entity / Record IDs:** `844 / 886` role aliases (`source_id=None`), `3,318 / 3,384` skill aliases (`source_id=None`), `60 / 95` roles (`0` external IDs), `6 / 1,848` skills (`SK-001881..SK-001886` with `0` external IDs), all `5` `knowledge_sources` rows (`last_synced_at=None`).
- **File Paths & Line References:** Live Neon `ssks.{role_aliases,skill_aliases,role_external_ids,skill_external_ids,knowledge_sources}`; `app/models/aliases.py:1-31`; `app/models/sources.py:1-42`.
- **Evidence:** Only `42` role aliases (`SSKS_CURATION`) and `66` skill aliases (`49` `C02_CUSTOM`, `17` `SSKS_CURATION`) have a populated `source_id`. `created_by` / origin tracking is missing on bulk-imported aliases.
- **Why It Is a Problem:** Cannot reliably distinguish whether an alias came from ESCO, O*NET, or manual editing, making bulk ESCO/O*NET synchronization or quality cleanups risky.
- **Downstream Impact:** Prevents automated re-import/diffing against ESCO v1.2.1 or O*NET v08/2023 without risking manual curations.
- **Recommended Correction:** Backfill `source_id` where traceable from `seed/import_ready/external_ids.csv` / entity source mappings, and enforce `source_id` / provenance attribution in import scripts and API alias/entity creation.
- **Dependencies / Decisions Required:** None for enforcement going forward; backfill heuristic requires sign-off.

### AUD-010 — Critical API & Service Validation Gaps Allow Invalid Knowledge Entry
- **Severity:** High
- **Category:** API & Service Validation
- **Affected Entity / Record IDs:** Application validation layer across roles, skills, aliases, domains, relationships, and candidates
- **File Paths & Line References:**
  - `services/shared-skill-knowledge/app/services/core.py:41-64` (`create_domain`, `retire_domain`): no canonical whitelist check; `retire_domain` does not verify whether active roles or skills still reference the domain.
  - `services/shared-skill-knowledge/app/services/core.py:75-116,139-183` (`create_skill`, `update_skill`, `create_role`, `update_role`): checks canonical `preferred_name` collision (`find_by_normalized_name`), but **does NOT check collisions against existing `VERIFIED` aliases**, **does NOT validate `SK-`/`RL-` ID format**, **does NOT trigger embedding creation/invalidation**, and `retire_skill`/`retire_role` leave aliases, relationships, and embeddings untouched.
  - `services/shared-skill-knowledge/app/services/relationships.py:343-351` (`DomainAssociationService.associate_skill_domain`): **does NOT verify `skill.status == "ACTIVE"` or `domain.status == "ACTIVE"`** (inconsistent with `CoreService._validate_role_domain` at `core.py:127-137` and `CandidateService._validate_active_domains` at `candidates.py:463-476`).
  - `services/shared-skill-knowledge/app/services/relationships.py:94-154,198-287` (`RelationshipService`, `CandidateRelationshipService`): verifies endpoint existence (`get_by_id`) but **does NOT verify `status == "ACTIVE"`**; allows inverse duplicates (`BROADER_THAN` + `NARROWER_THAN` or symmetric `RELATED_TO`/`EQUIVALENT_TO`), allows cycles in `PART_OF`/`PREREQUISITE_OF`/`BROADER_THAN`, and ignores previously `REJECTED` proposals (`get_pending_duplicate` at `app/repositories/relationships.py:119-129` only checks `PENDING`).
  - `services/shared-skill-knowledge/app/services/aliases.py:89-186` (`_ensure_no_canonical_collision`): uses `cid != entity_id` (allowing an alias identical to the target's own `preferred_name`, inconsistent with `CandidateService._validate_alias_for_target` at `candidates.py:562-566`), passes `active_only=True` (missing retired canonical collisions), and **does NOT block adding aliases to `RETIRED` entities**.
  - `services/shared-skill-knowledge/app/services/candidates.py:331-376,981-988,1065`: `create_candidate` only checks `normalize_name`, not `lexical_lookup_variants`; `merge_candidate_as_alias` exposes `retire_previous_canonical` (`app/schemas/candidates.py:418`) but rejects it for `APPROVED` and ignores it for `PENDING` (`retired_entity_id=None`).
  - `services/shared-skill-knowledge/app/repositories/base.py:41-53`: `generate_prefixed_sequence_id` computes `max(existing) + 1` in Python rather than using a DB sequence, risking concurrency race conditions on PostgreSQL and reusing gap/max logic.
- **Why It Is a Problem:** Validation rules differ arbitrarily between Admin CRUD, Alias CRUD, Domain Association, and Candidate Review endpoints, letting inconsistent or retired-referencing states enter Neon.
- **Downstream Impact:** Enables duplicate canonical vs verified aliases, inactive endpoint edges, redundant symmetric candidate relationship pairs, and race conditions under concurrent writes.
- **Recommended Correction:** Unify active-status checks, canonical-vs-verified-alias mutual exclusion, self-name alias rejection, symmetric/inverse/cycle checks for relationships, and PostgreSQL sequence-based ID generation.
- **Dependencies / Decisions Required:** Owner Decision #5 (skills/domains policy) & #8 (hierarchical cycle/inverse strictness).

### AUD-011 — Live Neon DDL Drift vs SQLAlchemy ORM Models
- **Severity:** High
- **Category:** Database Schema Integrity
- **Affected Entity / Record IDs:** Neon `ssks` tables (`skills`, `skill_external_ids`, `role_external_ids`, `role_aliases`, `skill_aliases`, `skill_relationships`, `candidate_skill_relationships`)
- **File Paths & Line References:**
  - `services/shared-skill-knowledge/app/models/core.py:26-35` vs `infrastructure/neon/setup.sql:75-85`
  - `services/shared-skill-knowledge/app/models/sources.py:27-29,40-42` vs `infrastructure/neon/setup.sql:182-200`
  - `services/shared-skill-knowledge/app/models/aliases.py:1-31` & `app/models/relationships.py:1-86` vs `infrastructure/neon/setup.sql:214-281`
- **Evidence:**
  1. `app/models/core.py:26-35` defines `check_valid_skill_type` & `check_valid_skill_nature`; Neon `ssks.skills` has **0 `CHECK` constraints** (`setup.sql:75-85`).
  2. `app/models/sources.py:27-29,40-42` defines `uq_skill_ext_id_source`, `uq_role_ext_id_source`, and `ON DELETE CASCADE`; Neon `skill_external_ids` & `role_external_ids` lack both unique constraints and `ON DELETE CASCADE` (`setup.sql:182-200`).
  3. Neon `aliases` and `relationships` FKs lack `ON DELETE CASCADE`; `candidate_skill_relationships` lacks ORM `CHECK` constraints on Neon; `reviewed_by` column type differs (`uuid` on `skill_relationships` vs `varchar(100)` on `candidate_skill_relationships`).
  4. `role_aliases` and `skill_aliases` lack DB-level unique constraints on `(role_id, normalized_alias)` / `(skill_id, normalized_alias)` or global verified alias uniqueness.
- **Why It Is a Problem:** Direct SQL imports, migrations, or concurrent API calls cannot rely on PostgreSQL to enforce invariants declared in SQLAlchemy models.
- **Downstream Impact:** SQLite unit tests pass against ORM metadata constraints that **do not exist in Neon PostgreSQL**, creating false confidence.
- **Recommended Correction:** Reconcile Neon DDL with ORM models via versioned SQL migrations (`CHECK`, `UNIQUE`, `ON DELETE CASCADE`, consistent `reviewed_by` type).
- **Dependencies / Decisions Required:** Migration window coordination with Neon maintainers.

### AUD-012 — Seed-Data, Manifest, Handover, and Documentation Desynchronization
- **Severity:** High
- **Category:** Seed Data & Repository Consistency
- **Affected Entity / Record IDs:**
  - `seed/ssks_neon_import/` (`94` roles, `1,847` skills, `3,380` skill aliases, obsolete `role_domains.csv`) vs Neon (`4` domains, `95` roles, `1,848` skills, `3,384` skill aliases)
  - `seed/import_ready/import_manifest.json:4-18` (claims `canonical_entities=1915`, `aliases=4333`, `approved_entities=1881`, `pending_entities=34`) vs actual CSVs (`1,877` canonical rows, `4,328` alias rows)
  - `services/evidence-based-skill-profile/data/dictionary/clean_skills.csv` (`1,853` rows: missing `SK-001881..SK-001886`, retains `11` `C02-*` IDs)
  - `services/evidence-based-skill-profile/data/ssks_handover/`: **`15 / 76`** `alias_additions.csv` rows are still missing in Neon (`HTML5`, `CSS3`, `CI/CD`, `continuous integration`, `data structures`, `algorithms`, `software testing`, `Android development`, `iOS`, `data visualization`, `data visualisation`, `verbal communication`, `written communication`, `team player`, `collaboration`), and **`11 / 11`** `new_skill_candidates.csv` (`Deep Learning`, `Natural Language Processing`, `Computer Vision`, `Artificial Intelligence`, `OpenCV`, `SQLite`, `Cypress`, `User Experience Design`, `Adaptability`, `Attention to Detail`, `Customer Service`) remain absent from canonical `skills` in Neon. (`0 / 43` `alias_removals.csv` remain in Neon — removals succeeded.)
  - `services/shared-skill-knowledge/README.md:158,231-244`: documents nonexistent `/ssks/snapshots/*` endpoints and obsolete `X-Reviewer-Id` header.
- **Evidence:** Direct file reads and Python diff checks against live Neon dump.
- **Why It Is a Problem:** Fresh environments seeded from `seed/ssks_neon_import/` diverge immediately from Neon (and include obsolete `role_domains.csv`), while C02 continues operating with 11 un-promoted local skills and 15 missing aliases.
- **Downstream Impact:** `test_seed_dataset_integrity.py` skips 5 checks for missing legacy artifacts; C02 extracts skills (`Deep Learning`, `NLP`, `CI/CD`, `HTML5`, `CSS3`) that either fall back to C02-local IDs or fail to normalize cleanly in SSKS.
- **Recommended Correction:** Sync `seed/ssks_neon_import/` cleanly with post-remediation Neon, drop obsolete `role_domains.csv` / update `import_core_seed.py` or clearly deprecate `seed/import_ready/`, ingest/review C02's 15 missing aliases & 11 skill candidates, and update `README.md`.
- **Dependencies / Decisions Required:** Owner Decision #9 (disposition of C02's 11 `new_skill_candidates` and 15 missing aliases).

### AUD-013 — Relationship Integrity & Governance Deficiencies (25 Canonical, 12 Candidate)
- **Severity:** Medium
- **Category:** Relationships
- **Affected Entity / Record IDs:**
  - `20` `PART_OF` stack relationships (`SK-001881..1884`, `SK-000849`): `verification_status='VERIFIED'`, `reviewed_by=None`, `evidence_description=None`, `evidence_url=None`, while `evidence_note` states `"Curated seed; validate against project verification policy before production use."`
  - `01d8fcbc-6842-5d47-9897-7af251cfddf4` (`SK-000390 TypeScript -> RELATED_TO -> SK-001191 Google Angular`): `reviewed_by=None`, `VERIFIED`.
  - `3` `NARROWER_THAN` edges (`SK-001606 React -> SK-000458 JavaScript Framework`, `SK-000878 MySQL -> SK-000499 database management systems`, `SK-001215 Microsoft Power BI -> SK-001513 Data analysis software`): lack inverse `BROADER_THAN` edges (`BROADER_THAN=0` across entire DB); `SK-000458` is itself duplicated by `SK-001565`.
  - `candidate_skill_relationships` (12 rows): see **Section E.7** (`a3a900ab` reverse-duplicates approved `5228e815`; two symmetric `PENDING` pairs; two identical `REJECTED` rows `8b5f4fc3` & `55bd91b6`).
  - `NO_RELATION` & `INSUFFICIENT_EVIDENCE`: explicitly excluded in C03 (`matching.py:152-158`), but unsupported in SSKS (`app/models/relationships.py:42-48`, `app/schemas/relationships.py`).
- **Evidence:** Direct inspection of `skill_relationships.json`, `candidate_skill_relationships.json`, `app/models/relationships.py`, and `services/readiness-engine/app/algorithms/matching.py:152-158`.
- **Why It Is a Problem:** Unreviewed placeholder relationships are marked `VERIFIED`; sparse graph coverage (`25` edges across `1,848` skills = 1.35% density) limits hierarchical/related matching in C03; candidate queue contains symmetric/reverse duplicates.
- **Downstream Impact:** C03 readiness matching cannot traverse `BROADER_THAN`, `EQUIVALENT_TO`, or `PREREQUISITE_OF` (all `0` rows); rejected pairs `JavaScript -> TypeScript` appear twice.
- **Recommended Correction:** Formalize review of the 20 seed `PART_OF` edges, clear inverse/symmetric duplicates in `candidate_skill_relationships`, and align SSKS & C03 on whether `NO_RELATION`/`INSUFFICIENT_EVIDENCE` belong in SSKS or solely in candidate review states.
- **Dependencies / Decisions Required:** Owner Decision #8 (inverse edge materialization & `NO_RELATION`/`INSUFFICIENT_EVIDENCE` support).

### AUD-014 — Candidate Entity Queue Noise & Missing Domain Proposals (88 rows, 85 Pending)
- **Severity:** Medium
- **Category:** Candidate Governance / C01 Ingestion Quality
- **Affected Entity / Record IDs:** All `85` `PENDING` candidates (`53` `SKILL`, `32` `ROLE`), e.g. `67d4c84d` (`'Internship'`), `c9418237` (`'Engineer'`), `a561f239` (`'Test Eng'`), `67e228d4` (`'Digital Marketing Intern'`), `400946ae` (`'Marketing Intern'`), `b16b602f` (`'Agriculture / Plantation Officer'`), `bac0ee68` (`'Finance / Accounting'`), `9f04e16f` (`'Food Safety / Quality'`), `dd49eba1` (`'UI/UX / Graphic Designer'`), `967a90d2` (`'HSE / Safety Officer'`).
- **File Paths & Line References:** Live Neon `ssks.candidate_entities`; `services/job-market-intelligence-engine/app/processing/ssks_candidates.py:1-479`.
- **Evidence:** `85 / 85` pending candidates originate from `C01` and **every single one (`85/85`) has `proposed_domain_ids = []`**. Pending `ROLE` submissions contain seniority levels (`Intern`, `Management Trainee`, `Assistant`, `Executive`, `Director`, `Lead`), generic fragments (`Internship`, `Engineer`), abbreviations (`Test Eng`), and slash-compound roles (`Finance / Accounting`, `UI/UX / Graphic Designer`, `Agriculture / Plantation Officer`).
- **Why It Is a Problem:** C01 sends unparsed/compound/seniority-specific job titles directly into SSKS's candidate review queue without proposing domains or splitting compound roles.
- **Downstream Impact:** Creates high manual review burden and risks polluting canonical `roles` with compound labels, abbreviations, or seniority-only concepts if approved verbatim.
- **Recommended Correction:** Improve C01 pre-submission filtering/splitting and domain hint mapping (without conflating C01 sectors with SSKS domains); add reviewer guidance/UI checks against compound slash titles and seniority-only roles.
- **Dependencies / Decisions Required:** Owner Decision #4 (seniority levels & compound title triage rules).

### AUD-015 — Cross-Service Integration Defects in C01, C02, C03, and C04
- **Severity:** High
- **Category:** Service-to-Service Integration
- **Affected Components:** C01, C02, C03, C04
- **File Paths & Line References:**
  - C03 auth failure: `services/readiness-engine/app/services/candidate_discovery_service.py:133-165` vs `services/shared-skill-knowledge/app/api/routers/candidate_relationships.py` & `app/api/dependencies.py` (`require_hr_or_admin`).
  - C03 normalization drift: `services/readiness-engine/app/algorithms/matching.py:262-265` (`term.strip().lower()`) vs `services/shared-skill-knowledge/app/core/text.py:1-110` (NFKC, zero-width stripping, dash translation, internal whitespace collapsing, wrapper expansion).
  - C03 phantom relationship types: `services/readiness-engine/app/algorithms/matching.py:152-158` references `"NO_RELATION"` and `"INSUFFICIENT_EVIDENCE"` which are rejected by SSKS `chk_skill_relationships_type` (`app/models/relationships.py:42-48`).
  - C04 disconnected from SSKS: `services/learning-service/app/schemas/learning.py:8,141` uses plain string names (`current_skills`, `identified_weak_skills`) with no `SK-*`/`RL-*` IDs or SSKS normalization client.
- **Evidence:** Static code inspection across C01–C04 services on `audit/ssks-knowledge-quality`.
- **Why It Is a Problem:** C03's automated candidate discovery endpoint calls are blocked at the HTTP boundary (`401/403` because `candidate_relationships` router requires an HR/Admin user JWT instead of accepting `require_hr_admin_or_service`), and C03 SQL-based exact matching disagrees with SSKS normalization rules on Unicode/dashes/whitespace.
- **Downstream Impact:** Candidate relationships discovered by C03 fail to persist into SSKS; C04 tracks unnormalized plain-text skill labels rather than canonical SSKS IDs.
- **Recommended Correction:** Allow `require_hr_admin_or_service` (if C03 service-key submission is intended) on `POST /ssks/candidates/relationships`, align C03 `normalize_term` with SSKS `normalize_name`, and plan SSKS ID integration for C04.
- **Dependencies / Decisions Required:** Owner Decision #8 & #10 (C03 internal service key permissions & C04 SSKS adoption scope).

---

## E. Duplicate and Ambiguity Registers

*(Audit only — surviving records are NOT unilaterally chosen; curator/owner decisions are flagged.)*

### E.1 Duplicate Roles Register (Live Neon `ssks.roles`, 95 rows)

#### Tier 1 — Exact Singular / Plural / Acronym Duplicates Across Sources (5 groups, 11 records)
| Group | Record IDs & Preferred Names | Domain | Sources / External IDs | Aliases | Issue Type |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **R-DUP-1** | `RL-000006` `data scientist` \| `RL-000034` `Data Scientists` | Both `DOM-IT` | `ESCO` \| `O*NET` | 5 \| 19 | Exact singular vs plural + casing |
| **R-DUP-2** | `RL-000018` `human resources manager` \| `RL-000024` `Human Resources Managers` \| `RL-000079` `HR Manager` | All `DOM-HR` | `ESCO` \| `O*NET` \| Custom (`[]`) | 5 \| 24 \| 1 | 3-way duplicate (singular, plural, acronym) |
| **R-DUP-3** | `RL-000016` `human resources officer` \| `RL-000078` `HR Officer` | Both `DOM-HR` | `ESCO` \| Custom (`[]`) | 19 \| 0 | Exact full form vs acronym (and `RL-000016` holds `'HR director'` alias) |
| **R-DUP-4** | `RL-000011` `marketing manager` \| `RL-000020` `Marketing Managers` | Both `DOM-BUS` | `ESCO` \| `O*NET` | 7 \| 25 | Exact singular vs plural + casing |
| **R-DUP-5** | `RL-000015` `web developer` \| `RL-000032` `Web Developers` | Both `DOM-IT` | `ESCO` \| `O*NET` | 0 \| 37 | Exact singular vs plural + casing (`RL-000015` has 0 aliases) |

#### Tier 2 — Overlapping Umbrella vs Specialization Clusters Requiring Owner Triage (8 clusters)
- **QA / Testing:** `RL-000003` `software tester` (`DOM-IT`, `ESCO`), `RL-000031` `Software Quality Assurance Analysts and Testers` (`DOM-IT`, `O*NET`), `RL-000044` `QA Automation Engineer` (`DOM-IT`, Custom).
- **Compensation & Benefits:** `RL-000004` `compensation analyst` (`DOM-HR`, `ESCO`), `RL-000027` `Compensation, Benefits, and Job Analysis Specialists` (`DOM-HR`, `O*NET`), `RL-000080` `Compensation and Benefits Analyst` (`DOM-HR`, Custom).
- **Cybersecurity / InfoSec:** `RL-000012` `cybersecurity risk manager` (`DOM-IT`, `ESCO`), `RL-000028` `Information Security Analysts` (`DOM-IT`, `O*NET`), `RL-000048` `Information Security Engineer` (`DOM-IT`, Custom), `RL-000071` `Cybersecurity Analyst` (`DOM-IT`, Custom, 0 aliases).
- **AI / ML Engineering:** `RL-000046` `Machine Learning Engineer` (`DOM-IT`), `RL-000047` `AI Engineer` (`DOM-IT`), `RL-000095` `AI Platform Engineer` (`DOM-IT`, Postman test artifact).
- **Talent Acquisition / Recruitment:** `RL-000002` `recruitment consultant` (`DOM-HR`, `ESCO`), `RL-000013` `talent acquisition manager` (`DOM-HR`, `ESCO`), `RL-000077` `Talent Acquisition Specialist` (`DOM-HR`, Custom).
- **Project Management:** `RL-000014` `project manager` (`DOM-BUS`, `ESCO`), `RL-000033` `Information Technology Project Managers` (`DOM-IT`, `O*NET`). *(Domain split between `DOM-BUS` and `DOM-IT`.)*
- **Business / Systems / BI Analysis:** `RL-000019` `ICT business analyst` (`DOM-BUS`, `ESCO`), `RL-000073` `Business Systems Analyst` (`DOM-IT`), `RL-000017` `data analyst` (`DOM-IT`, `ESCO`), `RL-000065` `Business Intelligence Analyst` (`DOM-BUS`).
- **Product Management:** `RL-000049` `Product Manager` (`DOM-IT`), `RL-000092` `Product Owner` (`DOM-BUS`). *(Domain split between `DOM-IT` and `DOM-BUS`.)*
- **Umbrella O*NET Plurals vs Specific Custom Roles:** `RL-000030` `Software Developers` (`DOM-IT`, `O*NET`) overlaps custom specializations (`RL-000036..RL-000040` and `RL-000070` `Software Architect`); `RL-000025` `Human Resources Specialists` (`DOM-HR`, `O*NET`, 82 aliases) overlaps custom HR specialist roles.

### E.2 Duplicate Skills Register (Live Neon `ssks.skills`, 1,848 rows)

*Note: Live Neon has **0 exact `normalized_name` collisions** among canonical skills. All duplications below stem from ESCO qualifiers (`(computer programming)`, `language`, `software`), vendor prefixes (`Microsoft`, `Apache`, `Oracle`, `Red Hat`), or punctuation sensitivity.*

| Group | Skill A (ID, Name, Type, Source, Domains) | Skill B (ID, Name, Type, Source, Domains) | Classification |
| :--- | :--- | :--- | :--- |
| **S-DUP-01** | `SK-000591` `Python (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-000899` `Python` (`PROGRAMMING_LANGUAGE`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-02** | `SK-000036` `Ruby (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-000903` `Ruby` (`PROGRAMMING_LANGUAGE`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-03** | `SK-000548` `Swift (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-000920` `Swift` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (+ type mismatch) |
| **S-DUP-04** | `SK-000662` `Pascal (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001599` `Pascal` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (+ type mismatch) |
| **S-DUP-05** | `SK-000125` `Prolog (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001466` `Prolog` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (+ type mismatch) |
| **S-DUP-06** | `SK-000181` `Smalltalk (computer programming)` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001627` `Smalltalk` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (+ type mismatch) |
| **S-DUP-07** | `SK-000010` `SAS language` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-000910` `SAS` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Equivalent / overlap** (language vs SAS platform/tool) |
| **S-DUP-08** | `SK-000062` `Visual Basic` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-000872` `Microsoft Visual Basic` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (plus `SK-001449` `Microsoft Visual Basic.NET` exists separately) |
| **S-DUP-09** | `SK-000246` `ASP.NET` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001211` `Microsoft ASP.NET` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-10** | `SK-000076` `Java` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001225` `Oracle Java` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-11** | `SK-000234` `Groovy` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001169` `Apache Groovy` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-12** | `SK-000647` `Hadoop` (`KNOWLEDGE`, `ESCO`, `DOM-IT`) | `SK-000792` `Apache Hadoop` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-13** | `SK-000317` `Eclipse` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001185` `Eclipse IDE` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-14** | `SK-000324` `Ansible` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001167` `Ansible software` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-15** | `SK-000284` `Puppet (tools for software configuration management)` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001229` `Puppet` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-16** | `SK-000691` `Jenkins (tools for software configuration management)` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001443` `Jenkins CI` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-17** | `SK-000458` `JavaScript Framework` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001565` `JavaScript framework software` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** (and `SK-001606` React points `NARROWER_THAN` `SK-000458`) |
| **S-DUP-18** | `SK-001309` `Active directory software` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | `SK-001359` `Microsoft Active Directory` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact / parent-child duplicate** (both `ONET_SOFTWARE`) |
| **S-DUP-19** | `SK-000517` `WildFly` (`SOFTWARE_OR_TOOL`, `ESCO`, `DOM-IT`) | `SK-001232` `Red Hat WildFly` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-20** | `SK-001188` `Geographic information system GIS software` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | `SK-001842` `Geographic information system GIS systems` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Exact concept duplicate** |
| **S-DUP-21** | `SK-000540` `SAP R3` (`PROGRAMMING_LANGUAGE`, `ESCO`, `DOM-IT`) | `SK-001618` `SAP ERP` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`, `[]`) | **Version / successor overlap** |
| **S-DUP-22** | `SK-000265` `SPARQL` (`KNOWLEDGE`, `ESCO`, `DOM-IT`) | `SK-000448` `resource description framework query language` (`OTHER_SKILL`, `ESCO`, `DOM-IT`) | **Equivalent concept** (SPARQL is the W3C RDF query language) |
| **S-DUP-23** | `SK-000476` `listen actively` (`OTHER_SKILL`, `BEHAVIOURAL`, `ESCO`, `DOM-HR`) | `SK-000731` `Active Listening` (`OTHER_SKILL`, `BEHAVIOURAL`, `ONET`, `[]`) | **Exact concept duplicate** |
| **S-DUP-24** | `SK-000394` `market research` (`KNOWLEDGE`, `ESCO`, `DOM-BUS`) | `SK-000509` `market analysis` (`KNOWLEDGE`, `ESCO`, `DOM-HR`) | **Overlapping / related** (split `DOM-BUS` vs `DOM-HR`) |
| **S-DUP-25** | `SK-000025` `labour legislation` (`KNOWLEDGE`, `ESCO`, `DOM-HR`) | `SK-000443` `employment law` (`KNOWLEDGE`, `ESCO`, `DOM-HR`) | **Equivalent concept** (regional wording ESCO) |
| **S-DUP-26** | `SK-000088` `coordinate events` (`OTHER_SKILL`, `ESCO`, `DOM-BUS`) | `SK-000480` `plan events` (`OTHER_SKILL`, `ESCO`, `DOM-BUS`) | **Related / distinct stages vs duplicate** (requires review) |
| **S-DUP-27** | `SK-000144` `manage staff` (`OTHER_SKILL`, `BEHAVIOURAL`, `ESCO`, `DOM-BUS,DOM-HR`) | `SK-000438` `supervise staff` (`OTHER_SKILL`, `OTHER`, `ESCO`, `DOM-HR`) | **Related / parent-child vs duplicate** |

#### Punctuation-Sensitive Distinct Concepts (MUST NOT Merge)
- **Languages:** `SK-000804` `C` (`SOFTWARE_OR_TOOL` — mis-typed), `SK-000214` `C#` (`PROGRAMMING_LANGUAGE`), `SK-000526` `C++` (`PROGRAMMING_LANGUAGE`) — all reduce to `'c'` if punctuation is stripped. Naive punctuation stripping in C01/C02/C03 would collide all three.
- **Distinct homonym:** `SK-000507` `SPARK` (`KNOWLEDGE`, `ESCO` — Spark Java micro framework) vs `SK-001173` `Apache Spark` (`SOFTWARE_OR_TOOL`, `ONET_SOFTWARE`) — distinct technologies despite similar name.

### E.3 Role Alias Collisions Register
*Live Neon has **0 exact `normalized_alias` collisions** across roles, and **0 exact canonical name collisions**. However, stripping O*NET parentheticals or comparing across duplicate roles reveals **9 hidden collisions**:*

1. `'HR Manager (Human Resources Manager)'` on `RL-000024` (`Human Resources Managers`) collides with canonical `RL-000079` (`HR Manager`) and `RL-000018` (`human resources manager`).
2. `'HR Director (Human Resources Director)'` on `RL-000024` conflicts semantically with `'HR director'` currently placed on **`RL-000016` (`human resources officer`)** — severe role/seniority misrouting.
3. `'Human Resources Specialist (HR Specialist)'` on `RL-000025` (`Human Resources Specialists`) collides with alias `'human resources specialist'` on `RL-000018` (`human resources manager`).
4. `'Talent Acquisition Partner (TAP)'` on `RL-000025` collides with `'talent acquisition partner'` on `RL-000013` (`talent acquisition manager`).
5. `'Recruitment Manager'` / `'Talent Acquisition Lead'` / `'HR Specialist'` variations spanning `RL-000002`, `RL-000013`, `RL-000018`, `RL-000024`, `RL-000025`, `RL-000077` split routing depending on punctuation/parenthetical form.
6. `RL-000030` (`Software Developers`, `O*NET`) carries `7` `* Architect` aliases despite dedicated canonical `RL-000070` (`Software Architect`).
7. `RL-000031` (`Software Quality Assurance Analysts and Testers`) carries `'UI/UX Architect'`, conflating QA testing with UI/UX architecture.
8. `RL-000025` (`Human Resources Specialists`) carries generic/unrelated governance terms (`Ethics Officer`, `Morale Officer`) alongside 80 other broad O*NET alternate titles.
9. `RL-000035` (`Human Resources Assistants, Except Payroll and Timekeeping`) carries non-HR titles (`Civil Service Clerk`, `Time Study Clerk`).

### E.4 Skill Alias Collisions Register
*Live Neon has **0 exact `normalized_alias` multi-target collisions** and **0 exact canonical-name vs verified-alias collisions**. Semantic/API validation gaps present:*

1. **Verified alias vs canonical concept conflict:** `SK-000062` (`Visual Basic`, ESCO) owns alias `'VB.NET'`, semantically colliding with canonical `SK-001449` (`Microsoft Visual Basic.NET`, `ONET_SOFTWARE`).
2. **Wrong-concept skill aliases:**
   - `SK-000470` (`database development tools`) -> `'Microcontrollers'` (embedded hardware)
   - `SK-000549` (`ICT project management methodologies`) -> `'Scrum'` (masks agile framework under broad category)
   - `SK-000463` (`tools for software configuration management`) -> `'NixOS'` (Linux distro), `'source control'`, `'revision control'` (processes/concepts mapped to tools)
   - `SK-000708` (`operating systems`) -> `'Novell'` (vendor)
   - `SK-000597` (`analyse external factors of companies`) -> `'scrutinize'` (over-broad verb)
3. **API structural loophole:** `app/services/aliases.py:89-186` (`_ensure_no_canonical_collision`) permits adding an alias identical to a record's own `preferred_name`, while `CoreService.create_skill`/`create_role` does not reject creating a canonical name that matches an existing `VERIFIED` alias.

### E.5 Ambiguous Aliases Register

1. **Over-loaded role aliases (`102` parenthetical O*NET strings, `9` seniority-mixed, `3` >100 chars):**
   - Seniority-mixed examples: `'HR VP'`, `'head of accounts'`, `'project director'`, plus `6` `... lead` aliases attached to non-senior canonical roles.
   - Generic/overly broad O*NET titles attached to single roles (`Ethics Officer`, `Morale Officer`, `Civil Service Clerk`, `Time Study Clerk`, `UI/UX Architect`).
2. **Over-broad umbrella skill alias buckets:**
   - `SK-000499` (`database management systems`) absorbs **43 vendor/product names** (`Sybase`, `Oracle 8I`, `Ingres ii`, etc.) as aliases instead of separate skills linked via `NARROWER_THAN`.
   - ESCO generic desktop skills (`use spreadsheets software`, `use word processing software`, `use presentation software`) absorb ~28–32 specific applications (`LaTeX`, `LibreOffice Calc`, `LibreOffice Writer`, `Prezi`, etc.) as aliases.
3. **Short / overly generic terms:** `'scrutinize'` (`SK-000597`), `'Novell'` (`SK-000708`).

### E.6 Potentially Equivalent Concepts Register

| Concept Pair / Group | Source 1 | Source 2 | Assessment |
| :--- | :--- | :--- | :--- |
| Programming languages (`Python`, `Ruby`, `Swift`, `Pascal`, `Prolog`, `Smalltalk`, `Visual Basic`, `Java`, `Groovy`) | ESCO (`... (computer programming)` / unprefixed) | O*NET Software (`Python`, `Oracle Java`, `Apache Groovy`, `Microsoft Visual Basic`, etc.) | **Exact concept equivalence** — candidates for merge or explicit `EQUIVALENT_TO` |
| Frameworks & DevOps (`ASP.NET`/`Microsoft ASP.NET`, `Hadoop`/`Apache Hadoop`, `Eclipse`/`Eclipse IDE`, `Ansible`/`Ansible software`, `Puppet`/`Puppet (...)`, `Jenkins`/`Jenkins CI`, `WildFly`/`Red Hat WildFly`, `JavaScript Framework`/`JavaScript framework software`) | ESCO | O*NET Software | **Exact concept equivalence** — currently split across two `SK-*` IDs |
| Query/Law/Behaviour (`SPARQL`/`resource description framework query language`, `labour legislation`/`employment law`, `listen actively`/`Active Listening`) | ESCO | ESCO / O*NET | **Equivalent concepts** — `SPARQL` vs `resource description framework query language` are identical W3C standard names |
| Related but distinct / parent-child (`SAS language`/`SAS`, `SAP R3`/`SAP ERP`, `market research`/`market analysis`, `coordinate events`/`plan events`, `manage staff`/`supervise staff`, `Active directory software`/`Microsoft Active Directory`) | ESCO / ONET_SOFTWARE | ONET_SOFTWARE / ESCO | **Requires domain expert review** — decide merge vs `NARROWER_THAN`/`RELATED_TO` |
| Distinct homonyms (`SPARK` `SK-000507` vs `Apache Spark` `SK-001173`) | ESCO (`KNOWLEDGE`) | O*NET Software (`SOFTWARE_OR_TOOL`) | **Distinct concepts** — MUST NOT merge (`SPARK` description is Spark Java framework) |

### E.7 Conflicting & Quality-Impaired Relationships Register

1. **Reverse duplicate across canonical & candidate tables:** Canonical `e6f458ee-ec0a-592c-83cd-cecd48277b98` (`SK-000389 levels of software testing -> RELATED_TO -> SK-000353 provide software testing documentation`, `VERIFIED`, approved from `5228e815`) coexists with `PENDING` candidate `a3a900ab-d1d1-5acd-af9c-2968a428a244` (`SK-000353 -> RELATED_TO -> SK-000389`, `score=0.6165`).
2. **Symmetric `PENDING` duplicates in `candidate_skill_relationships`:**
   - `bab49579` (`SK-000862 Microsoft Excel -> SK-001215 Microsoft Power BI`) and `1f3e0c0b` (`SK-001215 -> SK-000862`), both `PENDING` with identical `confidence_score=0.6604`.
   - `4ec322b4` (`SK-000124 perform data analysis -> SK-000151 apply statistical analysis techniques`) and `664cf78b` (`SK-000151 -> SK-000124`), both `PENDING` with identical `confidence_score=0.6393`.
3. **Duplicate `REJECTED` rows in `candidate_skill_relationships`:** `8b5f4fc3` and `55bd91b6` are both `(SK-000165 JavaScript -> RELATED_TO -> SK-000390 TypeScript, REJECTED, 0.6175)`.
4. **Missing inverse `BROADER_THAN` links:** All `3` `NARROWER_THAN` canonical edges (`SK-001606 -> SK-000458`, `SK-000878 -> SK-000499`, `SK-001215 -> SK-001513`) lack inverse `BROADER_THAN` rows (`0` total in DB).
5. **Unreviewed seed policy warning left `VERIFIED`:** All `20` `PART_OF` edges carry `reviewed_by=None` and `evidence_note="... Curated seed; validate against project verification policy before production use."`, yet are flagged `VERIFIED`.

---

## F. Domain Integrity Report

### Authoritative SSKS Canonical Domains vs C01 Industry Sectors

SSKS defines **3 agreed canonical domains** representing functional occupational clusters across Skillaro:
- `DOM-IT` (`Information Technology`, `code='IT'`)
- `DOM-HR` (`Human Resources`, `code='HR'`)
- `DOM-BUS` (`Business`, `code='BUSINESS'`)

C01 (`services/job-market-intelligence-engine/config/sector_mapping.yaml`) classifies scraped job postings into **industry sectors** (which represent employer industry verticals, e.g., Agriculture, Healthcare, Finance, IT, Construction, etc.). **Industry sectors and SSKS canonical domains are architecturally distinct and must not be mapped 1:1 into `DOM-*` identifiers without explicit ontology design.**

### Domain Assignment Inconsistencies Observed

1. **Unauthorized sector-derived domain in live Neon (`DOM-AGR`):** `domains` contains `DOM-AGR` (`name='Agriculture'`, `code='AGR'`, `description=None`, `status='ACTIVE'`), introduced via UI (`DomainsManagementView.tsx:155,180`) alongside `SK-001886` (`Agronomy & crop management`). It does not exist in `seed/ssks_neon_import/domains.csv` or `infrastructure/neon/setup.sql`.
2. **Domain coverage gap on skills:** `1,094 / 1,848` skills (`59.2%`) have **zero** rows in `skill_domains` (`1,058/1,058` `ONET_SOFTWARE`, `31/46` `ONET`, `SK-001881..SK-001885`). All `95` roles have a single valid domain (`DOM-IT=39`, `DOM-BUS=31`, `DOM-HR=25`), though `RL-000095` is a test role.
3. **Inconsistent domain splits across near-identical roles & skills:**
   - `RL-000014` `project manager` (`DOM-BUS`) vs `RL-000033` `Information Technology Project Managers` (`DOM-IT`)
   - `RL-000049` `Product Manager` (`DOM-IT`) vs `RL-000092` `Product Owner` (`DOM-BUS`)
   - `RL-000019` `ICT business analyst` (`DOM-BUS`) vs `RL-000073` `Business Systems Analyst` (`DOM-IT`)
   - `RL-000017` `data analyst` (`DOM-IT`) vs `RL-000065` `Business Intelligence Analyst` (`DOM-BUS`)
   - `SK-000394` `market research` (`DOM-BUS`) vs `SK-000509` `market analysis` (`DOM-HR`)
4. **C01 pending candidates lack domain proposals:** `85 / 85` pending candidates in Neon (all from C01) were submitted with `proposed_domain_ids = []`.
5. **Retired-domain & inactive-entity protection gap:** `DomainAssociationService.associate_skill_domain` (`app/services/relationships.py:343-351`) fails to verify that the domain or skill is `ACTIVE`, and `CoreService.retire_domain` (`app/services/core.py:41-64`) does not prevent retiring a domain still referenced by active roles or skills.

---

## G. Integration Impact Report

| Component | Current SSKS Integration | Concrete Impact of Audit Findings |
| :--- | :--- | :--- |
| **C01 (`job-market-intelligence-engine`)** | Calls SSKS normalization & submits unmatched job-ad entities via `POST /ssks/candidates/entities` (`app/integrations/ssks.py`, `app/processing/ssks_candidates.py`). Uses `sector_mapping.yaml` & `role_taxonomy.yaml`. | **1.** Role market intelligence splits across singular/plural/acronym duplicates (`RL-000006` vs `RL-000034`, `RL-000018`/`24`/`79`). **2.** Misplaced aliases route `"HR director"` to `RL-000016` (`human resources officer`) instead of `RL-000018`/`24`/`79`. **3.** `RL-000095` test role appears as valid canonical role. **4.** All 85 pending C01 candidates arrive with `proposed_domain_ids=[]` and noisy/compound/seniority strings; one (`SK-001886`) triggered ad-hoc `DOM-AGR` creation. **5.** C01's 1,094 domainless skills miss domain filtering. |
| **C02 (`evidence-based-skill-profile`)** | Calls SSKS normalization HTTP APIs (`app/integrations/ssks.py`) + reads local `data/dictionary/clean_skills.csv` & maintains unapplied `data/ssks_handover/`. | **1.** 15/76 `alias_additions` (`HTML5`, `CSS3`, `CI/CD`, `continuous integration`, `data structures`, `algorithms`, `software testing`, `Android development`, `iOS`, `data visualization`, `data visualisation`, `verbal communication`, `written communication`, `team player`, `collaboration`) and 11/11 `new_skill_candidates` (`Deep Learning`, `NLP`, `Computer Vision`, `Artificial Intelligence`, `OpenCV`, `SQLite`, `Cypress`, `UX Design`, `Adaptability`, `Attention to Detail`, `Customer Service`) remain un-applied in Neon. **2.** `clean_skills.csv` lacks `SK-001881..SK-001886`. **3.** Semantic alias bugs (`VB.NET` -> `Visual Basic`, `Scrum` -> `ICT project management methodologies`, `Microcontrollers` -> `database development tools`) misclassify extracted CV skills. |
| **C03 (`readiness-engine`)** | Reads `ssks.*` directly over SQL (`app/repositories/ssks_repo.py:1-516`), runs embedding similarity on `skill_embeddings`, posts candidate relationships (`candidate_discovery_service.py:133-165`). | **1.** `SK-001886` has no row in `skill_embeddings`, so it is invisible to C03 embedding similarity & discovery. **2.** `POST /ssks/candidates/relationships` fails (`401/403`) because C03 sends no HR/Admin JWT and `candidate_relationships` router lacks `require_hr_admin_or_service`. **3.** C03 `normalize_term` (`matching.py:262-265`) uses only `strip().lower()`, diverging from SSKS NFKC/dash/whitespace normalization. **4.** C03 filters `NO_RELATION`/`INSUFFICIENT_EVIDENCE` (`matching.py:152-158`) which SSKS does not support, and cannot use `EQUIVALENT_TO`/`BROADER_THAN`/`PREREQUISITE_OF` (all `0` rows). **5.** Split ESCO/O*NET skill duplicates fragment readiness calculations. |
| **C04 (`learning-service`, `interview-service`)** | No SSKS HTTP client or database contract; passes raw skill strings (`services/learning-service/app/schemas/learning.py:8,141`). | **1.** Plain strings bypass SSKS canonicalization (`SK-*`/`RL-*`), creating string-matching fragility against C01/C02/C03 outputs (e.g. `"Python"` vs `"Python (computer programming)"`). **2.** Cannot leverage SSKS prerequisites (`PREREQUISITE_OF=0` in Neon) or role-skill mappings until integrated. |

---

## H. Test Execution Report

### 1. SSKS Backend Test Suite
- **Exact Command:**
  `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services\shared-skill-knowledge\tests -ra --tb=short`
- **Actual Result:** **`230 passed, 15 skipped, 0 failed`** in `310.99s (0:05:10)`
- **Exact Skipped Breakdown (15):**
  1. **2 PostgreSQL/Neon compatibility tests** (`test_candidate_entity_review.py:978`, `test_postgres_neon_compatibility.py:102`): skipped because `SSKS_PG_TEST_URL` was not set.
  2. **6 database import tests** (`test_import_core_seed.py` `DatabaseTests`): skipped (`WinError 121` timeout on `localhost:5432`, no local Postgres server running).
  3. **2 migration tests** (`test_ssks_migration.py`): skipped (`WinError 1225` connection refused on `localhost:5432`).
  4. **5 seed dataset integrity tests** (`test_seed_dataset_integrity.py`): skipped due to missing archived files (`import_validation_report.txt`, `001_add_skill_nature_to_skills.sql`, `backup_import_ready/`, `review_required.csv`).
- **Coverage & Infrastructure Limitations:**
  - All 230 passing tests ran against **SQLite / mocked dependencies**, which **cannot verify PostgreSQL concurrency correctness**, `pgvector` `skill_embeddings` queries, PostgreSQL `JSONB`/`UUID` runtime behavior, or Neon's missing `CHECK`/`UNIQUE` DDL constraints.
  - Note: No automated tests currently block non-canonical domains, assert `SK-*` embedding completeness, check canonical-vs-verified-alias mutual exclusion on `CoreService`, verify inactive checks on `associate_skill_domain`, or validate C03 service-key access on `/ssks/candidates/relationships`.

### 2. Frontend SSKS Unit & Proxy Routing Tests
- **Exact Command:**
  `node --test frontend\tests\adminKnowledge.test.mjs frontend\tests\adminKnowledgeSsr.test.mjs frontend\tests\adminCandidateReviews.test.mjs frontend\tests\adminCandidatesSkillCatalogue.test.mjs frontend\tests\candidateEntityReview.test.mjs frontend\tests\ssksApiProxyRouting.test.mjs`
- **Actual Result:** **`33 passed, 0 failed, 0 skipped`** (`2245.35ms`)
- **Limitations:** Unit/proxy tests use mocked fetch/handlers and do not test end-to-end live backend or RBAC flows against Neon.

### 3. Tests Not Run
- C01 (`job-market-intelligence-engine`), C02 (`evidence-based-skill-profile`), C03 (`readiness-engine`), and C04 suites were **NOT RUN** during this SSKS-scoped read-only audit (integration behavior in Section G was verified by static code inspection and live Neon data inspection).

---

## I. Prioritized Remediation Backlog

*(Legend: **Safe** = implementation mechanics are deterministic once approved; **Decision Required** = depends on project owner decision in Section J.)*

| Group | Priority | Remediation Item | Finding IDs | Readiness |
| :--- | :---: | :--- | :---: | :--- |
| **1. Data Integrity Corrections** | P0 | Dispose of Postman test role `RL-000095` (`AI Platform Engineer`) & review/archive `postman-test-*` candidate rows | AUD-003 | **Decision Required (#2)** |
| 1. Data Integrity Corrections | P0 | Backfill `skill_embeddings` row for `SK-001886` (if retained) or remove with `SK-001886` | AUD-002 | **Decision Required (#1)** |
| 1. Data Integrity Corrections | P1 | Populate missing description on `SK-001885` (`ROS 2 Navigation`) | AUD-006 | **Safe** |
| 1. Data Integrity Corrections | P1 | Reconcile Neon DDL with ORM (`CHECK` constraints on `skills` & `candidate_skill_relationships`, `uq_*_ext_id_source`, `ON DELETE CASCADE`, `reviewed_by` type, `(entity_id, normalized_alias)` uniqueness) | AUD-011 | **Safe** (needs migration plan) |
| **2. Canonical Naming & Deduplication** | P1 | Resolve Tier 1 duplicate roles (`R-DUP-1`..`R-DUP-5`) & standardize canonical role naming (Title Case, singular, remove O*NET `, Except ...` phrasing) | AUD-005 | **Decision Required (#3, #4)** |
| 2. Canonical Naming & Deduplication | P1 | Triage Tier 2 overlapping role clusters (QA, Comp, Cyber, AI/ML, Recruitment, PM, BA/BI, Product, Software Dev, HR) | AUD-005 | **Decision Required (#4)** |
| 2. Canonical Naming & Deduplication | P1 | Resolve 27+ ESCO/O*NET skill duplicates/equivalents (`S-DUP-01`..`S-DUP-27`) via merge or `EQUIVALENT_TO` links | AUD-006 | **Decision Required (#6)** |
| 2. Canonical Naming & Deduplication | P2 | Reclassify mis-typed skills (`C`, `Kotlin`, `Ada`, `AWK`, `J`, `Bash`, `Prolog`, `Pascal`, `Smalltalk`, `Swift`, `SAS`, `SQL`, `BERT`, `ASP.NET`, `SAP R3`, `SK-001886`, 6 `BEHAVIOURAL` knowledge entries) & standardize skill capitalization | AUD-006 | **Decision Required (#6b)** |
| **3. Alias Corrections** | P0 | Fix high-impact semantic alias bugs (`'HR director'` on `RL-000016`; `'VB.NET'` on `SK-000062`; `'Microcontrollers'` on `SK-000470`; `'Scrum'` on `SK-000549`; `'NixOS'`/`'source control'` on `SK-000463`; `'Novell'` on `SK-000708`; `'scrutinize'` on `SK-000597`) | AUD-007, AUD-008 | **Decision Required (#7)** |
| 3. Alias Corrections | P1 | Decompose/clean `102` O*NET parenthetical role aliases, `9` seniority-mixed aliases, `3` >100-char aliases, and misplaced Architect/QA/HR/Clerk aliases (`RL-000030`, `31`, `25`, `35`) | AUD-007 | **Decision Required (#4, #7)** |
| 3. Alias Corrections | P1 | Triage over-broad umbrella skill aliases (`43` DBMS products on `SK-000499`; desktop apps on ESCO tool skills) | AUD-008 | **Decision Required (#7)** |
| 3. Alias Corrections | P1 | Review & apply C02 handover deltas (`15` missing `alias_additions` + `11` `new_skill_candidates`) | AUD-012 | **Decision Required (#9)** |
| **4. Relationship Corrections** | P1 | Formalize verification/review of the `20` `PART_OF` stack edges (`reviewed_by=None`, placeholder `evidence_note`) and `01d8fcbc` | AUD-013 | **Safe** (needs curator sign-off) |
| 4. Relationship Corrections | P2 | Resolve `candidate_skill_relationships` duplicates (`a3a900ab`, symmetric `PENDING` pairs `Excel`/`Power BI` & `data analysis`/`statistical analysis`, duplicate `REJECTED` rows `8b5f4fc3`/`55bd91b6`) | AUD-013 | **Safe** |
| 4. Relationship Corrections | P2 | Decide & implement `BROADER_THAN`/`NARROWER_THAN` inverse handling and `NO_RELATION`/`INSUFFICIENT_EVIDENCE` parity with C03 | AUD-013, AUD-015 | **Decision Required (#8)** |
| **5. Domain Corrections** | P0 | Decide disposition of `DOM-AGR` & `SK-001886`; decouple C01 industry sectors from SSKS canonical domains; remove `"Agriculture"` / `"AGR"` examples from `DomainsManagementView.tsx:155,180` | AUD-001 | **Decision Required (#1)** |
| 5. Domain Corrections | P1 | Backfill domain assignments for the `1,094` domainless skills (`1,058` `ONET_SOFTWARE`, `31` `ONET`, `SK-001881..SK-001885`) & reconcile split roles/skills (`Product Manager`/`Owner`, `Project Manager`, `Business Analyst`/`Systems Analyst`, `market research`/`analysis`) | AUD-004, AUD-005 | **Decision Required (#5)** |
| 5. Domain Corrections | P2 | Update C01 candidate submission logic so `proposed_domain_ids` are inferred/populated rather than `[]` (`85/85` pending rows) | AUD-014 | **Decision Required (#4)** |
| **6. API and Service Validation** | P1 | Enforce mutual exclusion between canonical `preferred_name` and `VERIFIED` aliases across both `CoreService` and `AliasService`; reject self-name aliases and mutations on `RETIRED` targets; validate `SK-`/`RL-` IDs | AUD-010 | **Safe** |
| 6. API and Service Validation | P1 | Require `ACTIVE` checks in `associate_skill_domain`, `RelationshipService`, `CandidateRelationshipService`; prevent retiring referenced domains without reassignment; enforce symmetric/inverse/cycle & previously-rejected relationship guards | AUD-010 | **Decision Required (#5, #8)** |
| 6. API and Service Validation | P1 | Integrate automatic/async `skill_embeddings` generation/invalidation into skill create/update/candidate approval | AUD-002, AUD-010 | **Safe** |
| 6. API and Service Validation | P1 | Allow internal service-key auth (`require_hr_admin_or_service`) on C03's `/ssks/candidates/relationships` endpoint (if service submission is approved) & align C03 `normalize_term` with SSKS `normalize_name`; fix `merge_candidate_as_alias` `retire_previous_canonical` behavior; switch `generate_prefixed_sequence_id` to DB sequences | AUD-010, AUD-015 | **Decision Required (#10)** |
| **7. Provenance & Ontology Improvements** | P2 | Re-sync `seed/ssks_neon_import/` with authoritative post-remediation DB, remove obsolete `role_domains.csv`, fix/archive `seed/import_ready/import_manifest.json`, and update `README.md` (remove obsolete `/ssks/snapshots/*` & `X-Reviewer-Id` docs) | AUD-012 | **Safe** |
| 7. Provenance & Ontology Improvements | P2 | Backfill `source_id` where traceable on existing aliases and require source/creator provenance on future bulk imports | AUD-009 | **Safe** |
| **8. Testing & Regression Protection** | P1 | Enable live PostgreSQL CI runs (`SSKS_PG_TEST_URL`) so `pgvector`, concurrency, and DDL tests run rather than skipping (`10` skipped today) | AUD-011 | **Safe** |
| 8. Testing & Regression Protection | P2 | Add regression tests for canonical-vs-verified-alias collision, inactive domain/skill association guards, embedding creation on candidate approval, C03 service auth, and fix/retire 5 skipped tests referencing removed backup/migration artifacts in `test_seed_dataset_integrity.py` | AUD-010, AUD-011 | **Safe** |

---

## J. Decisions Required from the Project Owner

1. **Canonical Domain Boundary (`DOM-AGR` vs C01 Sectors):** Should `DOM-AGR` (`Agriculture`) be retired/removed as sector leakage (with `SK-001886` reassigned or retired), or formally promoted to a 4th canonical domain with a curated description and seed entry? Should `CoreService.create_domain` enforce an allowlist or admin-only governance?
2. **Test Artifact Disposal (`RL-000095` & `postman-test-*`):** Should canonical role `RL-000095` (`AI Platform Engineer`) be deleted/retired as a Postman test artifact, or formally retained with proper aliases and cleaned candidate provenance?
3. **Canonical Role Naming Standard:** Should canonical role names be standardized to **Singular Title Case** (e.g., merging O*NET plurals `"Data Scientists"`, `"Marketing Managers"` and ESCO lowercase `"data scientist"`, `"marketing manager"` into `"Data Scientist"`, `"Marketing Manager"`), and should O*NET `, Except ...` suffixes be removed?
4. **Role Granularity & Seniority Policy:** In Tier 2 overlapping clusters (e.g., `QA Automation Engineer` vs `software tester`, `AI Engineer` vs `Machine Learning Engineer`, `Product Manager` vs `Product Owner`, and pending C01 roles with seniority markers like `Intern`, `Lead`, `Executive`, `Director` or compound slashes like `Finance / Accounting`), where should SSKS draw the boundary between distinct canonical roles vs aliases/seniority attributes?
5. **Skill Domain Cardinality:** Must every active canonical skill belong to at least one canonical domain (`DOM-IT`/`DOM-HR`/`DOM-BUS`), or may transversal skills intentionally remain domainless (`0` domains)? Specifically, should all `1,058` `ONET_SOFTWARE` and `SK-001881..SK-001885` skills be backfilled with `DOM-IT` (or multi-domain)?
6. **ESCO + O*NET Duplicate Skills (`merge` vs `EQUIVALENT_TO`) & Capitalization Policy:**
   - **(6a)** For exact concept equivalents (e.g., `Python (computer programming)` vs `Python`, `Oracle Java` vs `Java`, `Hadoop` vs `Apache Hadoop`, `ASP.NET` vs `Microsoft ASP.NET`), should one record be merged/retired as an alias of the other, or should both remain canonical linked via `EQUIVALENT_TO`?
   - **(6b)** Should canonical skill casing follow consistent Title Case for proper nouns/tools and standardized casing for competencies (`listen actively` vs `Active Listening`)?
7. **Umbrella Categories vs Specific Tools/Methodologies as Aliases:** Should specific tools/methodologies currently folded under generic skills as aliases (`43` DBMS products on `SK-000499`, `Scrum` on `SK-000549`, `LaTeX`/`Prezi`/`LibreOffice` on ESCO desktop skills, `VB.NET` on `SK-000062`) be removed and promoted to canonical skills linked via `NARROWER_THAN`/`PART_OF`?
8. **Relationship Ontology Policy:**
   - **(8a)** Should `NARROWER_THAN` / `BROADER_THAN` inverses be auto-materialized or enforced symmetrically at query time?
   - **(8b)** Should SSKS enforce DAG acyclicity on `PART_OF`, `PREREQUISITE_OF`, and `BROADER_THAN`/`NARROWER_THAN`?
   - **(8c)** Should `NO_RELATION` and `INSUFFICIENT_EVIDENCE` (referenced in C03 `matching.py:152-158`) be added to SSKS canonical/candidate relationship constraints, or removed from C03?
9. **C02 Handover Queue Ingestion:** Should the remaining `15` missing `alias_additions` (`HTML5`, `CSS3`, `CI/CD`, `iOS`, etc.) and `11` `new_skill_candidates` (`Deep Learning`, `NLP`, `Computer Vision`, `OpenCV`, `SQLite`, `Cypress`, etc.) in `services/evidence-based-skill-profile/data/ssks_handover/` be approved into Neon as part of remediation?
10. **Service-to-Service Auth & C04 Integration Scope:** Should C03 (`readiness-engine`) be authorized to submit candidate relationships via internal service key (`require_hr_admin_or_service`), and is C04 (`learning-service`, `interview-service`) slated to migrate from plain skill strings to SSKS `SK-*`/`RL-*` IDs in the next remediation sprint?
