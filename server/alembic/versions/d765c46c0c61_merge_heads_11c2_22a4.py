"""merge heads 11c2 + 22a4

Revision ID: d765c46c0c61
Revises: 11c2d3e4f5a6, 22a4b6c8d0ea
Create Date: 2025-12-29
"""

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "d765c46c0c61"
down_revision: Union[str, Sequence[str], None] = (
    "11c2d3e4f5a6",
    "22a4b6c8d0ea",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No-op merge to enforce a single Alembic head."""


def downgrade() -> None:
    """No-op."""
