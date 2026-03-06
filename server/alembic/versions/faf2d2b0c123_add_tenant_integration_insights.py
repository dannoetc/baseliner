"""add tenant integration insights

Revision ID: faf2d2b0c123
Revises: d2e3f4a5b6c7
Create Date: 2026-03-06 21:35:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "faf2d2b0c123"
down_revision = "d2e3f4a5b6c7"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "tenant_integration_insights",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("connection_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("insight_key", sa.String(length=256), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("priority_score", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("affected_asset_count", sa.Integer(), nullable=False),
        sa.Column("affected_finding_count", sa.Integer(), nullable=False),
        sa.Column("software_vendor", sa.String(length=128), nullable=True),
        sa.Column("software_name", sa.String(length=256), nullable=True),
        sa.Column("software_version", sa.String(length=128), nullable=True),
        sa.Column("recommended_version", sa.String(length=128), nullable=True),
        sa.Column("recommended_action_type", sa.String(length=64), nullable=True),
        sa.Column("recommended_action_payload", _json_col(), nullable=False),
        sa.Column("evidence", _json_col(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["tenant_integration_connections.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "provider",
            "insight_key",
            name="uq_tenant_integration_insights_tenant_provider_key",
        ),
    )
    op.create_index(
        "ix_tenant_integration_insights_tenant_provider",
        "tenant_integration_insights",
        ["tenant_id", "provider"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_insights_tenant_provider_status",
        "tenant_integration_insights",
        ["tenant_id", "provider", "status"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_integration_insights_tenant_provider_priority",
        "tenant_integration_insights",
        ["tenant_id", "provider", "priority_score"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_integration_insights_tenant_provider_priority",
        table_name="tenant_integration_insights",
    )
    op.drop_index(
        "ix_tenant_integration_insights_tenant_provider_status",
        table_name="tenant_integration_insights",
    )
    op.drop_index(
        "ix_tenant_integration_insights_tenant_provider",
        table_name="tenant_integration_insights",
    )
    op.drop_table("tenant_integration_insights")
