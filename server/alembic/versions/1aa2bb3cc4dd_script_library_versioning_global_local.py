"""script library versioning global/local clone metadata

Revision ID: 1aa2bb3cc4dd
Revises: fe3c1d2e4f5a
Create Date: 2026-02-05
"""

from __future__ import annotations

import hashlib
import uuid

import sqlalchemy as sa
from alembic import op

revision: str = "1aa2bb3cc4dd"
down_revision: str | None = "fe3c1d2e4f5a"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    ts_default = (
        sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")
    )
    false_default = sa.text("0") if dialect == "sqlite" else sa.text("false")

    if dialect == "postgresql":
        # Existing rows still use the original enum + check constraint from
        # 7df5c3b2a8e4 (global|tenant). Introduce "local" before rewriting data.
        # Postgres requires committing ADD VALUE before the new enum value is used.
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE scriptlibraryscope ADD VALUE IF NOT EXISTS 'local'")

        op.execute(
            "ALTER TABLE script_library_items DROP CONSTRAINT IF EXISTS ck_script_library_items_scope_tenant"
        )

    op.execute("UPDATE script_library_items SET scope='local' WHERE scope='tenant'")

    support_enum = sa.Enum(
        "supported", "community", "local", name="scriptlibrarysupporttier"
    )
    status_enum = sa.Enum(
        "draft", "published", "deprecated", name="scriptversionstatus"
    )
    if dialect != "sqlite":
        support_enum.create(bind, checkfirst=True)

    op.add_column(
        "script_library_items",
        sa.Column("support_tier", support_enum, nullable=False, server_default="local"),
    )
    op.add_column(
        "script_library_items",
        sa.Column(
            "deprecated", sa.Boolean(), nullable=False, server_default=false_default
        ),
    )
    op.add_column(
        "script_library_items", sa.Column("origin_item_id", UUID_COL, nullable=True)
    )
    op.add_column(
        "script_library_items", sa.Column("origin_version_id", UUID_COL, nullable=True)
    )
    op.add_column(
        "script_library_items",
        sa.Column("latest_published_version_id", UUID_COL, nullable=True),
    )

    op.create_table(
        "script_library_versions",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("script_item_id", UUID_COL, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=ts_default,
        ),
        sa.Column("created_by", sa.String(length=128), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", status_enum, nullable=False, server_default="draft"),
        sa.Column("message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["script_item_id"], ["script_library_items.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_script_library_versions_script_item_id",
        "script_library_versions",
        ["script_item_id"],
        unique=False,
    )
    op.create_index(
        "ix_script_library_versions_status",
        "script_library_versions",
        ["status"],
        unique=False,
    )

    if dialect != "sqlite":
        op.create_foreign_key(
            "fk_script_library_items_origin_item",
            "script_library_items",
            "script_library_items",
            ["origin_item_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_foreign_key(
            "fk_script_library_items_origin_version",
            "script_library_items",
            "script_library_versions",
            ["origin_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_foreign_key(
            "fk_script_library_items_latest_published_version",
            "script_library_items",
            "script_library_versions",
            ["latest_published_version_id"],
            ["id"],
            ondelete="SET NULL",
        )

    rows = bind.execute(
        sa.text(
            "SELECT id, body, sha256, created_at, created_by_actor_id FROM script_library_items"
        )
    ).fetchall()
    for row in rows:
        item_id = row[0]
        body = row[1] or ""
        sha = (row[2] or "").strip() or hashlib.sha256(body.encode("utf-8")).hexdigest()
        vid = str(uuid.uuid4())
        bind.execute(
            sa.text(
                """
                INSERT INTO script_library_versions
                (id, script_item_id, created_at, created_by, content, content_sha256, status, message)
                VALUES (:id, :script_item_id, :created_at, :created_by, :content, :content_sha256, :status, :message)
                """
            ),
            {
                "id": vid,
                "script_item_id": str(item_id),
                "created_at": row[3],
                "created_by": row[4],
                "content": body,
                "content_sha256": sha,
                "status": "published",
                "message": "Backfilled initial published version",
            },
        )
        bind.execute(
            sa.text(
                "UPDATE script_library_items SET latest_published_version_id=:v WHERE id=:i"
            ),
            {"v": vid, "i": str(item_id)},
        )

    if dialect != "sqlite":
        op.create_check_constraint(
            "ck_script_library_origin_only_local",
            "script_library_items",
            "((scope = 'local') OR (origin_item_id IS NULL AND origin_version_id IS NULL))",
        )

        op.create_check_constraint(
            "ck_script_library_items_scope_tenant",
            "script_library_items",
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'local' AND tenant_id IS NOT NULL))",
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect != "sqlite":
        op.drop_constraint(
            "ck_script_library_origin_only_local", "script_library_items", type_="check"
        )
    if dialect == "postgresql":
        op.drop_constraint(
            "ck_script_library_items_scope_tenant",
            "script_library_items",
            type_="check",
        )
        op.create_check_constraint(
            "ck_script_library_items_scope_tenant",
            "script_library_items",
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL))",
        )

    if dialect != "sqlite":
        op.drop_constraint(
            "fk_script_library_items_latest_published_version",
            "script_library_items",
            type_="foreignkey",
        )
        op.drop_constraint(
            "fk_script_library_items_origin_version",
            "script_library_items",
            type_="foreignkey",
        )
        op.drop_constraint(
            "fk_script_library_items_origin_item",
            "script_library_items",
            type_="foreignkey",
        )
    op.drop_index(
        "ix_script_library_versions_status", table_name="script_library_versions"
    )
    op.drop_index(
        "ix_script_library_versions_script_item_id",
        table_name="script_library_versions",
    )
    op.drop_table("script_library_versions")

    op.drop_column("script_library_items", "latest_published_version_id")
    op.drop_column("script_library_items", "origin_version_id")
    op.drop_column("script_library_items", "origin_item_id")
    op.drop_column("script_library_items", "deprecated")
    op.drop_column("script_library_items", "support_tier")

    op.execute("UPDATE script_library_items SET scope='tenant' WHERE scope='local'")
    if bind.dialect.name == "postgresql":
        sa.Enum(
            "supported", "community", "local", name="scriptlibrarysupporttier"
        ).drop(bind, checkfirst=True)
        sa.Enum("draft", "published", "deprecated", name="scriptversionstatus").drop(
            bind, checkfirst=True
        )
