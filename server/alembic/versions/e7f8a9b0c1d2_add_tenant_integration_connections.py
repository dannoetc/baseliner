"""add tenant integration connections for per-instance integration setup

Revision ID: e7f8a9b0c1d2
Revises: d1e2f3a4b5c6
Create Date: 2026-02-23 21:40:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "e7f8a9b0c1d2"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tenant_integration_connections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("config", _json_col(), nullable=False),
        sa.Column("secrets_enc", _json_col(), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=32), nullable=True),
        sa.Column("last_sync_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            name="uq_tenant_integration_connections_tenant_provider",
        ),
    )
    op.create_index(
        "ix_tenant_integration_connections_tenant_id",
        "tenant_integration_connections",
        ["tenant_id"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_connections_tenant_provider",
        "tenant_integration_connections",
        ["tenant_id", "provider"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_integration_connections_tenant_provider",
        table_name="tenant_integration_connections",
    )
    op.drop_index(
        "ix_tenant_integration_connections_tenant_id",
        table_name="tenant_integration_connections",
    )
    op.drop_table("tenant_integration_connections")
