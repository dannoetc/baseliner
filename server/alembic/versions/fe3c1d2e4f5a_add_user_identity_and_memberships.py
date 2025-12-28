"""add user identity and tenant memberships

Revision ID: fe3c1d2e4f5a
Revises: c9d0e1f2a3b4
Create Date: 2025-12-30

SQLite compatibility notes:
- Use string-based UUIDs and CURRENT_TIMESTAMP defaults.
"""

from __future__ import annotations

import sqlalchemy as sa

from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "fe3c1d2e4f5a"
down_revision: str | None = "1b2c3d4e5f6a"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    UUID_COL = sa.UUID().with_variant(sa.String(36), "sqlite")
    created_at_default = sa.text("CURRENT_TIMESTAMP") if dialect == "sqlite" else sa.text("now()")

    # Enum type used by tenant_memberships.role
    #
    # On Postgres, ENUM types are database-level objects. If we use a plain sa.Enum,
    # SQLAlchemy may attempt to CREATE TYPE during table creation even if we already
    # created it explicitly, causing DuplicateObject errors on retries.
    #
    # We create the Postgres ENUM once (checkfirst=True) and use a PG variant with
    # create_type=False so table creation never tries to recreate it.
    base_membershiprole = sa.Enum("owner", "admin", "member", name="membershiprole")
    pg_membershiprole = postgresql.ENUM(
        "owner",
        "admin",
        "member",
        name="membershiprole",
        create_type=False,
    )
    membershiprole = base_membershiprole.with_variant(pg_membershiprole, "postgresql")
    if dialect == "postgresql":
        pg_membershiprole.create(bind, checkfirst=True)

    op.create_table(
        "users",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True, unique=True),
        sa.Column("display_name", sa.String(length=320), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "oidc_identities",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("user_id", UUID_COL, nullable=False),
        sa.Column("issuer", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("issuer", "subject", name="uq_oidc_issuer_subject"),
    )

    op.create_table(
        "tenant_memberships",
        sa.Column("id", UUID_COL, nullable=False),
        sa.Column("user_id", UUID_COL, nullable=False),
        sa.Column("tenant_id", UUID_COL, nullable=False),
        sa.Column("role", membershiprole, nullable=False, server_default="member"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=created_at_default,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "tenant_id", name="uq_tenant_memberships_user_tenant"),
    )

    op.create_index(
        "ix_tenant_memberships_user_id", "tenant_memberships", ["user_id"], unique=False
    )
    op.create_index(
        "ix_tenant_memberships_tenant_id", "tenant_memberships", ["tenant_id"], unique=False
    )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.drop_index("ix_tenant_memberships_tenant_id", table_name="tenant_memberships")
    op.drop_index("ix_tenant_memberships_user_id", table_name="tenant_memberships")
    op.drop_table("tenant_memberships")
    op.drop_table("oidc_identities")
    op.drop_table("users")

    if dialect == "postgresql":
        pg_membershiprole = postgresql.ENUM(
            "owner",
            "admin",
            "member",
            name="membershiprole",
            create_type=False,
        )
        pg_membershiprole.drop(bind, checkfirst=True)
