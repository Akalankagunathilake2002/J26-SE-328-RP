# Phase 1 — SSKS Role-Normalization Readiness Audit

**Service:** Shared Skill Knowledge Service (SSKS) — `services/shared-skill-knowledge`  
**Target Endpoint:** `POST /ssks/normalize/roles`  
**Audit Mode:** Strictly Read-Only (zero changes to application code, seed files, database, configuration, or consuming services)  
**Target Consumer Context:** C01 (Job Market Intelligence Engine) bulk role-title normalization  

---

## A. Executive Summary

### Overall Readiness Assessment: **PARTIALLY READY (Infrastructure Ready; Taxonomy & Alias Remediation Required)**

SSKS's **endpoint and engine infrastructure** for bulk role normalization is **already implemented and operationally performant**, sharing the upgraded `NormalizationService`, `TaxonomyCache`, conservative lexical preprocessing, collision guard, and RapidFuzz suggestion engine used by skill normalization.

However, **the role taxonomy data itself is not yet clean or consistent enough for unattended C01 consumption** without targeted Phase 2 SSKS-only remediation.

### Does Current SSKS Support Bulk Role Normalization?

- **Yes.** `POST /ssks/normalize/roles` (`app/api/routers/normalization.py:23-33`) accepts `BulkNormalizeRequest` containing `1` to `500` strings (`app/schemas/normalization.py:20-21`), processes unique inputs in a single cached snapshot pass, preserves input ordering and length, protects against fuzzy auto-promotion (`canonical_id=None` on all `SUGGESTED` and `UNMATCHED` items), and completes a 500-item batch in **2.14 ms** (all exact/alias matches) to **694.90 ms** (worst-case 500 unique unmatched titles via HTTP).

### Most Important Gaps Identified

1. **Multi-Source Canonical Role Overlaps (`High`):** Overlapping ESCO (lowercase singular), O*NET (plural Title Case), and custom curated roles coexist with distinct `RL-*` IDs (e.g., `RL-000006` `data scientist` vs `RL-000034` `Data Scientists`; `RL-000015` `web developer` vs `RL-000032` `Web Developers`; `RL-000016` `human resources officer` vs `RL-000078` `HR Officer`; `RL-000018` `human resources manager` vs `RL-000024` `Human Resources Managers` vs `RL-000079` `HR Manager`).
2. **Misplaced Verified Role Aliases (`High`):** Broad O*NET/ESCO aliases split identical job titles across different `RL-*` IDs or misroute specializations:
   - `"Back End Developer"` (space) resolves to `RL-000032` (`Web Developers`), whereas `"Back-End Developer"` (hyphen) resolves to `RL-000036` (`Backend Developer`).
   - `"Front End Developer"` (space) resolves to `RL-000032` (`Web Developers`), whereas `"Front-End Developer"` (hyphen) resolves to `RL-000037` (`Frontend Developer`).
   - `"Full Stack Engineer"` and `"Full Stack Software Engineer"` resolve to `RL-000030` (`Software Developers`), bypassing `RL-000038` (`Full-Stack Developer`).
   - `"Cybersecurity Engineer"` resolves to `RL-000028` (`Information Security Analysts`), bypassing `RL-000048` (`Information Security Engineer`).
   - `"DevOps Engineer (Development Operations Engineer)"`, `"AI Specialist (Artificial Intelligence Specialist)"`, `"UI Designer (User Interface Designer)"`, and `"Embedded Software Engineer"` remain verified aliases on `RL-000030` (`Software Developers`), despite dedicated canonical roles (`RL-000039`, `RL-000047`, `RL-000045`, `RL-000008`).
