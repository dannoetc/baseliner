"""repair schema drift (device_groups active, policy_assignments updated_at)

Revision ID: 1767475649
Revises: 4b9f0d0e5abc
Create Date: 2025-02-03
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op

DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

# revision identifiers, used by Alembic.
revision = "1767475649"
down_revision = "4b9f0d0e5abc"
branch_labels = None
depends_on = None


def has_table(insp: sa.Inspector, name: str) -> bool:
    return insp.has_table(name)


def has_column(insp: sa.Inspector, table: str, col: str) -> bool:
    try:
        return any(c["name"] == col for c in insp.get_columns(table))
    except sa.exc.NoSuchTableError:
        return False


def has_index(insp: sa.Inspector, table: str, name: str) -> bool:
    try:
        return any(ix.get("name") == name for ix in insp.get_indexes(table))
    except sa.exc.NoSuchTableError:
        return False


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    dialect = bind.dialect.name

    # ------------------------------------------------------------------
    # device_groups: ensure column name matches ORM mapping (active)
    # ------------------------------------------------------------------
    if has_table(insp, "device_groups"):
        has_active = has_column(insp, "device_groups", "active")
        has_is_active = has_column(insp, "device_groups", "is_active")

        if not has_active:
            default_true = sa.text("1") if dialect == "sqlite" else sa.text("true")
            if has_is_active:
                if dialect == "sqlite":
                    with op.batch_alter_table("device_groups") as batch:
                        batch.alter_column("is_active", new_column_name="active")
                else:
                    op.alter_column("device_groups", "is_active", new_column_name="active")
            else:
                op.add_column(
                    "device_groups",
                    sa.Column("active", sa.Boolean(), nullable=False, server_default=default_true),
                )
                # Use dialect-appropriate boolean literal
                if dialect == "sqlite":
                    op.execute(sa.text("UPDATE device_groups SET active = 1"))
                else:
                    op.execute(sa.text("UPDATE device_groups SET active = true"))

        # Recreate tenant/active index to match the active column name
        index_name = "ix_device_groups_tenant_id_active"
        if has_index(insp, "device_groups", index_name):
            op.execute(sa.text(f"DROP INDEX IF EXISTS {index_name}"))
        op.create_index(index_name, "device_groups", ["tenant_id", "active"], unique=False)

    # ------------------------------------------------------------------
    # device_auth_tokens: ensure tenant_id exists (table was created after
    # tenancy plumbing on some graphs).
    # ------------------------------------------------------------------
    if has_table(insp, "device_auth_tokens") and not has_column(
        insp, "device_auth_tokens", "tenant_id"
    ):
        op.add_column("device_auth_tokens", sa.Column("tenant_id", sa.UUID(), nullable=True))

        if dialect == "postgresql":
            # IMPORTANT: cast bind to UUID so psycopg doesn't treat it as VARCHAR
            op.execute(
                sa.text(
                    "UPDATE device_auth_tokens SET tenant_id = (:tid)::uuid WHERE tenant_id IS NULL"
                ).bindparams(tid=str(DEFAULT_TENANT_ID))
            )
        else:
            op.execute(
                sa.text(
                    "UPDATE device_auth_tokens SET tenant_id = :tid WHERE tenant_id IS NULL"
                ).bindparams(tid=str(DEFAULT_TENANT_ID))
            )

        if not has_index(insp, "device_auth_tokens", "ix_device_auth_tokens_tenant_id"):
            op.create_index(
                "ix_device_auth_tokens_tenant_id",
                "device_auth_tokens",
                ["tenant_id"],
                unique=False,
            )

        if dialect == "postgresql":
            op.alter_column("device_auth_tokens", "tenant_id", nullable=False)
            try:
                op.create_foreign_key(
                    "fk_device_auth_tokens_tenant_id",
                    source_table="device_auth_tokens",
                    referent_table="tenants",
                    local_cols=["tenant_id"],
                    remote_cols=["id"],
                    ondelete="RESTRICT",
                )
            except Exception:
                pass

    # ------------------------------------------------------------------
    # policy_assignments: add updated_at/active if missing
    # ------------------------------------------------------------------
    if has_table(insp, "policy_assignments"):
        default_true = sa.text("1") if dialect == "sqlite" else sa.text("true")
        default_now = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")

        if not has_column(insp, "policy_assignments", "updated_at"):
            op.add_column(
                "policy_assignments",
                sa.Column(
                    "updated_at",
                    sa.DateTime(timezone=True),
                    nullable=True,
                    server_default=default_now,
                ),
            )
            op.execute(
                sa.text(
                    "UPDATE policy_assignments SET updated_at = created_at WHERE updated_at IS NULL"
                )
            )
            if dialect == "sqlite":
                with op.batch_alter_table("policy_assignments") as batch:
                    batch.alter_column(
                        "updated_at",
                        existing_type=sa.DateTime(timezone=True),
                        nullable=False,
                        server_default=None,
                    )
            else:
                op.alter_column(
                    "policy_assignments",
                    "updated_at",
                    existing_type=sa.DateTime(timezone=True),
                    nullable=False,
                    server_default=None,
                )

        if not has_column(insp, "policy_assignments", "active"):
            op.add_column(
                "policy_assignments",
                sa.Column(
                    "active",
                    sa.Boolean(),
                    nullable=True,
                    server_default=default_true,
                ),
            )
            if dialect == "sqlite":
                op.execute(sa.text("UPDATE policy_assignments SET active = 1 WHERE active IS NULL"))
            else:
                op.execute(
                    sa.text("UPDATE policy_assignments SET active = true WHERE active IS NULL")
                )

            if dialect == "sqlite":
                with op.batch_alter_table("policy_assignments") as batch:
                    batch.alter_column(
                        "active",
                        existing_type=sa.Boolean(),
                        nullable=False,
                        server_default=None,
                    )
            else:
                op.alter_column(
                    "policy_assignments",
                    "active",
                    existing_type=sa.Boolean(),
                    nullable=False,
                    server_default=None,
                )


def downgrade() -> None:
    # Downgrades are no-ops for repair migrations; restoring prior drift is unsafe.
    pass
