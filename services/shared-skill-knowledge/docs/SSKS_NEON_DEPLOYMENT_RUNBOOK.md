# SSKS Neon PostgreSQL Deployment, Migration & Rollback Runbook

**Service:** Shared Skill Knowledge Service (`services/shared-skill-knowledge`)
**Target Database:** `skillaro` (schema `ssks`)
**Migrations Covered:** `007_ssks_schema_hardening_and_merge_history.sql`, `008_ssks_catalogue_remediation.sql`

---

## 1. Environment & Connection Configuration

- **Production owner DSN:** `NEON_OWNER_URL` targeting the `/skillaro` database (never run remediation migrations against `/neondb`).
- **Disposable test branch DSN:** `SSKS_PG_TEST_URL` in `infrastructure/.env` **must** point to the `/skillaro` database on the disposable test branch (for example `postgresql://...ep-falling-wildflower-bi7jxcil-pooler.../skillaro?sslmode=require&channel_binding=require`), not `/neondb`.
- **PgBouncer (`-pooler`) compatibility:**
  - Neon pooled endpoints drop startup `options`/`server_settings={"search_path": ...}` parameters on checkout (`SHOW search_path` remains `'"$user", public'`).
  - Both `007` and `008` (and their `_down.sql` scripts) begin every transaction with `SET LOCAL search_path TO ssks, public;` so execution works identically across direct and `-pooler` endpoints.
  - Application runtime connections use `app.db.session.create_configured_async_engine`, which normalizes `postgresql://...?sslmode=require&channel_binding=require` for `asyncpg` and enforces `search_path` on both connection startup and transaction begin.

---

## 2. Pre-Migration Backup & Neon PITR Checkpoint (Mandatory)

Always establish an external recovery point **before** executing `007` or `008` on production Neon:

1. **Create a Neon restore checkpoint / branch (instant PITR):**
   - Record the exact UTC timestamp immediately before migration (`SELECT now();`).
   - In Neon Console (or `neonctl branches create`), capture a pre-migration branch/snapshot from `main` (e.g., `pre-ssks-007-008-backup-<YYYYMMDD>`).
2. **Take a logical `pg_dump` backup of schema `ssks` (direct owner URL):**

   ```bash
   pg_dump "$NEON_OWNER_URL" --schema=ssks --format=custom --file=ssks_pre007_backup.dump
   ```

3. **Verify zero active blocking connections and confirm target database identity:**

   ```sql
   SELECT current_database(), current_user, version();
   -- Must return: current_database = 'skillaro'
   ```

---

## 3. Forward Execution Sequence

Run migrations inside single transactions as `neondb_owner` (`NEON_OWNER_URL` or verified `SSKS_PG_TEST_URL`):

1. **Apply Migration `007`:**
   - Adds `seq_skill_id` / `seq_role_id`, status/type CHECK constraints, `role_merge_mappings`, `skill_merge_mappings`, `skill_embedding_status`, candidate quarantine columns, unique alias/external-ID constraints, `assessment_outcome`, `reviewed_by` UUID conversion, and FK cascade alignment.
2. **Apply Migration `008`:**
   - First captures an idempotent pre-008 logical snapshot in `ssks_backup.pre008_*` (`IF NOT EXISTS`), so original pre-008 state is preserved even if `008` is re-run.
   - Applies Decisions 1–9 (`DOM-AGR` description, `RL-000095` retirement, Postman quarantine, role/skill deduplication & merge mappings, cleaned aliases with provenance, `0` domainless active skills, verified relationships with evidence/reviewer, sequence advancement).
3. **Regenerate ACTIVE skill embeddings:**

   ```bash
   python services/shared-skill-knowledge/scripts/migration/generate_skill_embeddings.py \
     --apply --confirm-database skillaro
   ```

   - Against disposable Neon test DB: pass `--dsn-env SSKS_PG_TEST_URL --confirm-database skillaro`.
   - The script processes **only** `status = 'ACTIVE'` canonical skills and leaves `RETIRED` skills in `skill_embedding_status.sync_status = 'NOT_REQUIRED'`.

---

## 4. Rollback & Recovery Procedures

### A. Lossless SQL Rollback of `008` (when `ssks_backup.pre008_*` exists)

`migrations/008_ssks_catalogue_remediation_down.sql` restores all pre-008 rows and sequence values from `ssks_backup.pre008_*`, removes `008` additions (`SK-001887..SK-001907`, merge mappings, post-008 embeddings), and drops `ssks_backup`.

- If `ssks_backup.pre008_*` is missing (for example on an environment where an earlier version of `008` ran without snapshot capture), `008_down.sql` **fails intentionally with an explicit exception** rather than leaving partial state.

### B. SQL Rollback of `007`

`migrations/007_ssks_schema_hardening_and_merge_history_down.sql` sets `SET LOCAL search_path TO ssks, public;` and drops the `007` schema objects cleanly (requires no `'ASSESSED'` rows in `candidate_skill_relationships` prior to restoring the narrower `review_status` CHECK constraint).

### C. Neon Branch / PITR Recovery (Authoritative Production Fallback)

If rollback is required after SQL backup cleanup or schema-wide issues:

1. Pause application traffic / workers writing to `ssks`.
2. In Neon, restore `main` from the pre-migration PITR timestamp or promote the pre-migration backup branch created in Section 2 (`neon branches restore` / Neon Console **Restore branch**).
3. Re-verify `ssks` table counts and `current_database() = 'skillaro'`.

*(Logical fallback from `pg_dump` if needed: `pg_restore "$NEON_OWNER_URL" --clean --if-exists --schema=ssks ssks_pre007_backup.dump`.)*
