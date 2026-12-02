# SSKS Role Taxonomy Remediation & Selective Neon Sync — Execution Report

**Service:** Shared Skill Knowledge Service (SSKS) — `services/shared-skill-knowledge`  
**Migration Script:** `migrations/neon_sync/05_neon_role_taxonomy_remediation.sql`  
**Validation Script:** `migrations/neon_sync/06_neon_role_post_sync_validation.sql`  
**Database Target:** Neon PostgreSQL (`skillaro`, schema `ssks`)  
**Provenance Source Used:** `SRC-SSKS_CURATION` (`c77d3f89-c870-552e-8dc4-186309a1b203`)  

---

## 1. Summary of Changes Executed

Only role-alias and role-domain records were updated. **Zero** canonical `RL-*` IDs were retired, merged, renamed, or created, and **zero** unrelated tables (`skills`, `skill_aliases`, `skill_domains`, `skill_external_ids`, `knowledge_sources`, `candidate_entities`, `skill_relationships`, `skill_embeddings`, `users`) were modified.

### Before-and-After Table Counts (Neon `ssks` Schema)

| Table | Before Sync | After Sync | Delta | Modified? |
|---|---:|---:|---:|---|
| `ssks.roles` | 94 | 94 | 0 | **Unchanged** (read/lock guard only) |
| `ssks.role_aliases` | 897 | **886** | -11 (`32 UPDATE`, `21 DELETE`, `10 INSERT`) | **Yes** |
| `ssks.role_domains` | 93 | **94** | +1 (`1 INSERT`) | **Yes** |
| `ssks.role_external_ids` | 35 | 35 | 0 | **Unchanged** (read check only) |
| `ssks.knowledge_sources` | 5 | 5 | 0 | **Unchanged** |
| `ssks.skills` | 1,847 | 1,847 | 0 | **Unchanged** |
| `ssks.skill_aliases` | 3,380 | 3,380 | 0 | **Unchanged** |
| `ssks.candidate_entities` | 0 | 0 | 0 | **Unchanged** |

---

## 2. Exact Records Reassigned (`32` `role_aliases` Updated)

All 32 reassigned aliases preserved their existing `alias_id` (legacy `AL-*` & Neon UUID), `alias_text`, `normalized_alias`, and `verification_status='VERIFIED'`. Each was updated to its approved canonical `role_id` with `source_id = c77d3f89-c870-552e-8dc4-186309a1b203` (`SRC-SSKS_CURATION`):

