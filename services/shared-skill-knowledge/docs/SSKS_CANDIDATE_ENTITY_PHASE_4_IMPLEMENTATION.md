# SSKS Candidate Entity Pipeline — Phase 4 Admin UI Implementation Guide

- **Service / App:** Skillaro Admin Portal (`frontend/`) integrating with `services/shared-skill-knowledge` (`SSKS`)
- **Branch:** `Salma-SSKS/candidate-entity-pipeline`
- **Prerequisite Backend Phases:**
  - [SSKS_CANDIDATE_ENTITY_API_CONTRACT.md](./SSKS_CANDIDATE_ENTITY_API_CONTRACT.md)
  - [SSKS_CANDIDATE_ENTITY_LIFECYCLE.md](./SSKS_CANDIDATE_ENTITY_LIFECYCLE.md)
  - [SSKS_CANDIDATE_ENTITY_PHASE_2_IMPLEMENTATION.md](./SSKS_CANDIDATE_ENTITY_PHASE_2_IMPLEMENTATION.md)
  - [SSKS_CANDIDATE_ENTITY_PHASE_3_IMPLEMENTATION.md](./SSKS_CANDIDATE_ENTITY_PHASE_3_IMPLEMENTATION.md)
- **Status:** Implemented (Frontend Queue, Filters, Provenance Detail Drawer, `APPROVE_NEW` / `MAP_EXISTING` / `REJECT` Workflows, Authenticated `/api/ssks` JWT Proxy & Tests). No backend, gateway, auth, or database files were modified.

---

## 1. Frontend Application & Architecture Inspected

- **Location:** `frontend/`
- **Framework & Stack:** Next.js `16.3.8` (App Router, Turbopack), React `19.2.8`, TypeScript `^5`, Tailwind CSS `^4`, `lucide-react` `^1.55.0`.
- **Design System:** High-density pastel/bordered admin styling defined in `frontend/src/app/globals.css` (`#FAF8F5`, `#fff9f2`, `#FFE66D`, `#d0ffa4`, `#ffbaba`, `#7df9ff`, `#edddfc`, `border-ink`, `.hard-shadow`, `.hard-shadow-sm`).
- **Authentication & Gateway Architecture:**
  - `frontend/src/lib/auth.ts` stores the user JWT in an `httpOnly` cookie named `"session"` (`SESSION_COOKIE`) and enforces `requireAdmin(...)` in server routes/layouts.
  - Because `session` is `httpOnly`, browser client components cannot read the token directly. Furthermore, `frontend/src/app/api/ssks/[...path]/` existed as an empty directory while `frontend/src/lib/ssksApi.ts` called `${API_BASE}/ssks/...` without an `Authorization` header.
  - Phase 4 fills that exact architectural gap in the frontend using a Next.js same-origin server proxy (`/api/ssks/[...path]`) and server-only SSR helpers (`ssksServer.ts`) forwarding the `session` cookie JWT through `API_GATEWAY_URL`.

---

## 2. Page & Navigation Structure

- **Integrated Tab in Existing Candidate Management Page (`/admin/candidates`):**
  - Replaced the `"Coming Soon"` badge and placeholder inside [AdminCandidatesView.tsx](../../../frontend/src/components/admin/AdminCandidatesView.tsx) (`"Entity Candidates"` tab) with live `<CandidateEntityReviewView />`.
  - Supports `?tab=entities` query selection while preserving the existing `"Relationship Candidates"` tab and `CandidateRefineModal` untouched.
- **Dedicated Candidate Entity Review Page (`/admin/candidates/entities`):**
  - Created [page.tsx](../../../frontend/src/app/admin/candidates/entities/page.tsx) (`Candidate Entity Review — Skillaro Admin`), guarded by `requireAdmin("/admin/candidates/entities")` and linked from [AdminSidebar.tsx](../../../frontend/src/components/admin/AdminSidebar.tsx) (`Candidate Reviews -> Candidate Entity Review`).
- **Combined Sidebar Badge ([layout.tsx](../../../frontend/src/app/admin/layout.tsx)):**
  - Aggregates pending relationship proposals and pending candidate entity proposals using authenticated server fetches (`ssksServer.ts`).

---

## 3. Components & Modules Created or Modified

