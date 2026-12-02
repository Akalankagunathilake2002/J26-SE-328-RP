# SSKS Role Taxonomy & Alias Remediation Plan

**Service:** Shared Skill Knowledge Service (SSKS) — `services/shared-skill-knowledge`  
**Scope:** Strictly SSKS canonical roles, verified role aliases, external taxonomy identifiers, and provenance (read-only design; zero data or code modifications applied)  
**Target Invariants:** Exact canonical and verified-alias matches return `RL-*`; fuzzy suggestions, collisions, and unmatched inputs strictly return `canonical_id = null`.  

---

## A. Executive Summary

Investigation of the Neon database exports (`seed/ssks_neon_import/exports/current_ssks_db/`), UUID-mapped export artifacts (`exports/current_ssks_db/mapped/`), current seed CSVs (`seed/ssks_neon_import/`), and pre-UUID external ID backups confirms that while structural alias collisions were previously cleaned up (`952` → `897` role aliases), **significant semantic misplacements, overlapping canonical roles, O*NET parenthetical wrappers, seniority-contaminated aliases, and missing modern IT aliases remain**.

### Remediation Summary Counts

| Remediation Category | Count | Notes |
|---|---:|---|
| **Proposed Alias Reassignments** | **33** | 10 from the initial misplaced-alias shortlist + 23 additional misplaced aliases discovered in `role_aliases.csv` |
| **Proposed Alias Removals** | **26** | 11 seniority-contaminated, 1 malformed (`developerl`), 8 out-of-domain/misleading O*NET leftovers, 6 redundant/conflicting parenthetical wrappers |
| **Parenthetical Wrappers to Split / Unwrap** | **108 total** | 21 conflict with other roles; 87 wrap clean forms that never exist standalone (high-value IT subset prioritized first) |
| **Missing Aliases Recommended** | **20** | High-frequency IT role variants (`QA Engineer`, `SQA Engineer`, `Generative AI Engineer`, `UI/UX Architect`, `Solutions Architect`, `MLOps Engineer`, etc.) |
| **New Canonical Roles Recommended** | **0 immediate (2 conditional)** | Existing `RL-*` roles cover most titles; `Platform Engineer` and `Generative AI Engineer` (or `Analytics Engineer`) are documented for approval |
| **Canonical Role Overlaps Requiring Decisions** | **8 groups** | Spanning 18 canonical `RL-*` records; **no IDs retired/merged without downstream migration approval** |

---

## B. Export and Seed Comparison

### 1. Files Inspected

- **Pre-remediation Neon Export (`exports/current_ssks_db/`):** Exported `2026-11-27T19:38:29+00:00` from `ssks_db` (`export_manifest.json`, `validation_report.json`).
- **UUID-Mapped Export (`exports/current_ssks_db/mapped/`):** Generated `2026-11-28T10:31:39+00:00` using `uuid_mapping.csv` (`mapping_manifest.json`).
- **Pre-UUID External ID Backup (`exports/current_ssks_db/backups/external_ids_pre_uuid_migration/`):** Backed up `2026-11-28T10:33:31+00:00` (`backup_manifest.json`).
- **Current Seed Files (`seed/ssks_neon_import/`):** Post-remediation dataset synced via `migrations/neon_sync/02_neon_taxonomy_sync.sql` and verified via `03_neon_post_sync_validation.sql`.
- **Legacy Import Artifact (`seed/import_ready/aliases_unlocked.csv`):** Checked to verify original alias provenance structure.

### 2. Row Count & Content Discrepancies

| Table / File | `seed/ssks_neon_import/` | `exports/current_ssks_db/` | `exports/.../mapped/` | `exports/.../backups/` | Discrepancy Summary |
|---|---:|---:|---:|---:|---|
| `domains.csv` | 3 | 3 | 3 | — | Identical (`DOM-IT`, `DOM-HR`, `DOM-BUS`) |
| `knowledge_sources.csv` | 5 | 4 | 4 | — | `seed/` adds `SRC-SSKS_CURATION` (`c77d3f89-c870-552e-8dc4-186309a1b203`); `mapped/` converts `SRC-*` to UUIDs |
| `roles.csv` | 94 | 94 | 94 | — | **0 content diffs**; `seed/` uses space separator (`2026-10-16 12:39...+00`) vs ISO `T` (`+00:00`) in `exports/` |
| `role_domains.csv` | 93 | 93 | 93 | — | **100% identical** (`RL-000094` unmapped in all three) |
| `role_external_ids.csv` | 35 | 35 | 35 | 35 | `seed/` == `exports/` (`EXT-*`, `SRC-*`); `mapped/` uses UUIDs; `backups/` keeps `EXT-*` with UUID `source_id` |
| `role_aliases.csv` | **897** | **952** | **952** | — | **55 colliding aliases deleted** in `seed/` (e.g., `AL-000048` `Product Manager` on `RL-000020`); **0 added**; remaining 897 differ only in `source_id` serialization (`NULL` vs `\N`) |
| `candidate_entities.csv` | N/A | 0 | 0 | — | Empty in both exports and confirmed `0` in `03_neon_post_sync_validation.sql:204` |

**Key Provenance Finding from External IDs & Legacy Seed:**
- Only `RL-000001`–`RL-000019` (ESCO URIs) and `RL-000020`–`RL-000035` (O*NET SOC codes) have `role_external_ids.csv` records (35 total; `RL-000036`–`RL-000094` have none).
- `seed/import_ready/aliases_unlocked.csv` has columns `id, canonical_entity_id, record_type, value, is_verified` — no `source_id` existed in the original pipeline, explaining why all 897 rows in `role_aliases.csv` have `source_id = NULL`.

---

## C. Canonical Role Review (Overlapping Groups)

