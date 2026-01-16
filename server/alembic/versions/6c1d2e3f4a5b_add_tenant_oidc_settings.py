"""add tenant oidc settings

Revision ID: 6c1d2e3f4a5b
Revises: 5b6c7d8e9f01
Create Date: 2025-03-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "6c1d2e3f4a5b"
down_revision: str | None = "5b6c7d8e9f01"
branch_labels: str | None = None
depends_on: str | None = None

JSON_COL = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    created_at_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")

    op.create_table(
        "tenant_oidc_settings",
        sa.Column("tenant_id", UUID_COL, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("issuer_url", sa.Text(), nullable=True),
        sa.Column("client_id", sa.Text(), nullable=True),
        sa.Column("client_secret_enc", sa.Text(), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("email_claim", sa.String(length=128), nullable=True),
        sa.Column("name_claim", sa.String(length=128), nullable=True),
        sa.Column("groups_claim", sa.String(length=128), nullable=True),
        sa.Column(
            "allowed_domains",
            JSON_COL,
            nullable=False,
            server_default="[]",
        ),
        sa.Column(
            "required_groups",
            JSON_COL,
            nullable=False,
            server_default="[]",
        ),
        sa.Column(
            "role_mappings",
            JSON_COL,
            nullable=False,
            server_default="{}",
        ),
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
        sa.Column("updated_by", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id"),
    )

    op.create_index(
        "ix_tenant_oidc_settings_tenant_id",
        "tenant_oidc_settings",
        ["tenant_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_tenant_oidc_settings_tenant_id", table_name="tenant_oidc_settings")
    op.drop_table("tenant_oidc_settings")
