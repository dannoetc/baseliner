"""add incident center persistence tables

Revision ID: a9b8c7d6e5f4
Revises: f6b7c8d9e0f1
Create Date: 2026-02-27 22:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9b8c7d6e5f4"
down_revision: Union[str, Sequence[str], None] = "f6b7c8d9e0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "incident_records",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("incident_key", sa.String(length=255), nullable=False),
        sa.Column("incident_type", sa.String(length=64), nullable=False),
        sa.Column("incident_class", sa.String(length=64), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("priority_score", sa.Integer(), nullable=False),
        sa.Column("confidence_score", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("entity_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "incident_key", name="uq_incident_records_tenant_key"),
    )
    op.create_index(
        "ix_incident_records_tenant_state",
        "incident_records",
        ["tenant_id", "state"],
    )
    op.create_index(
        "ix_incident_records_tenant_severity",
        "incident_records",
        ["tenant_id", "severity"],
    )
    op.create_index(
        "ix_incident_records_tenant_priority_last_seen",
        "incident_records",
        ["tenant_id", "priority_score", "last_seen_at"],
    )
    op.create_index(
        "ix_incident_records_tenant_class_last_seen",
        "incident_records",
        ["tenant_id", "incident_class", "last_seen_at"],
    )

    op.create_table(
        "incident_actions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("incident_id", sa.UUID(), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.String(length=255), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("playbook_run_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incident_records.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["playbook_run_id"], ["remediation_playbook_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_incident_actions_tenant_incident_created",
        "incident_actions",
        ["tenant_id", "incident_id", "created_at"],
    )
    op.create_index(
        "ix_incident_actions_tenant_action_created",
        "incident_actions",
        ["tenant_id", "action_type", "created_at"],
    )

    op.create_table(
        "incident_action_queue",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("incident_id", sa.UUID(), nullable=True),
        sa.Column("playbook_run_id", sa.UUID(), nullable=True),
        sa.Column("queue_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("risk_level", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("assignee", sa.String(length=255), nullable=True),
        sa.Column("requested_by", sa.String(length=255), nullable=True),
        sa.Column("decided_by", sa.String(length=255), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incident_records.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["playbook_run_id"], ["remediation_playbook_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_incident_action_queue_tenant_status",
        "incident_action_queue",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_incident_action_queue_tenant_type_status",
        "incident_action_queue",
        ["tenant_id", "queue_type", "status"],
    )
    op.create_index(
        "ix_incident_action_queue_tenant_updated",
        "incident_action_queue",
        ["tenant_id", "updated_at"],
    )

    op.create_table(
        "remediation_bindings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("trigger_type", sa.String(length=64), nullable=False),
        sa.Column("trigger_value", sa.String(length=255), nullable=False),
        sa.Column("remediation_playbook_id", sa.UUID(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("conditions_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["remediation_playbook_id"], ["remediation_playbooks.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "trigger_type",
            "trigger_value",
            "remediation_playbook_id",
            name="uq_remediation_bindings_tenant_trigger_playbook",
        ),
    )
    op.create_index(
        "ix_remediation_bindings_tenant_trigger",
        "remediation_bindings",
        ["tenant_id", "trigger_type", "trigger_value"],
    )
    op.create_index(
        "ix_remediation_bindings_tenant_enabled",
        "remediation_bindings",
        ["tenant_id", "enabled"],
    )


def downgrade() -> None:
    op.drop_index("ix_remediation_bindings_tenant_enabled", table_name="remediation_bindings")
    op.drop_index("ix_remediation_bindings_tenant_trigger", table_name="remediation_bindings")
    op.drop_table("remediation_bindings")

    op.drop_index("ix_incident_action_queue_tenant_updated", table_name="incident_action_queue")
    op.drop_index("ix_incident_action_queue_tenant_type_status", table_name="incident_action_queue")
    op.drop_index("ix_incident_action_queue_tenant_status", table_name="incident_action_queue")
    op.drop_table("incident_action_queue")

    op.drop_index("ix_incident_actions_tenant_action_created", table_name="incident_actions")
    op.drop_index("ix_incident_actions_tenant_incident_created", table_name="incident_actions")
    op.drop_table("incident_actions")

    op.drop_index("ix_incident_records_tenant_class_last_seen", table_name="incident_records")
    op.drop_index("ix_incident_records_tenant_priority_last_seen", table_name="incident_records")
    op.drop_index("ix_incident_records_tenant_severity", table_name="incident_records")
    op.drop_index("ix_incident_records_tenant_state", table_name="incident_records")
    op.drop_table("incident_records")