**ID Preservation Rule:** Because `RL-*` IDs are already referenced externally—C01's `config/role_taxonomy.yaml` hardcodes `RL-000002`, `RL-000003`, `RL-000007`, `RL-000010`, `RL-000014`, `RL-000016`, `RL-000017`, `RL-000018`, `RL-000030`, `RL-000035`, and C03's seed/demo profiles hardcode `RL-000003`, `RL-000015`, `RL-000017`—**no canonical IDs are retired or merged in this plan without explicit downstream migration approval.**

| Group | ID | Preferred Name | Origin / External ID | Domains | Aliases | Assessment & Recommendation |
|---|---|---|---|---|---:|---|
| **Data Scientist** | `RL-000006`<br>`RL-000034` | `data scientist`<br>`Data Scientists` | ESCO (`258e46f9...`)<br>O*NET (`15-2051.00`) | `DOM-IT`<br>`DOM-IT` | 5<br>20 | **Duplicated concept** (singular ESCO vs plural O*NET). Keep both IDs for compatibility now; **recommend `RL-000006` (singular, already wins exact `"Data Scientist"` lookup) as canonical winner** subject to migrating `RL-000034` aliases & adding `"Data Scientists"` as an alias on `RL-000006` upon approval. |
| **Web Developer** | `RL-000015`<br>`RL-000032` | `web developer`<br>`Web Developers` | ESCO (`c40a2919...`)<br>O*NET (`15-1254.00`) | `DOM-IT`<br>`DOM-IT` | 0<br>48 | **Duplicated concept** (singular ESCO vs plural O*NET). **Critical:** C03 (`seed/industry-role-profiles/industry_role_profile_02.json`) hardcodes `RL-000015`. Currently `RL-000015` has 0 aliases while `RL-000032` holds 48 aliases (including `"Web Software Engineer"`, `"WordPress Developer"`). **Treat as overlapping & retain both IDs for compatibility**; long-term winner should be `RL-000015` (singular, C03-referenced) after moving web-dev aliases. |
| **Marketing Manager** | `RL-000011`<br>`RL-000020` | `marketing manager`<br>`Marketing Managers` | ESCO (`6fcf4638...`)<br>O*NET (`11-2021.00`) | `DOM-BUS`<br>`DOM-BUS` | 7<br>26 | **Duplicated concept** (singular ESCO vs plural O*NET). Keep both IDs for compatibility; **recommend `RL-000011` (singular)** as long-term canonical winner subject to alias migration approval. |
| **HR Manager** | `RL-000018`<br>`RL-000024`<br>`RL-000079` | `human resources manager`<br>`Human Resources Managers`<br>`HR Manager` | ESCO (`d5...`)<br>O*NET (`11-3121.00`)<br>Custom (`C02/SSKS`) | `DOM-HR`<br>`DOM-HR`<br>`DOM-HR` | 5<br>24<br>1 | **3-way duplicated concept.** C01 (`role_taxonomy.yaml:16`) hardcodes `RL-000018`. `RL-000079` (`HR Manager`) collides conceptually with both `RL-000018` and `RL-000024` (`HR Manager (Human Resources Manager)` is on `RL-000024`). **Retain all 3 for compatibility now; recommend `RL-000018` as canonical winner** (with `"HR Manager"` consolidated upon approved migration). |
| **HR Officer** | `RL-000016`<br>`RL-000078` | `human resources officer`<br>`HR Officer` | ESCO (`d3e32e5e...`)<br>Custom (`C02/SSKS`) | `DOM-HR`<br>`DOM-HR` | 19<br>0 | **Duplicated concept.** C01 (`role_taxonomy.yaml:31`) hardcodes `RL-000016`. `RL-000078` has 0 aliases (its `"human resources officer"` alias was deleted in remediation). **Retain both for compatibility now; recommend `RL-000016` as canonical winner** upon approved migration. |
| **Software Tester / QA** | `RL-000003`<br>`RL-000031` | `software tester`<br>`Software Quality Assurance Analysts and Testers` | ESCO (`106f79e4...`)<br>O*NET (`15-1253.00`) | `DOM-IT`<br>`DOM-IT` | 8<br>45 | **Broader vs overlapping.** C01 (`role_taxonomy.yaml:36`) and C03 (`industry_role_profile_01.json`) hardcode `RL-000003`. O*NET `RL-000031` is a broader QA + Testing bucket holding QA Engineer/Analyst aliases (plus noisy UI/UX & malware aliases). **Keep both as distinct or overlapping (retain both IDs)**; route general QA Engineer aliases carefully (see Section F) and clean non-QA aliases off `RL-000031`. |
| **Compensation Analyst** | `RL-000004`<br>`RL-000080` | `compensation analyst`<br>`Compensation and Benefits Analyst` | ESCO (`1fce1be0...`)<br>Custom (`C02/SSKS`) | `DOM-HR`<br>`DOM-HR` | 12<br>2 | **Specialised vs broader.** `RL-000004` focuses on compensation; `RL-000080` covers compensation + benefits (`C&B analyst`). Note `RL-000004` holds `"benefits and compensation analyst"` (`AL-001557`). **Keep both as distinct roles** (or review merging into `RL-000080` / `RL-000004` only if HR domain requires single bucket). |
| **Business Analyst** | `RL-000010`<br>`RL-000019`<br>`RL-000073` | `business analyst`<br>`ICT business analyst`<br>`Business Systems Analyst` | ESCO (`60082a99...`)<br>ESCO (`fe0fa514...`)<br>Custom (`C02/SSKS`) | `DOM-BUS`<br>`DOM-BUS`<br>`DOM-IT` | 8<br>4<br>1 | **Broader vs IT-specialised.** C01 (`role_taxonomy.yaml:48`) hardcodes `RL-000010`. `RL-000010` is general business/strategy analyst (`DOM-BUS`), whereas `RL-000019` (`ICT business analyst`) and `RL-000073` (`Business Systems Analyst`, `DOM-IT`) overlap heavily in IT systems analysis. **Keep `RL-000010` distinct (`DOM-BUS`)**; **treat `RL-000019` and `RL-000073` as overlapping** (retain both IDs for compatibility; `RL-000073` is cleaner singular IT naming). |

