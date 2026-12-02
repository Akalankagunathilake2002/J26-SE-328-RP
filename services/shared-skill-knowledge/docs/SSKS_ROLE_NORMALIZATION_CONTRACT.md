# SSKS Role Normalization API Contract

**Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)  
**Endpoint:** `POST /ssks/normalize/roles`  
**Contract Version:** v1 (Backward Compatible)

> **Authoritative Boundary Statement:**  
> SSKS is the authoritative source for canonical role identity and verified role aliases. It does not perform career-level extraction, and fuzzy suggestions are not verified matches.

---

## 1. Endpoint & Authentication

- **Method & Path:** `POST /ssks/normalize/roles` (`app/api/routers/normalization.py`)
- **Accepted Authentication Mechanisms** (`app/api/dependencies.py`):
  1. **Internal Service-to-Service Key** (recommended for automated pipelines such as C01):
     - Header: `X-Internal-Service-Key: <key>` (or fallback header `X-Service-Key: <key>`)
     - Validated in constant time against `INTERNAL_SERVICE_KEY` / `SSKS_INTERNAL_SERVICE_KEY` (minimum length: 32 characters).
  2. **End-User / Staff JWT Bearer Token**:
     - Header: `Authorization: Bearer <jwt>`
     - Accepted caller roles: `user`, `hr`, `admin` (validated via local JWT claims or `AUTH_URL` `/me` lookup when configured).
- **Authentication Failure Responses:**
  - `HTTP 401 Unauthorized`: Missing credentials, invalid/expired JWT, unsupported role, or invalid internal service key.
  - `HTTP 503 Service Unavailable`: `INTERNAL_SERVICE_KEY` or `JWT_SECRET` / `AUTH_URL` not configured (fail closed).

---

## 2. Request Schema & Bulk Constraints

Handled by `BulkNormalizeRequest` (`app/schemas/normalization.py`):

```json
{
  "items": [
    "Backend Developer",
    "Software Engineer",
    "Software Enginer",
    "Generative AI Engineer"
  ]
}
```

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `items` | `list[str]` | `min_length = 1`, `max_length = 500` | Every element must be a JSON string. |

### Bulk Validation & Ordering Guarantees
- **Strict 1:1 Position & Order Preservation:** `results` always has `len(results) == len(items)`, ordered identically to `items`, with `results[i].input_name == items[i]`.
- **Duplicate Preservation:** Duplicate inputs (or identical normalized forms with different raw casing/whitespace) are computed once per unique raw string in the request and replicated at each original index with the original `input_name` intact.
- **Empty / Whitespace-Only Strings:** Items such as `""` or `"   "` do not trigger validation errors; they return `status = "UNMATCHED"` with `input_name` preserved.
- **Fail-Whole Validation (`HTTP 422 Unprocessable Entity`):** Requests with `items = []`, `len(items) > 500`, non-list `items`, missing `items`, or non-string list elements (`null`, `123`) fail validation for the entire batch.

---

## 3. Response Schema & Examples

Handled by `BulkNormalizeResponse`, `NormalizeResultItem`, and `SuggestedMatch` (`app/schemas/normalization.py`):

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
      "input_name": "Software Engineer",
      "status": "MATCHED",
      "canonical_id": "RL-000030",
      "preferred_name": "Software Developers",
      "matching_method": "VERIFIED_ALIAS",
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

### Status & Matching Method Matrix

