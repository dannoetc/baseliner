"""add force_full_sweep device command

Revision ID: e6f7a8b9c0d1
Revises: d2e3f4a5b6c7
Create Date: 2026-03-06
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6f7a8b9c0d1"
down_revision: Union[str, Sequence[str], None] = "d2e3f4a5b6c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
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
                  AND e.enumlabel = 'force_full_sweep'
            ) THEN
                ALTER TYPE devicecommandtype ADD VALUE 'force_full_sweep';
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    # PostgreSQL enum value downgrade intentionally no-op.
    return
