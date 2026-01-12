"""add bulk secret encrypted column

Revision ID: 5b6c7d8e9f01
Revises: 4a6b7c8d9e0f
Create Date: 2025-03-11
"""

from __future__ import annotations

import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger(__name__)

# revision identifiers, used by Alembic.
revision: str = "5b6c7d8e9f01"
down_revision: Union[str, None] = "4a6b7c8d9e0f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "enroll_tokens", sa.Column("bulk_secret_encrypted", sa.String(length=1024), nullable=True)
    )

    bind = op.get_bind()
    try:
        from baseliner_server.core.config import settings
        from baseliner_server.core.crypto import encrypt_secret
    except Exception as exc:
        logger.warning("Skipping bulk_secret backfill (imports failed): %s", exc)
        return

    if not settings.bulk_secret_key:
        logger.warning("Skipping bulk_secret backfill (BASELINER_BULK_SECRET_KEY missing)")
        return

    rows = bind.execute(
        sa.text(
            "SELECT id, bulk_secret FROM enroll_tokens "
            "WHERE bulk_secret IS NOT NULL AND bulk_secret_encrypted IS NULL"
        )
    ).fetchall()
    for row in rows:
        encrypted = encrypt_secret(row.bulk_secret)
        bind.execute(
            sa.text("UPDATE enroll_tokens SET bulk_secret_encrypted = :enc WHERE id = :id"),
            {"enc": encrypted, "id": str(row.id)},
        )


def downgrade() -> None:
    op.drop_column("enroll_tokens", "bulk_secret_encrypted")