3. **Common IT Title & Seniority Gaps (`Medium`):** `"QA Engineer"` and `"Generative AI Engineer"` return `UNMATCHED` (with zero suggestions). Seniority-prefixed titles such as `"Senior Software Engineer"`, `"Senior Backend Developer"`, and `"Junior Software Engineer"` return `UNMATCHED` because SSKS does not strip seniority modifiers (and shouldn't do so silently without preserving seniority semantics), while 11 verified aliases still bake seniority words (`"Data Science Intern"`, `"senior project manager"`, `"operations lead"`).
4. **Thin Role-Normalization Test Coverage (`Medium`):** Out of 187 SSKS tests, only **6 test functions** exercise `/ssks/normalize/roles`, and none test the full 94-role seed corpus for modern IT role resolution, punctuation splits (`Back End` vs `Back-End`), or batch-scale role behavior.
5. **All-or-Nothing Batch Validation & Blank Strings (`Low`):** Empty/whitespace strings (`""`, `"   "`) inside `items` succeed (`200 OK`, `UNMATCHED`), whereas a single non-string element (`null`, `123`) rejects the entire batch with `HTTP 422`.

---

## B. Current Architecture

### 1. Relevant Files and Modules

| Layer | File Path | Key Symbols |
|---|---|---|
| **App & Router** | `app/main.py` | `create_app()` mounts routers under `/ssks` |
| **API Router** | `app/api/routers/normalization.py` | `normalize_skills()` (`POST /ssks/normalize/skills`), `normalize_roles()` (`POST /ssks/normalize/roles`) |
| **Auth & DI** | `app/api/dependencies.py` | `require_authenticated_user_or_service()`, `get_normalization_service()` |
| **Security** | `app/core/security.py` | `verify_internal_service_key()`, `resolve_principal()` |
| **Schemas** | `app/schemas/normalization.py` | `BulkNormalizeRequest`, `BulkNormalizeResponse`, `NormalizeResultItem`, `SuggestedMatch` |
| **Service** | `app/services/normalization.py` | `NormalizationService.normalize_roles()`, `_normalize_entities()`, `_resolve_exact_key()`, `_resolve_fuzzy()` |
| **Cache** | `app/core/cache.py` | `TaxonomyCache` (`_role_slot`), `TaxonomySnapshot`, `build_fuzzy_index()` |
| **Text Preprocessing** | `app/core/text.py` | `normalize_name()`, `strip_safe_wrappers()`, `lexical_lookup_variants()` |
| **Repositories** | `app/repositories/core.py` | `RoleRepository.list_id_name_pairs(active_only=True)` |
| **Alias Repository** | `app/repositories/aliases.py` | `RoleAliasRepository.list_verified_pairs()`, `get_verified_by_normalized_aliases()` |
| **Models** | `app/models/core.py`, `app/models/aliases.py` | `Role`, `RoleAlias` |
| **Settings** | `app/config/settings.py` | `taxonomy_cache_ttl_seconds` (`300.0`), `fuzzy_min_score` (`0.82`), `fuzzy_min_length` (`4`), `fuzzy_ambiguity_margin` (`0.05`), `fuzzy_max_suggestions` (`3`) |

### 2. Shared Infrastructure Verification

Role normalization (`POST /ssks/normalize/roles`) uses **the exact same `NormalizationService._normalize_entities()` engine** as skill normalization (`POST /ssks/normalize/skills`), parameterized by `entity_repo=RoleRepository`, `alias_repo=RoleAliasRepository`, `id_attr="role_id"`, and `kind="role"` (`app/services/normalization.py:53-60`). It uses an isolated `_role_slot` inside `TaxonomyCache` (`app/core/cache.py:80-81`) so skill mutations do not evict the role cache and vice versa.

### 3. Endpoint Execution Flow

```text
POST /ssks/normalize/roles
  │
  ├─► Auth: require_authenticated_user_or_service (JWT Bearer user/hr/admin OR X-Internal-Service-Key)
  ├─► Validation: BulkNormalizeRequest (items: list[str], 1 <= len <= 500)
  ├─► Service: NormalizationService.normalize_roles(request)
  │     │
  │     ├─► 1. Deduplicate inputs via dict.fromkeys(items)
  │     ├─► 2. Precompute normalize_name(item) and lexical_lookup_variants(item)
  │     ├─► 3. Fetch TaxonomySnapshot from TaxonomyCache._role_slot (TTL 300s, single-flight asyncio.Lock)
  │     │       └─ On cache miss/invalidation:
  │     │            - RoleRepository.list_id_name_pairs(active_only=True)
  │     │            - RoleAliasRepository.list_verified_pairs() (drops aliases whose role_id is inactive)
  │     │            - build_fuzzy_index() -> length-bucketed lookup tables
  │     ├─► 4. Per unique item:
  │     │       a. _resolve_exact_key(item, norm)
  │     │          - Canonical match (no collision) -> MATCHED / CANONICAL_NAME
  │     │          - Canonical collision (>1 canonical OR colliding alias) -> SUGGESTED (canonical_id=None, score=1.0)
  │     │          - Verified alias match (1 target) -> MATCHED / VERIFIED_ALIAS
  │     │          - Verified alias collision (>1 target) -> SUGGESTED (canonical_id=None, score=1.0)
  │     │       b. If None, iterate lexical_lookup_variants(item) through _resolve_exact_key()
  │     │       c. If still None, _resolve_fuzzy() using RapidFuzz DamerauLevenshtein.normalized_similarity
  │     │          - Minimum query length (after strip_safe_wrappers): 4 chars
  │     │          - Length pruning: [ceil(q_len * cutoff_eps), floor(q_len / cutoff_eps)]
  │     │          - Score cutoff: >= 0.82 (rounded to 4 decimals), deduplicated per canonical role_id
  │     │          - Ambiguity margin: if (top1 - top2) < 0.05, returns up to 3 suggestions; else top 1
  │     │          - Always sets status="SUGGESTED", canonical_id=None, preferred_name=None
  │     │       d. Otherwise -> UNMATCHED (canonical_id=None, matching_method=None, suggestions=[])
  │     └─► 5. Rehydrate results in original request order: [cached_results[item] for item in items]
```

### 4. Cache Invalidation Verification

Every role-mutating operation in SSKS invalidates `TaxonomyCache._role_slot`:
- `CoreService`: `create_role()` (`core.py:142`), `update_role()` (`core.py:160`), `retire_role()` (`core.py:167`)
- `AliasService`: `_create("ROLE")` (`aliases.py:133`), `_update("ROLE")` / `_verify("ROLE")` (`aliases.py:182`), `_delete("ROLE")` (`aliases.py:194`)
- `CandidateService`: `review_candidate()` when approving a `ROLE` (`candidates.py:176`), `merge_candidate_as_alias()` (`candidates.py:303`)

---

## C. Taxonomy Inventory

*(Note: Live Neon DB queries were not performed per read-only safety rules. Counts below are verified directly from `services/shared-skill-knowledge/seed/ssks_neon_import/` and cross-checked against `migrations/neon_sync/03_neon_post_sync_validation.sql`.)*

### 1. Quantitative Summary

| Metric | Count | Verification Source |
|---|---|---|
| **Active Canonical Roles** | **94** (`0` Inactive/Retired) | `seed/ssks_neon_import/roles.csv` & `03_neon_post_sync_validation.sql:198` |
| **Verified Role Aliases** | **897** (`0` Unverified) | `seed/ssks_neon_import/role_aliases.csv` & `03_neon_post_sync_validation.sql:192` |
| **Candidate Entities (`ROLE` or `SKILL`)** | **0** | `exports/current_ssks_db/candidate_entities.csv` & `03_neon_post_sync_validation.sql:204` |
| **Role-Domain Mappings** | **93** (`93/94` roles mapped) | `seed/ssks_neon_import/role_domains.csv` (`DOM-IT`: 37, `DOM-BUS`: 31, `DOM-HR`: 25) |
| **Role External Identifiers** | **35** (`RL-000001`–`RL-000035`) | `seed/ssks_neon_import/role_external_ids.csv` (ESCO & O*NET) |
| **Role Relationships** | **Not Supported** | `app/models/relationships.py` only models `SkillRelationship` |

### 2. Identifiers, Naming Conventions, and Origin Cohorts

All 94 roles strictly follow `RL-\d{6}` (`RL-000001` through `RL-000094`). However, the taxonomy reflects four distinct historical import cohorts with inconsistent casing and plurality:

1. **ESCO Cohort (`RL-000001`–`RL-000019`):** 17 of 19 have **lowercase-initial** `preferred_name` (e.g., `accounting manager`, `software tester`, `data scientist`, `cloud engineer`, `data analyst`, `web developer`, `human resources officer`, `human resources manager`).
2. **O*NET Cohort (`RL-000020`–`RL-000035`):** **Plural Title Case** occupation groups (e.g., `Software Developers`, `Web Developers`, `Data Scientists`, `Information Security Analysts`, `Software Quality Assurance Analysts and Testers`, `Human Resources Managers`).
3. **Curated Singular Cohort (`RL-000036`–`RL-000093`):** Clean singular Title Case industry titles (`Backend Developer`, `Frontend Developer`, `Full-Stack Developer`, `DevOps Engineer`, `Machine Learning Engineer`, `AI Engineer`, `Information Security Engineer`, `Cybersecurity Analyst`, `HR Officer`, `HR Manager`, etc.).
4. **Late Addition (`RL-000094`):** `Robotics Software Engineer` (`description="Builds ROS packages"`, 0 aliases, **no domain mapping**).

### 3. Data-Integrity Findings on Roles & Aliases

- **Zero Structural Collisions (Post-Remediation):** Across `roles.csv` and `role_aliases.csv`, there are **0** duplicate normalized canonical names, **0** aliases pointing to missing or inactive roles, **0** `normalized_alias != normalize_name(alias_text)` mismatches, **0** cross-role alias collisions, and **0** alias-vs-canonical collisions.
- **Overlapping / Duplicate Canonical Concepts:**
  - `RL-000006` (`data scientist`) vs `RL-000034` (`Data Scientists`)
  - `RL-000015` (`web developer`, 0 aliases) vs `RL-000032` (`Web Developers`, 48 aliases)
  - `RL-000011` (`marketing manager`) vs `RL-000020` (`Marketing Managers`)
  - `RL-000018` (`human resources manager`) vs `RL-000024` (`Human Resources Managers`) vs `RL-000079` (`HR Manager`)
  - `RL-000016` (`human resources officer`) vs `RL-000078` (`HR Officer`, 0 aliases)
  - `RL-000003` (`software tester`) vs `RL-000031` (`Software Quality Assurance Analysts and Testers`)
  - `RL-000004` (`compensation analyst`) vs `RL-000080` (`Compensation and Benefits Analyst`)
  - `RL-000010` (`business analyst`) vs `RL-000019` (`ICT business analyst`) vs `RL-000073` (`Business Systems Analyst`)
- **Misplaced / Broad-Bucket Verified Aliases:**
  - `RL-000030` (`Software Developers`) holds 70 aliases including `Full Stack Engineer`, `Full Stack Software Engineer`, `Embedded Engineer`, `Embedded Software Engineer`, `DevOps Engineer (Development Operations Engineer)`, `AI Specialist (Artificial Intelligence Specialist)`, `Software Quality Engineer (SQE)`, `UI Designer (User Interface Designer)`, `Extract Transform Load Developer`, `Infrastructure Engineer`, `Systems Engineer`, `Developer`, and `Software Requirements Engineer (SRE)`.
  - `RL-000032` (`Web Developers`) holds `Back End Developer` and `Front End Developer` (without hyphens), splitting them away from `RL-000036` (`Backend Developer`) and `RL-000037` (`Frontend Developer`).
  - `RL-000031` (`Software Quality Assurance Analysts and Testers`) holds `User Interface and User Experience Designer (UI/UX Designer)` and `User Interface and User Experience Architect (UI/UX Architect)`.
  - `RL-000028` (`Information Security Analysts`) holds `Cybersecurity Engineer`.
- **Seniority & Domain Noise in Aliases:**
  - 11 verified aliases contain seniority tokens (e.g., `Data Science Intern` on `RL-000034`, `senior project manager` on `RL-000014`, `operations lead` on `RL-000058`, `sales lead` on `RL-000063`).
  - Overly specific ESCO aliases exist on generic roles (`battery data analyst`, `mine electrification data analyst` on `RL-000017` `data analyst`; `electromobility data scientist` on `RL-000006`).
  - 1 typo verified alias exists: `embedded software developerl embedded systems engineer` on `RL-000008`.
  - 108 aliases use awkward parenthetical expansions like `Human Resources Assistant (HR Assistant)` or `DevOps Engineer (Development Operations Engineer)`, which rarely match natural job-ad text cleanly.
  - All 897 rows in `role_aliases.csv` have `source_id = NULL`.
- **Roles with Zero Aliases (5):** `RL-000015` (`web developer`), `RL-000071` (`Cybersecurity Analyst`), `RL-000078` (`HR Officer`), `RL-000091` (`Operations Analyst`), `RL-000094` (`Robotics Software Engineer`).

---

## D. Endpoint Contract

- **Method & Path:** `POST /ssks/normalize/roles` (`app/api/routers/normalization.py:23-33`)
- **Authentication:** `require_authenticated_user_or_service` (`app/api/dependencies.py:134-146`):
  - Human callers: `Authorization: Bearer <jwt>` (`user`, `hr`, or `admin`).
  - Automated services (C01): `X-Internal-Service-Key: <key>` (or alias `X-Service-Key`), validated against `INTERNAL_SERVICE_KEY` / `SSKS_INTERNAL_SERVICE_KEY` (minimum 32 chars; returns `503` if unconfigured, `401` if invalid).

### Request Schema (`BulkNormalizeRequest`, `app/schemas/normalization.py:20-21`)

```json
{
  "items": ["Backend Developer", "Software Engineer", "Generative AI Engineer"]
}
```

- `items`: `list[str]`, `min_length=1`, `max_length=500`.

### Response Schema (`BulkNormalizeResponse`, `app/schemas/normalization.py:7-24`)

```json
{
  "results": [
    {
      "input_name": "Backend Developer",
      "status": "MATCHED",
      "canonical_id": "RL-000036",
      "preferred_name": "Backend Developer",
      "matching_method": "CANONICAL_NAME",
      "suggestions": []
    },
    {
      "input_name": "Software Enginer",
      "status": "SUGGESTED",
      "canonical_id": null,
      "preferred_name": null,
      "matching_method": "FUZZY_SUGGESTION",
      "suggestions": [
        {
          "canonical_id": "RL-000030",
          "preferred_name": "Software Developers",
          "score": 0.9412
        }
      ]
    },
    {
      "input_name": "Generative AI Engineer",
      "status": "UNMATCHED",
      "canonical_id": null,
      "preferred_name": null,
      "matching_method": null,
      "suggestions": []
    }
  ]
}
```

### Match Classification & Authoritative ID Invariant (`VERIFIED`)

| Outcome | `status` | `matching_method` | `canonical_id` / `preferred_name` | `suggestions` | Authoritative? |
|---|---|---|---|---|---|
| 1. Exact canonical match | `"MATCHED"` | `"CANONICAL_NAME"` | Populated (`RL-*`, canonical name) | `[]` | **Yes** |
| 2. Verified alias match | `"MATCHED"` | `"VERIFIED_ALIAS"` | Populated (`RL-*`, canonical name) | `[]` | **Yes** |
| 3. Fuzzy suggestion | `"SUGGESTED"` | `"FUZZY_SUGGESTION"` | `null` / `null` | 1 (clear) or up to 3 (ambiguous) | **No** |
| 4. Exact/alias collision | `"SUGGESTED"` | `"FUZZY_SUGGESTION"` | `null` / `null` | Up to 3 colliding targets (`score=1.0`) | **No** |
| 5. Unmatched | `"UNMATCHED"` | `null` | `null` / `null` | `[]` | **No** |

**Contract Verification:** `canonical_id` and `preferred_name` are **strictly `null`** on all fuzzy suggestions and collisions. A consumer checking `status == "MATCHED"` (or `canonical_id is not None`) cannot mistake a suggestion for a verified match. However, notice that exact/alias collisions share `matching_method = "FUZZY_SUGGESTION"` (with `score = 1.0`) rather than a dedicated `"AMBIGUOUS"` method or status.

---

## E. Representative Test Results

All outputs below were **empirically observed** by invoking `POST /ssks/normalize/roles` on `app.main.app` against an isolated in-memory SQLite database populated strictly from `seed/ssks_neon_import/` (`94` active roles, `897` verified aliases).

### 1. Core Representative Role Identities (15 Required Inputs)

| Input | `status` | `canonical_id` | `preferred_name` | `matching_method` | `suggestions` | Assessment |
|---|---|---|---|---|---|---|
| `Backend Developer` | `MATCHED` | `RL-000036` | `Backend Developer` | `CANONICAL_NAME` | `[]` | Clean canonical match |
| `Frontend Developer` | `MATCHED` | `RL-000037` | `Frontend Developer` | `CANONICAL_NAME` | `[]` | Clean canonical match |
| `Full Stack Developer` | `MATCHED` | `RL-000038` | `Full-Stack Developer` | `VERIFIED_ALIAS` | `[]` | Resolves via alias |
| `DevOps Engineer` | `MATCHED` | `RL-000039` | `DevOps Engineer` | `CANONICAL_NAME` | `[]` | Clean canonical match |
| `Machine Learning Engineer` | `MATCHED` | `RL-000046` | `Machine Learning Engineer` | `CANONICAL_NAME` | `[]` | Clean canonical match |
| `AI Engineer` | `MATCHED` | `RL-000047` | `AI Engineer` | `CANONICAL_NAME` | `[]` | Clean canonical match |
| `Generative AI Engineer` | `UNMATCHED` | `null` | `null` | `null` | `[]` | Missing alias/role |
| `Software Engineer` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` | Resolves to O*NET plural role |
| `Software Developer` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` | Resolves to O*NET plural role |
| `Senior Software Engineer` | `UNMATCHED` | `null` | `null` | `null` | `[]` | Seniority prefix blocks match |
| `QA Engineer` | `UNMATCHED` | `null` | `null` | `null` | `[]` | Missing alias (`RL-000031` only has parenthetical) |
| `Data Analyst` | `MATCHED` | `RL-000017` | `data analyst` | `CANONICAL_NAME` | `[]` | Matches lowercase ESCO role |
| `Data Scientist` | `MATCHED` | `RL-000006` | `data scientist` | `CANONICAL_NAME` | `[]` | Matches lowercase ESCO role (`RL-000034` unused) |
| `Cloud Engineer` | `MATCHED` | `RL-000007` | `cloud engineer` | `CANONICAL_NAME` | `[]` | Matches lowercase ESCO role |
| `Cybersecurity Engineer` | `MATCHED` | `RL-000028` | `Information Security Analysts` | `VERIFIED_ALIAS` | `[]` | **Misrouted**: bypasses `RL-000048` (`Information Security Engineer`) |

### 2. Edge Cases, Variations, and Additional Probes

| Category | Input | `status` | `canonical_id` | `preferred_name` | `matching_method` | `suggestions` |
|---|---|---|---|---|---|---|
| **Duplicates / Case** | `Backend Developer`, `backend developer`, `BACKEND DEVELOPER` | `MATCHED` | `RL-000036` | `Backend Developer` | `CANONICAL_NAME` | `[]` |
| **Mixed Case** | `dEvOpS eNgInEeR` | `MATCHED` | `RL-000039` | `DevOps Engineer` | `CANONICAL_NAME` | `[]` |
| **Whitespace** | `"  Software Engineer  "` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` |
| **Tab / Newline** | `"\tData Analyst\n"` | `MATCHED` | `RL-000017` | `data analyst` | `CANONICAL_NAME` | `[]` |
| **Hyphen vs Space** | `Back-End Developer` | `MATCHED` | `RL-000036` | `Backend Developer` | `VERIFIED_ALIAS` | `[]` |
| **Hyphen vs Space** | `Back End Developer` | `MATCHED` | `RL-000032` | `Web Developers` | `VERIFIED_ALIAS` | `[]` **(Split!)** |
| **Hyphen vs Space** | `Front-End Developer` | `MATCHED` | `RL-000037` | `Frontend Developer` | `VERIFIED_ALIAS` | `[]` |
| **Hyphen vs Space** | `Front End Developer` | `MATCHED` | `RL-000032` | `Web Developers` | `VERIFIED_ALIAS` | `[]` **(Split!)** |
| **Slash spacing** | `UI / UX Designer` & `UI/UX Designer` | `MATCHED` | `RL-000045` | `UI/UX Designer` | `CANONICAL_NAME` | `[]` |
| **Wrappers / Bullets** | `(Software Engineer)` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` |
| **Wrappers / Bullets** | `• DevOps Engineer,` | `MATCHED` | `RL-000039` | `DevOps Engineer` | `CANONICAL_NAME` | `[]` |
| **Misrouted Variant** | `Full Stack Engineer` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` **(Bypasses `RL-000038`)** |
| **Misrouted Variant** | `Embedded Software Engineer` | `MATCHED` | `RL-000030` | `Software Developers` | `VERIFIED_ALIAS` | `[]` **(Bypasses `RL-000008`)** |
| **Typos (Fuzzy)** | `Software Enginer` | `SUGGESTED` | `null` | `null` | `FUZZY_SUGGESTION` | `RL-000030` (`0.9412`) |
| **Typos (Fuzzy)** | `Backnd Developer` | `SUGGESTED` | `null` | `null` | `FUZZY_SUGGESTION` | `RL-000036` (`0.9412`) |
| **Empty / Blank** | `""`, `"   "` | `UNMATCHED` | `null` | `null` | `null` | `[]` |
| **Unrecognized** | `Quantum Underwater Architect`, `Chief Happiness Ninja` | `UNMATCHED` | `null` | `null` | `null` | `[]` |
| **Short Titles** | `BA` | `MATCHED` | `RL-000010` | `business analyst` | `VERIFIED_ALIAS` | `[]` |
| **Short Titles** | `SRE` | `MATCHED` | `RL-000072` | `Site Reliability Engineer` | `VERIFIED_ALIAS` | `[]` |
| **Short Titles** | `PM`, `SE`, `QA`, `AI`, `ML`, `UI` | `UNMATCHED` | `null` | `null` | `null` | `[]` |
| **Validation Errors** | `{"items": []}`, `["SE", 123]`, `["SE", null]`, `{"items": "SE"}`, `501 items` | `HTTP 422` | — | — | — | Whole request rejected |
| **Missing Auth** | No JWT or Service Key | `HTTP 401` | — | — | — | `{"detail": "Not authenticated"}` |

---

## F. Bulk-Normalization Assessment

| Requirement | Status | Details & Evidence |
|---|---|---|
| **Multiple titles per request** | **Supported** | `BulkNormalizeRequest.items: list[str]` (`app/schemas/normalization.py:21`). |
| **Batch size limits** | **Supported** | `min_length=1`, `max_length=500` enforced by Pydantic (`HTTP 422` above 500). |
| **1:1 result mapping** | **Supported** | Returns 1 `NormalizeResultItem` per input element, including empty/blank strings. |
| **Input ordering preserved** | **Supported** | `results=[cached_results[item] for item in items]` (`app/services/normalization.py:254`). |
| **Duplicate inputs consistent** | **Supported** | `unique_inputs = list(dict.fromkeys(items))` computes each unique raw string once and replicates the result across duplicates. |
| **Single invalid item isolates?** | **No (Fail-Whole)** | Any non-string item (`null`, `int`) fails FastAPI/Pydantic validation with `HTTP 422` for the entire batch; no per-item partial errors. |
| **Empty/whitespace string handling** | **Permissive** | Empty `""` or `"   "` does not fail; returns `UNMATCHED` with `input_name` preserved. |
| **Efficient DB queries** | **Supported** | Warm `TaxonomyCache` executes **0 DB queries**. Cold cache executes **2 lightweight tuple queries** (`list_id_name_pairs` + `list_verified_pairs`). |
| **Realistic batch latency** | **Supported** | 500 matched items: **2.14 ms**; 500 unique unmatched items: **694.90 ms** via ASGI/HTTP. |
| **Unambiguous consumer output** | **Mostly Supported** | `status`, `canonical_id`, `preferred_name`, `matching_method`, `suggestions` are clean. Minor gap: collisions reuse `FUZZY_SUGGESTION` method instead of an explicit collision indicator. |

---

## G. Findings and Risks

| ID | Description | Severity | Evidence | Impact on C01 |
|---|---|---|---|---|
| **F-01** | **Split & misrouted verified aliases across overlapping canonical roles** (`Back End Developer` → `RL-000032` vs `Back-End Developer` → `RL-000036`; `Full Stack Engineer` → `RL-000030` vs `Full Stack Developer` → `RL-000038`; `Cybersecurity Engineer` → `RL-000028` vs `RL-000048`). | **High** | `seed/ssks_neon_import/role_aliases.csv`; verified via `POST /ssks/normalize/roles` | C01 job ads for identical roles will fragment across different `RL-*` IDs (`RL-000030`, `RL-000032`, `RL-000036`, `RL-000038`), skewing demand counts and C03 profiles. |
| **F-02** | **Coexisting duplicate/overlapping canonical roles from ESCO, O*NET, and custom cohorts** (e.g., `RL-000006` `data scientist` vs `RL-000034` `Data Scientists`; `RL-000015` `web developer` vs `RL-000032` `Web Developers`; `RL-000018` vs `RL-000024` vs `RL-000079` HR Manager). | **High** | `seed/ssks_neon_import/roles.csv` (`RL-000001`–`RL-000094`) | Causes ambiguity for consumers, blocks clean alias assignment (5 roles left with 0 aliases due to collision guard), and leaves `preferred_name` casing inconsistent (`data analyst` vs `Backend Developer`). |
| **F-03** | **Missing common IT aliases & roles** (`QA Engineer`, `Generative AI Engineer`, `Quality Assurance Engineer`, `UI/UX Architect` all return `UNMATCHED` with `[]` suggestions). | **Medium** | Representative test run (`test_ssks_roles_live.py`) | C01 will fail to resolve high-volume IT job titles via SSKS until aliases/roles are curated. |
| **F-04** | **Seniority-prefixed titles fail to match and 11 aliases bake seniority into role identity** (`Senior Software Engineer` → `UNMATCHED`; `Data Science Intern` is a verified alias on `RL-000034`). | **Medium** | `role_aliases.csv` (`AL-000763`); test run for `Senior Software Engineer` | If C01 does not strip seniority first, senior/junior titles go `UNMATCHED`; if C01 sends `"Data Science Intern"`, SSKS resolves it to `RL-000034` without signaling seniority. |
| **F-05** | **108 parenthetical ESCO/O*NET aliases & 1 typo alias (`developerl`) pollute fuzzy index** (e.g., `DevOps Engineer (Development Operations Engineer)` on `RL-000030`). | **Medium** | `role_aliases.csv` (`AL-000519`, `AL-000787`, etc.) | Parenthetical aliases rarely match real titles exactly and can distort fuzzy matching or human review. |
| **F-06** | **Minimal dedicated regression coverage for role normalization.** Only 6 test functions touch `/ssks/normalize/roles`, and none assert expected mappings on the 94-role seed corpus. | **Medium** | `tests/test_normalization_and_candidates.py`, `test_rapidfuzz_and_ambiguity.py`, `test_cache_and_lexical_preprocessing.py`, `test_alias_remediation_and_integrity.py` | Regressions in role taxonomy or role normalization could ship undetected. |
| **F-07** | **Collision outcomes report `matching_method="FUZZY_SUGGESTION"` (`score=1.0`) instead of a distinct collision signal, and `RL-000094` lacks a domain mapping.** | **Low** | `app/services/normalization.py:138-148, 169-179`; `seed/ssks_neon_import/role_domains.csv` | Consumers inspecting `matching_method` cannot easily distinguish a fuzzy typo suggestion from an exact multi-target taxonomy collision. |
| **F-08** | **All `role_aliases.csv` rows have `source_id = NULL`.** | **Informational** | `seed/ssks_neon_import/role_aliases.csv` | Reduces provenance traceability for role aliases compared to `SSKS_CURATION` skill aliases. |

---

## H. Recommended Phase 2 Work (SSKS-Only)

1. **P0 — Role Taxonomy & Alias Remediation (Data Cleanup + Neon Sync):**
   - Reassign misplaced verified aliases to their specific canonical roles (`Back End Developer` → `RL-000036`, `Front End Developer` → `RL-000037`, `Full Stack Engineer` / `Full Stack Software Engineer` → `RL-000038`, `Embedded Software Engineer` / `Embedded Engineer` → `RL-000008`, `Cybersecurity Engineer` → `RL-000048`, `DevOps Engineer (...)` → `RL-000039`, `AI Specialist (...)` → `RL-000047`, `UI Designer (...)` / `UI/UX Designer (...)` → `RL-000045`, `Software Quality Engineer (SQE)` → `RL-000031`).
   - Decide canonical winners for overlapping ESCO/O*NET/Curated pairs (e.g., `RL-000006` vs `RL-000034`, `RL-000015` vs `RL-000032`, `RL-000016` vs `RL-000078`, `RL-000018` vs `RL-000024` vs `RL-000079`) and standardize `preferred_name` casing (Title Case) and retire or merge duplicates.
   - Remove seniority-baked aliases (`Data Science Intern`, `senior project manager`, etc.) and fix the `developerl` typo alias.
2. **P1 — Curate Missing Modern IT Role Aliases & Roles:**
   - Add verified aliases for high-frequency variants (`QA Engineer`, `Quality Assurance Engineer`, `SQA Engineer` on `RL-000031` or `RL-000003`; `Generative AI Engineer` / `GenAI Engineer` on `RL-000047` or as a new canonical role).
   - Assign `DOM-IT` to `RL-000094` (`Robotics Software Engineer`) and backfill `source_id` provenance on `role_aliases`.
3. **P1 — Expand Role-Normalization Regression Suite:**
   - Add a dedicated seed-corpus role-normalization test suite covering all 15+ representative IT roles, hyphen/space variants (`Back-End` vs `Back End`), short role acronyms (`BA`, `SRE`, `QA`, `PM`), seniority-prefix non-auto-matching, and 500-item batch ordering/deduplication.
4. **P2 — Optional Contract Polish:**
   - Consider adding a distinct collision indicator (or `COLLISION` matching method if backwards-compatible with C01/C02) and document clearly that SSKS expects seniority-stripped role titles.

---

## I. Verification Evidence

### 1. Automated Pytest Suite

Executed from repository root using the service virtual environment (`services/shared-skill-knowledge/.venv/Scripts/python.exe`):

1. **Normalization & Integrity Test Subset:**
   - **Command:** `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests/test_normalization_and_candidates.py services/shared-skill-knowledge/tests/test_rapidfuzz_and_ambiguity.py services/shared-skill-knowledge/tests/test_cache_and_lexical_preprocessing.py services/shared-skill-knowledge/tests/test_alias_remediation_and_integrity.py -v`
   - **Result:** `86 passed in 14.52s`
2. **Full SSKS Test Suite:**
   - **Command:** `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests -q`
   - **Result:** `173 passed, 14 skipped in 31.96s`
   - *Skip Note:* The 14 skipped tests correspond to gated live-Postgres tests (`SSKS_PG_TEST_URL` unset) and retired one-time migration artifact checks in `test_final_import_ready.py`, `test_import_core_seed.py`, `test_postgres_neon_compatibility.py`, and `test_ssks_migration.py`.

### 2. Read-Only Representative & Performance Measurements

Executed against `app.main.app` via `httpx.AsyncClient(ASGITransport(app=app))` backed by an isolated in-memory SQLite database seeded from `seed/ssks_neon_import/` (`94` roles, `897` aliases):

| Benchmark Case | Items | Total Time (ms) | Per-Item Time (ms) | Notes |
|---|---:|---:|---:|---|
| Cold cache + 15 representative roles | 15 | 59.07 | 3.938 | Includes initial `TaxonomyCache._role_slot` build |
| Warm cache — all matched | 100 | 1.88 | 0.019 | `dict` lookup + ASGI overhead |
| Warm cache — all matched (max batch) | 500 | 2.14 | 0.004 | Deduplicated + O(1) lookup |
| Warm cache — 100 unique unmatched | 100 | 135.52 | 1.355 | Full RapidFuzz scan per unique item |
| Warm cache — 500 unique unmatched (max batch) | 500 | 694.90 | 1.390 | Worst-case max batch HTTP latency |
| Warm cache — 500 mixed (matched + unmatched) | 500 | 488.29 | 0.977 | Realistic C01 mixed batch |
| Direct service (uncached vs cached, 500 unmatched) | 500 | 103.80 / 105.43 | 0.208 / 0.211 | In-memory repo without ASGI/SQLite overhead |

### 3. Limitations Encountered

- **No Live Neon Querying:** In accordance with strict read-only safety rules, no queries or load tests were run against the remote Neon database. Taxonomy inventory counts were verified from `seed/ssks_neon_import/` CSVs and reconciled against `migrations/neon_sync/03_neon_post_sync_validation.sql`.
- **Windows Sandbox Note:** `asyncio.run()` blocked inside the restricted Windows sandbox environment (IOCP/socketpair restriction), so read-only pytest and ASGI verification commands were executed outside the sandbox with zero filesystem/database mutations (`git status` clean except for this audit report).