---

## D. Alias Reassignment Register

All 33 records below were verified directly in `seed/ssks_neon_import/role_aliases.csv` and `exports/current_ssks_db/uuid_mapping.csv`. None collide with existing canonical names or other verified aliases.

### 1. Shortlist Reassignments (10 Reassigned, 1 Requires Caution/Split)

| Alias ID | Neon UUID | Alias Text | Current Role | Proposed Role | Reason & Evidence | Confidence |
|---|---|---|---|---|---|---|
| `AL-000652` | `21a2d6ac-af20-5500-97a1-483bba6452c6` | `Back End Developer` | `RL-000032` (`Web Developers`) | `RL-000036` (`Backend Developer`) | Hyphenated `"Back-End Developer"` already maps to `RL-000036`; space variant wrongly routes to `RL-000032`. | **High** |
| `AL-000658` | `84ba6945-d7f6-5ccb-bba3-d7e05d5e2b5d` | `Front End Developer` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | Hyphenated `"Front-End Developer"` already maps to `RL-000037`; space variant wrongly routes to `RL-000032`. | **High** |
| `AL-000528` | `09f6fe58-6092-5377-b5b0-f85cb15107a0` | `Full Stack Engineer` | `RL-000030` (`Software Developers`) | `RL-000038` (`Full-Stack Developer`) | `RL-000038` specifically models full-stack development; `"Full Stack Developer"` is already on `RL-000038`. | **High** |
| `AL-000529` | `33970b98-73c8-5499-b2ec-35d47de4d09c` | `Full Stack Software Engineer` | `RL-000030` (`Software Developers`) | `RL-000038` (`Full-Stack Developer`) | Specific full-stack role matches `RL-000038` definition (`client-side and server-side`). | **High** |
| `AL-000523` | `4f2e0a20-4fdb-5fb5-89ce-194f4400c342` | `Embedded Software Engineer` | `RL-000030` (`Software Developers`) | `RL-000008` (`embedded systems software developer`) | Exact occupational match to `RL-000008` (`program, implement... software to be run on an embedded system`). | **High** |
| `AL-000522` | `a6d051b5-4dd2-58b7-a080-e54815847214` | `Embedded Engineer` | `RL-000030` (`Software Developers`) | `RL-000008` (`embedded systems software developer`) | In software/IT taxonomy, `"Embedded Engineer"` designates embedded software/firmware roles (`RL-000008`). | **Medium-High** |
| `AL-000404` | `02accd74-c8c6-59de-abd2-e62c98d21a6a` | `Cybersecurity Engineer` | `RL-000028` (`Information Security Analysts`) | `RL-000048` (`Information Security Engineer`) | `RL-000048` covers security engineering (`Implements and maintains technical security controls`); `RL-000028` is analyst/monitoring. | **High** |
| `AL-000519` | `a3015b90-3a22-51c7-9145-c3343d26278d` | `DevOps Engineer (Development Operations Engineer)` | `RL-000030` (`Software Developers`) | `RL-000039` (`DevOps Engineer`) *(or remove — see Sec. E)* | `RL-000039` is canonical `DevOps Engineer`. Because `"DevOps Engineer"` already matches `RL-000039` directly, **prefer removal or reassignment to `RL-000039`**. | **High** |
| `AL-000491` | `7b287654-953f-5557-9285-bd482c65e53a` | `AI Specialist (Artificial Intelligence Specialist)` | `RL-000030` (`Software Developers`) | `RL-000047` (`AI Engineer`) *(or unwrap to `"AI Specialist"` on `RL-000047`)* | Belongs under `RL-000047` (`AI Engineer`) rather than generic `Software Developers`. Note duplicate `AL-000462` on `RL-000029` has `"Artificial Intelligence Specialist (AI Specialist)"`. | **Medium-High** |
| `AL-000564` | `a047d32f-1056-5b57-bd2b-cfe38a4cf293` | `Software Quality Engineer (SQE)` | `RL-000030` (`Software Developers`) | `RL-000031` (`Software Quality Assurance Analysts and Testers`) | `RL-000031` models SQA/QE roles (`Software Quality Engineer` `AL-000622` is already on `RL-000031`). | **High** |

