"""add proof of control tables

Revision ID: 4a5b6c7d8e9f
Revises: d765c46c0c61
Create Date: 2026-03-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4a5b6c7d8e9f"
down_revision: Union[str, Sequence[str], None] = "d765c46c0c61"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    uuid_type = sa.UUID().with_variant(sa.String(36), "sqlite")
    created_at_default = (
        sa.text("CURRENT_TIMESTAMP")
        if bind.dialect.name == "sqlite"
        else sa.text("now()")
    )

    proof_status = postgresql.ENUM(
        "noncompliant",
        "remediated",
        "validated_compliant",
        name="proofrecordstatus",
        create_type=False,
    )
    exposure_status = postgresql.ENUM(
        "open",
        "remediated",
        "waived",
        name="exposurewindowstatus",
        create_type=False,
    )
    proof_status.create(bind, checkfirst=True)
    exposure_status.create(bind, checkfirst=True)

    op.create_table(
        "proof_records",
        sa.Column("id", uuid_type, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("source_run_id", uuid_type, nullable=True),
        sa.Column("source_run_item_id", uuid_type, nullable=True),
        sa.Column("device_id", uuid_type, nullable=True),
        sa.Column("device_key", sa.String(length=128), nullable=True),
        sa.Column("hostname", sa.String(length=255), nullable=True),
        sa.Column("baseline_pack_id", uuid_type, nullable=True),
        sa.Column("baseline_pack_name", sa.String(length=200), nullable=True),
        sa.Column("policy_id", uuid_type, nullable=True),
        sa.Column("policy_name", sa.String(length=200), nullable=True),
        sa.Column("framework", sa.String(length=128), nullable=False),
        sa.Column("control_id", sa.String(length=128), nullable=False),
        sa.Column("control_title", sa.String(length=512), nullable=True),
        sa.Column("severity", sa.String(length=32), nullable=True),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=256), nullable=False),
        sa.Column("status", proof_status, nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_run_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_run_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pre_state_json", sa.JSON(), nullable=False),
        sa.Column("post_state_json", sa.JSON(), nullable=False),
        sa.Column("remediation_json", sa.JSON(), nullable=False),
        sa.Column("validation_json", sa.JSON(), nullable=False),
        sa.Column("source_evidence_json", sa.JSON(), nullable=False),
        sa.Column("links_json", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "source_run_item_id",
            "framework",
            "control_id",
            name="uq_proof_records_source_control",
        ),
    )
    op.create_index(
        "ix_proof_records_lookup",
        "proof_records",
        ["tenant_id", "baseline_pack_id", "event_at"],
        unique=False,
    )
    op.create_index(
        "ix_proof_records_device",
        "proof_records",
        ["tenant_id", "device_id", "event_at"],
        unique=False,
    )
    op.create_index(
        "ix_proof_records_control",
        "proof_records",
        ["tenant_id", "framework", "control_id", "event_at"],
        unique=False,
    )

    op.create_table(
        "exposure_windows",
        sa.Column("id", uuid_type, nullable=False),
        sa.Column("tenant_id", uuid_type, nullable=False),
        sa.Column("device_id", uuid_type, nullable=True),
        sa.Column("device_key", sa.String(length=128), nullable=True),
        sa.Column("hostname", sa.String(length=255), nullable=True),
        sa.Column("baseline_pack_id", uuid_type, nullable=True),
        sa.Column("baseline_pack_name", sa.String(length=200), nullable=True),
        sa.Column("framework", sa.String(length=128), nullable=False),
        sa.Column("control_id", sa.String(length=128), nullable=False),
        sa.Column("control_title", sa.String(length=512), nullable=True),
        sa.Column("severity", sa.String(length=32), nullable=True),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=256), nullable=False),
        sa.Column("status", exposure_status, nullable=False),
        sa.Column("first_noncompliant_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_noncompliant_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("remediated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exposure_duration_seconds", sa.Integer(), nullable=True),
        sa.Column("latest_proof_record_id", uuid_type, nullable=True),
        sa.Column("latest_status", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "device_id",
            "baseline_pack_id",
            "framework",
            "control_id",
            "resource_type",
            "resource_id",
            "first_noncompliant_at",
            name="uq_exposure_windows_scope_started_at",
        ),
    )
    op.create_index(
        "ix_exposure_windows_lookup",
        "exposure_windows",
        ["tenant_id", "baseline_pack_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_exposure_windows_device",
        "exposure_windows",
        ["tenant_id", "device_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_exposure_windows_control",
        "exposure_windows",
        ["tenant_id", "framework", "control_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_exposure_windows_control", table_name="exposure_windows")
    op.drop_index("ix_exposure_windows_device", table_name="exposure_windows")
    op.drop_index("ix_exposure_windows_lookup", table_name="exposure_windows")
    op.drop_table("exposure_windows")

    op.drop_index("ix_proof_records_control", table_name="proof_records")
    op.drop_index("ix_proof_records_device", table_name="proof_records")
    op.drop_index("ix_proof_records_lookup", table_name="proof_records")
    op.drop_table("proof_records")

    bind = op.get_bind()
    postgresql.ENUM(name="exposurewindowstatus").drop(bind, checkfirst=True)
    postgresql.ENUM(name="proofrecordstatus").drop(bind, checkfirst=True)
