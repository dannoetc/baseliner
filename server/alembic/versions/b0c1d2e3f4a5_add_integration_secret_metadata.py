"""add integration secret metadata

Revision ID: b0c1d2e3f4a5
Revises: 4a5b6c7d8e9f
Create Date: 2026-03-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b0c1d2e3f4a5"
down_revision: Union[str, Sequence[str], None] = "4a5b6c7d8e9f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_integration_connections",
        sa.Column("secret_key_source", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "tenant_integration_connections",
        sa.Column("secret_key_version", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "tenant_integration_connections",
        sa.Column("last_secret_saved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tenant_integration_connections",
        sa.Column("last_secret_saved_by", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tenant_integration_connections", "last_secret_saved_by")
    op.drop_column("tenant_integration_connections", "last_secret_saved_at")
    op.drop_column("tenant_integration_connections", "secret_key_version")
    op.drop_column("tenant_integration_connections", "secret_key_source")
