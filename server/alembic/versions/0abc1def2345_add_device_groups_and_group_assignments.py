"""add device groups and group policy assignments

Revision ID: 0abc1def2345
Revises: 6d1a2b3c4d5e
Create Date: 2025-12-31

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0abc1def2345"
down_revision: str | None = "6d1a2b3c4d5e"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    UUID_COL = sa.UUID().with_variant(sa.String(length=36), "sqlite")

    if not insp.has_table("device_groups"):
        op.create_table(
            "device_groups",
            sa.Column("id", UUID_COL, nullable=False),
            sa.Column("tenant_id", UUID_COL, nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("tenant_id", "name", name="uq_device_groups_tenant_name"),
        )
        op.create_index("ix_device_groups_tenant_id", "device_groups", ["tenant_id"], unique=False)
        op.create_index(
            "ix_device_groups_tenant_id_active",
            "device_groups",
            ["tenant_id", "is_active"],
            unique=False,
        )

    if not insp.has_table("device_group_memberships"):
        op.create_table(
            "device_group_memberships",
            sa.Column("id", UUID_COL, nullable=False),
            sa.Column("tenant_id", UUID_COL, nullable=False),
            sa.Column("group_id", UUID_COL, nullable=False),
            sa.Column("device_id", UUID_COL, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["group_id"], ["device_groups.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "group_id", "device_id", name="uq_device_group_memberships_group_device"
            ),
        )
        op.create_index(
            "ix_device_group_memberships_tenant_id",
            "device_group_memberships",
            ["tenant_id"],
            unique=False,
        )
        op.create_index(
            "ix_device_group_memberships_tenant_device",
            "device_group_memberships",
            ["tenant_id", "device_id"],
            unique=False,
        )
        op.create_index(
            "ix_device_group_memberships_tenant_group",
            "device_group_memberships",
            ["tenant_id", "group_id"],
            unique=False,
        )

    op.create_table(
        "policy_group_assignments",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("tenant_id", UUID_COL, nullable=False),
        sa.Column("group_id", UUID_COL, nullable=False),
        sa.Column("policy_id", UUID_COL, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["device_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "group_id", "policy_id", name="uq_policy_group_assignments_group_policy"
        ),
    )
    op.create_index(
        "ix_policy_group_assignments_tenant_id",
        "policy_group_assignments",
        ["tenant_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_policy_group_assignments_tenant_id",
        table_name="policy_group_assignments",
    )
    op.drop_table("policy_group_assignments")

    op.drop_index(
        "ix_device_group_memberships_tenant_id",
        table_name="device_group_memberships",
    )
    op.drop_table("device_group_memberships")

    op.drop_index("ix_device_groups_tenant_id_active", table_name="device_groups")
    op.drop_index("ix_device_groups_tenant_id", table_name="device_groups")
    op.drop_table("device_groups")