| File | Purpose |
|---|---|
| `frontend/src/lib/ssksProxy.ts` | Testable request-forwarding helper preserving trailing slashes/query params and attaching `Authorization: Bearer <token>` (never internal service keys). |
| `frontend/src/app/api/ssks/[...path]/route.ts` | Next.js App Router proxy (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) reading the `httpOnly` `session` cookie and forwarding to `${API_GATEWAY_URL}/ssks/...`. |
| `frontend/src/lib/ssksServer.ts` | Server-only (`server-only`) SSR helpers reading `SESSION_COOKIE` for `/admin/candidates`, `/admin/candidates/entities`, and `/admin/layout.tsx`. |
| `frontend/src/lib/ssksApi.ts` | Browser `/api/ssks` routing, structured `SsksApiError` (`status`, `detail`, `errorCode`), and Phase 2/3 types & API functions. |
| `frontend/src/components/admin/candidateEntityHelpers.ts` | Form validators, payload builders (`APPROVE_NEW`, `MAP_EXISTING`, `REJECT`), normalization/status formatters, and structured HTTP error translator. |
| `frontend/src/components/admin/CandidateEntityReviewView.tsx` | Queue header (`Candidate Entity Review`), `Pending` / `Approved` / `Rejected` / `All` sections, API-backed filters, high-density table, pagination, loading/empty/error banners. |
| `frontend/src/components/admin/CandidateEntityDetailPanel.tsx` | Slide-over detail drawer showing candidate info, non-authoritative normalization context, submission provenance timeline, resolved audit summary, and three resolution actions. |
| `frontend/src/components/admin/CandidateEntityApproveNewForm.tsx` | Type-adaptive `Approve as New Canonical Entity` workflow with domain pills, explicit alias controls, optional external IDs, and confirmation step. |
| `frontend/src/components/admin/CandidateEntityMapExistingForm.tsx` | `Map to Existing Canonical Entity` workflow with bounded active same-type search (`limit=30`), explicit `create_alias=false` default, additive domains, and confirmation step. |
| `frontend/src/components/admin/CandidateEntityRejectForm.tsx` | `Reject Candidate` workflow requiring a non-empty rejection reason, provenance notice, and confirmation step. |
| `frontend/src/components/admin/AdminCandidatesView.tsx` | Replaced `Entity Candidates` `"Coming Soon"` placeholder with `CandidateEntityReviewView`. |
| `frontend/src/app/admin/candidates/page.tsx` | SSR loading with authenticated `ssksServer.ts` helpers + `?tab=entities` support. |
| `frontend/src/app/admin/candidates/entities/page.tsx` | Dedicated `/admin/candidates/entities` admin route. |
| `frontend/src/app/admin/layout.tsx` & `AdminSidebar.tsx` | Updated sidebar sub-link and SSR pending badge count with `ssksServer.ts`. |

---

## 4. API Integration Details

Browser calls in `src/lib/ssksApi.ts` resolve through `/api/ssks/...` (`frontend/src/app/api/ssks/[...path]/route.ts`), which forwards via `API_GATEWAY_URL`:
- `GET /ssks/candidates/entities` (`limit`, `offset`, `review_status`, `entity_type`, `resolution_outcome`, `source_component`, `search`, `reviewed_after`)
- `GET /ssks/candidates/entities/{candidate_entity_id}`
- `PATCH /ssks/candidates/entities/{candidate_entity_id}/review` (`APPROVE_NEW`, `MAP_EXISTING`, `REJECT`)
- `GET /ssks/skills/?limit=30&offset=0&status=ACTIVE&search=...` (lazy target lookup for `SKILL` `MAP_EXISTING`)
- `GET /ssks/roles/?limit=30&offset=0&status=ACTIVE&search=...` (lazy target lookup for `ROLE` `MAP_EXISTING`)
- `GET /ssks/domains/?status=ACTIVE` (active domain choices)
- `GET /ssks/sources?limit=100` (registered knowledge sources for optional external identifiers)

---

## 5. Candidate Queue & Detail Functionality

- **Queue Section Tabs:** Defaults to **Pending** (`review_status=PENDING`); **Approved**, **Rejected**, and **All Candidates** sections remain inspectable.
- **High-Density Table Columns:** `Submitted Name`, `Entity Type`, `Source`, `Submissions` count, `Submitted Date`, `Status`, `Resolution` (`NEW_CANONICAL`, `MAPPED_EXISTING`, `REJECTED` + canonical ID/name), and `Review`/`Inspect` action.
- **Detail Drawer:**
  - Displays all administrator-facing metadata plus the chronological `submissions` provenance array (`source_component`, `source_reference`, `submission_method`, `confidence_score`, `model_name`, `evidence_reference`, `submission_context`, `normalization_context`).
  - Explicitly labels `normalization_context` suggestions as **informational hints only (not authoritative matches)** and highlights any `retired_canonical_match` warning.
  - Displays resolved `canonical_id`, `canonical_preferred_name`/`resolved_name`, `created_alias_id`, `reviewed_by`, `reviewed_at`, and `review_note` (rejection reason) in read-only audit mode for non-pending rows without rendering any review buttons.

---

## 6. Three Resolution Workflows

