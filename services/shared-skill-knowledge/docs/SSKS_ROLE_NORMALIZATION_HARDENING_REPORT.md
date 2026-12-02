# Phase 3 — SSKS Role Normalization Hardening & Contract Validation Report

**Service:** Shared Skill Knowledge Service (SSKS) — `services/shared-skill-knowledge`  
**Target Endpoint:** `POST /ssks/normalize/roles`  
**Prerequisite Baseline:** Phase 2B (`94` canonical roles, `886` verified role aliases, `94` role-domain mappings)  
**Scope Mode:** SSKS-only (zero Neon synchronization, zero taxonomy edits, zero external service edits)

---

## 1. Initial Implementation Findings (Pre-Change Audit)

Inspection of `app/services/normalization.py`, `app/api/routers/normalization.py`, `app/schemas/normalization.py`, `app/core/cache.py`, `app/core/text.py`, `app/repositories/core.py`, `app/repositories/aliases.py`, `app/services/core.py`, `app/services/aliases.py`, and `app/services/candidates.py` verified the following before edits:

1. **Exact & Verified-Alias Engine (`_resolve_exact_key`):**
   - `100%` of the **94** active canonical roles resolve via `CANONICAL_NAME` and `100%` of the **886** verified aliases resolve via `VERIFIED_ALIAS` against their exact Phase 2B `RL-*` targets.
   - Note on taxonomy naming distinctions: in the preserved Phase 2B taxonomy, `Backend Developer` (`RL-000036`), `Frontend Developer` (`RL-000037`), `Full-Stack Developer` (`RL-000038`), `Data Scientist` (`RL-000006`), `DevOps Engineer` (`RL-000039`), `Mobile Application Developer` (`RL-000040`), and `Robotics Software Engineer` (`RL-000094`) are `CANONICAL_NAME` matches, whereas `Software Engineer` (`RL-000030` `Software Developers`), `Full Stack Developer` (unhyphenated → `RL-000038`), and `Cybersecurity Engineer` (`RL-000048` `Information Security Engineer`) are `VERIFIED_ALIAS` matches.
2. **Collision & Ambiguity Safety:**
   - Exact canonical duplicates, canonical-vs-alias collisions, and multi-target verified aliases refuse arbitrary resolution and return `status="SUGGESTED"`, `canonical_id=None`, `matching_method="FUZZY_SUGGESTION"`, `score=1.0`, sorted deterministically by `RL-*` ID.
3. **Fuzzy Index & Calibration (`_resolve_fuzzy`):**
   - `build_fuzzy_index()` indexes **both** active canonical names and verified role aliases (`980` distinct normalized keys across `75` length buckets for the Phase 2B role corpus).
   - RapidFuzz `DamerauLevenshtein.normalized_similarity` (`min_score=0.82`, `min_length=4`, `ambiguity_margin=0.05`, `max_suggestions=3`) accurately catches typos on both canonicals and aliases while keeping `canonical_id=None` and rejecting short acronyms (`QA`, `AI`, `ML`, `PM`) and misleading near-matches (`QA Engineer`, `Java Developer`, `Engineer`, `Manager`).
4. **Formatting & Hyphen/Space Conservatism:**
   - Unicode `NFKC`, format-character (`Cf`) stripping, dash/quote translation, safe wrapper/bullet stripping, `/` and ` - ` normalization, and `&` ↔ `and` expansion work safely without modifying skill normalization (`.NET`, `C++`, `C#`, `Node.js`, `SQL`).
   - Hyphenated titles absent from `role_aliases.csv` (`Full-Stack Engineer`, `Back-End Engineer`, `Front-End Engineer`) intentionally do not auto-collapse to space-separated aliases; instead they safely return `SUGGESTED` (`canonical_id=None`) with top candidate scores `>= 0.94`.
5. **Measured Concurrency Gap (Event-Loop Blocking):**
   - Profiling `500` unique unmatched role titles on the asyncio event loop revealed **1,004.68 ms** (up to **1,337.43 ms**) of synchronous RapidFuzz execution with **zero** event-loop timer heartbeats (`max_lag = 1,004.68 ms`). A single worst-case bulk unmatched request blocked concurrent health checks and exact-match calls for over 1 second.

---

## 2. Changes Made

Only two files within `services/shared-skill-knowledge/` were modified or added (plus documentation):

1. **Narrow Event-Loop Offload Fix — [`app/services/normalization.py`](../app/services/normalization.py):**
   - Added `_FUZZY_OFFLOAD_THRESHOLD = 8`.
   - Split `_normalize_entities()` into fast synchronous `O(1)` exact/variant resolution followed by RapidFuzz execution for `fuzzy_pending`.
   - When `len(fuzzy_pending) >= 8`, `_resolve_fuzzy` executes across the immutable read-only `TaxonomySnapshot` inside `await asyncio.to_thread(...)`, keeping exact/small batches overhead-free while releasing the asyncio event loop for large fuzzy batches.
   - Zero changes to matching rules, scoring, skill normalization, schemas, or database queries.
