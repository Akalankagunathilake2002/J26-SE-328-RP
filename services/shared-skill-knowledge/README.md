# Shared Skill Knowledge Service (SSKS)

## 1. Overview

The Shared Skill Knowledge Service (SSKS) is the central knowledge service of Skillaro. It maintains canonical skills, job roles, domains, aliases, external taxonomy identifiers, and directional relationships between skills.

SSKS provides a common source of skill knowledge so that each component does not need to maintain its own independent skill definitions.

### How it supports Skillaro

| Component | How it uses SSKS |
|---|---|
| C01 – Job Market Intelligence Engine | Normalizes skills extracted from job postings to canonical skill IDs. |
| C02 – Student Skill Profile Builder | Normalizes skills submitted by students. |
| C03 – Readiness Engine | Reads SSKS knowledge directly via PostgreSQL read-only schema grants and `X-Internal-Service-Key` for candidate relationship submission. |
| C04 – Personalized Learning | Can use skill relationships, especially prerequisites, to support learning paths. |

**Boundary:** SSKS manages shared skill knowledge and its review workflows. It does not calculate student-job matching scores or career readiness scores.

## 2. Project Structure

The service is implemented using FastAPI, SQLAlchemy, and Pydantic.

```text
services/shared-skill-knowledge/
├── app/
│   ├── main.py
│   ├── config/
│   │   └── settings.py
│   ├── db/
│   │   ├── base.py
│   │   └── session.py
│   ├── models/
│   │   ├── core.py
│   │   ├── aliases.py
│   │   ├── relationships.py
│   │   ├── sources.py
│   │   ├── embeddings.py
│   │   └── candidates.py
│   ├── schemas/
│   │   ├── core.py
│   │   ├── aliases.py
│   │   ├── normalization.py
│   │   ├── relationships.py
│   │   ├── candidates.py
│   │   └── embeddings.py
│   ├── repositories/
│   │   ├── base.py
│   │   ├── core.py
│   │   ├── aliases.py
│   │   ├── sources.py
│   │   ├── candidates.py
│   │   ├── relationships.py
│   │   └── embeddings.py
│   ├── services/
│   │   ├── core.py
│   │   ├── aliases.py
│   │   ├── normalization.py
│   │   ├── candidates.py
│   │   ├── relationships.py
│   │   └── embeddings.py
│   └── api/
│       ├── dependencies.py
│       └── routers/
│           ├── domains.py
│           ├── skills.py
│           ├── roles.py
│           ├── aliases.py
│           ├── skill_domains.py
│           ├── normalization.py
│           ├── candidates.py
│           ├── relationships.py
│           ├── candidate_relationships.py
│           └── embeddings.py
├── migrations/
├── scripts/
│   ├── db_import/
│   ├── import_prep/
│   └── migration/
├── seed/
│   ├── ssks_neon_import/
│   └── import_ready/
├── tests/
├── Dockerfile
├── requirements.txt
└── README.md
```

The structure follows a layered design:

- **Routers:** Define HTTP endpoints and handle requests and responses.
- **Schemas:** Validate incoming requests and shape API responses.
- **Services:** Implement business rules, normalization, validation, and review workflows.
- **Repositories:** Handle database queries and persistence.
- **Models:** Define the database entities and relationships.
- **Scripts and seed files:** Support offline data preparation and import.
- **Tests:** Check the API, business rules, taxonomy invariants, normalization, review workflows, and seed integrity.

## 3. Main Data Concepts

| Concept | Purpose |
|---|---|
| Canonical skills | Authoritative skill records with stable `SK-xxxxxx` IDs, `1..N` active domain assignments when `ACTIVE`, and historical `skill_merge_mappings` for retired duplicates. |
| Canonical roles | Authoritative job-role records with stable `RL-xxxxxx` IDs, `0..1` canonical domain (`roles.domain_id`), and `role_merge_mappings` for retired duplicates. |
| Domains | Governed functional areas (`DOM-IT`, `DOM-HR`, `DOM-BUS`, `DOM-AGR`, plus approved admin additions). Distinct from C01 industry sectors. |
| Aliases | Store alternative names for canonical skills or roles (`VERIFIED` or `UNVERIFIED`), mutually exclusive with active canonical names and self-names. |
| External IDs | Connect canonical entities to identifiers from external taxonomies (`ESCO`, `ONET`, `ONET_SOFTWARE`, `C02_CUSTOM`, `SSKS_CURATION`). |
| Knowledge sources | Record source systems and sync metadata. |
| Skill relationships | Store one-direction, verified/unverified acyclic links between active canonical skills (`EQUIVALENT_TO`, `BROADER_THAN`, `NARROWER_THAN`, `PART_OF`, `PREREQUISITE_OF`, `RELATED_TO`), with query-time inverse projection. |
| Candidate entities | Hold proposed skills or roles awaiting review, with submission tracking, merge-as-alias support, and test-artifact quarantine. |
| Candidate relationships | Hold proposed skill relationships (`PENDING`, `APPROVED`, `REJECTED`) and reviewer assessment outcomes (`ASSESSED`: `NO_RELATION` / `INSUFFICIENT_EVIDENCE`). |
| Skill embeddings & sync status | Store 384-dim vectors alongside explicit `PENDING` / `STALE` / `READY` / `NOT_REQUIRED` sync tracking in `skill_embedding_status`. |

