"""add feed sync state and feed channels

Revision ID: ab12cd34ef56
Revises: 3c4d5e6f7a8b
Create Date: 2025-02-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "ab12cd34ef56"
down_revision = "3c4d5e6f7a8b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    feed_channel_enum = sa.Enum("stable", "beta", name="feedchannel")
    feed_channel_enum.create(op.get_bind(), checkfirst=True)

    op.add_column(
        "script_library_versions",
        sa.Column("feed_channel", feed_channel_enum, nullable=False, server_default="stable"),
    )
    op.add_column(
        "software_library_versions",
        sa.Column("feed_channel", feed_channel_enum, nullable=False, server_default="stable"),
    )

    op.create_table(
        "feed_sync_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_applied_revision", sa.String(length=128), nullable=True),
        sa.Column("last_applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("channel", sa.String(length=16), nullable=False, server_default="stable"),
        sa.Column("frozen", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_table("feed_sync_state")
    op.drop_column("software_library_versions", "feed_channel")
    op.drop_column("script_library_versions", "feed_channel")

    feed_channel_enum = sa.Enum("stable", "beta", name="feedchannel")
    feed_channel_enum.drop(op.get_bind(), checkfirst=True)