| Outcome | `status` | `matching_method` | `canonical_id` / `preferred_name` | `suggestions` | Authoritative Canonical Identity? |
|---|---|---|---|---|---|
| Canonical match | `"MATCHED"` | `"CANONICAL_NAME"` | Populated (`RL-*`, canonical `preferred_name`) | `[]` | **Yes** |
| Verified alias match | `"MATCHED"` | `"VERIFIED_ALIAS"` | Populated (`RL-*`, canonical `preferred_name`) | `[]` | **Yes** |
| Fuzzy suggestion (clear or ambiguous) | `"SUGGESTED"` | `"FUZZY_SUGGESTION"` | `null` / `null` | `1` (clear) or up to `3` (within ambiguity margin) | **No** |
| Exact canonical or verified-alias collision | `"SUGGESTED"` | `"FUZZY_SUGGESTION"` | `null` / `null` | Up to `3` colliding targets (`score = 1.0`, sorted by `canonical_id`) | **No** |
| Unmatched | `"UNMATCHED"` | `null` | `null` / `null` | `[]` | **No** |

---

## 4. Matching Precedence & Normalization Behaviour

Each unique `input_name` passes through the following ordered resolution stages (`app/services/normalization.py`, `app/core/text.py`):

1. **Text Normalization (`normalize_name`):**
   - Strips Unicode format characters (`Cf`, e.g., zero-width spaces `\u200b`, BOM `\ufeff`).
   - Applies Unicode `NFKC` compatibility normalization (folds fullwidth forms and compatibility characters).
   - Translates Unicode dashes (`\u2010`–`\u2015`, `\u2212`) to ASCII `-` and curly quotes to ASCII quotes.
   - Applies full Unicode `.casefold()` and collapses repeated whitespace (`.split()`).
2. **Primary Exact Key Lookup (`_resolve_exact_key`):**
   - **Canonical Precedence:** Checks active canonical `roles.preferred_name` values first (`CANONICAL_NAME`).
   - **Verified-Alias Lookup:** Only if no canonical match exists, checks `role_aliases` where `verification_status == "VERIFIED"` AND the target `role_id` has `status == "ACTIVE"` (`VERIFIED_ALIAS`). Unverified aliases and retired roles are excluded.
3. **Conservative Lexical Variants (`lexical_lookup_variants`):**
   - Executed only when the primary normalized key does not match.
   - Tries safe wrapper/bullet/trailing-delimiter stripping (`(Role)`, `[Role]`, `"Role"`, `• Role,`, `- Role`), slash/hyphen whitespace normalization (`UI / UX Designer` → `ui/ux designer`, `Front - End Developer` → `front-end developer`), and `&` ↔ `and` expansion.
   - Does **not** blindly collapse hyphens to spaces or strip domain/seniority tokens, preventing unintended merges across distinct titles.
4. **Fuzzy Suggestion (`_resolve_fuzzy`):**
   - Executed only when neither primary nor safe-variant exact lookup resolves.
   - Strips outer safe wrappers, requires `len(query) >= 4` (`fuzzy_min_length = 4`), prunes lengths cleanly by Damerau-Levenshtein length bounds, and runs RapidFuzz `DamerauLevenshtein.normalized_similarity` with threshold `>= 0.82` (`fuzzy_min_score`).
   - Candidate index includes **both** active canonical `preferred_name` values and verified role aliases (`build_fuzzy_index`), deduplicated to the best score per canonical `role_id`.
   - Always emits `status = "SUGGESTED"`, `canonical_id = null`, `preferred_name = null`.
   - **Ambiguity Margin:** If the top two canonical candidates differ by `< 0.05` (`fuzzy_ambiguity_margin`), returns up to `3` (`fuzzy_max_suggestions`) candidates sorted by `(-score, canonical_id)`. Otherwise returns the single top candidate (`suggestions[:1]`).
5. **Unmatched Fallback:**
   - Inputs shorter than `4` characters that do not match an exact canonical or verified alias (e.g., `"QA"`, `"AI"`, `"ML"`, `"PM"`), or inputs scoring `< 0.82` (e.g., `"Generative AI Engineer"`, `"QA Engineer"`, `"Platform Engineer"`), return `status = "UNMATCHED"`, `canonical_id = null`, `preferred_name = null`, `matching_method = null`, `suggestions = []`.
   - Normalization is read-only: unmatched or suggested inputs **never** auto-create `candidate_entities` rows.

