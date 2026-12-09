-- Rollback for Migration 006: Restore role_domains many-to-many table from roles.domain_id

BEGIN;

CREATE TABLE IF NOT EXISTS role_domains (
    role_id VARCHAR(50) NOT NULL REFERENCES roles(role_id) ON DELETE CASCADE,
    domain_id VARCHAR(50) NOT NULL REFERENCES domains(domain_id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, domain_id)
);

INSERT INTO role_domains (role_id, domain_id)
SELECT role_id, domain_id
FROM roles
WHERE domain_id IS NOT NULL
ON CONFLICT DO NOTHING;

DROP INDEX IF EXISTS ix_roles_domain_id;
ALTER TABLE roles DROP COLUMN IF EXISTS domain_id;

COMMIT;
