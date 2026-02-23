"""add compliance jobs table for async compliance snapshot/export workflows

Revision ID: d1e2f3a4b5c6
Revises: c4f1e2a3b4c5
Create Date: 2026-02-23 19:10:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "d1e2f3a4b5c6"
down_revision = "c4f1e2a3b4c5"
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    compliance_job_type = sa.Enum("snapshot", "monthly_export", name="compliancejobtype")
    compliance_job_type_pg = postgresql.ENUM(
        "snapshot",
        "monthly_export",
        name="compliancejobtype",
        create_type=False,
    )
    compliance_job_type = compliance_job_type.with_variant(compliance_job_type_pg, "postgresql")
    compliance_job_status = sa.Enum(
        "pending", "running", "completed", "failed", name="compliancejobstatus"
    )
    compliance_job_status_pg = postgresql.ENUM(
        "pending",
        "running",
        "completed",
        "failed",
        name="compliancejobstatus",
        create_type=False,
    )
    compliance_job_status = compliance_job_status.with_variant(
        compliance_job_status_pg, "postgresql"
    )

    if is_postgres:
        compliance_job_type_pg.create(bind, checkfirst=True)
        compliance_job_status_pg.create(bind, checkfirst=True)

    op.create_table(
        "compliance_jobs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("job_type", compliance_job_type, nullable=False),
        sa.Column("status", compliance_job_status, nullable=False),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("request_payload", _json_col(), nullable=False),
        sa.Column("result_payload", _json_col(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_compliance_jobs_tenant_created",
        "compliance_jobs",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_compliance_jobs_tenant_status",
        "compliance_jobs",
        ["tenant_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_compliance_jobs_tenant_type_status",
        "compliance_jobs",
        ["tenant_id", "job_type", "status"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    op.drop_index("ix_compliance_jobs_tenant_type_status", table_name="compliance_jobs")
    op.drop_index("ix_compliance_jobs_tenant_status", table_name="compliance_jobs")
    op.drop_index("ix_compliance_jobs_tenant_created", table_name="compliance_jobs")
    op.drop_table("compliance_jobs")

    if is_postgres:
        sa.Enum(name="compliancejobstatus").drop(bind, checkfirst=True)
        sa.Enum(name="compliancejobtype").drop(bind, checkfirst=True)