---

## 5. Collision & Ambiguity Handling

- **Exact / Alias Collisions:** If multiple active canonical roles share a normalized `preferred_name`, or a canonical name collides with a verified alias belonging to a different active role, or a verified alias maps to multiple active roles, SSKS **refuses automatic canonical resolution**:
  - Returns `status = "SUGGESTED"`, `canonical_id = null`, `preferred_name = null`, `matching_method = "FUZZY_SUGGESTION"`, and colliding candidates with `score = 1.0`.
- **Semantic Overlaps vs Exact Strings:** Overlapping cohort canonicals preserved in Phase 2B (e.g., `RL-000006` `data scientist` vs `RL-000034` `Data Scientists`; `RL-000079` `HR Manager` vs `RL-000018` `human resources manager`) have distinct normalized strings and resolve deterministically on exact input. Near-tie typos across those groups (e.g., `"Human Resources Manage"`) stay `"SUGGESTED"` with `canonical_id = null` and multiple candidates.
- **Backward Compatibility Proposal:** Exact collisions currently share `matching_method = "FUZZY_SUGGESTION"` (`score = 1.0`). Introducing a dedicated `"COLLISION"` enum value or boolean `"collision"` flag is left as a future minor-version proposal so existing C01/C02 parsers are not disrupted.

---

## 6. Taxonomy Cache & Async Execution Behaviour

- **Isolated TTL Snapshot Cache (`TaxonomyCache`):**
  - Role normalization reads `TaxonomyCache._role_slot` exclusively; skill normalization uses `_skill_slot`. Mutations to skills never evict the role cache, and role mutations never evict the skill cache.
  - Default TTL: `300.0` seconds (`TAXONOMY_CACHE_TTL_SECONDS`).
  - Cache hits execute **0 database queries**. Cache misses use single-flight per-loop `asyncio.Lock` synchronization and run **2 lightweight read queries** (`RoleRepository.list_id_name_pairs(active_only=True)` + `RoleAliasRepository.list_verified_pairs()`).
  - Immediate invalidation on all role, role-alias, and `ROLE` candidate approval/merge-as-alias mutations (`CoreService`, `AliasService`, `CandidateService`).
- **Event-Loop Non-Blocking Guarantee:**
  - Exact canonical/verified-alias resolution runs synchronously in $O(1)$ dict lookups (`< 0.2 ms` for 500 matches).
  - When a request leaves `>= 8` unique items requiring RapidFuzz scans, the pure-CPU fuzzy batch executes on a worker thread via `asyncio.to_thread` over the immutable `TaxonomySnapshot`, keeping `/ssks/health` and concurrent requests responsive.

---

## 7. Upstream Preprocessing & Consumer Responsibilities

### Expected Upstream Preprocessing (Seniority & Role Extraction)
- SSKS does **not** extract, strip, or parse career levels (`Senior`, `Junior`, `Lead`, `Principal`, `Staff`, `Intern`, `Level II`).
- Titles such as `"Senior Software Engineer"`, `"Junior Backend Developer"`, `"Lead Data Engineer"`, and `"Software Engineering Intern"` are intentionally **not** auto-matched to base canonical roles so seniority semantics are not silently discarded by SSKS.
- Upstream extractors (e.g., C01) should extract and retain seniority metadata separately before submitting the base role phrase to `POST /ssks/normalize/roles`.

### Consumer Integration Rules
1. **Treat only `status == "MATCHED"` (`canonical_id != null`) as authoritative.** Do not promote `SUGGESTED` items automatically into demand counts or canonical user profiles without verification.
2. **Batch up to 500 titles per HTTP call** to amortize network/auth overhead while preserving original ordering.
3. **Preserve `RL-*` canonical IDs** across historical aggregations; canonical human-readable titles should be read from `preferred_name` returned by SSKS rather than hardcoding display strings downstream.
