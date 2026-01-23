"""DDL helpers for dynamic device group tables.

These are provided for documentation and manual bootstrapping when migrations
aren't yet wired. Production deployments should codify these in Alembic.
"""

DYNAMIC_GROUPS_DDL = """
CREATE TABLE IF NOT EXISTS dynamic_groups (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    expression_ast JSONB NOT NULL,
    owner VARCHAR(128),
    priority INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_dynamic_groups_tenant_name
    ON dynamic_groups (tenant_id, name);
CREATE INDEX IF NOT EXISTS ix_dynamic_groups_tenant_id
    ON dynamic_groups (tenant_id);

CREATE TABLE IF NOT EXISTS dynamic_group_memberships (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    group_id UUID NOT NULL REFERENCES dynamic_groups(id) ON DELETE CASCADE,
    device_id UUID NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    matched BOOLEAN NOT NULL,
    matched_at TIMESTAMPTZ,
    reason JSONB,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_dynamic_group_memberships_group_device
    ON dynamic_group_memberships (group_id, device_id);
CREATE INDEX IF NOT EXISTS ix_dynamic_group_memberships_group_matched
    ON dynamic_group_memberships (group_id, matched);
CREATE INDEX IF NOT EXISTS ix_dynamic_group_memberships_device_id
    ON dynamic_group_memberships (device_id);

CREATE TABLE IF NOT EXISTS dynamic_group_field_index (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    group_id UUID NOT NULL REFERENCES dynamic_groups(id) ON DELETE CASCADE,
    field_path TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_dynamic_group_field_index_field_path
    ON dynamic_group_field_index (field_path);
"""

DEVICE_ATTRIBUTE_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS ix_devices_device_attributes
    ON devices USING GIN (device_attributes);
"""
