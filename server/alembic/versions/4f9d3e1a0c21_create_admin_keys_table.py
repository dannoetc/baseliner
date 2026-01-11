"""Create admin_keys table

Revision ID: 4f9d3e1a0c21
Revises: 2c7b6c4f2ad1
Create Date: 2025-12-24

SQLite compatibility notes:
- SQLite does not support a native UUID type name; use a string variant.
- SQLite does not have `now()`; use CURRENT_TIMESTAMP.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "4f9d3e1a0c21"
down_revision = "2c7b6c4f2ad1"
branch_labels = None
depends_on = None


def _postgres_create_enum_if_missing(bind):
    """
    Create the adminscope enum type in Postgres if it does not already exist.
    Use native SQL with DO/EXCEPTION to be robust across Postgres versions.
    """
    bind.execute(
        sa.text(
            r"""
DO $$
BEGIN
  -- Try to create the enum type if it doesn't exist. If it already exists, ignore the error.
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'adminscope') THEN
    CREATE TYPE adminscope AS ENUM ('superadmin', 'tenant_admin');
  END IF;
END$$;
"""
        )
    )


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")

    created_at_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")

    if dialect == "postgresql":
        # Ensure the enum exists (guarded).
        _postgres_create_enum_if_missing(bind)

        # Create the admin_keys table using a raw CREATE TABLE statement that references the adminscope enum.
        # This avoids relying on SQLAlchemy's Enum DDL hooks (which can attempt to create the enum again).
        # Use safe column definitions and add constraints / indexes after.
        op.execute(
            sa.text(
                """
CREATE TABLE IF NOT EXISTS admin_keys (
  id UUID NOT NULL PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
  key_hash VARCHAR(255) NOT NULL,
  scope adminscope NOT NULL DEFAULT 'tenant_admin',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  note TEXT NULL,
  CONSTRAINT uq_admin_keys_tenant_id_key_hash UNIQUE (tenant_id, key_hash)
);
"""
            )
        )

        # Create index on tenant_id
        op.execute(
            sa.text("CREATE INDEX IF NOT EXISTS ix_admin_keys_tenant_id ON admin_keys (tenant_id);")
        )

    else:
        # SQLite: use SQLAlchemy helpers (Enum renders as a CHECK constraint).
        adminscope = sa.Enum("superadmin", "tenant_admin", name="adminscope")
        op.create_table(
            "admin_keys",
            sa.Column("id", UUID_COL, nullable=False),
            sa.Column("tenant_id", UUID_COL, nullable=False),
            sa.Column("key_hash", sa.String(length=255), nullable=False),
            sa.Column("scope", adminscope, nullable=False, server_default="tenant_admin"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=created_at_default,
            ),
            sa.Column("note", sa.Text(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.UniqueConstraint("tenant_id", "key_hash", name="uq_admin_keys_tenant_id_key_hash"),
        )

        op.create_index("ix_admin_keys_tenant_id", "admin_keys", ["tenant_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # Drop index and table
    try:
        op.drop_index("ix_admin_keys_tenant_id", table_name="admin_keys")
    except Exception:
        pass
    try:
        op.drop_table("admin_keys")
    except Exception:
        pass

    if dialect == "postgresql":
        # Drop enum only if it exists. Keep checkfirst-like semantics via guarded SQL.
        bind.execute(
            sa.text(
                r"""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_type WHERE typname = 'adminscope') THEN
    -- Only drop if there are no dependencies (will error if used by other objects).
    BEGIN
      DROP TYPE adminscope;
    EXCEPTION WHEN others THEN
      -- If drop fails due to dependencies, ignore to avoid breaking downgrade in complex states.
      RAISE NOTICE 'Could not drop adminscope type due to dependencies, skipping.';
    END;
  END IF;
END$$;
"""
            )
        )
