"""add bulk enroll secret

Revision ID: 4a6b7c8d9e0f
Revises: 2a4b5c6d7e8f
Create Date: 2025-03-11
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4a6b7c8d9e0f"
down_revision: Union[str, None] = "2a4b5c6d7e8f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("enroll_tokens", sa.Column("bulk_secret", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("enroll_tokens", "bulk_secret")
