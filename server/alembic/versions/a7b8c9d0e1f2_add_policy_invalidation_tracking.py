"""add policy invalidation tracking to devices

Revision ID: a7b8c9d0e1f2
Revises: 9a3b1c4d5e6f
Create Date: 2025-01-25
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "a7b8c9d0e1f2"
down_revision = "9a3b1c4d5e6f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_column("devices", "policy_invalidated_at"):
        return

    op.add_column(
        "devices",
        sa.Column("policy_invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(
        "ix_devices_policy_invalidated_at", "devices", ["policy_invalidated_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_devices_policy_invalidated_at", table_name="devices")
    op.drop_column("devices", "policy_invalidated_at")