A candidate is separate from a canonical entity until it is approved. In the current entity workflow, approval creates a canonical skill or role; approval as an alias is a possible future enhancement.

## 4. API Endpoints

All endpoints use the `/ssks` prefix. The following are the current documented endpoints; interactive documentation is available at `/ssks/docs`.

### 4.1 Health, skills, roles, and domains

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/ssks/health` | Check service health. |
| GET | `/ssks/domains/` | List domains. |
| POST | `/ssks/domains/` | Create a governed domain (requires code & 10+ char description). |
| PATCH | `/ssks/domains/{domain_id}` | Update domain metadata. |
| POST | `/ssks/domains/{domain_id}/retire` | Retire an unreferenced domain. |
| GET | `/ssks/skills/` | List skills, with pagination and filters. |
| GET | `/ssks/skills/merge-mappings` | List historical skill merge mappings (`retired_skill_id` -> `surviving_skill_id`). |
| GET | `/ssks/skills/{skill_id}` | Retrieve a skill by ID (includes `merged_into_skill_id` when retired & merged). |
| POST | `/ssks/skills/` | Create a canonical skill (`ACTIVE` skills require >=1 `domain_ids`). |
| PATCH | `/ssks/skills/{skill_id}` | Update an active/inactive skill (marks embedding `STALE` on text changes). |
| POST | `/ssks/skills/{skill_id}/retire` | Retire a canonical skill (marks embedding `NOT_REQUIRED`). |
| GET | `/ssks/roles/` | List roles, with pagination and filters. |
| GET | `/ssks/roles/merge-mappings` | List historical role merge mappings (`retired_role_id` -> `surviving_role_id`). |
| GET | `/ssks/roles/{role_id}` | Retrieve a role by ID (includes `merged_into_role_id` when retired & merged). |
| POST | `/ssks/roles/` | Create a canonical role. |
| PATCH | `/ssks/roles/{role_id}` | Update an active/inactive role. |
| POST | `/ssks/roles/{role_id}/retire` | Retire a canonical role. |

The list endpoints support pagination and applicable filters, including status and domain. The skills endpoint also supports skill type and skill nature filters. Retired entities are read-only and preserved for historical traceability.

### 4.2 Normalization

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/ssks/normalize/skills` | Normalize a list of skill names. |
| POST | `/ssks/normalize/roles` | Normalize a list of role names. |

Normalization follows this order:

1. Standardize the input text.
2. Check for a canonical name match.
3. Check for a verified alias.
4. Return fuzzy similarity suggestions if no exact match is found.
5. Return `UNMATCHED` when no suitable match is found.

Fuzzy suggestions do not automatically create entities or confirm a match.

### 4.3 Candidate entity workflow

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/ssks/candidates/entities` | Submit a candidate skill or role (`is_quarantined=true` auto-flagged for test markers). |
| GET | `/ssks/candidates/entities` | List candidates with applicable filters. |
| POST | `/ssks/candidates/entities/status` | Batch lookup candidate resolution status. |
| GET | `/ssks/candidates/entities/{id}` | Retrieve a candidate. |
| PATCH | `/ssks/candidates/entities/{id}/review` | Review a candidate (`APPROVE_NEW`, `MAP_EXISTING`, `REJECT`; admin JWT). |
| POST | `/ssks/candidates/entities/{id}/merge-as-alias` | Attach candidate as canonical alias (`admin` JWT). |
| POST | `/ssks/candidates/entities/{id}/quarantine` | Quarantine a noisy/test candidate (`admin` JWT). |

The current workflow checks for duplicate canonical names, verified aliases, and pending candidates before accepting a submission.

When approved, a candidate becomes a canonical skill or role (with required domain assignment for active skills) or maps to an existing entity. Quarantined candidates cannot be approved into the canonical catalogue.

All review endpoints require authenticated JWTs with the required role (`hr` or `admin`).

### 4.4 Canonical skill relationships

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/ssks/relationships` | Create a canonical skill relationship. |
| GET | `/ssks/relationships` | List relationships with filters. |
| GET | `/ssks/relationships/{id}` | Retrieve a relationship. |
| PATCH | `/ssks/relationships/{id}` | Update permitted relationship fields. |
| DELETE | `/ssks/relationships/{id}` | Delete a relationship. |

