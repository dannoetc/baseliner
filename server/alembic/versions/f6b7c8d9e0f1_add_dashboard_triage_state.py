"""add dashboard triage workflow state

Revision ID: f6b7c8d9e0f1
Revises: f5a6b7c8d9e0
Create Date: 2026-02-27 19:05:00.000000
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "f6b7c8d9e0f1"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dashboard_triage_state",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("incident_key", sa.String(length=255), nullable=False),
        sa.Column("incident_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("assignee", sa.String(length=255), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority_override", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("last_action_by", sa.String(length=255), nullable=True),
        sa.Column("last_action_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "incident_key",
            name="uq_dashboard_triage_state_tenant_incident",
        ),
    )
    op.create_index(
        "ix_dashboard_triage_state_tenant_status",
        "dashboard_triage_state",
        ["tenant_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_dashboard_triage_state_tenant_assignee",
        "dashboard_triage_state",
        ["tenant_id", "assignee"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_dashboard_triage_state_tenant_assignee", table_name="dashboard_triage_state")
    op.drop_index("ix_dashboard_triage_state_tenant_status", table_name="dashboard_triage_state")
    op.drop_table("dashboard_triage_state")
