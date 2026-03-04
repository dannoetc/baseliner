"""add integration-managed fields for device groups

Revision ID: e8f1a2b3c4d5
Revises: c7d8e9f0a1b2
Create Date: 2026-02-28 23:05:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "e8f1a2b3c4d5"
down_revision = "c7d8e9f0a1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "device_groups",
        sa.Column(
            "integration_managed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "device_groups",
        sa.Column("integration_provider", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "device_groups",
        sa.Column("integration_external_id", sa.String(length=256), nullable=True),
    )
    op.add_column(
        "device_groups",
        sa.Column("integration_last_synced_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "device_groups",
        sa.Column(
            "integration_metadata",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.create_index(
            "uq_device_groups_tenant_integration_external",
            "device_groups",
            ["tenant_id", "integration_provider", "integration_external_id"],
            unique=True,
        )
    else:
        op.create_unique_constraint(
            "uq_device_groups_tenant_integration_external",
            "device_groups",
            ["tenant_id", "integration_provider", "integration_external_id"],
        )
    op.create_index(
        "ix_device_groups_tenant_integration_managed_provider",
        "device_groups",
        ["tenant_id", "integration_managed", "integration_provider"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_device_groups_tenant_integration_managed_provider", table_name="device_groups"
    )
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.drop_index("uq_device_groups_tenant_integration_external", table_name="device_groups")
    else:
        op.drop_constraint(
            "uq_device_groups_tenant_integration_external",
            "device_groups",
            type_="unique",
        )
    op.drop_column("device_groups", "integration_metadata")
    op.drop_column("device_groups", "integration_last_synced_at")
    op.drop_column("device_groups", "integration_external_id")
    op.drop_column("device_groups", "integration_provider")
    op.drop_column("device_groups", "integration_managed")
