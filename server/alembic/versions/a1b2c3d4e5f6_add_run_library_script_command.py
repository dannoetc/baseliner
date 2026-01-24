"""add run_library_script to devicecommandtype

Revision ID: a1b2c3d4e5f6
Revises: 9a3b1c4d5e6f
Create Date: 2026-01-24

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "9a3b1c4d5e6f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # SQLite (and other backends) use CHECK constraints for enums; nothing to alter.
        return

    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_type t
                JOIN pg_enum e ON t.oid = e.enumtypid
                WHERE t.typname = 'devicecommandtype'
                  AND e.enumlabel = 'run_library_script'
            ) THEN
                ALTER TYPE devicecommandtype ADD VALUE 'run_library_script';
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # Removing a value from a PostgreSQL ENUM requires a type rebuild; keep as no-op.
    return
