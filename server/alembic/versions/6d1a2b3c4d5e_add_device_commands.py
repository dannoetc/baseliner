"""add device command queue

Revision ID: 6d1a2b3c4d5e
Revises: f301e0450253
Create Date: 2025-12-29

SQLite compatibility notes:
- Use UUID string variants.
- Use CURRENT_TIMESTAMP for defaults.
- Use portable JSON with postgres JSONB variant.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "6d1a2b3c4d5e"
down_revision: str | None = "f301e0450253"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    ts_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")

    JSON_COL = sa.JSON().with_variant(
        postgresql.JSONB(astext_type=sa.Text()),
        "postgresql",
    )

    # Postgres named ENUM types are global schema objects.
    # If a previous deploy partially ran migrations, these types may already exist.
    # Use create_type=False to prevent SQLAlchemy from re-creating them implicitly
    # during table creation (which would raise DuplicateObject).
    if dialect == "postgresql":
        type_enum = postgresql.ENUM(
            "trigger_run",
            "one_off",
            name="devicecommandtype",
            create_type=False,
        )
        status_enum = postgresql.ENUM(
            "pending",
            "leased",
            "succeeded",
            "failed",
            "canceled",
            "expired",
            name="devicecommandstatus",
            create_type=False,
        )
        type_enum.create(bind, checkfirst=True)
        status_enum.create(bind, checkfirst=True)
    else:
        type_enum = sa.Enum("trigger_run", "one_off", name="devicecommandtype")
        status_enum = sa.Enum(
            "pending",
            "leased",
            "succeeded",
            "failed",
            "canceled",
            "expired",
            name="devicecommandstatus",
        )

    op.create_table(
        "device_commands",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("tenant_id", UUID_COL, nullable=False),
        sa.Column("device_id", UUID_COL, nullable=False),
        sa.Column("type", type_enum, nullable=False),
        sa.Column("payload", JSON_COL, nullable=False),
        sa.Column("status", status_enum, nullable=False, server_default="pending"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=ts_default,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("leased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("leased_by_device_id", UUID_COL, nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
    )

    op.create_index("ix_device_commands_tenant_id", "device_commands", ["tenant_id"])
    op.create_index("ix_device_commands_device_id", "device_commands", ["device_id"])
    op.create_index("ix_device_commands_status", "device_commands", ["status"])
    op.create_index("ix_device_commands_expires_at", "device_commands", ["expires_at"])
    op.create_index(
        "ix_device_commands_lease_expires_at",
        "device_commands",
        ["lease_expires_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_index("ix_device_commands_lease_expires_at", table_name="device_commands")
    op.drop_index("ix_device_commands_expires_at", table_name="device_commands")
    op.drop_index("ix_device_commands_status", table_name="device_commands")
    op.drop_index("ix_device_commands_device_id", table_name="device_commands")
    op.drop_index("ix_device_commands_tenant_id", table_name="device_commands")
    op.drop_table("device_commands")

    if dialect == "postgresql":
        status_enum = postgresql.ENUM(
            "pending",
            "leased",
            "succeeded",
            "failed",
            "canceled",
            "expired",
            name="devicecommandstatus",
            create_type=False,
        )
        type_enum = postgresql.ENUM(
            "trigger_run",
            "one_off",
            name="devicecommandtype",
            create_type=False,
        )

        status_enum.drop(bind, checkfirst=True)
        type_enum.drop(bind, checkfirst=True)
