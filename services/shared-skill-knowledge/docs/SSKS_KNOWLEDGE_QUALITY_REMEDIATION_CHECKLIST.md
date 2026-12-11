# Skillaro — SSKS Knowledge Quality Remediation Checklist

**Branch:** `fix/ssks-knowledge-quality-remediation`  
**Baseline Commit:** `1c94c3ac6df27574c6526c81c8c1b22593f7cadb` (`main`)  
**Decisions Reference:** [SSKS_KNOWLEDGE_QUALITY_REMEDIATION_DECISIONS.md](./SSKS_KNOWLEDGE_QUALITY_REMEDIATION_DECISIONS.md)  
**Audit Reference:** [SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md](./SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md)  

---

## 1. Phase Execution Tracker & Affected Entity Inventory

### Phase 0 — Safe Implementation Baseline (`Status: Completed / Baseline Set`)
- [x] Verify git state & preserve uncommitted [SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md](./SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md).
- [x] Confirm `main` & `origin/main` at `1c94c3ac6df27574c6526c81c8c1b22593f7cadb`; leave `audit/ssks-knowledge-quality` untouched.
- [x] Create & checkout `fix/ssks-knowledge-quality-remediation`.
- [x] Create version-controlled [SSKS_KNOWLEDGE_QUALITY_REMEDIATION_DECISIONS.md](./SSKS_KNOWLEDGE_QUALITY_REMEDIATION_DECISIONS.md).
- [x] Create this remediation checklist with exact affected entity IDs and acceptance tests.

---

### Phase 1 — Critical Catalogue & Data Integrity (`Workstreams 1, 3 partial, 4 partial` — **Priority P0**)

| ID | Task | Status | Exact Affected Entity IDs / Files |
| :--- | :--- | :--- | :--- |
| **P1-01** | Retire test role without hard-delete; quarantine Postman candidates | Done (code + seed + SQL `007`/`008`) | `RL-000095` -> `RETIRED`; `5d77b5c8`, `8e6b02a5` -> `is_quarantined=TRUE`; auto-quarantine + `POST .../quarantine` |
| **P1-02** | Reconcile `DOM-AGR` governance, metadata & seed/setup parity | Done (code + UI + seed + SQL `setup.sql`/`008`) | `DOM-AGR` description populated; `DomainsManagementView.tsx`, `knowledgeHelpers.ts`, `CoreService` |
| **P1-03** | Track & sync missing skill embeddings (`SK-001886` + new skills `SK-001887..1907`) | Done (`skill_embedding_status` + `007`/`008` + script) | Explicit `PENDING`/`STALE`/`READY`/`NOT_REQUIRED` lifecycle; `SK-001886..1907` queued `PENDING` for embedding generator post-migration |
| **P1-04** | Populate missing description on `SK-001885` | Done (seed + SQL `008`) | `SK-001885` (`ROS 2 Navigation`) description populated |
| **P1-05** | Fix high-impact semantic alias errors | Done (seed + SQL `008`) | `Microcontrollers`, `Scrum`, `VB.NET`, `NixOS`, `source control`, `revision control`, `Novell`, `scrutinize`, `HR director` cleaned |

---

### Phase 2 — Canonical Catalogue Reconstruction (`Workstreams 2, 3, 4` — **Priority P0/P1**)

| ID | Task | Status | Notes |
| :--- | :--- | :--- | :--- |
| **P2-01** | Standardize canonical role names & resolve Tier-1 duplicates | Done (seed + SQL `008`) | `95` total / `87` active roles (`RL-000095` + `7` merged into `role_merge_mappings.csv`) |
| **P2-02** | Triage Tier-2 overlapping role clusters & separate distinct occupations | Done (seed + SQL `008`) | `RL-000071 -> RL-000028` merged; distinct specialist roles preserved |
| **P2-03** | Clean role aliases (`905` cleaned verified aliases) | Done (seed + SQL `008`) | Parentheticals decomposed, seniority/misplaced aliases stripped, `100%` `source_id` provenance backfilled |
| **P2-04** | Consolidate ESCO/O\*NET duplicate skills & preserve distinct concepts | Done (seed + SQL `008`) | `30` exact duplicate concepts merged into `skill_merge_mappings.csv`; `C`/`C#`/`C++` and `SPARK`/`Apache Spark` preserved |
| **P2-05** | Reclassify skill types/natures, normalize casing & elevate umbrella tools | Done (seed + SQL `008`) | Languages, `ASP.NET`, `SAP R/3`, `BERT`, `6` behavioural skills fixed; `10` standalone skills (`SK-001887..1896`) elevated |
| **P2-06** | Backfill all domainless active skills & check C01 domain mapping | Done (seed + SQL `008` + C01 YAML) | `0 / 1,839` active skills lack domains (`2,181` `skill_domains` rows); `Agriculture: DOM-AGR` added to C01 `sector_mapping.yaml` |

---

