# Skillaro — SSKS Knowledge Quality Remediation: Consolidated Owner Decisions

**Date:** 11 December 2026  
**Branch:** `fix/ssks-knowledge-quality-remediation`  
**Starting Commit:** `1c94c3ac6df27574c6526c81c8c1b22593f7cadb` (`main`)  
**Permanent Audit Record Branch:** `audit/ssks-knowledge-quality` (must remain unchanged)  
**Audit Report Baseline:** [SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md](./SSKS_KNOWLEDGE_QUALITY_AUDIT_REPORT.md)  
**Status:** Owner decisions recorded; Phase 0 baseline established  

---

## 1. Purpose and Scope Boundaries

This decision record governs remediation of the Skillaro Shared Skill Knowledge Service (`services/shared-skill-knowledge`, SSKS) catalogue, domain governance, aliases, semantic relationships, embeddings, database schema parity, seeds, documentation, admin UI governance, and C03 Readiness Engine integration.

### Included in Scope
- SSKS backend, database model, and migrations.
- Canonical role and skill catalogue quality.
- Domain assignments and domain governance.
- Role and skill aliases.
- Semantic relationships and ontology validation.
- Embedding generation and synchronization.
- Candidate submission and approval workflows.
- Database constraints, provenance, seeds, and documentation.
- SSKS administration frontend where required.
- C03 Readiness Engine integration, including normalization, authentication, and candidate-relationship submission.
- Regression, integration, and PostgreSQL testing.
- Compatibility fixes in C01 and C02 strictly tied to SSKS contracts and catalogue synchronization.

### Explicitly Excluded from Scope
- C04 `learning-service` and `interview-service` integration.
- C04 migration from plain skill strings to canonical SSKS IDs.
- Unrelated C01 or C02 feature development.
- Unapproved changes to other component architectures.

---

## 2. Consolidated Owner Decisions

### Decision 1 — Canonical Domain Boundary
- Retain `DOM-IT`, `DOM-HR`, and `DOM-BUS`.
- Accept `DOM-AGR` as a valid canonical SSKS domain, and support approved future domain additions through controlled governance rather than a permanent hardcoded three-domain allowlist.
- Keep `DOM-AGR` strictly distinct from C01's `sector_mapping.yaml` industry-sector classification.
- Retain `SK-001886` (`Agronomy & crop management`) as eligible for the active catalogue subject to domain and data-quality validation.
- Synchronize `DOM-AGR` (with a meaningful description) across `seed/ssks_neon_import/domains.csv`, `infrastructure/neon/setup.sql`, and live Neon; replace misleading placeholder examples in `DomainsManagementView.tsx` with governed domain creation UX.

### Decision 2 — Test Artifact Disposal
- Retire `RL-000095` (`AI Platform Engineer`) from the active canonical role catalogue while preserving its ID, record, and historical references (no hard delete).
- Quarantine Postman test candidate/submission records (`5d77b5c8-b08a-4bf3-8efe-ccc25d89e9c5`, `8e6b02a5-7389-4b1c-be1a-af9adcaead58`, `postman-test-001`, `postman-test-002`) and prevent test submissions from entering production approval workflows.
- Legitimate future `AI Platform Engineer` additions remain possible through evidence-backed curation.

### Decision 3 — Canonical Role Naming Standard
- Canonical role names must be Singular (where natural), Title Case, clear, professional, recognizable, unambiguous, and free of slash-separated compound occupation labels.
- Genuine alternative names, ESCO/O\*NET labels, abbreviations, and spelling variants belong in aliases or external source provenance (`role_external_ids`).
- Distinct occupations (e.g., `Software Developer`, `Software Architect`, `Application Developer`, `Backend Developer`, `Frontend Developer`) must remain independent canonical roles rather than being collapsed as aliases.

### Decision 4 — Role Granularity and Seniority
- Distinct occupational identities and meaningfully distinct specializations receive distinct canonical role records.
- `careerLevel` / seniority is a separate profile/role property — **never** part of a canonical skill identity, and seniority variants do not automatically spawn separate canonical roles unless occupational scope meaningfully differs.
- Compound job-ad titles (e.g., C01 pending slash labels) must be reviewed and mapped rather than blindly promoted.
- Aliases are strictly reserved for genuinely equivalent role names.

### Decision 5 — Skill-Domain Cardinality
- Every active canonical skill must have **at least one** valid canonical domain assignment (`skill_domains`), with justified multi-domain assignments permitted and transversal skills not exempt.
- Backfill all `1,094` currently domainless active skills (`1,058` `ONET_SOFTWARE`, `31` `ONET`, `SK-001881..SK-001885`) based on real functional meaning before enforcing non-empty active domain rules.

### Decision 6 — ESCO/O\*NET Skill Consolidation
- Consolidate genuine duplicate concepts (`27+` identified groups) into single canonical skills via controlled retirement/mapping and alias/provenance preservation (never casual hard deletion).
- Keep related-but-distinct concepts separate (`C`, `C#`, `C++`; `SPARK` vs `Apache Spark`) and connect related concepts using semantic relationships.

