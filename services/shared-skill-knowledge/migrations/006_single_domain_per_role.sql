-- Migration 006: Single-domain-per-role architecture
-- Replaces the many-to-many role_domains table with a nullable roles.domain_id foreign key.
-- Fails safely if any role currently has more than one domain in role_domains.

BEGIN;

-- 1. Add nullable domain_id FK column and index on roles
ALTER TABLE roles
    ADD COLUMN IF NOT EXISTS domain_id VARCHAR(50) REFERENCES domains(domain_id);

CREATE INDEX IF NOT EXISTS ix_roles_domain_id ON roles (domain_id);

-- 2. Verify no role has multiple domain associations before migrating
DO $$
DECLARE
    ambiguous_count INTEGER;
    ambiguous_roles TEXT;
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_name = 'role_domains'
          AND table_schema = current_schema()
    ) THEN
        SELECT COUNT(*), STRING_AGG(role_id, ', ' ORDER BY role_id)
        INTO ambiguous_count, ambiguous_roles
        FROM (
            SELECT role_id
            FROM role_domains
            GROUP BY role_id
            HAVING COUNT(*) > 1
        ) multi;

        IF ambiguous_count > 0 THEN
            RAISE EXCEPTION
                'Migration aborted: % role(s) have multiple domain associations in role_domains (%). Resolve ambiguity before migrating.',
                ambiguous_count, ambiguous_roles;
        END IF;

        -- 3. Migrate existing single-domain associations onto roles.domain_id
        UPDATE roles r
        SET domain_id = rd.domain_id
        FROM role_domains rd
        WHERE rd.role_id = r.role_id;
    END IF;
END $$;

-- 4. Drop obsolete role_domains join table
DROP TABLE IF EXISTS role_domains;

COMMIT;
