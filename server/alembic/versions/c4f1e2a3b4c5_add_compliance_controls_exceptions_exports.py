"""add compliance controls, exceptions, export jobs, and run item controls snapshot

Revision ID: c4f1e2a3b4c5
Revises: 1e9c7f65bd41, 4f9d3e1a0c21, 6b7c8d9e0f1a, 9a3b1c4d5e6f, ab12cd34ef56, b9e8c7d6f5a4, c9d0e1f2a3b4, d4e5f6a7b8c9
Create Date: 2026-02-21 16:10:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "c4f1e2a3b4c5"
down_revision = (
    "1e9c7f65bd41",
    "4f9d3e1a0c21",
    "6b7c8d9e0f1a",
    "9a3b1c4d5e6f",
    "ab12cd34ef56",
    "b9e8c7d6f5a4",
    "c9d0e1f2a3b4",
    "d4e5f6a7b8c9",
)
branch_labels = None
depends_on = None


def _json_col():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    # PostgreSQL enum types are database-level objects. Build dialect-specific variants with
    # create_type=False so table creation never attempts duplicate CREATE TYPE on retries.
    control_severity = sa.Enum("critical", "high", "medium", "low", name="controlseverity")
    control_severity_pg = postgresql.ENUM(
        "critical", "high", "medium", "low", name="controlseverity", create_type=False
    )
    control_severity = control_severity.with_variant(control_severity_pg, "postgresql")
    compliance_exception_status = sa.Enum(
        "pending", "approved", "revoked", name="complianceexceptionstatus"
    )
    compliance_exception_status_pg = postgresql.ENUM(
        "pending",
        "approved",
        "revoked",
        name="complianceexceptionstatus",
        create_type=False,
    )
    compliance_exception_status = compliance_exception_status.with_variant(
        compliance_exception_status_pg, "postgresql"
    )
    compliance_waiver_type = sa.Enum("temporary", "indefinite", name="compliancewaivertype")
    compliance_waiver_type_pg = postgresql.ENUM(
        "temporary", "indefinite", name="compliancewaivertype", create_type=False
    )
    compliance_waiver_type = compliance_waiver_type.with_variant(
        compliance_waiver_type_pg, "postgresql"
    )
    evidence_export_status = sa.Enum(
        "pending", "running", "completed", "failed", name="evidenceexportstatus"
    )
    evidence_export_status_pg = postgresql.ENUM(
        "pending",
        "running",
        "completed",
        "failed",
        name="evidenceexportstatus",
        create_type=False,
    )
    evidence_export_status = evidence_export_status.with_variant(
        evidence_export_status_pg, "postgresql"
    )

    if is_postgres:
        control_severity_pg.create(bind, checkfirst=True)
        compliance_exception_status_pg.create(bind, checkfirst=True)
        compliance_waiver_type_pg.create(bind, checkfirst=True)
        evidence_export_status_pg.create(bind, checkfirst=True)

    op.create_table(
        "controls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("framework", sa.String(length=128), nullable=False),
        sa.Column("control_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("severity", control_severity, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("references", _json_col(), nullable=False),
        sa.Column("tags", _json_col(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id", "framework", "control_id", name="uq_controls_tenant_framework_id"
        ),
    )
    op.create_index(
        "ix_controls_tenant_framework_control_id",
        "controls",
        ["tenant_id", "framework", "control_id"],
        unique=False,
    )

    op.create_table(
        "policy_resource_controls",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("policy_id", sa.UUID(), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=256), nullable=False),
        sa.Column("control_pk", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["control_pk"], ["controls.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_id",
            "resource_type",
            "resource_id",
            "control_pk",
            name="uq_policy_resource_controls",
        ),
    )
    op.create_index(
        "ix_policy_resource_controls_control_pk",
        "policy_resource_controls",
        ["control_pk"],
        unique=False,
    )
    op.create_index(
        "ix_policy_resource_controls_tenant_policy_resource",
        "policy_resource_controls",
        ["tenant_id", "policy_id", "resource_type", "resource_id"],
        unique=False,
    )

    op.add_column(
        "run_items",
        sa.Column("controls_json", _json_col(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.create_index(
        "ix_run_items_tenant_resource",
        "run_items",
        ["tenant_id", "resource_type", "resource_id"],
        unique=False,
    )
    if is_postgres:
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_run_items_controls_json_gin ON run_items USING GIN (controls_json jsonb_path_ops)"
        )
    if is_postgres:
        op.alter_column("run_items", "controls_json", server_default=None)

    op.create_table(
        "compliance_exceptions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("baseline_pack_id", sa.UUID(), nullable=False),
        sa.Column("framework", sa.String(length=128), nullable=False),
        sa.Column("control_id", sa.String(length=128), nullable=False),
        sa.Column("device_id", sa.UUID(), nullable=True),
        sa.Column("all_devices", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resource_type", sa.String(length=64), nullable=True),
        sa.Column("resource_id", sa.String(length=256), nullable=True),
        sa.Column("status", compliance_exception_status, nullable=False),
        sa.Column("waiver_type", compliance_waiver_type, nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("attachments", _json_col(), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=False),
        sa.Column("approved_by", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(all_devices = true AND device_id IS NULL) OR (all_devices = false)",
            name="ck_compliance_exceptions_scope",
        ),
        sa.ForeignKeyConstraint(["baseline_pack_id"], ["policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_compliance_exceptions_lookup",
        "compliance_exceptions",
        [
            "tenant_id",
            "baseline_pack_id",
            "framework",
            "control_id",
            "device_id",
            "status",
            "expires_at",
        ],
        unique=False,
    )

    op.create_table(
        "evidence_exports",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("baseline_pack_id", sa.UUID(), nullable=False),
        sa.Column("month_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("include_exceptions", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", evidence_export_status, nullable=False),
        sa.Column("requested_by", sa.String(length=128), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["baseline_pack_id"], ["policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_evidence_exports_lookup",
        "evidence_exports",
        ["tenant_id", "baseline_pack_id", "month_start"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"

    op.drop_index("ix_evidence_exports_lookup", table_name="evidence_exports")
    op.drop_table("evidence_exports")

    op.drop_index("ix_compliance_exceptions_lookup", table_name="compliance_exceptions")
    op.drop_table("compliance_exceptions")

    if is_postgres:
        op.execute("DROP INDEX IF EXISTS ix_run_items_controls_json_gin")
    op.drop_index("ix_run_items_tenant_resource", table_name="run_items")
    op.drop_column("run_items", "controls_json")

    op.drop_index(
        "ix_policy_resource_controls_tenant_policy_resource", table_name="policy_resource_controls"
    )
    op.drop_index("ix_policy_resource_controls_control_pk", table_name="policy_resource_controls")
    op.drop_table("policy_resource_controls")

    op.drop_index("ix_controls_tenant_framework_control_id", table_name="controls")
    op.drop_table("controls")

    if is_postgres:
        sa.Enum(name="evidenceexportstatus").drop(bind, checkfirst=True)
        sa.Enum(name="compliancewaivertype").drop(bind, checkfirst=True)
        sa.Enum(name="complianceexceptionstatus").drop(bind, checkfirst=True)
        sa.Enum(name="controlseverity").drop(bind, checkfirst=True)
