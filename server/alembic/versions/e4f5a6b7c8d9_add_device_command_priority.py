"""add priority to device commands

Revision ID: e4f5a6b7c8d9
Revises: c1d2e3f4a5b6
Create Date: 2026-02-25
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4f5a6b7c8d9"
down_revision: Union[str, Sequence[str], None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "device_commands",
        sa.Column("priority", sa.Integer(), nullable=False, server_default=sa.text("100")),
    )
    op.create_index(
        "ix_device_commands_status_priority_created",
        "device_commands",
        ["status", "priority", "created_at"],
        unique=False,
    )
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column("device_commands", "priority", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_device_commands_status_priority_created", table_name="device_commands")
    op.drop_column("device_commands", "priority")
