"""add unique constraints and provisioning job steps

Revision ID: 0002_constraints_and_job_steps
Revises: 0001_init_control_plane
Create Date: 2026-02-17 21:25:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_constraints_and_job_steps"
down_revision = "0001_init_control_plane"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cp_instances") as batch_op:
        batch_op.create_unique_constraint("uq_cp_instances_slug", ["slug"])
        batch_op.create_unique_constraint("uq_cp_instances_tenant_url", ["tenant_url"])

    with op.batch_alter_table("cp_nodes") as batch_op:
        batch_op.create_unique_constraint("uq_cp_nodes_name", ["name"])
        batch_op.create_unique_constraint("uq_cp_nodes_address", ["address"])

    op.create_table(
        "cp_provisioning_job_steps",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("message", sa.String(length=2048), nullable=False),
        sa.Column("timestamp", sa.String(length=64), nullable=False),
    )
    op.create_index("ix_cp_provisioning_job_steps_job_id", "cp_provisioning_job_steps", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_cp_provisioning_job_steps_job_id", table_name="cp_provisioning_job_steps")
    op.drop_table("cp_provisioning_job_steps")

    with op.batch_alter_table("cp_nodes") as batch_op:
        batch_op.drop_constraint("uq_cp_nodes_address", type_="unique")
        batch_op.drop_constraint("uq_cp_nodes_name", type_="unique")

    with op.batch_alter_table("cp_instances") as batch_op:
        batch_op.drop_constraint("uq_cp_instances_tenant_url", type_="unique")
        batch_op.drop_constraint("uq_cp_instances_slug", type_="unique")