| Legacy ID | Neon UUID | Alias Text | Previous Role | New Role |
|---|---|---|---|---|
| `AL-000652` | `21a2d6ac-af20-5500-97a1-483bba6452c6` | `Back End Developer` | `RL-000032` | `RL-000036` (`Backend Developer`) |
| `AL-000653` | `1b74b9ff-d736-5456-bbd5-b3e4b16af858` | `Back End Engineer` | `RL-000032` | `RL-000036` (`Backend Developer`) |
| `AL-000654` | `174c5c09-1138-5ded-bc49-b8d5aff3595e` | `Back End Software Engineer` | `RL-000032` | `RL-000036` (`Backend Developer`) |
| `AL-000658` | `84ba6945-d7f6-5ccb-bba3-d7e05d5e2b5d` | `Front End Developer` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000659` | `bfeb4045-8cd2-525c-9800-9d2a05b2d901` | `Front End Engineer` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000660` | `9ef7a7c2-7d16-5add-8a33-5e7add123abc` | `Front End React Developer` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000661` | `c3f874d0-5073-5c9a-8065-533439540f82` | `Front End Software Engineer` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000662` | `561390db-cb35-5f07-a2d0-4e1f6eb59094` | `Front End Web Developer` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000684` | `7a7b8232-1ec0-5ef0-8c77-002ac6879e01` | `UI Developer (User Interface Developer)` | `RL-000032` | `RL-000037` (`Frontend Developer`) |
| `AL-000528` | `09f6fe58-6092-5377-b5b0-f85cb15107a0` | `Full Stack Engineer` | `RL-000030` | `RL-000038` (`Full-Stack Developer`) |
| `AL-000529` | `33970b98-73c8-5499-b2ec-35d47de4d09c` | `Full Stack Software Engineer` | `RL-000030` | `RL-000038` (`Full-Stack Developer`) |
| `AL-000664` | `72fe5ec8-420b-5aad-9d39-44ea77433284` | `Full Stack Web Developer` | `RL-000032` | `RL-000038` (`Full-Stack Developer`) |
| `AL-000523` | `4f2e0a20-4fdb-5fb5-89ce-194f4400c342` | `Embedded Software Engineer` | `RL-000030` | `RL-000008` (`embedded systems software developer`) |
| `AL-000522` | `a6d051b5-4dd2-58b7-a080-e54815847214` | `Embedded Engineer` | `RL-000030` | `RL-000008` (`embedded systems software developer`) |
| `AL-000404` | `02accd74-c8c6-59de-abd2-e62c98d21a6a` | `Cybersecurity Engineer` | `RL-000028` | `RL-000048` (`Information Security Engineer`) |
| `AL-000644` | `5f71629b-30d8-56b3-a528-fa38ec8c93bc` | `Test Automation Engineer` | `RL-000031` | `RL-000044` (`QA Automation Engineer`) |
| `AL-000591` | `6cbc16c5-3d14-5384-9d15-9ff1ee7037ec` | `Automation Tester` | `RL-000031` | `RL-000044` (`QA Automation Engineer`) |
| `AL-000605` | `f0b048c7-b965-58dd-b897-61ec122edd6a` | `Quality Assurance Automation Engineer (QA Automation Engineer)` | `RL-000031` | `RL-000044` (`QA Automation Engineer`) |
| `AL-000526` | `58e7aa72-cf5e-555b-ad2d-28a0ad56477f` | `Extract Transform Load Developer` | `RL-000030` | `RL-000005` (`data engineer`) |
| `AL-000496` | `7cbee865-b439-5319-89d7-6ed610d40b23` | `Application Integration Engineer` | `RL-000030` | `RL-000075` (`Integration Engineer`) |
| `AL-000542` | `7b4fcd92-a314-572b-b65b-d77d4749ca82` | `Mobile Device Developer` | `RL-000030` | `RL-000040` (`Mobile Application Developer`) |
| `AL-000229` | `8c4a4e82-1eec-5678-b508-7bf113a53a8f` | `HRIS Analyst (Human Resources Information System Analyst)` | `RL-000025` | `RL-000082` (`HRIS Analyst`) |
| `AL-000519` | `a3015b90-3a22-51c7-9145-c3343d26278d` | `DevOps Engineer (Development Operations Engineer)` | `RL-000030` | `RL-000039` (`DevOps Engineer`) |
| `AL-000518` | `d3364e94-3e47-55ab-962e-27c147f4355a` | `DevOps Developer (Development and Operations Developer)` | `RL-000030` | `RL-000039` (`DevOps Engineer`) |
| `AL-000460` | `a58ae0ad-213f-50c4-9a8c-48b8b916efdf` | `AI Engineer (Artificial Intelligence Engineer)` | `RL-000029` | `RL-000047` (`AI Engineer`) |
| `AL-000462` | `24bb8888-e8cb-543c-8c15-1e38ddaab632` | `Artificial Intelligence Specialist (AI Specialist)` | `RL-000029` | `RL-000047` (`AI Engineer`) |
| `AL-000491` | `7b287654-953f-5557-9285-bd482c65e53a` | `AI Specialist (Artificial Intelligence Specialist)` | `RL-000030` | `RL-000047` (`AI Engineer`) |
| `AL-000481` | `e5bd1321-8573-57ea-bb7c-a7052f59c4d1` | `NLP Engineer (Natural Language Processing Engineer)` | `RL-000029` | `RL-000047` (`AI Engineer`) |
| `AL-000564` | `a047d32f-1056-5b57-bd2b-cfe38a4cf293` | `Software Quality Engineer (SQE)` | `RL-000030` | `RL-000031` (`Software Quality Assurance Analysts and Testers`) |
| `AL-000649` | `6bb38626-6d6c-51ea-97af-cb6364697523` | `User Interface and User Experience Designer (UI/UX Designer)` | `RL-000031` | `RL-000045` (`UI/UX Designer`) |
| `AL-000223` | `593152fd-3e92-5d47-8e52-b675021622a4` | `HR Business Partner (Human Resources Business Partner)` | `RL-000025` | `RL-000051` (`HR Business Partner`) |
| `AL-000226` | `730fe3e3-095d-5d6f-8d86-eb92820d0e06` | `HR Generalist (Human Resources Generalist)` | `RL-000025` | `RL-000052` (`HR Generalist`) |

---

## 3. Exact Aliases Removed (`21` `role_aliases` Deleted)

| Legacy ID | Neon UUID | Former Role | Alias Text | Removal Reason |
|---|---|---|---|---|
| `AL-000763` | `7c380a3f-dacb-50fb-8068-3130712c1cd3` | `RL-000034` | `Data Science Intern` | Seniority-contaminated (`Intern` on Data Scientists) |
| `AL-001631` | `ce84acde-737a-5cf6-aed1-f15305f9390f` | `RL-000014` | `senior project manager` | Seniority-contaminated (`senior` on project manager) |
| `AL-001558` | `71f3411e-2ee8-5848-bffc-4f9f12ed2e04` | `RL-000004` | `compensation lead` | Seniority-contaminated (`lead` on compensation analyst) |
| `AL-001614` | `42b8732a-78bc-5240-a112-4af9ee7c89c8` | `RL-000012` | `IT security chief` | Executive seniority (`chief`) on cybersecurity risk manager |
| `AL-001615` | `2217a407-c5a0-5d69-893c-f930e98e6259` | `RL-000012` | `ICT security chief` | Executive seniority (`chief`) on cybersecurity risk manager |
| `AL-001582` | `6b4e120a-b687-57c1-8bc4-a166043c01a6` | `RL-000008` | `embedded software developerl embedded systems engineer` | Malformed (`developerl` typo + concatenated titles) |
| `AL-000580` | `13c7ec77-bc03-5c6a-a5e0-d8b9cb157d89` | `RL-000030` | `UI Designer (User Interface Designer)` | Redundant/misplaced wrapper (`RL-000045` owns `UI designer`) |
| `AL-000647` | `bd97d003-9680-5a95-bacc-85fa865ee0e2` | `RL-000031` | `User Experience Designer (UX Designer)` | Redundant/misplaced wrapper (`RL-000045` owns `UX designer`) |
| `AL-000650` | `ed534938-0a55-5822-acd1-3878d21dd780` | `RL-000031` | `User Interface Designer (UI Designer)` | Redundant/misplaced wrapper (`RL-000045` owns `UI designer`) |
| `AL-000565` | `bfa654dd-ba15-527a-a0fd-69a761bd3206` | `RL-000030` | `Software Requirements Engineer (SRE)` | Misleading `SRE` acronym collision with `RL-000072` (`Site Reliability Engineer`) |
| `AL-000735` | `075051f8-d70d-5765-95c3-5f45f8eb7c4d` | `RL-000033` | `Project Manager (PM)` | Conflicting parenthetical against `RL-000014` (`project manager`) |
| `AL-000021` | `3d6423ff-fb0a-5e32-8558-a574351c0379` | `RL-000020` | `BD Manager (Business Development Manager)` | Conflicting parenthetical against `RL-000059` (`Business Development Manager`) |
| `AL-000593` | `497e784d-fc67-5d3d-83d9-e9ce9eda9588` | `RL-000031` | `Bug Bounty Hunter` | Out-of-domain O*NET leftover on QA Testers |
| `AL-000601` | `14f3301d-d661-539d-83fe-dd55b2a43c17` | `RL-000031` | `Malware Analyst` | Out-of-domain O*NET leftover on QA Testers |
| `AL-000615` | `46d6c4ab-3c0e-52f1-883a-00c21b63e339` | `RL-000031` | `Software Installer` | Out-of-domain O*NET leftover on QA Testers |
| `AL-000682` | `738bd874-95c0-5c50-b7b6-8010745e09c6` | `RL-000032` | `Tableau Developer` | Out-of-domain O*NET leftover on Web Developers |
| `AL-000472` | `e1d49055-c84c-5963-a822-2eca8f2f7d78` | `RL-000029` | `Digital Solutions Manager` | Out-of-domain O*NET leftover on Computer Research Scientists |
| `AL-000489` | `95921d02-7f5c-5efc-b3d5-fbe2df10219d` | `RL-000029` | `Scientist` | Overly generic term causing cross-domain false positives |
| `AL-000263` | `8352a6ab-fb52-58c7-a035-a9830e9cda32` | `RL-000025` | `Prisoner Classification Interviewer` | Irrelevant US corrections O*NET leftover on HR Specialists |
| `AL-000214` | `63df68ee-0f62-5d5b-8a2e-5677075a729e` | `RL-000025` | `Enlisted Advisor` | Irrelevant US military O*NET leftover on HR Specialists |
| `AL-000188` | `cfba5c1b-516b-58ea-8122-5ed38bd019fa` | `RL-000025` | `Business Intelligence Engineer` | Out-of-domain O*NET error on HR Specialists |

---

## 4. Exact Aliases Added (`10` `role_aliases` Inserted)

All 10 added verified aliases use deterministic UUIDv5 IDs (`ssks.skillaro.v2` namespace), `verification_status='VERIFIED'`, and `source_id = c77d3f89-c870-552e-8dc4-186309a1b203` (`SRC-SSKS_CURATION`):

| Legacy ID | Neon UUID | Target Role | Alias Text | Normalized Alias |
|---|---|---|---|---|
| `AL-005049` | `6ffb8684-5cfe-55f6-bd68-2497e5ee3aca` | `RL-000047` (`AI Engineer`) | `NLP Engineer` | `nlp engineer` |
| `AL-005050` | `5b47b87a-2e55-509f-be61-9a0e9821148f` | `RL-000046` (`Machine Learning Engineer`) | `MLOps Engineer` | `mlops engineer` |
| `AL-005051` | `bef93546-f40c-5e94-96bb-7482e6ba210d` | `RL-000039` (`DevOps Engineer`) | `DevSecOps Engineer` | `devsecops engineer` |
| `AL-005052` | `66d07105-4e8d-5a4c-bb55-05c8a00035ee` | `RL-000048` (`Information Security Engineer`) | `Application Security Engineer` | `application security engineer` |
| `AL-005053` | `a1407e16-516c-5b15-8b71-6de082612e5f` | `RL-000048` (`Information Security Engineer`) | `AppSec Engineer` | `appsec engineer` |
| `AL-005054` | `930556e5-881d-5655-b505-d6b1f4178bc3` | `RL-000040` (`Mobile Application Developer`) | `iOS Developer` | `ios developer` |
| `AL-005055` | `fac8eaf1-83a5-58c6-9f2b-976c11e72b3e` | `RL-000040` (`Mobile Application Developer`) | `Android Developer` | `android developer` |
| `AL-005056` | `407a82c0-b72e-5777-995d-3beb5f550bf2` | `RL-000070` (`Software Architect`) | `Solutions Architect` | `solutions architect` |
| `AL-005057` | `b5ce19cb-77ee-5d10-b345-6c4ed5e1a1de` | `RL-000028` (`Information Security Analysts`) | `SOC Analyst` | `soc analyst` |
| `AL-005058` | `85266d87-25c3-5fe8-a8d7-933614af54d4` | `RL-000028` (`Information Security Analysts`) | `Cybersecurity Specialist` | `cybersecurity specialist` |

---

## 5. Role-Domain Changes (`1` Row Inserted)

- Inserted `('RL-000094', 'DOM-IT')` into `ssks.role_domains` and `seed/ssks_neon_import/role_domains.csv` for `Robotics Software Engineer`.

---

## 6. Records Held for Owner Approval (Unchanged)

- **Canonical Overlapping Groups:** All 8 overlapping canonical role groups (18 `RL-*` IDs) preserved unchanged.
- **Held Missing IT Titles:** `QA Engineer`, `Quality Assurance Engineer` (`RL-000003` vs `RL-000031`); `SQA Engineer` (`RL-000031`); `Generative AI Engineer` & `GenAI Engineer` (`RL-000047` vs new canonical role); `Platform Engineer` (`RL-000039` vs new canonical role); `Analytics Engineer`; `Penetration Tester`; `UI/UX Architect` (and held `AL-000648` on `RL-000031`); `Cloud Architect`.
- **Held Reassignment / Removal Candidates:** `AL-000517` (`DevOps Architect (Development and Operations Architect)` on `RL-000030`); 6 `* lead` aliases on Manager roles (`AL-001755`, `AL-001757`, `AL-001767`, `AL-001770`, `AL-001773`, `AL-001843`); legitimate occupational level names (`HR Assistant`, `staff accountant`, etc.).

---

## 7. Pre-Sync Backup & Post-Sync Validation

- **Pre-Sync Backup Directory:** `seed/ssks_neon_import/exports/backups/role_remediation_pre_sync/`
  - `roles.csv`: 94 rows (`sha256: 2dacaba87c4c6e1f82fd05940bf8462afcaffad0f92ab240710873f956835622`, verified)
  - `role_aliases.csv`: 897 rows (`sha256: 69c3f5e746af5792912156f9b6985088db19c50fb192808179a994d582f0e171`, verified)
  - `role_domains.csv`: 93 rows (`sha256: 063695a9a3367bc70cf2da99cf75d4e442228e1063fea232bc1741627617307d`, verified)
  - `role_external_ids.csv`: 35 rows (`sha256: 82a340b04163fbeb8f06ab8cad1591b565ecb4f48ade3ae0eef442bbe951ee70`, verified)
  - Manifest: `backup_manifest.json`
- **Post-Sync Validation Report (`post_sync_validation_report.json`):** All **12 of 12** checks in `06_neon_role_post_sync_validation.sql` reported `PASS`:
  - `01_roles_count_unchanged`: `94` (`PASS`)
  - `02_role_external_ids_unchanged`: `35` (`PASS`)
  - `03_role_aliases_count`: `886` (`PASS`)
  - `04_role_domains_count`: `94` (`PASS`)
  - `05_rl_000094_dom_it_present`: `1` (`PASS`)
  - `06_all_32_reassignments_verified`: `32` (`PASS`)
  - `07_all_21_removals_absent`: `0` (`PASS`)
  - `08_all_10_additions_present`: `10` (`PASS`)
  - `09_no_duplicate_verified_role_aliases`: `0` (`PASS`)
  - `10_no_canonical_vs_alias_role_collisions`: `0` (`PASS`)
  - `11_no_inactive_or_missing_role_aliases`: `0` (`PASS`)
  - `12_unrelated_tables_untouched`: `1847 / 3380 / 5 / 0` (`PASS`)

---

## 8. Regression Test Results

1. **Role Remediation Regression Suite (`tests/test_role_taxonomy_remediation.py`):**
   - Command: `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests/test_role_taxonomy_remediation.py -v`
   - Result: **2 passed in 0.62s** (verifies `RL-000094` `DOM-IT`, all 32 reassignments, all 10 additions, all 21 removals, all 10 held items, canonical names, fuzzy typos, unmatched inputs, duplicates, and a 500-item batch).
2. **Full SSKS Test Suite (`services/shared-skill-knowledge/tests`):**
   - Command: `services\shared-skill-knowledge\.venv\Scripts\python.exe -m pytest services/shared-skill-knowledge/tests -q`
   - Result: **175 passed, 14 skipped in 34.74s** (the 14 skipped tests are gated live-Postgres tests requiring `SSKS_PG_TEST_URL` and retired one-time migration artifact checks).
