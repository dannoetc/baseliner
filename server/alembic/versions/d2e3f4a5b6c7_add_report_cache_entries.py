"""add report cache entries

Revision ID: d2e3f4a5b6c7
Revises: c0d1e2f3a4b5
Create Date: 2026-03-06
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d2e3f4a5b6c7"
down_revision: Union[str, Sequence[str], None] = "c0d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    uuid_type = sa.UUID().with_variant(sa.String(36), "sqlite")
    created_at_default = (
        sa.text("CURRENT_TIMESTAMP") if bind.dialect.name == "sqlite" else sa.text("now()")
    )

    op.create_table(
        "report_cache_entries",
        sa.Column("id", uuid_type, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("report_family", sa.String(length=64), nullable=False),
        sa.Column("report_key", sa.String(length=255), nullable=False),
        sa.Column("filters_json", sa.JSON(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("data_as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "report_key", name="uq_report_cache_entries_tenant_key"),
    )
    op.create_index(
        "ix_report_cache_entries_tenant_family",
        "report_cache_entries",
        ["tenant_id", "report_family"],
        unique=False,
    )
    op.create_index(
        "ix_report_cache_entries_tenant_expires",
        "report_cache_entries",
        ["tenant_id", "expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_report_cache_entries_tenant_expires", table_name="report_cache_entries")
    op.drop_index("ix_report_cache_entries_tenant_family", table_name="report_cache_entries")
    op.drop_table("report_cache_entries")
