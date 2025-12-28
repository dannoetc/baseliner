"""add admin key revoked_at

Revision ID: 1b2c3d4e5f6a
Revises: 0f3f5d9b8d1a
Create Date: 2025-01-01 00:00:00
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1b2c3d4e5f6a"
down_revision: Union[str, None] = "0f3f5d9b8d1a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("admin_keys", sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_admin_keys_revoked_at", "admin_keys", ["revoked_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_admin_keys_revoked_at", table_name="admin_keys")
    op.drop_column("admin_keys", "revoked_at")
