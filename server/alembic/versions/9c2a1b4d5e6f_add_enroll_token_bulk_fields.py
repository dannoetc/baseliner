"""add bulk enroll token fields

Revision ID: 9c2a1b4d5e6f
Revises: 1767475649
Create Date: 2025-03-11
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Use portable JSON with postgres JSONB variant.
JSON_COL = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

# revision identifiers, used by Alembic.
revision: str = "9c2a1b4d5e6f"
down_revision: Union[str, None] = "1767475649"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "enroll_tokens",
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="single"),
    )
    op.add_column("enroll_tokens", sa.Column("max_uses", sa.Integer(), nullable=True))
    op.add_column(
        "enroll_tokens",
        sa.Column("uses_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "enroll_tokens", sa.Column("allowed_prefix", sa.String(length=128), nullable=True)
    )
    op.add_column("enroll_tokens", sa.Column("allowed_tags", JSON_COL, nullable=True))
    op.add_column("enroll_tokens", sa.Column("device_group_id", sa.UUID(), nullable=True))
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.create_foreign_key(
            "fk_enroll_tokens_device_group_id",
            "enroll_tokens",
            "device_groups",
            ["device_group_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.drop_constraint("fk_enroll_tokens_device_group_id", "enroll_tokens", type_="foreignkey")
    op.drop_column("enroll_tokens", "device_group_id")
    op.drop_column("enroll_tokens", "allowed_tags")
    op.drop_column("enroll_tokens", "allowed_prefix")
    op.drop_column("enroll_tokens", "uses_count")
    op.drop_column("enroll_tokens", "max_uses")
    op.drop_column("enroll_tokens", "kind")
