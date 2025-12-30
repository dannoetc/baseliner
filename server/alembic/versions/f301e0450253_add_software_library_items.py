"""add software library items

Revision ID: f301e0450253
Revises: d765c46c0c61
Create Date: 2025-12-29

SQLite compatibility notes:
- Use UUID string variants.
- Use CURRENT_TIMESTAMP for defaults.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f301e0450253"
down_revision: str | None = "d765c46c0c61"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    ts_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")
    if dialect == "postgresql":
        # Use explicit PostgreSQL ENUM types but avoid implicit CREATE TYPE during table creation.
        scope_enum = postgresql.ENUM(
            "global", "tenant", name="softwarelibraryscope", create_type=False
        )
        source_enum = postgresql.ENUM(
            "winget", "powershell", name="softwaresourcetype", create_type=False
        )
        scope_enum.create(bind, checkfirst=True)
        source_enum.create(bind, checkfirst=True)
    else:
        scope_enum = sa.Enum("global", "tenant", name="softwarelibraryscope")
        source_enum = sa.Enum("winget", "powershell", name="softwaresourcetype")

    op.create_table(
        "software_library_items",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("scope", scope_enum, nullable=False, server_default="tenant"),
        sa.Column("tenant_id", UUID_COL, nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("publisher", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("source_type", source_enum, nullable=False),
        sa.Column("winget_id", sa.String(length=255), nullable=True),
        sa.Column("winget_source", sa.String(length=64), nullable=True),
        sa.Column("winget_version", sa.String(length=64), nullable=True),
        sa.Column("ps_script", sa.Text(), nullable=True),
        sa.Column("ps_uninstall_script", sa.Text(), nullable=True),
        sa.Column("detect_script", sa.Text(), nullable=True),
        sa.Column("install_timeout_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=ts_default,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=ts_default,
        ),
        sa.Column(
            "created_by_actor_type",
            sa.String(length=32),
            nullable=False,
            server_default="system",
        ),
        sa.Column(
            "created_by_actor_id",
            sa.String(length=64),
            nullable=False,
            server_default="system",
        ),
        sa.Column("last_validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_validation_error", sa.Text(), nullable=True),
        sa.Column(
            "active",
            sa.Boolean(),
            nullable=False,
            server_default=(sa.text("1") if dialect == "sqlite" else sa.text("true")),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL))",
            name="ck_software_library_items_scope_tenant",
        ),
        sa.CheckConstraint(
            "((source_type = 'winget' AND winget_id IS NOT NULL AND ps_script IS NULL AND winget_source IS NOT NULL) "
            "OR (source_type = 'powershell' AND ps_script IS NOT NULL AND winget_id IS NULL))",
            name="ck_software_library_items_source_required",
        ),
    )

    op.create_index(
        "ix_software_library_items_scope",
        "software_library_items",
        ["scope"],
        unique=False,
    )
    op.create_index(
        "ix_software_library_items_tenant_id",
        "software_library_items",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_software_library_items_source_type",
        "software_library_items",
        ["source_type"],
        unique=False,
    )
    op.create_index(
        "ix_software_library_items_name",
        "software_library_items",
        ["name"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_index("ix_software_library_items_name", table_name="software_library_items")
    op.drop_index("ix_software_library_items_source_type", table_name="software_library_items")
    op.drop_index("ix_software_library_items_tenant_id", table_name="software_library_items")
    op.drop_index("ix_software_library_items_scope", table_name="software_library_items")
    op.drop_table("software_library_items")
    if dialect == "postgresql":
        scope_enum = postgresql.ENUM(
            "global", "tenant", name="softwarelibraryscope", create_type=False
        )
        source_enum = postgresql.ENUM(
            "winget", "powershell", name="softwaresourcetype", create_type=False
        )
        source_enum.drop(bind, checkfirst=True)
        scope_enum.drop(bind, checkfirst=True)
