"""add expires_at to service api keys

Revision ID: 22a4b6c8d0ea
Revises: 10b3c5d7e9fa
Create Date: 2025-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "22a4b6c8d0ea"
down_revision: str | None = "10b3c5d7e9fa"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "service_api_keys",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("service_api_keys", "expires_at")