*(Note on shortlisted item #10: `AL-000580` `'UI Designer (User Interface Designer)'` on `RL-000030`: `RL-000045` (`UI/UX Designer`) **already has** `'UI designer'` (`AL-001723`), and `RL-000031` has `'User Interface Designer (UI Designer)'` (`AL-000650`). Therefore `AL-000580` should be **removed** as a redundant/misplaced parenthetical rather than reassigned, while `'User Interface Designer'` standalone is added to `RL-000045` if desired.)*

### 2. Additional Misplaced Aliases Discovered During Full Scan (23 Records)

| Alias ID | Neon UUID | Alias Text | Current Role | Proposed Role | Reason & Evidence | Confidence |
|---|---|---|---|---|---|---|
| `AL-000653` | `1b74b9ff-d736-5456-bbd5-b3e4b16af858` | `Back End Engineer` | `RL-000032` (`Web Developers`) | `RL-000036` (`Backend Developer`) | Backend engineering title; belongs with `RL-000036` alongside `"Backend Engineer"`. | **High** |
| `AL-000654` | `174c5c09-1138-5ded-bc49-b8d5aff3595e` | `Back End Software Engineer` | `RL-000032` (`Web Developers`) | `RL-000036` (`Backend Developer`) | Backend software engineering title; matches `RL-000036`. | **High** |
| `AL-000659` | `bfeb4045-8cd2-525c-9800-9d2a05b2d901` | `Front End Engineer` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | Frontend engineering title; matches `RL-000037`. | **High** |
| `AL-000660` | `9ef7a7c2-7d16-5add-8a33-5e7add123abc` | `Front End React Developer` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | Client-side React frontend title; matches `RL-000037`. | **High** |
| `AL-000661` | `c3f874d0-5073-5c9a-8065-533439540f82` | `Front End Software Engineer` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | Frontend software engineering title; matches `RL-000037`. | **High** |
| `AL-000662` | `561390db-cb35-5f07-a2d0-4e1f6eb59094` | `Front End Web Developer` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | Frontend web developer; `RL-000037` explicitly covers web interfaces. | **High** |
| `AL-000664` | `72fe5ec8-420b-5aad-9d39-44ea77433284` | `Full Stack Web Developer` | `RL-000032` (`Web Developers`) | `RL-000038` (`Full-Stack Developer`) | Full-stack role; matches `RL-000038`. | **High** |
| `AL-000605` | `f0b048c7-b965-58dd-b897-61ec122edd6a` | `Quality Assurance Automation Engineer (QA Automation Engineer)` | `RL-000031` (`SQA Analysts and Testers`) | `RL-000044` (`QA Automation Engineer`) | Exact synonym of `RL-000044` (consider unwrapping to `"Quality Assurance Automation Engineer"`). | **High** |
| `AL-000644` | `5f71629b-30d8-56b3-a528-fa38ec8c93bc` | `Test Automation Engineer` | `RL-000031` (`SQA Analysts and Testers`) | `RL-000044` (`QA Automation Engineer`) | Exact match to `RL-000044` (`Designs and maintains automated tests`). | **High** |
| `AL-000591` | `6cbc16c5-3d14-5384-9d15-9ff1ee7037ec` | `Automation Tester` | `RL-000031` (`SQA Analysts and Testers`) | `RL-000044` (`QA Automation Engineer`) | Automated testing role; matches `RL-000044`. | **High** |
| `AL-000460` | `a58ae0ad-213f-50c4-9a8c-48b8b916efdf` | `AI Engineer (Artificial Intelligence Engineer)` | `RL-000029` (`Computer & Info Research Scientists`) | `RL-000047` (`AI Engineer`) | Direct match to `RL-000047` (unwrap to `"Artificial Intelligence Engineer"` on `RL-000047` since `"AI Engineer"` is canonical). | **High** |
| `AL-000462` | `24bb8888-e8cb-543c-8c15-1e38ddaab632` | `Artificial Intelligence Specialist (AI Specialist)` | `RL-000029` (`Computer & Info Research Scientists`) | `RL-000047` (`AI Engineer`) | Applied AI specialist belongs on `RL-000047`, not theoretical research scientist. | **Medium-High** |
| `AL-000648` | `be2347f1-0d5c-5bba-b0af-516ace735762` | `User Interface and User Experience Architect (UI/UX Architect)` | `RL-000031` (`SQA Analysts and Testers`) | `RL-000045` (`UI/UX Designer`) | UI/UX design role wrongly placed under QA Testers by O*NET mapping. | **High** |
| `AL-000649` | `6bb38626-6d6c-51ea-97af-cb6364697523` | `User Interface and User Experience Designer (UI/UX Designer)` | `RL-000031` (`SQA Analysts and Testers`) | `RL-000045` (`UI/UX Designer`) | Exact synonym of `RL-000045`; completely wrong on QA Testers. | **High** |
| `AL-000684` | `7a7b8232-1ec0-5ef0-8c77-002ac6879e01` | `UI Developer (User Interface Developer)` | `RL-000032` (`Web Developers`) | `RL-000037` (`Frontend Developer`) | `RL-000037` already owns `"UI developer"` (`AL-001697`). | **Medium-High** |
| `AL-000518` | `d3364e94-3e47-55ab-962e-27c147f4355a` | `DevOps Developer (Development and Operations Developer)` | `RL-000030` (`Software Developers`) | `RL-000039` (`DevOps Engineer`) | DevOps role; belongs on `RL-000039`. | **High** |
| `AL-000517` | `b7acfefb-8002-5dd9-a295-49e256896f1b` | `DevOps Architect (Development and Operations Architect)` | `RL-000030` (`Software Developers`) | `RL-000039` (`DevOps Engineer`) | Closer to `RL-000039` than generic `Software Developers`. | **Medium** |
| `AL-000526` | `58e7aa72-cf5e-555b-ad2d-28a0ad56477f` | `Extract Transform Load Developer` | `RL-000030` (`Software Developers`) | `RL-000005` (`data engineer`) | ETL pipelines are core `data engineer` (`RL-000005`) work. | **High** |
| `AL-000496` | `7cbee865-b439-5319-89d7-6ed610d40b23` | `Application Integration Engineer` | `RL-000030` (`Software Developers`) | `RL-000075` (`Integration Engineer`) | Matches `RL-000075` (`Builds and maintains integrations, APIs, and data exchange`). | **High** |
| `AL-000542` | `7b4fcd92-a314-572b-b65b-d77d4749ca82` | `Mobile Device Developer` | `RL-000030` (`Software Developers`) | `RL-000040` (`Mobile Application Developer`) | Matches `RL-000040`. | **High** |
| `AL-000229` | `8c4a4e82-1eec-5678-b508-7bf113a53a8f` | `HRIS Analyst (Human Resources Information System Analyst)` | `RL-000025` (`Human Resources Specialists`) | `RL-000082` (`HRIS Analyst`) | `RL-000082` is canonical `HRIS Analyst`. | **High** |
| `AL-000223` | `593152fd-...` *(lookup in `uuid_mapping`)* | `HR Business Partner (Human Resources Business Partner)` | `RL-000025` (`Human Resources Specialists`) | `RL-000051` (`HR Business Partner`) | Exact match to `RL-000051` (which already owns both outer & inner standalone). Remove or align. | **High** |
| `AL-000226` | *(in `uuid_mapping`)* | `HR Generalist (Human Resources Generalist)` | `RL-000025` (`Human Resources Specialists`) | `RL-000052` (`HR Generalist`) | Exact match to `RL-000052`. | **High** |

*(Note: `AL-000188` `'Business Intelligence Engineer'` on `RL-000025` `Human Resources Specialists` is also grossly misplaced and should be moved to `RL-000065` `Business Intelligence Analyst` or `RL-000005` `data engineer` — see Section E/I.)*

---

## E. Alias Removal Register

### 1. Seniority-Contaminated Aliases (11 Recommended for Removal)

SSKS owns **role identity**, while career level / seniority is a separate dimension extracted by consumers (e.g., C01's `career_level`). Scanning all 897 aliases found 24 records with level-like tokens; 13 are legitimate occupational names (`HR Assistant`, `staff accountant`, `Head Hunter`, `Employment Assistant`, `Personnel Associate`), while **11** encode seniority onto a generic role and must be removed:

| Alias ID | Neon UUID | Current Role | Alias Text | Seniority Token | Action & Reasoning |
|---|---|---|---|---|---|
| `AL-000763` | `7c380a3f-dacb-50fb-8068-3130712c1cd3` | `RL-000034` (`Data Scientists`) | `Data Science Intern` | `Intern` | Encodes internship career level directly onto canonical Data Scientist. **Remove.** |
| `AL-001631` | `ce84acde-737a-5cf6-aed1-f15305f9390f` | `RL-000014` (`project manager`) | `senior project manager` | `senior` | Encodes `SENIOR` modifier onto `project manager`; violates seniority-free role identity. **Remove.** |
| `AL-001558` | `71f3411e-2ee8-5848-bffc-4f9f12ed2e04` | `RL-000004` (`compensation analyst`) | `compensation lead` | `lead` | Mixes `LEAD` seniority onto an analyst role. **Remove.** |
| `AL-001755` | `bf2d89fb-c622-5609-aaed-86abcccda034` | `RL-000058` (`Operations Manager`) | `operations lead` | `lead` | Seniority-level variant of Operations Manager. **Remove (or review).** |
| `AL-001757` | `d6807603-caf2-59a7-b3e7-4dc6c5bedc7d` | `RL-000059` (`Business Development Manager`) | `business development lead` | `lead` | Seniority-level variant. **Remove (or review).** |
| `AL-001767` | `d2d25a7a-1446-527d-a4ba-8cf6730a2493` | `RL-000063` (`Sales Manager`) | `sales lead` | `lead` | Seniority-level variant. **Remove (or review).** |
| `AL-001770` | `310716e5-52e7-5381-b869-65b9c685dc9c` | `RL-000064` (`Customer Success Manager`) | `customer success lead` | `lead` | Seniority-level variant. **Remove (or review).** |
| `AL-001773` | `41140369-fb6b-5c96-8520-603f8251bf5e` | `RL-000066` (`Supply Chain Manager`) | `supply chain lead` | `lead` | Seniority-level variant. **Remove (or review).** |
| `AL-001843` | `7efca86b-231b-5be1-aec3-3acb76ef085a` | `RL-000011` (`marketing manager`) | `marketing lead` | `lead` | Seniority-level variant. **Remove (or review).** |
| `AL-001614` | `42b8732a-78bc-5240-a112-4af9ee7c89c8` | `RL-000012` (`cybersecurity risk manager`) | `IT security chief` | `chief` | Executive seniority (`CISO`/`chief`) baked into risk manager. **Remove.** |
| `AL-001615` | `2217a407-c5a0-5d69-893c-f930e98e6259` | `RL-000012` (`cybersecurity risk manager`) | `ICT security chief` | `chief` | Executive seniority baked into risk manager. **Remove.** |

### 2. Malformed, Redundant Parenthetical, & Misleading Aliases (15 Recommended for Removal)

| Alias ID | Neon UUID | Current Role | Alias Text | Category | Action & Reasoning |
|---|---|---|---|---|---|
| `AL-001582` | `6b4e120a-b687-57c1-8bc4-a166043c01a6` | `RL-000008` (`embedded systems software developer`) | `embedded software developerl embedded systems engineer` | **Malformed (Typo)** | Contains stray `'l'` (`developerl`) and concatenated two titles without delimiter. **Remove** and replace with clean `"Embedded Systems Engineer"` (already covered by `"Embedded Software Engineer"` reassignment). |
| `AL-000580` | `13c7ec77-bc03-5c6a-a5e0-d8b9cb157d89` | `RL-000030` (`Software Developers`) | `UI Designer (User Interface Designer)` | **Redundant / Misplaced** | `RL-000045` (`UI/UX Designer`) already owns `"UI designer"`. **Remove.** |
| `AL-000647` | `bd97d003-9680-5a95-bacc-85fa865ee0e2` | `RL-000031` (`SQA Analysts and Testers`) | `User Experience Designer (UX Designer)` | **Redundant / Misplaced** | `RL-000045` already owns `"UX designer"`. **Remove.** |
| `AL-000650` | `ed534938-0a55-5822-acd1-3878d21dd780` | `RL-000031` (`SQA Analysts and Testers`) | `User Interface Designer (UI Designer)` | **Redundant / Misplaced** | `RL-000045` already owns `"UI designer"`. **Remove.** |
| `AL-000565` | `bfa654dd-ba15-527a-a0fd-69a761bd3206` | `RL-000030` (`Software Developers`) | `Software Requirements Engineer (SRE)` | **Misleading Acronym** | `SRE` stands for `Site Reliability Engineer` (`RL-000072`) in industry; `"Software Requirements Engineer"` already exists on `RL-000031` (`AL-000624`). **Remove.** |
| `AL-000735` | *(in `uuid_mapping`)* | `RL-000033` (`IT Project Managers`) | `Project Manager (PM)` | **Conflicting Parenthetical** | `RL-000014` is canonical `project manager`. **Remove** from `RL-000033`. |
| `AL-000021` | *(in `uuid_mapping`)* | `RL-000020` (`Marketing Managers`) | `BD Manager (Business Development Manager)` | **Conflicting Parenthetical** | `RL-000059` is canonical `Business Development Manager` (and already owns `BDM`). **Remove** from `RL-000020`. |
| `AL-000593` | `497e784d-fc67-5d3d-83d9-e9ce9eda9588` | `RL-000031` (`SQA Analysts and Testers`) | `Bug Bounty Hunter` | **Out-of-Domain O*NET** | Security/offensive testing role, not QA analyst; move to `RL-000028`/`RL-000071` or **remove**. |
| `AL-000601` | `14f3301d-d661-539d-83fe-dd55b2a43c17` | `RL-000031` (`SQA Analysts and Testers`) | `Malware Analyst` | **Out-of-Domain O*NET** | Security analyst role (`RL-000028`/`RL-000071`), not QA tester. **Remove (or move to `RL-000028`).** |
| `AL-000615` | `46d6c4ab-3c0e-52f1-883a-00c21b63e339` | `RL-000031` (`SQA Analysts and Testers`) | `Software Installer` | **Out-of-Domain O*NET** | IT support/deployment technician, not QA. **Remove.** |
| `AL-000682` | `738bd874-95c0-5c50-b7b6-8010745e09c6` | `RL-000032` (`Web Developers`) | `Tableau Developer` | **Out-of-Domain O*NET** | BI/Data Visualization role (`RL-000065`), not Web Developer. **Remove (or move to `RL-000065`).** |
| `AL-000472` | `e1d49055-c84c-5963-a822-2eca8f2f7d78` | `RL-000029` (`Computer Research Scientists`) | `Digital Solutions Manager` | **Out-of-Domain O*NET** | Management title, not research scientist. **Remove.** |
| `AL-000489` | `95921d02-7f5c-5efc-b3d5-fbe2df10219d` | `RL-000029` (`Computer Research Scientists`) | `Scientist` | **Overly Generic** | Generic term across physics/biology/chemistry; causes false matches in multi-sector ads. **Remove.** |
| `AL-000263` | `8352a6ab-fb52-58c7-a035-a9830e9cda32` | `RL-000025` (`Human Resources Specialists`) | `Prisoner Classification Interviewer` | **Irrelevant O*NET** | US corrections occupation noise from O*NET. **Remove.** |
| `AL-000214` | `63df68ee-0f62-5d5b-8a2e-5677075a729e` | `RL-000025` (`Human Resources Specialists`) | `Enlisted Advisor` | **Irrelevant O*NET** | US military occupation noise from O*NET. **Remove.** |

*(Note: Additionally, `AL-000386` `Counterespionage Analyst` and `AL-000432` `International Affairs Specialist` on `RL-000028` `Information Security Analysts` are O*NET intelligence/diplomacy leftovers flagged for optional cleanup.)*

### 3. Parenthetical Aliases Strategy (108 Records)

- **Distribution:** 47 are `Full Title (Abbreviation)` (e.g., `Quality Assurance Engineer (QA Engineer)`), 61 are `Abbreviation (Full Title)` (e.g., `HR Advisor (Human Resource Advisor)`).
- **Finding:** **0 of 108** have their clean outer or inner part present standalone on the same role, and **21 of 108** conflict with other canonical roles! Real job advertisements almost never write `"Quality Assurance Engineer (QA Engineer)"` verbatim.
- **Strategy:** Do **not** blindly strip parentheses across all 108 rows in bulk without collision review. Instead: (a) remove the conflicting/redundant wrappers (listed above), and (b) unwrap the high-value IT/HR/Business terms into separate standalone verified aliases (`"QA Engineer"`, `"Quality Assurance Engineer"`, `"SOC Analyst"`, `"HR Assistant"`) while retiring the parenthetical wrapper rows once their clean synonyms are added.

---

## F. Missing Role Coverage

| Title Evaluated | Current SSKS Output | Recommendation | Target Role / Rationale |
|---|---|---|---|
| **QA Engineer** | `UNMATCHED` | **Verified Alias** | Add `"QA Engineer"` to `RL-000031` (`Software Quality Assurance Analysts and Testers`) — or `RL-000003` pending overlap decision (see Section J). |
| **Quality Assurance Engineer** | `UNMATCHED` | **Verified Alias** | Add `"Quality Assurance Engineer"` to `RL-000031` (currently trapped inside `AL-000606` `'Quality Assurance Engineer (QA Engineer)'`). |
| **SQA Engineer** | `UNMATCHED` | **Verified Alias** | Add `"SQA Engineer"` to `RL-000031` (currently trapped inside `AL-000618` `'Software Quality Assurance Engineer (SQA Engineer)'`). |
| **Generative AI Engineer** | `UNMATCHED` | **Verified Alias (or Conditional New Role)** | **Short-term:** Map as verified alias on `RL-000047` (`AI Engineer`, `"Develops and integrates artificial-intelligence models and applications"`), because in current job postings Generative AI Engineering is a specialization of AI Engineering. **Conditional alternative:** Create a dedicated canonical role only if C01/C03 require separate skill profiles for LLM/RAG vs general AI. |
| **GenAI Engineer** | `UNMATCHED` | **Verified Alias** | Add `"GenAI Engineer"` alongside `"Generative AI Engineer"` (`RL-000047`). |
| **Cloud Engineer** | `MATCHED` (`RL-000007`) | **Retain (Existing)** | Canonical `RL-000007` (`cloud engineer`); add `"Cloud Architect"` / `"AWS Cloud Engineer"`? Only `"Cloud Architect"` as alias on `RL-000007` (or keep distinct). |
| **Cybersecurity Engineer** | `MATCHED` (`RL-000028`) | **Reassign Alias** | Reassign `AL-000404` from `RL-000028` (`Information Security Analysts`) to `RL-000048` (`Information Security Engineer`). |
| **Robotics Software Engineer** | `MATCHED` (`RL-000094`) | **Retain + Add Domain** | Canonical `RL-000094` exists; add missing `role_domains` mapping (`DOM-IT`) and optionally alias `"Robotics Engineer"`. |
| **Embedded Software Engineer** | `MATCHED` (`RL-000030`) | **Reassign Alias** | Reassign `AL-000523` from `RL-000030` (`Software Developers`) to `RL-000008` (`embedded systems software developer`). |
| **UI/UX Architect** | `UNMATCHED` | **Verified Alias** | Reassign & unwrap `AL-000648` to `"UI/UX Architect"` on `RL-000045` (`UI/UX Designer`) — or keep fuzzy/alias on `RL-000070`? Better on `RL-000045` as UI/UX design leadership. |
| **Solutions Architect** | `SUGGESTED` (`RL-000070`, `0.9474`) | **Verified Alias** | `RL-000070` (`Software Architect`) already owns `"solution architect"` (`AL-001835`); add plural `"Solutions Architect"` as verified alias. |
| **MLOps Engineer** | `UNMATCHED` | **Verified Alias** | Add to `RL-000046` (`Machine Learning Engineer`, `"Builds, deploys, and maintains machine-learning systems and pipelines"`). |
| **DevSecOps Engineer** | `UNMATCHED` | **Verified Alias** | Add to `RL-000039` (`DevOps Engineer`). |
| **NLP Engineer** | `UNMATCHED` | **Verified Alias** | Unwrap `AL-000481` (`'NLP Engineer (Natural Language Processing Engineer)'`) and assign `"NLP Engineer"` to `RL-000047` (`AI Engineer`). |
| **Application Security Engineer / AppSec Engineer / Security Engineer** | `UNMATCHED` / `MATCHED` | **Verified Alias** | `RL-000048` already owns `"security engineer"`; add `"Application Security Engineer"` and `"AppSec Engineer"` to `RL-000048`. |
| **Penetration Tester** | `UNMATCHED` | **Verified Alias** | Add `"Penetration Tester"` and `"Pentester"` to `RL-000028` (`Information Security Analysts`) or `RL-000071` (`Cybersecurity Analyst`). |
| **iOS Developer / Android Developer** | `SUGGESTED` (`RL-000025` false match!) / `UNMATCHED` | **Verified Alias** | Add `"iOS Developer"` and `"Android Developer"` to `RL-000040` (`Mobile Application Developer`) — also eliminates the false `0.8462` fuzzy suggestion `"iOS Developer"` → `RL-000025` (`Human Resources Specialists`, `"Job Developer"`). |
| **Platform Engineer** | `UNMATCHED` | **Conditional New Role or Alias** | Distinct modern DevOps/infrastructure engineering role; either create new canonical role (requires approval) or alias to `RL-000039` (`DevOps Engineer`). |
| **Analytics Engineer** | `UNMATCHED` | **Verified Alias or Conditional New Role** | Hybrid of `data engineer` (`RL-000005`) and `data analyst` (`RL-000017`). Keep `UNMATCHED` until candidate review or map to `RL-000005` if approved. |
| **Engineering Manager / Tech Lead** | `UNMATCHED` | **Remain Unmatched** | `"Tech Lead"` carries seniority/leadership ambiguity; `"Engineering Manager"` is missing a clean canonical role in SSKS and should go through candidate review if needed by C01. |

---

## G. Provenance Recommendations

1. **Do Not Fabricate Historical Attribution:** Do **not** retroactively assign `SRC-ESCO` or `SRC-ONET` to existing `role_aliases.csv` rows where `source_id = NULL`, because `aliases_unlocked.csv` lacked per-alias source columns and many aliases were mixed or curated across imports.
2. **Use `SRC-SSKS_CURATION` for All Remediation Actions:** `seed/ssks_neon_import/knowledge_sources.csv` already defines `SRC-SSKS_CURATION` (`c77d3f89-c870-552e-8dc4-186309a1b203`, `SSKS Taxonomy Audit & Remediation`, `1.0`). Every alias **reassigned, unwrapped, corrected, or newly added** during this remediation should set `source_id = c77d3f89-c870-552e-8dc4-186309a1b203`.
3. **Preserve `NULL` for Untouched Legacy Aliases (or Add `LEGACY_IMPORT` Only if Required):** Untouched `source_id = NULL` rows can remain `NULL` (permitted by `RoleAlias` schema) until audited. If non-null provenance is later desired, introduce an explicit `LEGACY_IMPORT` source rather than guessing ESCO vs O*NET.

---

## H. Compatibility and Migration Risks

- **C01 (`config/role_taxonomy.yaml`):** Hardcodes `RL-000002`, `RL-000003`, `RL-000007`, `RL-000010`, `RL-000014`, `RL-000016`, `RL-000017`, `RL-000018`, `RL-000030`, `RL-000035`. Retiring any of these would break C01 `role_profiles` publishing.
- **C03 (`services/readiness-engine`):** Seed fixtures and demo scripts reference `RL-000003`, `RL-000015` (`web developer`), and `RL-000017`. Retiring `RL-000015` without updating C03 and historical `job_market.role_profiles` rows would orphan student analyses and profiles.
- **Shift in `RL-*` Distribution After Alias Reassignment:** Reassigning `"Back End Developer"`, `"Full Stack Engineer"`, `"Embedded Software Engineer"`, and `"Cybersecurity Engineer"` will shift future normalization results from broad buckets (`RL-000030`, `RL-000032`, `RL-000028`) to specific roles (`RL-000036`, `RL-000038`, `RL-000008`, `RL-000048`). Downstream consumers must be aware before syncing to Neon.
- **Strict Invariants Preserved:** All proposed changes operate strictly on `role_aliases` (and optional approved new `roles`) without altering `NormalizationService` matching thresholds, collision guards, or `canonical_id = null` rules for fuzzy/ambiguous/unmatched outputs.

---

## I. Prioritised Remediation Backlog

### P0 — Clearly Incorrect Alias Mappings (Immediate Data Fixes)
1. Reassign the **10 confirmed misplaced shortlist aliases** (`Back End Developer` → `RL-000036`, `Front End Developer` → `RL-000037`, `Full Stack Engineer` & `Full Stack Software Engineer` → `RL-000038`, `Embedded Software Engineer` & `Embedded Engineer` → `RL-000008`, `Cybersecurity Engineer` → `RL-000048`, `DevOps Engineer (...)` → `RL-000039` or remove, `AI Specialist (...)` → `RL-000047`, `Software Quality Engineer (SQE)` → `RL-000031`).
2. Reassign the **23 newly discovered misplaced aliases** (`Back End Engineer`/`Software Engineer` → `RL-000036`, `Front End *` → `RL-000037`, `Full Stack Web Developer` → `RL-000038`, `Test Automation Engineer`/`Automation Tester`/`QA Automation Engineer (...)` → `RL-000044`, `UI/UX Designer (...)`/`UI/UX Architect (...)` → `RL-000045`, `AI Engineer (...)` → `RL-000047`, `Extract Transform Load Developer` → `RL-000005`, `Application Integration Engineer` → `RL-000075`, `Mobile Device Developer` → `RL-000040`, `HRIS Analyst (...)` → `RL-000082`, etc.).
3. Move or remove `AL-000188` (`Business Intelligence Engineer` on `Human Resources Specialists`).
4. Remove `AL-000565` (`Software Requirements Engineer (SRE)` conflicting with `RL-000072`), `AL-000735` (`Project Manager (PM)` on `RL-000033`), `AL-000021` (`BD Manager (...)` on `RL-000020`), and redundant misplaced UI/UX wrappers (`AL-000580`, `AL-000647`, `AL-000650`).

### P1 — High-Value Missing IT Aliases & Data-Quality Corrections
1. Remove the **11 seniority-contaminated aliases** (`Data Science Intern`, `senior project manager`, `compensation lead`, 6 `* lead` aliases, `IT/ICT security chief`).
2. Remove malformed alias `AL-001582` (`embedded software developerl embedded systems engineer`).
3. Remove the **8 out-of-domain/noisy O*NET leftovers** (`Bug Bounty Hunter`, `Malware Analyst`, `Software Installer`, `Tableau Developer`, `Digital Solutions Manager`, `Scientist`, `Prisoner Classification Interviewer`, `Enlisted Advisor`).
4. Add high-value missing IT aliases (attributed to `SRC-SSKS_CURATION`): `QA Engineer`, `Quality Assurance Engineer`, `SQA Engineer`, `UI/UX Architect`, `Generative AI Engineer`, `GenAI Engineer`, `NLP Engineer`, `Solutions Architect`, `MLOps Engineer`, `DevSecOps Engineer`, `Application Security Engineer`, `AppSec Engineer`, `Penetration Tester`, `iOS Developer`, `Android Developer`, `Cybersecurity Specialist`, `SOC Analyst`.
5. Add `DOM-IT` mapping for `RL-000094` (`Robotics Software Engineer`).

### P2 — Canonical Overlap Decisions & Broader Taxonomy Improvements
1. Execute approved merge/retirement or alias-consolidation decisions for the **8 overlapping canonical role groups** (especially `RL-000006`/`RL-000034`, `RL-000015`/`RL-000032`, `RL-000018`/`RL-000024`/`RL-000079`, `RL-000016`/`RL-000078`).
2. Standardize lowercase ESCO `preferred_name` capitalization (`data analyst` → `Data Analyst`, `data scientist` → `Data Scientist`, `cloud engineer` → `Cloud Engineer`, etc. — safe because `normalize_name()` is casefolded).
3. Systematically unwrap the remaining clean O*NET parenthetical aliases (87 rows) where neither outer nor inner form exists standalone.
4. Decide on dedicated canonical roles for `Platform Engineer`, `Generative AI Engineer`, and `Analytics Engineer`.

### P3 — Optional Provenance & Naming Improvements
1. Audit remaining `source_id = NULL` role aliases and optionally introduce a `LEGACY_IMPORT` source rather than leaving `NULL`.
2. Add comprehensive seed-corpus role-normalization tests protecting all reassigned and newly added IT aliases.

---

## J. Decisions Requiring Human Approval

The following actions **must not** be executed without explicit owner/team approval:

1. **Canonical Overlap Strategy for the 8 Role Groups (Section C):** Approving which `RL-*` IDs are retained for backward compatibility vs scheduled for retirement + downstream C01/C03 migration (specifically `RL-000015` vs `RL-000032`, `RL-000006` vs `RL-000034`, `RL-000018`/`RL-000024`/`RL-000079`, `RL-000016`/`RL-000078`, `RL-000003`/`RL-000031`).
2. **QA Routing (`RL-000003` vs `RL-000031`):** Deciding whether `"QA Engineer"` / `"Quality Assurance Engineer"` should resolve to `RL-000031` (`Software Quality Assurance Analysts and Testers`) or `RL-000003` (`software tester`, currently referenced by C01 and C03).
3. **Generative AI & Platform Roles:** Deciding whether `"Generative AI Engineer"` / `"GenAI Engineer"` and `"Platform Engineer"` should map as aliases onto `RL-000047` (`AI Engineer`) and `RL-000039` (`DevOps Engineer`), or be created as new canonical `RL-*` roles.
4. **Canonical `preferred_name` Casing Standardization:** Approving Title Case cleanup on the 17 lowercase ESCO roles (`data analyst` → `Data Analyst`, etc.).
5. **Removal of `lead` / `chief` Aliases:** Confirming whether `"operations lead"`, `"sales lead"`, `"marketing lead"`, etc. should be deleted as seniority-contaminated or retained for business-role matching.
6. **Parenthetical Alias Unwrapping:** Confirming bulk unwrapping of the remaining 87 parenthetical O*NET/ESCO aliases.
