"""add enroll token state tracking fields

Revision ID: 0f3f5d9b8d1a
Revises: 4f9d3e1a0c21
Create Date: 2024-06-01 00:00:00

"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0f3f5d9b8d1a"
down_revision: Union[str, None] = "4f9d3e1a0c21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "enroll_tokens", sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("enroll_tokens", sa.Column("issued_by_admin_key_id", sa.UUID(), nullable=True))
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_enroll_tokens_issued_by_admin_key_id",
            "enroll_tokens",
            "admin_keys",
            ["issued_by_admin_key_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_index("ix_enroll_tokens_created_at", "enroll_tokens", ["created_at"], unique=False)
    op.create_index("ix_enroll_tokens_used_at", "enroll_tokens", ["used_at"], unique=False)
    op.create_index("ix_enroll_tokens_revoked_at", "enroll_tokens", ["revoked_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_enroll_tokens_revoked_at", table_name="enroll_tokens")
    op.drop_index("ix_enroll_tokens_used_at", table_name="enroll_tokens")
    op.drop_index("ix_enroll_tokens_created_at", table_name="enroll_tokens")
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.drop_constraint(
            "fk_enroll_tokens_issued_by_admin_key_id", "enroll_tokens", type_="foreignkey"
        )
    op.drop_column("enroll_tokens", "issued_by_admin_key_id")
    op.drop_column("enroll_tokens", "revoked_at")
