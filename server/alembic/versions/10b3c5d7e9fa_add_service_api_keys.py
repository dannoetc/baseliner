"""add service api keys table

Revision ID: 10b3c5d7e9fa
Revises: fe3c1d2e4f5a
Create Date: 2025-01-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

JSON_COL = sa.JSON().with_variant(
    postgresql.JSONB(astext_type=sa.Text()),
    "postgresql",
)

# revision identifiers, used by Alembic.
revision: str = "10b3c5d7e9fa"
down_revision: Union[str, None] = "fe3c1d2e4f5a"
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "service_api_keys",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("prefix", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=255), nullable=False),
        sa.Column("scopes", JSON_COL, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_actor_type", sa.String(length=32), nullable=False),
        sa.Column("created_by_actor_id", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "prefix", name="uq_service_api_keys_tenant_prefix"),
    )
    op.create_index(
        "ix_service_api_keys_tenant_id", "service_api_keys", ["tenant_id"], unique=False
    )
    op.create_index("ix_service_api_keys_prefix", "service_api_keys", ["prefix"], unique=False)
    op.create_index(
        "ix_service_api_keys_revoked_at", "service_api_keys", ["revoked_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_service_api_keys_revoked_at", table_name="service_api_keys")
    op.drop_index("ix_service_api_keys_prefix", table_name="service_api_keys")
    op.drop_index("ix_service_api_keys_tenant_id", table_name="service_api_keys")
    op.drop_table("service_api_keys")
