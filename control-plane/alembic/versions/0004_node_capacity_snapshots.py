"""add node capacity snapshots table

Revision ID: 0004_node_capacity_snapshots
Revises: 0003_add_filter_indexes
Create Date: 2026-02-17 23:15:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_node_capacity_snapshots"
down_revision = "0003_add_filter_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cp_node_capacity_snapshots",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("node_id", sa.String(length=64), nullable=False),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
        sa.Column("cpu_allocatable_millicores", sa.Integer(), nullable=False),
        sa.Column("cpu_used_millicores", sa.Integer(), nullable=False),
        sa.Column("memory_allocatable_mb", sa.Integer(), nullable=False),
        sa.Column("memory_used_mb", sa.Integer(), nullable=False),
        sa.Column("disk_allocatable_gb", sa.Integer(), nullable=False),
        sa.Column("disk_used_gb", sa.Integer(), nullable=False),
        sa.Column("instance_count", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_cp_node_capacity_snapshots_node_id", "cp_node_capacity_snapshots", ["node_id"]
    )
    op.create_index(
        "ix_cp_node_capacity_snapshots_timestamp", "cp_node_capacity_snapshots", ["timestamp"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_cp_node_capacity_snapshots_timestamp", table_name="cp_node_capacity_snapshots"
    )
    op.drop_index("ix_cp_node_capacity_snapshots_node_id", table_name="cp_node_capacity_snapshots")
    op.drop_table("cp_node_capacity_snapshots")