Supported types are `EQUIVALENT_TO`, `BROADER_THAN`, `NARROWER_THAN`, `PART_OF`, `PREREQUISITE_OF`, and `RELATED_TO`.

Relationships are stored in one authoritative direction. Passing `include_inverses=true` to `GET /ssks/relationships` projects symmetric/inverse edges at query time (`is_derived_inverse=true`). Self-references, symmetric/inverse duplicates, inactive endpoints, `VERIFIED` edges without evidence, and hierarchical DAG cycles (`PART_OF`, `PREREQUISITE_OF`, `BROADER_THAN`/`NARROWER_THAN`) are rejected.

### 4.5 Candidate relationship workflow: Refine & Verify Workbench

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/ssks/candidates/relationships` | Submit a proposed relationship (`hr`, `admin`, or C03 `X-Internal-Service-Key`). |
| GET | `/ssks/candidates/relationships` | List relationship candidates with filters and pagination. |
| GET | `/ssks/candidates/relationships/{id}` | Retrieve a relationship candidate by ID. |
| PATCH | `/ssks/candidates/relationships/{id}/review` | Review candidate (`APPROVE`, `REJECT`, or `ASSESS` with `NO_RELATION` / `INSUFFICIENT_EVIDENCE`; `hr` or `admin` JWT only). |

#### Candidate Review Request Schema (`PATCH /ssks/candidates/relationships/{id}/review`)

The review endpoint enables an administrator to refine and verify candidate relationships rather than performing a binary approve/reject:

```json
{
  "action": "APPROVE",
  "source_skill_id": "SK-000004",
  "target_skill_id": "SK-000005",
  "relationship_type": "PART_OF",
  "review_note": "Relationship type and direction corrected during admin workbench review.",
  "evidence_description": "Reviewed against authoritative documentation describing the components of the MERN stack.",
  "evidence_url": "https://www.mongodb.com/mern-stack"
}
```

- **`action`** (*required*): `"APPROVE"`, `"REJECT"`, or `"ASSESS"`.
- **`assessment_outcome`** (*required for `ASSESS`*): `"NO_RELATION"` or `"INSUFFICIENT_EVIDENCE"` (or optional metadata on `REJECT`). Assessment outcomes remain on `candidate_skill_relationships` and do not insert edges into canonical `skill_relationships`.
- **`source_skill_id`** (*optional override*): The reviewed source skill ID. Falls back to candidate proposal if omitted.
- **`target_skill_id`** (*optional override*): The reviewed target skill ID. Falls back to candidate proposal if omitted.
- **`relationship_type`** (*optional override*): One of the 6 canonical SSKS relationship types (`EQUIVALENT_TO`, `BROADER_THAN`, `NARROWER_THAN`, `PART_OF`, `PREREQUISITE_OF`, `RELATED_TO`). Falls back to candidate proposal if omitted.
- **`review_note`** (*optional*): Administrative review comment or audit note.
- **`evidence_description`** (*optional*): Technical justification or reference explanation supporting the relationship (required alongside `review_note` when approving `VERIFIED`).
- **`evidence_url`** (*optional*): Valid HTTP/HTTPS URL referencing authoritative documentation or external specifications.

#### Validation & Approval Behavior

1. **Review Status Eligibility:** Only candidates with `review_status = "PENDING"` can be reviewed. Submitting a review for an already-reviewed candidate returns `409 Conflict`.
2. **Self-Referential Check:** Source and target skill IDs must be different (`422 Unprocessable Entity`).
3. **Relationship Types:** Must match one of the 6 canonical ontology types (`422 Unprocessable Entity`). Directional semantics are strictly preserved (e.g. `React -> PART_OF -> MERN Stack`).
4. **Canonical Skill Existence & Active Status:** Both resolved skills must exist and be `ACTIVE` (`404`/`422`).
5. **Duplicate / Conflict / Cycle Prevention:** Blocks duplicate edges, inverse/symmetric conflicts (`409 Conflict`), and hierarchical DAG cycles (`422 Unprocessable Entity`).
6. **Transactional Atomicity:** Canonical relationship creation and candidate approval execute atomically; failures roll back leaving the candidate `PENDING`.
7. **Provenance Persistence:** `evidence_description`, `evidence_url`, `reviewed_by` (authenticated reviewer UUID), and review timestamp are persisted onto both records.
8. **Assessment & Rejection Safety:** `ASSESS` (`NO_RELATION` / `INSUFFICIENT_EVIDENCE`) and `REJECT` record reviewer identity and rationale without creating canonical relationship edges.

### 4.6 Domain associations

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/ssks/skills/{skill_id}/domains` | List domains associated with a skill (`0..N`). |
| PUT | `/ssks/skills/{skill_id}/domains/{domain_id}` | Associate a skill with a domain. |
| DELETE | `/ssks/skills/{skill_id}/domains/{domain_id}` | Remove a skill-domain association. |

