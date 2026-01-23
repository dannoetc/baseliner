"""add dynamic group indexes

Revision ID: 9a3b1c4d5e6f
Revises: 7c2b1d4e5f6a
Create Date: 2026-01-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "9a3b1c4d5e6f"
down_revision = "7c2b1d4e5f6a"
branch_labels = None
depends_on = None


def _has_table(insp: sa.Inspector, table: str) -> bool:
    try:
        return insp.has_table(table)
    except Exception:
        return False


def _has_index(insp: sa.Inspector, table: str, name: str) -> bool:
    try:
        return any(ix.get("name") == name for ix in insp.get_indexes(table))
    except Exception:
        return False


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if _has_table(insp, "device_groups"):
        if not _has_index(insp, "device_groups", "ix_device_groups_tenant_id"):
            op.create_index(
                "ix_device_groups_tenant_id",
                "device_groups",
                ["tenant_id"],
                unique=False,
            )

    if _has_table(insp, "device_group_memberships"):
        if not _has_index(
            insp, "device_group_memberships", "ix_device_group_memberships_tenant_id"
        ):
            op.create_index(
                "ix_device_group_memberships_tenant_id",
                "device_group_memberships",
                ["tenant_id"],
                unique=False,
            )
        if not _has_index(
            insp, "device_group_memberships", "ix_device_group_memberships_device_id"
        ):
            op.create_index(
                "ix_device_group_memberships_device_id",
                "device_group_memberships",
                ["device_id"],
                unique=False,
            )
        if not _has_index(
            insp,
            "device_group_memberships",
            "ix_device_group_memberships_group_matched",
        ):
            op.create_index(
                "ix_device_group_memberships_group_matched",
                "device_group_memberships",
                ["group_id", "matched"],
                unique=False,
            )

    if _has_table(insp, "device_group_field_index"):
        if not _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_field_path",
        ):
            op.create_index(
                "ix_device_group_field_index_field_path",
                "device_group_field_index",
                ["field_path"],
                unique=False,
            )
        if not _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_tenant_id",
        ):
            op.create_index(
                "ix_device_group_field_index_tenant_id",
                "device_group_field_index",
                ["tenant_id"],
                unique=False,
            )
        if not _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_tenant_field_path",
        ):
            op.create_index(
                "ix_device_group_field_index_tenant_field_path",
                "device_group_field_index",
                ["tenant_id", "field_path"],
                unique=False,
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if _has_table(insp, "device_group_field_index"):
        if _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_tenant_field_path",
        ):
            op.drop_index(
                "ix_device_group_field_index_tenant_field_path",
                table_name="device_group_field_index",
            )
        if _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_tenant_id",
        ):
            op.drop_index(
                "ix_device_group_field_index_tenant_id",
                table_name="device_group_field_index",
            )
        if _has_index(
            insp,
            "device_group_field_index",
            "ix_device_group_field_index_field_path",
        ):
            op.drop_index(
                "ix_device_group_field_index_field_path",
                table_name="device_group_field_index",
            )

    if _has_table(insp, "device_group_memberships"):
        if _has_index(
            insp,
            "device_group_memberships",
            "ix_device_group_memberships_group_matched",
        ):
            op.drop_index(
                "ix_device_group_memberships_group_matched",
                table_name="device_group_memberships",
            )
        if _has_index(
            insp,
            "device_group_memberships",
            "ix_device_group_memberships_device_id",
        ):
            op.drop_index(
                "ix_device_group_memberships_device_id",
                table_name="device_group_memberships",
            )
        if _has_index(
            insp,
            "device_group_memberships",
            "ix_device_group_memberships_tenant_id",
        ):
            op.drop_index(
                "ix_device_group_memberships_tenant_id",
                table_name="device_group_memberships",
            )

    if _has_table(insp, "device_groups"):
        if _has_index(insp, "device_groups", "ix_device_groups_tenant_id"):
            op.drop_index("ix_device_groups_tenant_id", table_name="device_groups")
