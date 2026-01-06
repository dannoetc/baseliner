"""add 'deactivated' to devicestatus enum

Revision ID: b9e8c7d6f5a4
Revises: 7df5c3b2a8e4
Create Date: 2026-02-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "b9e8c7d6f5a4"
down_revision = "7df5c3b2a8e4"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    # PostgreSQL uses a native ENUM type; add the missing value if needed.
    if dialect == "postgresql":
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1
                    FROM pg_type t
                    JOIN pg_enum e ON t.oid = e.enumtypid
                    WHERE t.typname = 'devicestatus'
                      AND e.enumlabel = 'deactivated'
                ) THEN
                    ALTER TYPE devicestatus ADD VALUE 'deactivated';
                END IF;
            END $$;
            """
        )
        return

    # SQLite represents Enum types with CHECK constraints. Rebuild the column so the
    # constraint includes the new value.
    if dialect == "sqlite":
        old_enum = sa.Enum("active", "deleted", name="devicestatus")
        new_enum = sa.Enum("active", "deactivated", "deleted", name="devicestatus")
        with op.batch_alter_table("devices") as batch_op:
            batch_op.alter_column(
                "status",
                existing_type=old_enum,
                type_=new_enum,
                existing_nullable=False,
            )
        return

    # Fallback for other dialects.
    op.alter_column(
        "devices",
        "status",
        type_=sa.Enum("active", "deactivated", "deleted", name="devicestatus"),
        existing_nullable=False,
    )


def downgrade() -> None:
    # PostgreSQL cannot easily remove an enum value without rebuilding the type;
    # keep the migration irreversible for simplicity. SQLite batches above rebuilt
    # the CHECK constraint to allow the value, which is also left in place.
    return
