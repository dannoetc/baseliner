"""add integration sync run lease + scheduling fields

Revision ID: a4b5c6d7e8f9
Revises: f1a2b3c4d5e6
Create Date: 2026-02-24 03:05:00.000000
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a4b5c6d7e8f9"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.add_column(
        "tenant_integration_sync_runs",
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "tenant_integration_sync_runs",
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.add_column(
        "tenant_integration_sync_runs",
        sa.Column("lease_owner", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "tenant_integration_sync_runs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_tenant_integration_sync_runs_tenant_available",
        "tenant_integration_sync_runs",
        ["tenant_id", "available_at"],
        unique=False,
    )
    # SQLite cannot DROP COLUMN defaults via ALTER COLUMN syntax.
    if dialect != "sqlite":
        op.alter_column("tenant_integration_sync_runs", "attempt", server_default=None)
        op.alter_column("tenant_integration_sync_runs", "available_at", server_default=None)


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_integration_sync_runs_tenant_available",
        table_name="tenant_integration_sync_runs",
    )
    op.drop_column("tenant_integration_sync_runs", "lease_expires_at")
    op.drop_column("tenant_integration_sync_runs", "lease_owner")
    op.drop_column("tenant_integration_sync_runs", "available_at")
    op.drop_column("tenant_integration_sync_runs", "attempt")
