"""add policy invalidation tracking to devices

Revision ID: a7b8c9d0e1f2
Revises: 9a3b1c4d5e6f
Create Date: 2025-01-25
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a7b8c9d0e1f2"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
        try:
            return any(col.get("name") == column for col in inspector.get_columns(table))
        except Exception:
            return False

    if _has_column(insp, "devices", "policy_invalidated_at"):
        return

    op.add_column(
        "devices",
        sa.Column("policy_invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index("ix_devices_policy_invalidated_at", "devices", ["policy_invalidated_at"])


def downgrade() -> None:
    op.drop_index("ix_devices_policy_invalidated_at", table_name="devices")
    op.drop_column("devices", "policy_invalidated_at")
