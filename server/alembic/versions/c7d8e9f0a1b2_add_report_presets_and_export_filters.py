"""add report presets and export filters payload

Revision ID: c7d8e9f0a1b2
Revises: b1c2d3e4f5a6
Create Date: 2026-02-28 22:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "c7d8e9f0a1b2"
down_revision = "b1c2d3e4f5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evidence_exports",
        sa.Column(
            "filters_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )

    op.create_table(
        "report_presets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("report_slug", sa.String(length=64), nullable=False),
        sa.Column("filters_json", sa.JSON(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", sa.String(length=128), nullable=False),
        sa.Column("updated_by", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_report_presets_tenant_name"),
    )
    op.create_index(
        "ix_report_presets_tenant_slug",
        "report_presets",
        ["tenant_id", "report_slug"],
    )
    op.create_index(
        "ix_report_presets_tenant_default",
        "report_presets",
        ["tenant_id", "is_default"],
    )


def downgrade() -> None:
    op.drop_index("ix_report_presets_tenant_default", table_name="report_presets")
    op.drop_index("ix_report_presets_tenant_slug", table_name="report_presets")
    op.drop_table("report_presets")
    op.drop_column("evidence_exports", "filters_json")
