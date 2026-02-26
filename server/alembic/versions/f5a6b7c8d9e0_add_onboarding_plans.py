"""add onboarding plans for staged tenant rollout workflows

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-02-26 22:05:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "f5a6b7c8d9e0"
down_revision = "e4f5a6b7c8d9"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "onboarding_plans",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default=sa.text("'audit'")),
        sa.Column(
            "rollout_strategy",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'canary'"),
        ),
        sa.Column("policy_ids", _json_col(), nullable=False),
        sa.Column("target_group_ids", _json_col(), nullable=False),
        sa.Column("canary_group_ids", _json_col(), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_onboarding_plans_tenant_name"),
    )
    op.create_index(
        "ix_onboarding_plans_tenant_id", "onboarding_plans", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_onboarding_plans_tenant_created",
        "onboarding_plans",
        ["tenant_id", "created_at"],
        unique=False,
    )

    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column("onboarding_plans", "mode", server_default=None)
        op.alter_column("onboarding_plans", "rollout_strategy", server_default=None)
        op.alter_column("onboarding_plans", "paused", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_onboarding_plans_tenant_created", table_name="onboarding_plans")
    op.drop_index("ix_onboarding_plans_tenant_id", table_name="onboarding_plans")
    op.drop_table("onboarding_plans")