1. **`APPROVE_NEW` (`Approve as New Canonical Entity`):**
   - Renders `Skill Type` (required) and `Skill Nature` (optional) **only** for `SKILL` candidates; hides skill attributes for `ROLE` candidates.
   - Pre-populates valid active domains from `proposed_domain_ids`, allows `preferred_name` & `description` overrides, explains canonical vs alias semantics, keeps `add_submitted_name_as_alias=false` by default (opt-in only when `preferred_name` differs), supports explicit extra aliases and optional `external_ids`, and shows a confirmation summary before PATCH submission.
2. **`MAP_EXISTING` (`Map to Existing Canonical Entity`):**
   - Queries only `ACTIVE` canonical entities of the matching `entity_type` (`search` + `limit=30`) without loading the full taxonomy into browser memory.
   - Defaults `create_alias = false` and omits `alias_name` unless the admin explicitly checks `"Create submitted name as a verified alias"` and enters a synonym. Supports optional additive `domain_ids` with helper text clarifying existing target domains are kept.
3. **`REJECT` (`Reject Candidate`):**
   - Requires a non-empty `review_note`, explains that provenance and history remain preserved, asks for confirmation, and disables buttons during submission to prevent duplicate PATCH calls.

---

## 7. Authentication Handling

- Client components never handle raw JWTs, never read `session` cookies, never send internal service keys (`X-Internal-Service-Key`), and never hardcode internal microservice URLs.
- All browser SSKS calls go to Next.js `/api/ssks/...` on the same origin; `ssksProxy.ts` attaches `Authorization: Bearer <jwt>` from `cookies().get("session")` and sends it to `${API_GATEWAY_URL}/ssks/...`.
- `401` displays an expired-session banner with a direct `/login?next=/admin/candidates/entities` link; `403` displays an admin-authorization-required notice; `409` displays conflict details; `422` displays validation errors; `0` / network errors show actionable gateway messages.

---

## 8. Tests, Lint, TypeScript & Build Results

1. **Phase 4 Frontend Unit & SSR Test Suite (`node --test frontend/tests/candidateEntityReview.test.mjs`):**
   - Compiles the real TypeScript/TSX modules (`ssksProxy.ts`, `ssksApi.ts`, `candidateEntityHelpers.ts`, and all 5 React admin components) via `typescript` + `react-dom/server`.
   - **Result:** **`9` passed, `0` failed** covering JWT proxy forwarding/`401`/`403`/`409`/`422`/`503`, `ssksApi` filter query params & bounded canonical search & error formatting, `APPROVE_NEW`/`MAP_EXISTING`/`REJECT` validation & payload builders, Queue table & empty state rendering, Detail panel provenance/informational hints/resolved audit mode, and `SKILL` vs `ROLE` + explicit alias form rendering.
2. **Existing Frontend Classification Script (`node frontend/scripts/test-classification.mjs`):**
   - Preserved & passing.
3. **ESLint on All 15 Phase 4 Files:**
   - **Result:** **`0` errors**, `1` pre-existing warning (`snapshotMeta` unused variable in `AdminCandidatesView.tsx`).
4. **TypeScript Check (`frontend\node_modules\.bin\tsc.cmd --noEmit`):**
   - **Result:** **`0` TypeScript errors across all Phase 4 files**. Pre-existing errors remain only in unrelated workspace files (`src/components/mock-interview/SearchSelect.tsx` missing `node_modules/react-select`, plus stale `.next/types` for `/api/interview-recordings/[id]`, `/company/interviews/[id]`, `/reset-password`).
5. **Production Build (`npm run build` in `frontend/`):**
   - Halted on two pre-existing environment/dependency conditions outside Phase 4:
     1. Missing `react-select` package in `frontend/node_modules/` (imported by pre-existing `src/components/mock-interview/SearchSelect.tsx`).
     2. Offline sandbox blocking `next/font/google` (`fonts.googleapis.com` downloads).

---

## 9. Known Limitations & Backend Dependencies

1. **Total Queue Count for Pagination:** `GET /ssks/candidates/entities` returns an array (`list[CandidateEntityOut]`) rather than a `{items, total}` envelope, so pagination uses page-size boundary detection (`rows.length === 25`) rather than total page counts.
2. **Production Build Prerequisites:** Running `npm install` inside `frontend/` (to install `react-select`) in a network-enabled environment (or configuring fonts cleanly) is required to run a full `next build`.

---

## 10. Scope Confirmations

- Confirmed **zero** modifications to `services/shared-skill-knowledge/app/`, `migrations/`, `tests/`, C01–C04, API Gateway, Auth service, infrastructure/Neon setup, or live Neon data.
- Confirmed **no** commits or pushes were performed.
