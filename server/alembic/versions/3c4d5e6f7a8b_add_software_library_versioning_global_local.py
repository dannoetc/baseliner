"""add software library versioning global/local

Revision ID: 3c4d5e6f7a8b
Revises: 2bb3cc4dd5ee
Create Date: 2026-02-05 23:55:00.000000
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "3c4d5e6f7a8b"
down_revision = "2bb3cc4dd5ee"
branch_labels = None
depends_on = None


def _definition_from_row(row: dict) -> dict:
    source_type = row.get("source_type")
    if source_type == "winget":
        version_mode = "exact" if row.get("winget_version") else "latest"
        return {
            "install_method": "winget",
            "winget": {
                "package_id": row.get("winget_id"),
                "source": row.get("winget_source"),
                "desired_version_mode": version_mode,
                "desired_version": row.get("winget_version"),
                "install_scope": "machine",
                "extra_install_args": None,
                "allow_prerelease": False,
            },
            "detection": {
                "mode": "winget",
                "expected_package_id": row.get("winget_id"),
            },
            "remediation": {"auto_update": True, "allow_downgrade": False},
            "scripts": {
                "pre_install_script_id": str(row.get("pre_install_script_id"))
                if row.get("pre_install_script_id")
                else None,
                "post_install_script_id": str(row.get("post_install_script_id"))
                if row.get("post_install_script_id")
                else None,
            },
        }
    return {
        "install_method": "powershell",
        "powershell": {
            "detect_script": row.get("detect_script"),
            "install_script": row.get("ps_script"),
            "uninstall_script": row.get("ps_uninstall_script"),
        },
        "remediation": {"auto_update": True},
    }


def _sha(definition: dict) -> str:
    canonical = json.dumps(
        definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")

    if dialect == "postgresql":
        # Existing installs use softwarelibraryscope (global|tenant). Add
        # "local" before rewriting data and relax the legacy scope check.
        with op.get_context().autocommit_block():
            op.execute(
                "ALTER TYPE softwarelibraryscope ADD VALUE IF NOT EXISTS 'local'"
            )
        op.execute(
            "ALTER TABLE software_library_items DROP CONSTRAINT IF EXISTS ck_software_library_items_scope_tenant"
        )

    software_support_tier = sa.Enum(
        "supported", "community", "local", name="softwarelibrarysupporttier"
    )
    software_version_status = sa.Enum(
        "draft", "published", "deprecated", name="softwareversionstatus"
    )
    if dialect != "sqlite":
        software_support_tier.create(bind, checkfirst=True)

    op.add_column(
        "software_library_items",
        sa.Column("support_tier", software_support_tier, nullable=True),
    )
    op.add_column(
        "software_library_items", sa.Column("origin_item_id", UUID_COL, nullable=True)
    )
    op.add_column(
        "software_library_items",
        sa.Column("origin_version_id", UUID_COL, nullable=True),
    )
    op.add_column(
        "software_library_items",
        sa.Column("latest_published_version_id", UUID_COL, nullable=True),
    )
    op.add_column(
        "software_library_items",
        sa.Column(
            "deprecated", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "software_library_items",
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.execute("UPDATE software_library_items SET scope='local' WHERE scope='tenant'")
    if dialect == "postgresql":
        op.execute(
            "UPDATE software_library_items SET support_tier = CASE WHEN scope='global' THEN 'supported'::softwarelibrarysupporttier ELSE 'local'::softwarelibrarysupporttier END"
        )
    else:
        op.execute(
            "UPDATE software_library_items SET support_tier = CASE WHEN scope='global' THEN 'supported' ELSE 'local' END"
        )

    op.create_table(
        "software_library_versions",
        sa.Column("id", UUID_COL, primary_key=True),
        sa.Column("software_item_id", UUID_COL, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("status", software_version_status, nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("definition_json", sa.JSON(), nullable=False),
        sa.Column("definition_sha256", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["software_item_id"], ["software_library_items.id"], ondelete="CASCADE"
        ),
    )
    op.create_index(
        "ix_software_library_versions_item_id",
        "software_library_versions",
        ["software_item_id"],
    )

    items = (
        bind.execute(sa.text("SELECT * FROM software_library_items")).mappings().all()
    )
    now = datetime.now(timezone.utc)
    for row in items:
        definition = _definition_from_row(row)
        version_id = str(uuid.uuid4())
        bind.execute(
            sa.text(
                """
                INSERT INTO software_library_versions
                (id, software_item_id, created_at, created_by, status, schema_version, definition_json, definition_sha256, message)
                VALUES (:id, :software_item_id, :created_at, :created_by, :status, :schema_version, :definition_json, :definition_sha256, :message)
                """
            ),
            {
                "id": version_id,
                "software_item_id": str(row["id"]),
                "created_at": row.get("updated_at") or row.get("created_at") or now,
                "created_by": row.get("created_by_actor_id"),
                "status": "published",
                "schema_version": 1,
                "definition_json": json.dumps(definition),
                "definition_sha256": _sha(definition),
                "message": "Backfilled initial version",
            },
        )
        bind.execute(
            sa.text(
                "UPDATE software_library_items SET latest_published_version_id = :v WHERE id = :id"
            ),
            {"v": version_id, "id": str(row["id"])},
        )

    with op.batch_alter_table("software_library_items") as batch_op:
        batch_op.alter_column("support_tier", nullable=False)
        batch_op.create_foreign_key(
            "fk_software_library_origin_item",
            "software_library_items",
            ["origin_item_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_software_library_origin_version",
            "software_library_versions",
            ["origin_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_software_library_latest_version",
            "software_library_versions",
            ["latest_published_version_id"],
            ["id"],
            ondelete="SET NULL",
        )

    if dialect == "postgresql":
        op.create_check_constraint(
            "ck_software_library_items_scope_tenant",
            "software_library_items",
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'local' AND tenant_id IS NOT NULL) OR (scope='tenant' AND tenant_id IS NOT NULL))",
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    with op.batch_alter_table("software_library_items") as batch_op:
        for fk in [
            "fk_software_library_origin_item",
            "fk_software_library_origin_version",
            "fk_software_library_latest_version",
        ]:
            try:
                batch_op.drop_constraint(fk, type_="foreignkey")
            except Exception:
                pass

    op.drop_index(
        "ix_software_library_versions_item_id", table_name="software_library_versions"
    )
    op.drop_table("software_library_versions")

    op.drop_column("software_library_items", "deprecated_at")
    op.drop_column("software_library_items", "deprecated")
    op.drop_column("software_library_items", "latest_published_version_id")
    op.drop_column("software_library_items", "origin_version_id")
    op.drop_column("software_library_items", "origin_item_id")
    op.drop_column("software_library_items", "support_tier")

    if dialect == "postgresql":
        op.execute(
            "UPDATE software_library_items SET scope='tenant' WHERE scope='local'"
        )
        op.drop_constraint(
            "ck_software_library_items_scope_tenant",
            "software_library_items",
            type_="check",
        )
        op.create_check_constraint(
            "ck_software_library_items_scope_tenant",
            "software_library_items",
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL))",
        )

    if dialect != "sqlite":
        sa.Enum(name="softwareversionstatus").drop(bind, checkfirst=True)
        sa.Enum(name="softwarelibrarysupporttier").drop(bind, checkfirst=True)