### Phase 3 — Ontology & Relationship Remediation (`Workstream 5` — **Priority P1/P2**)

| ID | Task | Status | Notes |
| :--- | :--- | :--- | :--- |
| **P3-01** | One-direction storage + query-time inverse projection + DAG cycle/duplicate/self-ref guards | Done (code + tests) | Enforced in `RelationshipService` & `CandidateRelationshipService`; `include_inverses=true` added |
| **P3-02** | Formalize `20` `PART_OF` edges + `01d8fcbc` & require evidence/reviewer for `VERIFIED` | Done (code + seed + SQL `008`) | Curated evidence & reviewer UUID populated across all `47` canonical relationships |
| **P3-03** | Clean duplicate/reverse candidate relationships & support `NO_RELATION`/`INSUFFICIENT_EVIDENCE` | Done (code + seed + SQL `007`/`008`) | `assessment_outcome` + `ASSESS` workflow implemented; `3` duplicate/reverse pending proposals rejected in seed & `008` |

---

### Phase 4 — Backend, Database & Embedding Hardening (`Workstream 6` — **Priority P1**)

| ID | Task | Status | Notes |
| :--- | :--- | :--- | :--- |
| **P4-01** | Reconcile ORM vs live Neon DDL | Done (`setup.sql` + SQL `007`) | Added CHECKs, unique constraints, cascade FKs, UUID `reviewed_by`, merge history & embedding sync tables |
| **P4-02** | Enforce API/service mutual exclusion, active guards & domain retirement protection | Done (code + tests) | Enforced in `CoreService`, `AliasService`, `DomainAssociationService`, `CandidateService` |
| **P4-03** | Integrate embedding status lifecycle & concurrency-safe prefixed IDs | Done (code + SQL `007`) | `skill_embedding_status` synced + PostgreSQL `seq_skill_id` / `seq_role_id` |

---

### Phase 5 — Component & Seed Synchronization (`Workstreams 7, 8` — **Priority P0/P1/P2**)

| ID | Task | Status | Notes |
| :--- | :--- | :--- | :--- |
| **P5-01** | Triage C02 handover deltas (`15` missing aliases + `11` new skill candidates) | Done (seed + SQL `008`) | All `15` aliases approved (`SRC-C02_CUSTOM`); all `11` skills (`SK-001897..1907`) approved with valid domains (`C02` auto-syncs post-Neon migration) |
| **P5-02** | Refresh authoritative seeds, provenance & README | Done | `role_domains.csv` dropped, `import_manifest.json` updated, `README.md` rewritten |
| **P5-03** | Fix C03 auth, normalization parity, relationship outcome handling | Done (`readiness-engine` + tests) | `POST /ssks/candidates/relationships` accepts `X-Internal-Service-Key`; C03 `normalize_term` aligned with SSKS |

---

### Phase 6 — Final Verification & Production Neon Release Gate
- [x] Run SSKS backend SQLite & seed integrity test suite (including `test_remediation_quality_gates.py`).
- [x] Run SSKS frontend unit & SSR/proxy test suite (`33 passed`).
- [x] Run C03 matching & candidate discovery test suite (`43 passed` + full C03 suite).
- [x] Run PostgreSQL integration/concurrency suite with `SSKS_PG_TEST_URL` configured against the disposable Neon branch's `/skillaro` database (`DB_SCHEMA=ssks`; see [SSKS_NEON_DEPLOYMENT_RUNBOOK.md](./SSKS_NEON_DEPLOYMENT_RUNBOOK.md)).
- [ ] Take pre-migration Neon snapshot backup, apply `007` then `008` to production Neon under explicit owner approval, run `scripts/migration/generate_skill_embeddings.py` for ACTIVE skills (`SK-001886..1907`), and verify live `COUNT(*)` / zero-domainless parity.

---

## 2. Recorded Architectural Resolutions (`A1–A5`)

1. **`SSKS_PG_TEST_URL` (`A1`):** Dedicated disposable Neon test branch targeting the `/skillaro` database (`DB_SCHEMA=ssks`; never `/neondb` or production Neon).
2. **Merge History (`A2`):** Dedicated `role_merge_mappings` & `skill_merge_mappings` tables (`retired_*_id` -> `surviving_*_id`); retired duplicates preserve historical IDs.
3. **Assessment Outcomes (`A3`):** `NO_RELATION` & `INSUFFICIENT_EVIDENCE` stored as `assessment_outcome` (`review_status='ASSESSED'`) on `candidate_skill_relationships`.
4. **Embedding Sync (`A4`):** Synchronous `skill_embedding_status` state (`PENDING` / `STALE` / `READY` / `NOT_REQUIRED`), updated to `READY` upon vector upsert.
5. **Git Workflow (`A5`):** All remediation changes kept uncommitted on `fix/ssks-knowledge-quality-remediation`; `audit/ssks-knowledge-quality` untouched at `1c94c3ac6df27574c6526c81c8c1b22593f7cadb`.
