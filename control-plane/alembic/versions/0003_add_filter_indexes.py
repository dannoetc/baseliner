"""add indexes for common control-plane filters

Revision ID: 0003_add_filter_indexes
Revises: 0002_constraints_and_job_steps
Create Date: 2026-02-17 22:35:00
"""

from __future__ import annotations

from alembic import op

revision = "0003_add_filter_indexes"
down_revision = "0002_constraints_and_job_steps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_cp_instances_channel", "cp_instances", ["channel"])
    op.create_index("ix_cp_instances_sync_status", "cp_instances", ["sync_status"])
    op.create_index("ix_cp_feed_revisions_channel", "cp_feed_revisions", ["channel"])
    op.create_index("ix_cp_activity_channel", "cp_activity", ["channel"])
    op.create_index("ix_cp_activity_instance_id", "cp_activity", ["instance_id"])
    op.create_index("ix_cp_activity_timestamp", "cp_activity", ["timestamp"])
    op.create_index("ix_cp_audit_events_instance_id", "cp_audit_events", ["instance_id"])
    op.create_index("ix_cp_audit_events_timestamp", "cp_audit_events", ["timestamp"])
    op.create_index("ix_cp_instance_placements_node_id", "cp_instance_placements", ["node_id"])


def downgrade() -> None:
    op.drop_index("ix_cp_instance_placements_node_id", table_name="cp_instance_placements")
    op.drop_index("ix_cp_audit_events_timestamp", table_name="cp_audit_events")
    op.drop_index("ix_cp_audit_events_instance_id", table_name="cp_audit_events")
    op.drop_index("ix_cp_activity_timestamp", table_name="cp_activity")
    op.drop_index("ix_cp_activity_instance_id", table_name="cp_activity")
    op.drop_index("ix_cp_activity_channel", table_name="cp_activity")
    op.drop_index("ix_cp_feed_revisions_channel", table_name="cp_feed_revisions")
    op.drop_index("ix_cp_instances_sync_status", table_name="cp_instances")
    op.drop_index("ix_cp_instances_channel", table_name="cp_instances")