2. **Comprehensive Role-Normalization Regression Suite — [`tests/test_role_normalization_hardening.py`](../tests/test_role_normalization_hardening.py):**
   - Added 7 comprehensive async/API tests covering the full Phase 2B corpus (`94` canonical roles, `886` verified aliases).
3. **Contract & Hardening Documentation:**
   - Created [`docs/SSKS_ROLE_NORMALIZATION_CONTRACT.md`](SSKS_ROLE_NORMALIZATION_CONTRACT.md).
   - Created [`docs/SSKS_ROLE_NORMALIZATION_HARDENING_REPORT.md`](SSKS_ROLE_NORMALIZATION_HARDENING_REPORT.md).

---

## 3. Tests Added

Inside `tests/test_role_normalization_hardening.py`:

| Test Function | Coverage Scope |
|---|---|
| `test_role_canonical_names_and_all_verified_aliases_full_corpus` | All 94 canonical roles (`CANONICAL_NAME`) + all 886 verified aliases (`VERIFIED_ALIAS`), plus explicit Phase 2B curated/reassigned IT titles. |
| `test_role_formatting_variations_and_non_collapse` | Case, leading/trailing/repeated whitespace, brackets/quotes/bullets/delimiters, `/` & `&` & Unicode dashes, fullwidth/zero-width/NBSP Unicode, and non-collapse of `Full-Stack Engineer` / `Back-End Engineer`. |
| `test_role_seniority_overlapping_and_unmatched_controls` | Seniority prefixes (`Senior Software Engineer`, `Junior Backend Developer`, `Lead Data Engineer`, `Principal Software Architect`, `Software Engineering Intern`), all 6 overlapping role pairs + multi-candidate fuzzy overlap (`Human Resources Manage`), and all 10 unmatched controls (`QA Engineer`, `Generative AI Engineer`, `Platform Engineer`, etc.). |
| `test_role_exact_and_fuzzy_collision_safety_and_fuzzy_validation` | Canonical typos, verified-alias typos, `0.80` vs `0.8667` cutoff boundary, `< 4` char acronym gating (`QA`, `AI`, `ML`) vs exact short aliases (`BA`, `SRE`, `DBA`, `HRBP`, `BDM`), misleading near-matches rejected, and role exact/alias collision refusal. |
| `test_role_normalization_regression_protection_and_cache_isolation` | `SQL` (`SK-000919`) and `.NET` (`SK-001208`) protection alongside roles, `_skill_slot` vs `_role_slot` invalidation isolation, and HTTP role-alias cache invalidation. |
| `test_role_normalization_api_contract_validation_and_auth` | Response key structure, `user`/`hr`/`admin` JWTs, `X-Internal-Service-Key` & `X-Service-Key`, `401`/`503` fail-closed auth paths, duplicate & empty/whitespace handling, 500-item batch, and `422` bounds/type errors (`[]`, `501`, `[123]`, `[None]`, string `items`, `{}`). |
| `test_role_normalization_offloads_large_fuzzy_batch_without_blocking_event_loop` | Empirically verifies event-loop heartbeats continue firing during a 500-item unmatched role batch. |

---

## 4. Test Results

Executed after final implementation edits from repository root using `services/shared-skill-knowledge/.venv/Scripts/python.exe`:

1. **Targeted Role Hardening & Remediation Suites:**
   - Command: `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests/test_role_normalization_hardening.py services/shared-skill-knowledge/tests/test_role_taxonomy_remediation.py -v`
   - Result: **9 passed in 3.31s** (0 failures, 0 skipped).
2. **Full SSKS Regression Suite:**
   - Command: `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests -q`
   - Result: **182 passed, 14 skipped in 35.24s** (14 skipped are pre-existing gated live-Postgres tests requiring `SSKS_PG_TEST_URL` and retired one-time migration artifact checks).

---

## 5. Benchmark Results

Measured after final edits via `httpx.AsyncClient(ASGITransport(app=app))` backed by an in-memory SQLite database seeded with all `94` active roles and `886` verified role aliases (`5` timed runs per warm configuration, median reported):