> **Cardinality note:** Skills support many-to-many domain associations (`Skill → 0..N domains` via `skill_domains`). Roles support at most one canonical domain (`Role → 0..1 domain` via `roles.domain_id`, managed on `POST /ssks/roles/` and `PATCH /ssks/roles/{role_id}`). The legacy `role_domains` table and `/ssks/roles/{role_id}/domains` endpoints have been retired.

These endpoints manage many-to-many domain associations separately from creating canonical skills or roles.

### 4.7 Skill embeddings & manual batch generation

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/ssks/embeddings/skills/summary` | Get lifecycle summary counts, active model metadata, and latest generation job (`admin` JWT). |
| POST | `/ssks/embeddings/jobs/generate` | Start a manual background batch for `PENDING`/`STALE` active skills (`admin` JWT, `202 Accepted`). |
| POST | `/ssks/embeddings/jobs/retry-failed` | Reset and retry all eligible `FAILED` active skills in a manual batch (`admin` JWT, `202 Accepted`). |
| POST | `/ssks/embeddings/skills/{skill_id}/retry` | Retry a single `FAILED` active skill (`admin` JWT, `202 Accepted`). |
| GET | `/ssks/embeddings/jobs/latest` | Get the latest generation job status and persisted progress (`admin` JWT). |
| GET | `/ssks/embeddings/jobs/{job_id}` | Get status and progress for a specific generation job (`admin` JWT). |
| GET | `/ssks/embeddings/skills/failures` | List paginated `FAILED` skill records with sanitized errors and `X-Total-Count` (`admin` JWT). |
| GET | `/ssks/embeddings/skills/status` | List explicit skill embedding sync states (`PENDING`, `STALE`, `READY`, `FAILED`, `NOT_REQUIRED`; `admin` JWT). |
| GET | `/ssks/embeddings/skills` | List stored 384-dim skill embeddings (`admin` JWT). |
| GET | `/ssks/embeddings/skills/{skill_id}` | Get embeddings for a skill (`admin` JWT). |
| PUT | `/ssks/embeddings/skills/{skill_id}` | Upsert a 384-dim skill embedding and mark sync state `READY` (`admin` JWT). |
| DELETE | `/ssks/embeddings/skills/{skill_id}` | Delete embeddings and reset sync state to `PENDING` (`admin` JWT). |

## 5. Knowledge Flow

The intended flow between components is:

1. C01 and C02 submit skill or role names for normalization (`POST /ssks/normalize/*`).
2. SSKS returns canonical matches, verified-alias matches, fuzzy suggestions, or unmatched results.
3. Unknown entities are submitted as candidates (`POST /ssks/candidates/entities`) with suggested domain IDs and reviewed cleanly by admins.
4. C03 reads active SSKS tables/embeddings directly from PostgreSQL and proposes candidate relationships via `POST /ssks/candidates/relationships` using `X-Internal-Service-Key`.
5. HR/Admin reviewers approve positive relationships (requiring evidence and cycle checks) or record `ASSESSED` (`NO_RELATION` / `INSUFFICIENT_EVIDENCE`) outcomes.

## 6. Current Implementation and Authentication

The current implementation includes core entity endpoints, historical merge-mapping lookups, normalization, candidate entity/relationship workflows, ontology governance, domain associations, and embedding synchronization tracking.

### Authentication, Human RBAC, and Internal Service Auth

SSKS verifies human callers via `Authorization: Bearer <jwt>` (signed with `JWT_SECRET`, resolving missing `role` claims via `AUTH_URL/me`) using the authoritative Auth roles:

- `user`: Read published canonical knowledge, read verified aliases/relationships, read merge mappings, and call skill/role normalization.
- `hr`: All `user` permissions, plus view unverified aliases/relationships, submit and review candidate relationships, and submit candidate entities.
- `admin`: Full SSKS management permissions (canonical CRUD/retire, alias/relationship CRUD & verification, merge-as-alias, quarantine, domain associations, embeddings).

#### Internal Service-to-Service Authentication (C01, C02 & C03)

Automated internal services authenticate without impersonating human HR/Admin accounts by sending a dedicated shared credential header:

- **Header:** `X-Internal-Service-Key: <key>`
- **Environment variable:** `INTERNAL_SERVICE_KEY` (or `SSKS_INTERNAL_SERVICE_KEY`), minimum 32 characters. Fails closed (`503` if unconfigured, `401` if invalid).
- **Permitted endpoints (least privilege):**
  - `POST /ssks/normalize/skills` and `POST /ssks/normalize/roles`
  - `POST /ssks/candidates/entities` and batch/read status lookups
  - `POST /ssks/candidates/relationships` (C03 automated discovery submission; always lands `PENDING`)
  - `GET /ssks/roles/`, `GET /ssks/roles/{role_id}`, `GET /ssks/roles/merge-mappings`, and `GET /ssks/skills/merge-mappings`
- **Denied:** Candidate review, merge-as-alias, quarantine, canonical CRUD/retire, alias verification, embeddings mutations, and all administrative operations.

Example request from C01/C02:

```http
POST /ssks/normalize/skills HTTP/1.1
Host: shared-skill-knowledge:8005
X-Internal-Service-Key: <SSKS_INTERNAL_SERVICE_KEY>
Content-Type: application/json

{"items": ["Python", "PostgreSQL"]}
```

Important boundaries:

- **Authorization Model:** Health (`GET /ssks/health`) is public. All other endpoints require a valid Bearer JWT or a valid `X-Internal-Service-Key` on permitted service routes.
- **Test Suite Environment:** The unit/API suite runs on SQLite + aiosqlite for fast, isolated verification; PostgreSQL-specific concurrency and schema checks require `SSKS_PG_TEST_URL` pointing to the disposable test branch's `/skillaro` database (with `DB_SCHEMA=ssks`, never `/neondb` or production). Authoritative seeds live in `seed/ssks_neon_import/` and schema/data migrations in `migrations/`. See [docs/SSKS_NEON_DEPLOYMENT_RUNBOOK.md](docs/SSKS_NEON_DEPLOYMENT_RUNBOOK.md) for PgBouncer (`-pooler`), backup, and rollback procedures.

## 7. Planned Improvements

### Authentication and permissions

Integrate the shared authentication service and enforce role-based permissions. For example, administrators could manage canonical knowledge, while designated reviewers could review candidate entities and relationships.

### Canonical entity lifecycle management

Add controlled update and delete operations for skills and roles, including safeguards for records referenced by aliases, relationships, external IDs, and consuming components.

### Alias review and provenance

Extend candidate review so an administrator can decide whether a submission should become a new canonical entity or an alias of an existing entity. Track the source, verification status, and review decision for each alias.

### Stronger relationship review

Allow reviewers to edit proposed relationship details, manage supporting evidence and sources, and efficiently submit or review multiple relationship proposals. Preserve the distinction between proposed and verified relationships.

### Improved source management

Support traceable provenance using taxonomy identifiers, source URLs, documents, or other evidence. Where appropriate, allow multiple relationships to be submitted with their respective sources.

### Optional LLM assistance

Investigate LLM-assisted relationship suggestions. Suggestions should be reviewed by an authorized person before becoming verified knowledge.

### Readiness Engine cache synchronization

Implement and test a daily or weekly cache refresh schedule in C03, using snapshot version validation to detect when its cached knowledge is outdated.

## 8. Setup and Testing

The service can be run locally using the Python dependencies in `requirements.txt` and Uvicorn:

```bash
cd services/shared-skill-knowledge
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload
```

Open `http://localhost:8005/ssks/docs` to explore the API interactively.

Run the automated tests from the service directory:

```bash
pytest
```

The tests cover core APIs, normalization, taxonomy/seed invariants, candidate review, relationship governance, domain associations, embedding status tracking, and remediation quality gates. SQLite results must not be treated as proof of PostgreSQL concurrency without running `SSKS_PG_TEST_URL` (`/skillaro`, `DB_SCHEMA=ssks`) tests.

## 9. Key Takeaway

**SSKS is the authoritative knowledge layer of Skillaro.** It centralizes canonical skills and roles, historical merge mappings, normalization, directional acyclic relationships, candidate review, and embedding sync state.