"""Device groups and group-targeted policy assignments.

Revision ID: 3f6d9a1c2e7b
Revises: 0f13df607edd
Create Date: 2026-01-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "3f6d9a1c2e7b"
down_revision = "0f13df607edd"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    # ---------------------------------------------------------------------
    # New tables
    # ---------------------------------------------------------------------
    if not insp.has_table("device_groups"):
        op.create_table(
            "device_groups",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column("tenant_id", sa.UUID(), nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.UniqueConstraint("tenant_id", "name", name="uq_device_groups_tenant_name"),
        )
        op.create_index("ix_device_groups_tenant_id", "device_groups", ["tenant_id"])
        op.create_index(
            "ix_device_groups_tenant_id_active", "device_groups", ["tenant_id", "active"]
        )

    if not insp.has_table("device_group_memberships"):
        op.create_table(
            "device_group_memberships",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column("tenant_id", sa.UUID(), nullable=False),
            sa.Column("group_id", sa.UUID(), nullable=False),
            sa.Column("device_id", sa.UUID(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["group_id"], ["device_groups.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.UniqueConstraint(
                "group_id", "device_id", name="uq_device_group_memberships_group_device"
            ),
        )
        op.create_index(
            "ix_device_group_memberships_tenant_device",
            "device_group_memberships",
            ["tenant_id", "device_id"],
        )
        op.create_index(
            "ix_device_group_memberships_tenant_group",
            "device_group_memberships",
            ["tenant_id", "group_id"],
        )

    # ---------------------------------------------------------------------
    # policy_assignments: add group_id + allow device_id to be nullable
    # ---------------------------------------------------------------------
    if insp.has_table("policy_assignments"):
        dialect = bind.dialect.name
        if dialect == "sqlite":
            with op.batch_alter_table("policy_assignments", recreate="always") as batch:
                if not _has_column(insp, "policy_assignments", "group_id"):
                    batch.add_column(
                        sa.Column(
                            "group_id",
                            sa.UUID(),
                            sa.ForeignKey("device_groups.id", ondelete="CASCADE"),
                            nullable=True,
                        )
                    )
                # Make device_id nullable for group-targeted assignments
                batch.alter_column("device_id", existing_type=sa.UUID(), nullable=True)

                # Replace the original unique constraint
                if _has_constraint(
                    insp, "policy_assignments", "uq_policy_assignment_device_policy"
                ):
                    batch.drop_constraint("uq_policy_assignment_device_policy", type_="unique")

                batch.create_unique_constraint(
                    "uq_policy_assignments_policy_device", ["policy_id", "device_id"]
                )
                batch.create_unique_constraint(
                    "uq_policy_assignments_policy_group", ["policy_id", "group_id"]
                )
                batch.create_check_constraint(
                    "ck_policy_assignments_target_oneof",
                    "(device_id IS NOT NULL AND group_id IS NULL) OR (device_id IS NULL AND group_id IS NOT NULL)",
                )
                batch.create_index(
                    "ix_policy_assignments_tenant_id_group_id", ["tenant_id", "group_id"]
                )
        else:
            if not _has_column(insp, "policy_assignments", "group_id"):
                op.add_column(
                    "policy_assignments",
                    sa.Column(
                        "group_id",
                        sa.UUID(),
                        sa.ForeignKey("device_groups.id", ondelete="CASCADE"),
                        nullable=True,
                    ),
                )

            op.alter_column(
                "policy_assignments", "device_id", existing_type=sa.UUID(), nullable=True
            )

            if _has_constraint(insp, "policy_assignments", "uq_policy_assignment_device_policy"):
                op.drop_constraint(
                    "uq_policy_assignment_device_policy", "policy_assignments", type_="unique"
                )
            op.create_unique_constraint(
                "uq_policy_assignments_policy_device",
                "policy_assignments",
                ["policy_id", "device_id"],
            )
            op.create_unique_constraint(
                "uq_policy_assignments_policy_group",
                "policy_assignments",
                ["policy_id", "group_id"],
            )
            op.create_check_constraint(
                "ck_policy_assignments_target_oneof",
                "policy_assignments",
                "(device_id IS NOT NULL AND group_id IS NULL) OR (device_id IS NULL AND group_id IS NOT NULL)",
            )
            op.create_index(
                "ix_policy_assignments_tenant_id_group_id",
                "policy_assignments",
                ["tenant_id", "group_id"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    if insp.has_table("policy_assignments"):
        dialect = bind.dialect.name
        if dialect == "sqlite":
            with op.batch_alter_table("policy_assignments", recreate="always") as batch:
                if _has_constraint(
                    insp, "policy_assignments", "ck_policy_assignments_target_oneof"
                ):
                    batch.drop_constraint("ck_policy_assignments_target_oneof", type_="check")
                if _has_constraint(
                    insp, "policy_assignments", "uq_policy_assignments_policy_group"
                ):
                    batch.drop_constraint("uq_policy_assignments_policy_group", type_="unique")
                if _has_constraint(
                    insp, "policy_assignments", "uq_policy_assignments_policy_device"
                ):
                    batch.drop_constraint("uq_policy_assignments_policy_device", type_="unique")

                # Restore the original unique
                batch.create_unique_constraint(
                    "uq_policy_assignment_device_policy", ["device_id", "policy_id"]
                )

                if _has_column(insp, "policy_assignments", "group_id"):
                    batch.drop_column("group_id")

                batch.alter_column("device_id", existing_type=sa.UUID(), nullable=False)
        else:
            if _has_constraint(insp, "policy_assignments", "ck_policy_assignments_target_oneof"):
                op.drop_constraint(
                    "ck_policy_assignments_target_oneof", "policy_assignments", type_="check"
                )
            if _has_constraint(insp, "policy_assignments", "uq_policy_assignments_policy_group"):
                op.drop_constraint(
                    "uq_policy_assignments_policy_group", "policy_assignments", type_="unique"
                )
            if _has_constraint(insp, "policy_assignments", "uq_policy_assignments_policy_device"):
                op.drop_constraint(
                    "uq_policy_assignments_policy_device", "policy_assignments", type_="unique"
                )

            op.create_unique_constraint(
                "uq_policy_assignment_device_policy",
                "policy_assignments",
                ["device_id", "policy_id"],
            )
            if _has_index(insp, "policy_assignments", "ix_policy_assignments_tenant_id_group_id"):
                op.drop_index(
                    "ix_policy_assignments_tenant_id_group_id", table_name="policy_assignments"
                )
            if _has_column(insp, "policy_assignments", "group_id"):
                op.drop_column("policy_assignments", "group_id")
            op.alter_column(
                "policy_assignments", "device_id", existing_type=sa.UUID(), nullable=False
            )

    if insp.has_table("device_group_memberships"):
        op.drop_table("device_group_memberships")
    if insp.has_table("device_groups"):
        op.drop_table("device_groups")


def _has_column(insp: sa.Inspector, table_name: str, col_name: str) -> bool:
    return any(c["name"] == col_name for c in insp.get_columns(table_name))


def _has_constraint(insp: sa.Inspector, table_name: str, name: str) -> bool:
    uniques = insp.get_unique_constraints(table_name)
    checks = []
    try:
        checks = insp.get_check_constraints(table_name)
    except NotImplementedError:
        checks = []
    return any(c.get("name") == name for c in uniques + checks)


def _has_index(insp: sa.Inspector, table_name: str, name: str) -> bool:
    return any(ix.get("name") == name for ix in insp.get_indexes(table_name))
