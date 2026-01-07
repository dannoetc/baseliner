"""add script library and winget pre/post scripts

Revision ID: 7df5c3b2a8e4
Revises: 1767475649
Create Date: 2025-12-31

SQLite compatibility notes:
- Use UUID string variants.
- Use CURRENT_TIMESTAMP defaults.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7df5c3b2a8e4"
down_revision: str | None = "1767475649"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    ts_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")
    default_true = sa.text("1") if dialect == "sqlite" else sa.text("true")

    scope_enum = sa.Enum("global", "tenant", name="scriptlibraryscope")
    lang_enum = sa.Enum("powershell", name="scriptlanguage")

    op.create_table(
        "script_library_items",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("scope", scope_enum, nullable=False, server_default="tenant"),
        sa.Column("tenant_id", UUID_COL, nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("language", lang_enum, nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "active",
            sa.Boolean(),
            nullable=False,
            server_default=default_true,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=ts_default
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=ts_default
        ),
        sa.Column(
            "created_by_actor_type", sa.String(length=32), nullable=False, server_default="system"
        ),
        sa.Column(
            "created_by_actor_id", sa.String(length=64), nullable=False, server_default="system"
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "((scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL))",
            name="ck_script_library_items_scope_tenant",
        ),
    )
    op.create_index(
        "ix_script_library_items_scope", "script_library_items", ["scope"], unique=False
    )
    op.create_index(
        "ix_script_library_items_tenant_id", "script_library_items", ["tenant_id"], unique=False
    )
    op.create_index("ix_script_library_items_name", "script_library_items", ["name"], unique=False)
    op.create_index(
        "ix_script_library_items_active", "script_library_items", ["active"], unique=False
    )

    # Software library: allow optional pre/post script references.
    op.add_column(
        "software_library_items",
        sa.Column("pre_install_script_id", UUID_COL, nullable=True),
    )
    op.add_column(
        "software_library_items",
        sa.Column("post_install_script_id", UUID_COL, nullable=True),
    )
    op.create_index(
        "ix_software_library_items_pre_install_script_id",
        "software_library_items",
        ["pre_install_script_id"],
        unique=False,
    )
    op.create_index(
        "ix_software_library_items_post_install_script_id",
        "software_library_items",
        ["post_install_script_id"],
        unique=False,
    )
    if dialect != "sqlite":
        op.create_foreign_key(
            "fk_swlib_pre_install_script",
            source_table="software_library_items",
            referent_table="script_library_items",
            local_cols=["pre_install_script_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )
        op.create_foreign_key(
            "fk_swlib_post_install_script",
            source_table="software_library_items",
            referent_table="script_library_items",
            local_cols=["post_install_script_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    # Drop software library FKs/columns first to satisfy constraints.
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect != "sqlite":
        op.drop_constraint(
            "fk_swlib_pre_install_script", "software_library_items", type_="foreignkey"
        )
        op.drop_constraint(
            "fk_swlib_post_install_script", "software_library_items", type_="foreignkey"
        )
    op.drop_index(
        "ix_software_library_items_pre_install_script_id", table_name="software_library_items"
    )
    op.drop_index(
        "ix_software_library_items_post_install_script_id", table_name="software_library_items"
    )
    op.drop_column("software_library_items", "pre_install_script_id")
    op.drop_column("software_library_items", "post_install_script_id")

    op.drop_index("ix_script_library_items_active", table_name="script_library_items")
    op.drop_index("ix_script_library_items_name", table_name="script_library_items")
    op.drop_index("ix_script_library_items_tenant_id", table_name="script_library_items")
    op.drop_index("ix_script_library_items_scope", table_name="script_library_items")
    op.drop_table("script_library_items")

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        lang_enum = sa.Enum("powershell", name="scriptlanguage")
        scope_enum = sa.Enum("global", "tenant", name="scriptlibraryscope")
        lang_enum.drop(bind, checkfirst=True)
        scope_enum.drop(bind, checkfirst=True)
