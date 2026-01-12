"""merge enroll token bulk fields with existing head

Revision ID: 2a4b5c6d7e8f
Revises: 9c2a1b4d5e6f, b9e8c7d6f5a4
Create Date: 2025-03-11
"""

from __future__ import annotations

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "2a4b5c6d7e8f"
down_revision: Union[str, tuple[str, str], None] = ("9c2a1b4d5e6f", "b9e8c7d6f5a4")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
