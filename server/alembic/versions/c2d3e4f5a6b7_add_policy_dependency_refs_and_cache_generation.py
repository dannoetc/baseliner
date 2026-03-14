"""add policy dependency refs

Revision ID: c2d3e4f5a6b7
Revises: b0c1d2e3f4a5
Create Date: 2026-03-12
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b0c1d2e3f4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _normalize_dependency_id(value: Any) -> str | None:
    raw = str(value or "").strip().lower()
    return raw or None


def _extract_dependency_refs(document: Any) -> list[tuple[str, str]]:
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except Exception:
            return []
    if not isinstance(document, dict):
        return []
    resources = document.get("resources")
    if not isinstance(resources, list):
        return []

    refs: set[tuple[str, str]] = set()
    for resource in resources:
        if not isinstance(resource, dict):
            continue
        if str(resource.get("type") or "").strip().lower() == "software.library_item":
            software_id = _normalize_dependency_id(resource.get("id"))
            if software_id:
                refs.add(("software_item", software_id))
        for key in (
            "pre_install_ref",
            "post_install_ref",
            "detect_ref",
            "remediate_ref",
            "uninstall_ref",
        ):
            ref = resource.get(key)
            if not isinstance(ref, dict):
                continue
            script_id = _normalize_dependency_id(ref.get("id"))
            if script_id:
                refs.add(("script_item", script_id))
    return sorted(refs)


def _can_manage_dependency_index_ddl(bind) -> bool:
    if bind.dialect.name != "postgresql":
        return True
    owns_devices = bind.execute(
        sa.text(
            """
            SELECT COALESCE(pg_get_userbyid(c.relowner) = current_user, false)
            FROM pg_class AS c
            JOIN pg_namespace AS n ON n.oid = c.relnamespace
            WHERE c.relname = 'devices' AND n.nspname = current_schema()
            """
        )
    ).scalar()
    can_create = bind.execute(
        sa.text("SELECT has_schema_privilege(current_schema(), 'CREATE')")
    ).scalar()
    return bool(owns_devices) and bool(can_create)


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    uuid_col = sa.UUID().with_variant(sa.String(36), "sqlite")
    created_at_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")
    inspector = sa.inspect(bind)

    if not _can_manage_dependency_index_ddl(bind):
        return

    if inspector.has_table("policy_dependency_refs"):
        return

    op.create_table(
        "policy_dependency_refs",
        sa.Column("id", uuid_col, nullable=False),
        sa.Column("tenant_id", uuid_col, nullable=False),
        sa.Column("policy_id", uuid_col, nullable=False),
        sa.Column("dependency_type", sa.String(length=64), nullable=False),
        sa.Column("dependency_id", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["policy_id"], ["policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "policy_id",
            "dependency_type",
            "dependency_id",
            name="uq_policy_dependency_refs",
        ),
    )
    op.create_index(
        "ix_policy_dependency_refs_lookup",
        "policy_dependency_refs",
        ["tenant_id", "dependency_type", "dependency_id"],
        unique=False,
    )
    op.create_index(
        "ix_policy_dependency_refs_policy_id",
        "policy_dependency_refs",
        ["policy_id"],
        unique=False,
    )

    policy_table = sa.table(
        "policies",
        sa.column("id", uuid_col),
        sa.column("tenant_id", uuid_col),
        sa.column("document", sa.JSON()),
    )
    dep_table = sa.table(
        "policy_dependency_refs",
        sa.column("id", uuid_col),
        sa.column("tenant_id", uuid_col),
        sa.column("policy_id", uuid_col),
        sa.column("dependency_type", sa.String(length=64)),
        sa.column("dependency_id", sa.String(length=64)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    for row in bind.execute(
        sa.select(policy_table.c.id, policy_table.c.tenant_id, policy_table.c.document)
    ):
        for dependency_type, dependency_id in _extract_dependency_refs(row.document):
            bind.execute(
                dep_table.insert().values(
                    id=uuid.uuid4(),
                    tenant_id=row.tenant_id,
                    policy_id=row.id,
                    dependency_type=dependency_type,
                    dependency_id=dependency_id,
                    created_at=now,
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        inspector = sa.inspect(bind)
        if inspector.has_table("policy_dependency_refs"):
            op.drop_index(
                "ix_policy_dependency_refs_policy_id", table_name="policy_dependency_refs"
            )
            op.drop_index("ix_policy_dependency_refs_lookup", table_name="policy_dependency_refs")
            op.drop_table("policy_dependency_refs")
        return

    op.execute(sa.text("DROP INDEX IF EXISTS ix_policy_dependency_refs_policy_id"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_policy_dependency_refs_lookup"))
    op.execute(sa.text("DROP TABLE IF EXISTS policy_dependency_refs"))
    op.execute(sa.text("DROP INDEX IF EXISTS ix_devices_policy_cache_generation"))
    op.execute(sa.text("ALTER TABLE devices DROP COLUMN IF EXISTS policy_cache_generation"))
