"""add device command queue

Revision ID: 6d1a2b3c4d5e
Revises: f301e0450253
Create Date: 2025-12-29

Portability notes:
- Use UUID string variants for SQLite.
- Use CURRENT_TIMESTAMP for defaults on SQLite; now() on Postgres.
- Use portable JSON with Postgres JSONB variant.
- Use CHECK-constrained string enums (native_enum=False) to avoid Postgres ENUM type DDL
  issues during retries/partial migrations.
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


def _uuid_col() -> sa.TypeEngine:
    # SQLAlchemy's UUID works on Postgres; use string storage on SQLite.
    return sa.UUID().with_variant(sa.String(36), "sqlite")


def _json_col() -> sa.TypeEngine:
    # Portable JSON with a JSONB variant for Postgres.
    return sa.JSON().with_variant(
        postgresql.JSONB(astext_type=sa.Text()),
        "postgresql",
    )


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    uuid_col = _uuid_col()
    json_col = _json_col()

    ts_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")
    status_default = sa.text("'pending'")

    # Use non-native enums everywhere (VARCHAR + CHECK) to avoid CREATE TYPE collisions
    # on Postgres if migrations are retried after partial failure.
    type_enum = sa.Enum(
        "trigger_run",
        "one_off",
        name="devicecommandtype",
        native_enum=False,
    )
    status_enum = sa.Enum(
        "pending",
        "leased",
        "succeeded",
        "failed",
        "canceled",
        "expired",
        name="devicecommandstatus",
        native_enum=False,
    )

    op.create_table(
        "device_commands",
        sa.Column("id", uuid_col, nullable=False),
        sa.Column("tenant_id", uuid_col, nullable=False),
        sa.Column("device_id", uuid_col, nullable=False),
        sa.Column("type", type_enum, nullable=False),
        sa.Column("payload", json_col, nullable=False),
        sa.Column("status", status_enum, nullable=False, server_default=status_default),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=ts_default
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("leased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("leased_by_device_id", uuid_col, nullable=True),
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
    op.create_index("ix_device_commands_lease_expires_at", "device_commands", ["lease_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_device_commands_lease_expires_at", table_name="device_commands")
    op.drop_index("ix_device_commands_expires_at", table_name="device_commands")
    op.drop_index("ix_device_commands_status", table_name="device_commands")
    op.drop_index("ix_device_commands_device_id", table_name="device_commands")
    op.drop_index("ix_device_commands_tenant_id", table_name="device_commands")
    op.drop_table("device_commands")

    # With native_enum=False, constraints are dropped with the table on most backends.
