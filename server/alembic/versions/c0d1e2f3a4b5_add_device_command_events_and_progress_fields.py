"""add device command events and progress metadata

Revision ID: c0d1e2f3a4b5
Revises: f9a0b1c2d3e4
Create Date: 2026-03-05
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c0d1e2f3a4b5"
down_revision: Union[str, Sequence[str], None] = "f9a0b1c2d3e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    uuid_type = sa.UUID().with_variant(sa.String(36), "sqlite")

    op.add_column(
        "device_commands",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "device_commands",
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "device_commands",
        sa.Column("last_progress_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "device_commands",
        sa.Column("last_progress_message", sa.Text(), nullable=True),
    )

    op.create_table(
        "device_command_events",
        sa.Column("id", uuid_type, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("command_id", uuid_type, nullable=False),
        sa.Column("device_id", uuid_type, nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(length=32), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["command_id"], ["device_commands.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_device_command_events_tenant_command_sequence",
        "device_command_events",
        ["tenant_id", "command_id", "sequence"],
        unique=False,
    )
    op.create_index(
        "ix_device_command_events_tenant_command_created",
        "device_command_events",
        ["tenant_id", "command_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_device_command_events_tenant_command_created",
        table_name="device_command_events",
    )
    op.drop_index(
        "ix_device_command_events_tenant_command_sequence",
        table_name="device_command_events",
    )
    op.drop_table("device_command_events")

    op.drop_column("device_commands", "last_progress_message")
    op.drop_column("device_commands", "last_progress_at")
    op.drop_column("device_commands", "finished_at")
    op.drop_column("device_commands", "started_at")
