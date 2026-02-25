"""add remediation automation tables

Revision ID: b2c3d4e5f6a7
Revises: a4b5c6d7e8f9
Create Date: 2026-02-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "automation_windows",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("scope_id", sa.String(length=64), nullable=True),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_automation_windows_tenant_scope",
        "automation_windows",
        ["tenant_id", "scope_type", "scope_id"],
    )
    op.create_index(
        "ix_automation_windows_active_time",
        "automation_windows",
        ["tenant_id", "is_active", "starts_at", "ends_at"],
    )

    op.create_table(
        "automation_schedules",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("scope_id", sa.String(length=64), nullable=True),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("jitter_seconds", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_automation_schedules_tenant_enabled",
        "automation_schedules",
        ["tenant_id", "enabled"],
    )
    op.create_index(
        "ix_automation_schedules_due",
        "automation_schedules",
        ["enabled", "next_run_at"],
    )

    op.create_table(
        "remediation_playbooks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=256), nullable=False),
        sa.Column("fix_script_id", sa.UUID(), nullable=True),
        sa.Column("fix_params_json", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["fix_script_id"], ["script_library_items.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "resource_type",
            "resource_id",
            name="uq_remediation_playbooks_tenant_resource",
        ),
    )
    op.create_index(
        "ix_remediation_playbooks_tenant_enabled",
        "remediation_playbooks",
        ["tenant_id", "enabled"],
    )

    op.create_table(
        "remediation_playbook_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("playbook_id", sa.UUID(), nullable=True),
        sa.Column("device_id", sa.UUID(), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=256), nullable=False),
        sa.Column("trigger_run_id", sa.UUID(), nullable=True),
        sa.Column("trigger_reason", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("evidence_run_id", sa.UUID(), nullable=True),
        sa.Column("diagnostic_command_id", sa.UUID(), nullable=True),
        sa.Column("diagnostic_meta_json", sa.JSON(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["playbook_id"], ["remediation_playbooks.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trigger_run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["evidence_run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["diagnostic_command_id"], ["device_commands.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_remediation_playbook_runs_tenant_status",
        "remediation_playbook_runs",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_remediation_playbook_runs_tenant_resource",
        "remediation_playbook_runs",
        ["tenant_id", "device_id", "resource_type", "resource_id"],
    )
    op.create_index(
        "ix_remediation_playbook_runs_trigger_run",
        "remediation_playbook_runs",
        ["trigger_run_id"],
    )

    op.create_table(
        "remediation_playbook_steps",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("playbook_run_id", sa.UUID(), nullable=False),
        sa.Column("step_ordinal", sa.Integer(), nullable=False),
        sa.Column("step_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("command_id", sa.UUID(), nullable=True),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("error_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["playbook_run_id"],
            ["remediation_playbook_runs.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["command_id"], ["device_commands.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "playbook_run_id",
            "step_ordinal",
            name="uq_remediation_playbook_steps_run_ordinal",
        ),
    )
    op.create_index(
        "ix_remediation_playbook_steps_run_status",
        "remediation_playbook_steps",
        ["playbook_run_id", "status"],
    )
    op.create_index(
        "ix_remediation_playbook_steps_command_id",
        "remediation_playbook_steps",
        ["command_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_remediation_playbook_steps_command_id", table_name="remediation_playbook_steps"
    )
    op.drop_index(
        "ix_remediation_playbook_steps_run_status", table_name="remediation_playbook_steps"
    )
    op.drop_table("remediation_playbook_steps")

    op.drop_index(
        "ix_remediation_playbook_runs_trigger_run", table_name="remediation_playbook_runs"
    )
    op.drop_index(
        "ix_remediation_playbook_runs_tenant_resource", table_name="remediation_playbook_runs"
    )
    op.drop_index(
        "ix_remediation_playbook_runs_tenant_status", table_name="remediation_playbook_runs"
    )
    op.drop_table("remediation_playbook_runs")

    op.drop_index("ix_remediation_playbooks_tenant_enabled", table_name="remediation_playbooks")
    op.drop_table("remediation_playbooks")

    op.drop_index("ix_automation_schedules_due", table_name="automation_schedules")
    op.drop_index("ix_automation_schedules_tenant_enabled", table_name="automation_schedules")
    op.drop_table("automation_schedules")

    op.drop_index("ix_automation_windows_active_time", table_name="automation_windows")
    op.drop_index("ix_automation_windows_tenant_scope", table_name="automation_windows")
    op.drop_table("automation_windows")