| Scenario | Batch Size | Total Latency (ms) | Per-Item Latency (ms) | DB Queries |
|---|---:|---:|---:|---:|
| **Cold Cache** (mixed, populates `TaxonomyCache._role_slot`) | 10 | 54.88 | 5.4880 | 2 |
| **Warm Cache — Exact Matches** (canonical + verified alias) | 1 | 1.72 | 1.7197 | 0 |
| **Warm Cache — Exact Matches** | 10 | 2.06 | 0.2055 | 0 |
| **Warm Cache — Exact Matches** | 100 | 1.87 | 0.0187 | 0 |
| **Warm Cache — Exact Matches** | 500 | 2.08 | 0.0042 | 0 |
| **Warm Cache — Realistic Mixed** (50% exact, 25% typo, 25% unmatched) | 1 | 1.86 | 1.8644 | 0 |
| **Warm Cache — Realistic Mixed** | 10 | 7.72 | 0.7718 | 0 |
| **Warm Cache — Realistic Mixed** | 100 | 85.08 | 0.8508 | 0 |
| **Warm Cache — Realistic Mixed** | 500 | 416.23 | 0.8325 | 0 |
| **Warm Cache — Worst-Case Unique Unmatched** | 1 | 4.30 | 4.2986 | 0 |
| **Warm Cache — Worst-Case Unique Unmatched** | 10 | 23.02 | 2.3022 | 0 |
| **Warm Cache — Worst-Case Unique Unmatched** | 100 | 224.39 | 2.2439 | 0 |
| **Warm Cache — Worst-Case Unique Unmatched** | 500 | 1,000.25 | 2.0005 | 0 |
| **Concurrent Load** (`16` simultaneous `100`-item mixed HTTP requests) | 1,600 total | 1,374.02 total (85.88 avg/req) | 0.8588 | 0 |

### Event-Loop Responsiveness Comparison (500 Unique Unmatched Roles)
- **Before Offload Fix (`normalize.py` synchronous loop):** `1,004.68 ms` elapsed, **0** concurrent timer heartbeats, **1,004.68 ms** event-loop stall.
- **After Offload Fix (`asyncio.to_thread` for `>= 8` fuzzy items):**
  - Service-level async loop heartbeat: `39` ticks fired during batch, max loop lag `39.70 ms` (avg `22.13 ms`).
  - HTTP `/ssks/health` concurrent probes during `500`-item unmatched POST (`1,015.75 ms`): `8` probes completed (`median = 112.42 ms`, `max = 157.10 ms`).

---

## 6. API Compatibility Assessment

- **100% Backward Compatible:** Request (`BulkNormalizeRequest`) and response (`BulkNormalizeResponse`, `NormalizeResultItem`, `SuggestedMatch`) field names, types, enum literals (`MATCHED`/`SUGGESTED`/`UNMATCHED`, `CANONICAL_NAME`/`VERIFIED_ALIAS`/`FUZZY_SUGGESTION`), ordering rules, and HTTP status codes (`200`, `401`, `422`, `503`) remain completely unchanged.
- **Collision Signal Proposal:** As documented in [`SSKS_ROLE_NORMALIZATION_CONTRACT.md`](SSKS_ROLE_NORMALIZATION_CONTRACT.md), exact/alias collisions currently report `matching_method = "FUZZY_SUGGESTION"` with `score = 1.0`. Adding an explicit collision method/indicator is deferred as a non-breaking future API version proposal once C01/C02 schema tolerances are reviewed.

---

## 7. Remaining Limitations

1. **Seniority Extraction Out of Scope:** Titles prefixed with seniority (`Senior ...`, `Junior ...`, `Lead ...`, `Principal ...`, `... Intern`) remain unmatched unless curated verbatim; upstream services (C01) must extract seniority before role normalization.
2. **Preserved Held Taxonomy Items:** Ten common IT roles/aliases held from Phase 2B (`QA Engineer`, `Quality Assurance Engineer`, `SQA Engineer`, `Generative AI Engineer`, `GenAI Engineer`, `Platform Engineer`, `Analytics Engineer`, `Penetration Tester`, `UI/UX Architect`, `Cloud Architect`) remain `UNMATCHED` pending owner approval.
3. **Space-Only Reassigned Aliases:** Hyphenated equivalents without dedicated verified aliases (`Full-Stack Engineer`, `Back-End Engineer`, `Front-End Engineer`) return high-confidence `SUGGESTED` (`>= 0.94`, `canonical_id=None`) rather than `MATCHED` because aggressive hyphen-to-space collapsing is avoided globally.
4. **Fail-Whole Pydantic Batch Validation:** Any single non-string element rejects the entire batch with `HTTP 422`.
5. **Test Environment:** Benchmarks and API tests ran against in-memory SQLite (`ASGITransport`); Neon database tables were neither queried nor modified in Phase 3.

---

## 8. Scope Isolation Confirmation

- **Modified/Created Files:** Strictly inside `services/shared-skill-knowledge/` (`app/services/normalization.py`, `tests/test_role_normalization_hardening.py`, `docs/SSKS_ROLE_NORMALIZATION_CONTRACT.md`, `docs/SSKS_ROLE_NORMALIZATION_HARDENING_REPORT.md`).
- **Taxonomy, Neon, & Other Services:** Zero changes to Phase 2B seed CSVs, zero Neon sync calls, zero skill-normalization rule changes, and zero changes to C01, C02, C03, C04, API Gateway, Auth service, or infrastructure. Nothing was committed or pushed.
