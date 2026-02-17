"""init control-plane schema

Revision ID: 0001_init_control_plane
Revises:
Create Date: 2026-02-17 21:05:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_init_control_plane"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cp_instances",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("customer", sa.String(length=256), nullable=False),
        sa.Column("environment", sa.String(length=64), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("health", sa.String(length=32), nullable=False),
        sa.Column("last_heartbeat", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("last_revision", sa.String(length=128), nullable=False),
        sa.Column("sync_status", sa.String(length=32), nullable=False),
        sa.Column("frozen", sa.Boolean(), nullable=False),
        sa.Column("tenant_url", sa.String(length=512), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("recent_events_json", sa.JSON(), nullable=False),
        sa.Column("feed_status_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "cp_library_items",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("support_tier", sa.String(length=32), nullable=False),
        sa.Column("deprecated", sa.Boolean(), nullable=False),
        sa.Column("latest_version", sa.String(length=64), nullable=False),
        sa.Column("versions_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "cp_feed_revisions",
        sa.Column("revision", sa.String(length=128), primary_key=True),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("published_at", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.String(length=2048), nullable=False),
        sa.Column("scripts_count", sa.Integer(), nullable=False),
        sa.Column("software_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("signature", sa.String(length=256), nullable=False),
        sa.Column("download_url", sa.String(length=1024), nullable=True),
        sa.Column("scripts_json", sa.JSON(), nullable=False),
        sa.Column("software_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "cp_audit_events",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("actor", sa.String(length=256), nullable=False),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("instance_id", sa.String(length=64), nullable=True),
        sa.Column("instance_name", sa.String(length=256), nullable=True),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
    )

    op.create_table(
        "cp_users",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("email", sa.String(length=256), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("last_active", sa.String(length=64), nullable=False),
    )

    op.create_table(
        "cp_api_tokens",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
    )

    op.create_table(
        "cp_activity",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("type", sa.String(length=64), nullable=False),
        sa.Column("message", sa.String(length=512), nullable=False),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
        sa.Column("instance_id", sa.String(length=64), nullable=True),
        sa.Column("revision", sa.String(length=128), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=True),
    )

    op.create_table(
        "cp_nodes",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("address", sa.String(length=256), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("max_instances", sa.Integer(), nullable=False),
        sa.Column("current_instances", sa.Integer(), nullable=False),
        sa.Column("last_heartbeat", sa.String(length=64), nullable=False),
        sa.Column("labels_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "cp_node_events",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("node_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=512), nullable=True),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
    )

    op.create_table(
        "cp_instance_placements",
        sa.Column("instance_id", sa.String(length=64), primary_key=True),
        sa.Column("node_id", sa.String(length=64), nullable=False),
        sa.Column("assigned_at", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
    )

    op.create_table(
        "cp_provisioning_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.String(length=64), nullable=True),
        sa.Column("finished_at", sa.String(length=64), nullable=True),
        sa.Column("node_id", sa.String(length=64), nullable=True),
        sa.Column("instance_id", sa.String(length=64), nullable=True),
        sa.Column("tenant_url", sa.String(length=512), nullable=True),
        sa.Column("dry_run", sa.Boolean(), nullable=False),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("logs_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("cp_provisioning_jobs")
    op.drop_table("cp_instance_placements")
    op.drop_table("cp_node_events")
    op.drop_table("cp_nodes")
    op.drop_table("cp_activity")
    op.drop_table("cp_api_tokens")
    op.drop_table("cp_users")
    op.drop_table("cp_audit_events")
    op.drop_table("cp_feed_revisions")
    op.drop_table("cp_library_items")
    op.drop_table("cp_instances")
