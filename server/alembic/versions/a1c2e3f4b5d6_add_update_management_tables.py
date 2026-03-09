"""add update management tables

Revision ID: a1c2e3f4b5d6
Revises: 9e41e25906a8
Create Date: 2026-03-09 00:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "a1c2e3f4b5d6"
down_revision = "9e41e25906a8"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "update_approvals",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("scope_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("sources_json", _json_col(), nullable=False),
        sa.Column("windows_classifications_json", _json_col(), nullable=False),
        sa.Column("reboot_policy", sa.String(length=32), nullable=False),
        sa.Column("approval_required", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "scope_type",
            "scope_id",
            name="uq_update_approvals_tenant_scope",
        ),
    )
    op.create_index(
        "ix_update_approvals_tenant_id", "update_approvals", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_update_approvals_tenant_status",
        "update_approvals",
        ["tenant_id", "status"],
        unique=False,
    )

    op.create_table(
        "device_update_offers",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("device_id", sa.UUID(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("update_key", sa.String(length=256), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("classification", sa.String(length=64), nullable=True),
        sa.Column("kb_ids_json", _json_col(), nullable=False),
        sa.Column("current_version", sa.String(length=128), nullable=True),
        sa.Column("available_version", sa.String(length=128), nullable=True),
        sa.Column("reboot_required", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("raw", _json_col(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "device_id",
            "source",
            "update_key",
            name="uq_device_update_offers_tenant_device_source_key",
        ),
    )
    op.create_index(
        "ix_device_update_offers_tenant_id", "device_update_offers", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_device_update_offers_tenant_device",
        "device_update_offers",
        ["tenant_id", "device_id"],
        unique=False,
    )
    op.create_index(
        "ix_device_update_offers_tenant_source",
        "device_update_offers",
        ["tenant_id", "source"],
        unique=False,
    )
    op.create_index(
        "ix_device_update_offers_tenant_status",
        "device_update_offers",
        ["tenant_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_device_update_offers_tenant_status", table_name="device_update_offers")
    op.drop_index("ix_device_update_offers_tenant_source", table_name="device_update_offers")
    op.drop_index("ix_device_update_offers_tenant_device", table_name="device_update_offers")
    op.drop_index("ix_device_update_offers_tenant_id", table_name="device_update_offers")
    op.drop_table("device_update_offers")

    op.drop_index("ix_update_approvals_tenant_status", table_name="update_approvals")
    op.drop_index("ix_update_approvals_tenant_id", table_name="update_approvals")
    op.drop_table("update_approvals")
