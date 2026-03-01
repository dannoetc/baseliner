"""add agent releases and rollout tables

Revision ID: f9a0b1c2d3e4
Revises: e8f1a2b3c4d5
Create Date: 2026-02-28
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f9a0b1c2d3e4"
down_revision: Union[str, Sequence[str], None] = "e8f1a2b3c4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1
                    FROM pg_type t
                    JOIN pg_enum e ON t.oid = e.enumtypid
                    WHERE t.typname = 'devicecommandtype'
                      AND e.enumlabel = 'agent_update'
                ) THEN
                    ALTER TYPE devicecommandtype ADD VALUE 'agent_update';
                END IF;
            END $$;
            """
        )

    op.create_table(
        "agent_releases",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("tenant_id", sa.CHAR(length=36), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("artifact_storage_key", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("installer_kind", sa.String(length=64), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "version", name="uq_agent_releases_tenant_version"),
    )
    op.create_index(
        "ix_agent_releases_tenant_active",
        "agent_releases",
        ["tenant_id", "active"],
        unique=False,
    )
    op.create_index(
        "ix_agent_releases_tenant_channel",
        "agent_releases",
        ["tenant_id", "channel"],
        unique=False,
    )

    op.create_table(
        "agent_release_rollouts",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("tenant_id", sa.CHAR(length=36), nullable=False),
        sa.Column("release_id", sa.CHAR(length=36), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("strategy_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("current_wave", sa.Integer(), nullable=False),
        sa.Column("next_wave_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pause_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(["release_id"], ["agent_releases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_release_rollouts_release_created",
        "agent_release_rollouts",
        ["release_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_agent_release_rollouts_tenant_status",
        "agent_release_rollouts",
        ["tenant_id", "status"],
        unique=False,
    )

    op.create_table(
        "agent_release_rollout_targets",
        sa.Column("id", sa.CHAR(length=36), nullable=False),
        sa.Column("tenant_id", sa.CHAR(length=36), nullable=False),
        sa.Column("rollout_id", sa.CHAR(length=36), nullable=False),
        sa.Column("device_id", sa.CHAR(length=36), nullable=False),
        sa.Column("wave", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("command_id", sa.CHAR(length=36), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["command_id"], ["device_commands.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["rollout_id"], ["agent_release_rollouts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "rollout_id",
            "device_id",
            name="uq_agent_release_rollout_targets_rollout_device",
        ),
    )
    op.create_index(
        "ix_agent_release_rollout_targets_device_rollout",
        "agent_release_rollout_targets",
        ["device_id", "rollout_id"],
        unique=False,
    )
    op.create_index(
        "ix_agent_release_rollout_targets_rollout_wave",
        "agent_release_rollout_targets",
        ["rollout_id", "wave"],
        unique=False,
    )
    op.create_index(
        "ix_agent_release_rollout_targets_rollout_wave_status",
        "agent_release_rollout_targets",
        ["rollout_id", "wave", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_release_rollout_targets_rollout_wave_status",
        table_name="agent_release_rollout_targets",
    )
    op.drop_index(
        "ix_agent_release_rollout_targets_rollout_wave",
        table_name="agent_release_rollout_targets",
    )
    op.drop_index(
        "ix_agent_release_rollout_targets_device_rollout",
        table_name="agent_release_rollout_targets",
    )
    op.drop_table("agent_release_rollout_targets")
    op.drop_index(
        "ix_agent_release_rollouts_tenant_status", table_name="agent_release_rollouts"
    )
    op.drop_index(
        "ix_agent_release_rollouts_release_created", table_name="agent_release_rollouts"
    )
    op.drop_table("agent_release_rollouts")
    op.drop_index("ix_agent_releases_tenant_channel", table_name="agent_releases")
    op.drop_index("ix_agent_releases_tenant_active", table_name="agent_releases")
    op.drop_table("agent_releases")
    # PostgreSQL enum value downgrade intentionally no-op.

