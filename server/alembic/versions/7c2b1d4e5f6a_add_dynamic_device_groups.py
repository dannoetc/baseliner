"""add dynamic device group fields

Revision ID: 7c2b1d4e5f6a
Revises: 6c1d2e3f4a5b
Create Date: 2025-03-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "7c2b1d4e5f6a"
down_revision = "6c1d2e3f4a5b"
branch_labels = None
depends_on = None


_DEF_JSON = sa.text("'{}'")
_JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    if is_postgres:
        sa.Enum(
            "static",
            "dynamic",
            name="devicegroupmembershipmode",
        ).create(bind, checkfirst=True)
    op.add_column(
        "device_groups",
        sa.Column(
            "membership_mode",
            sa.Enum("static", "dynamic", name="devicegroupmembershipmode"),
            nullable=False,
            server_default="static",
        ),
    )
    op.add_column("device_groups", sa.Column("expression_ast", _JSON_TYPE, nullable=True))
    op.add_column(
        "device_groups",
        sa.Column("expression_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "device_groups",
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("device_groups", sa.Column("owner", sa.Text(), nullable=True))
    op.add_column(
        "device_groups",
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
    )

    op.add_column(
        "device_group_memberships",
        sa.Column("matched", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "device_group_memberships",
        sa.Column("matched_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "device_group_memberships",
        sa.Column("reason", _JSON_TYPE, nullable=True),
    )
    op.add_column(
        "device_group_memberships",
        sa.Column("group_expression_version", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_device_group_memberships_group_matched",
        "device_group_memberships",
        ["group_id", "matched"],
        unique=False,
    )

    op.add_column(
        "devices",
        sa.Column("device_attributes", _JSON_TYPE, nullable=False, server_default=_DEF_JSON),
    )
    if is_postgres:
        op.create_index(
            "ix_devices_device_attributes",
            "devices",
            ["device_attributes"],
            unique=False,
            postgresql_using="gin",
        )
    else:
        op.create_index(
            "ix_devices_device_attributes",
            "devices",
            ["device_attributes"],
            unique=False,
        )

    created_at_default = sa.text("now()") if is_postgres else sa.text("CURRENT_TIMESTAMP")
    op.create_table(
        "device_group_field_index",
        sa.Column("group_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("field_path", sa.Text(), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["group_id"], ["device_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("group_id", "field_path"),
    )
    op.create_index(
        "ix_device_group_field_index_field_path",
        "device_group_field_index",
        ["field_path"],
        unique=False,
    )

    op.execute("UPDATE device_group_memberships SET matched = true WHERE matched IS NULL")


def downgrade() -> None:
    op.drop_index("ix_device_group_field_index_field_path", table_name="device_group_field_index")
    op.drop_table("device_group_field_index")

    op.drop_index("ix_devices_device_attributes", table_name="devices")
    op.drop_column("devices", "device_attributes")

    op.drop_index(
        "ix_device_group_memberships_group_matched", table_name="device_group_memberships"
    )
    op.drop_column("device_group_memberships", "group_expression_version")
    op.drop_column("device_group_memberships", "reason")
    op.drop_column("device_group_memberships", "matched_at")
    op.drop_column("device_group_memberships", "matched")

    op.drop_column("device_groups", "priority")
    op.drop_column("device_groups", "owner")
    op.drop_column("device_groups", "last_evaluated_at")
    op.drop_column("device_groups", "expression_version")
    op.drop_column("device_groups", "expression_ast")
    op.drop_column("device_groups", "membership_mode")
    op.execute("DROP TYPE IF EXISTS devicegroupmembershipmode")
