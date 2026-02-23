"""add tenant integration sync runs, assets, and findings

Revision ID: f1a2b3c4d5e6
Revises: e7f8a9b0c1d2
Create Date: 2026-02-24 00:05:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "f1a2b3c4d5e6"
down_revision = "e7f8a9b0c1d2"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tenant_integration_sync_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("sync_type", sa.String(length=64), nullable=False),
        sa.Column("trigger", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("stats", _json_col(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("requested_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["tenant_integration_connections.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tenant_integration_sync_runs_tenant_created",
        "tenant_integration_sync_runs",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_sync_runs_tenant_status",
        "tenant_integration_sync_runs",
        ["tenant_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_sync_runs_connection_created",
        "tenant_integration_sync_runs",
        ["connection_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "tenant_integration_assets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("asset_type", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=256), nullable=False),
        sa.Column("display_name", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column("raw", _json_col(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["tenant_integration_connections.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            "asset_type",
            "external_id",
            name="uq_tenant_integration_assets_tenant_provider_type_external",
        ),
    )
    op.create_index(
        "ix_tenant_integration_assets_tenant_provider",
        "tenant_integration_assets",
        ["tenant_id", "provider"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_assets_tenant_provider_type",
        "tenant_integration_assets",
        ["tenant_id", "provider", "asset_type"],
        unique=False,
    )

    op.create_table(
        "tenant_integration_findings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("finding_key", sa.String(length=256), nullable=False),
        sa.Column("control_id", sa.String(length=128), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("asset_external_id", sa.String(length=256), nullable=True),
        sa.Column("evidence", _json_col(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["tenant_integration_connections.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            "finding_key",
            name="uq_tenant_integration_findings_tenant_provider_key",
        ),
    )
    op.create_index(
        "ix_tenant_integration_findings_tenant_provider",
        "tenant_integration_findings",
        ["tenant_id", "provider"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_findings_tenant_provider_status",
        "tenant_integration_findings",
        ["tenant_id", "provider", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_integration_findings_tenant_provider_status",
        table_name="tenant_integration_findings",
    )
    op.drop_index(
        "ix_tenant_integration_findings_tenant_provider",
        table_name="tenant_integration_findings",
    )
    op.drop_table("tenant_integration_findings")

    op.drop_index(
        "ix_tenant_integration_assets_tenant_provider_type",
        table_name="tenant_integration_assets",
    )
    op.drop_index(
        "ix_tenant_integration_assets_tenant_provider",
        table_name="tenant_integration_assets",
    )
    op.drop_table("tenant_integration_assets")

    op.drop_index(
        "ix_tenant_integration_sync_runs_connection_created",
        table_name="tenant_integration_sync_runs",
    )
    op.drop_index(
        "ix_tenant_integration_sync_runs_tenant_status",
        table_name="tenant_integration_sync_runs",
    )
    op.drop_index(
        "ix_tenant_integration_sync_runs_tenant_created",
        table_name="tenant_integration_sync_runs",
    )
    op.drop_table("tenant_integration_sync_runs")
