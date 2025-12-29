"""merge heads for readyz

Revision ID: 11c2d3e4f5a6
Revises: 10b3c5d7e9fa
Create Date: 2025-12-29
"""

# revision identifiers, used by Alembic.
revision: str = "11c2d3e4f5a6"
down_revision: str | None = "10b3c5d7e9fa"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """No-op: merge/anchor revision for a single-head history."""
    pass


def downgrade() -> None:
    """No-op."""
    pass