### Decision 7 — Umbrella Categories and Specific Skills
- Independently identifiable tools, languages, frameworks, and methodologies (`Scrum`, `Agile Methodology`, `VB.NET`, `Visual Basic`, `PostgreSQL`, `MySQL`, `LaTeX`, `Prezi`, `LibreOffice`, etc.) must be represented as canonical skills rather than misfiled as aliases of broad umbrella categories (`Database Management Systems`, `ICT project management methodologies`, desktop software skills).
- Express taxonomy hierarchy with relationships (`NARROWER_THAN`/`BROADER_THAN`/`PART_OF`) rather than wrong-granularity aliases.

### Decision 8 — Relationship Ontology
- Store authoritative relationships in one direction (`skill_relationships`) and derive inverse representations at query time (`BROADER_THAN` <-> `NARROWER_THAN`, symmetric `RELATED_TO` / `EQUIVALENT_TO`).
- Prevent self-references, duplicate edges (including symmetric/inverse duplicates), and cycles in hierarchical relationships (`PART_OF`, `PREREQUISITE_OF`, `BROADER_THAN`/`NARROWER_THAN`).
- Require evidence and reviewer identity before transitioning a relationship to `VERIFIED`.
- Support `RELATED_TO`, `NO_RELATION`, and `INSUFFICIENT_EVIDENCE` with explicit semantics: treat `NO_RELATION` and `INSUFFICIENT_EVIDENCE` as **assessment outcomes**, not positive canonical edges, and align C03 and SSKS contracts accordingly.

### Decision 9 — C02 Handover
- Validate all `15` missing `alias_additions.csv` items and `11` `new_skill_candidates.csv` items from `services/evidence-based-skill-profile/data/ssks_handover/` for semantic validity, duplicates, naming, domain assignment, and provenance.
- Promote only approved records via controlled, versioned migration; document any rejected or deferred items with explicit rationale.

### Decision 10 — Service Authentication and Integration (C03 Only)
- Fix C03 `readiness-engine` `401`/`403` failures on `POST /ssks/candidates/relationships` using secure service-to-service authentication while keeping human review mandatory for canonical relationship approval.
- Align C03 `normalize_term` with SSKS `normalize_name`, keep credentials out of frontend/logs/source control, and add integration tests covering auth, validation, and failure modes.
- C04 remains explicitly out of scope.

---

## 3. Governance, Change-Control, and Migration Safety Rules

1. **No changes to `audit/ssks-knowledge-quality`.**
2. **No unapproved live Neon modifications:** All Neon data/DDL mutations require a written migration + rollback plan, pre-migration backup/snapshot, representative PostgreSQL verification, and explicit owner approval first.
3. **No hard deletion of canonical entities** where retirement (`RETIRED`) and controlled historical mapping preserve integrity.
4. **No automated merges on lexical similarity alone**; **no alias without semantic equivalence**; **no domain assignment solely to satisfy a constraint**.
5. **No automatic promotion of C03 candidate relationships** without human review.
6. **No C04 changes and no unrelated C01/C02 features.**
7. **Every catalogue change requires provenance and automated tests.**
8. **New architectural decisions not settled above must be escalated to the project owner before implementation.**

---

## 4. Phase 0 Follow-Up Architecture Approvals (Resolved)

- **PostgreSQL Test Target:** Use a dedicated disposable Neon test branch via `SSKS_PG_TEST_URL` pointing to `/skillaro` (`DB_SCHEMA=ssks`) for migration, DDL parity, and concurrency verification (never `/neondb` or production Neon; see [SSKS_NEON_DEPLOYMENT_RUNBOOK.md](./SSKS_NEON_DEPLOYMENT_RUNBOOK.md)).
- **Historical Merge Mapping Tables:** Create dedicated `role_merge_mappings` and `skill_merge_mappings` history tables to map retired/consolidated role and skill IDs to surviving canonical entities while preserving historical references.
- **Relationship Assessment Outcomes:** Store `NO_RELATION` and `INSUFFICIENT_EVIDENCE` as assessment/review outcomes on `candidate_skill_relationships`, keeping `skill_relationships` strictly for positive canonical edges.
- **Embedding Lifecycle Synchronization:** Synchronously track an explicit pending/stale embedding state in DB on skill creation, updates, and candidate approval, and provide/trigger asynchronous or service regeneration so missing/stale embeddings are never silent.
- **Git Change Control:** Keep all implementation changes uncommitted on `fix/ssks-knowledge-quality-remediation` until full remediation review.

---

## 5. Required Quality Gates (Definition of Done)

- Canonical roles & skills comply with naming, uniqueness, and consolidation standards; domainless active skills = `0`.
- Semantic aliases validated, misplaced aliases cleaned, provenance preserved.
- Authoritative one-way relationships checked for direction, duplicates, cycles, and `VERIFIED` evidence/reviewer metadata; C03 assessment outcomes aligned.
- Live Neon DDL / migration scripts match SQLAlchemy ORM (`CHECK`, `UNIQUE`, FKs, `reviewed_by`, sequence-based IDs, embedding sync).
- All `skill_embeddings` current (`0` missing/untracked stale embeddings).
- C02 handover reconciled and authoritative repo seeds + `README.md` synchronized.
- C03 service-key relationship submission, normalization parity, and PostgreSQL integration tests pass (all skipped tests documented; never report unrun suites as passed).
