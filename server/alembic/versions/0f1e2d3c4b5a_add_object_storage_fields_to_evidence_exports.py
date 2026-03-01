"""add object storage metadata fields to evidence exports

Revision ID: 0f1e2d3c4b5a
Revises: f6b7c8d9e0f1
Create Date: 2026-02-28 21:10:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0f1e2d3c4b5a"
down_revision = "f6b7c8d9e0f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evidence_exports",
        sa.Column(
            "storage_backend", sa.String(length=32), nullable=False, server_default="filesystem"
        ),
    )
    op.add_column(
        "evidence_exports",
        sa.Column("object_key", sa.String(length=1024), nullable=True),
    )
    op.add_column(
        "evidence_exports",
        sa.Column(
            "content_type",
            sa.String(length=128),
            nullable=False,
            server_default="application/zip",
        ),
    )
    op.add_column(
        "evidence_exports",
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "evidence_exports",
        sa.Column("checksum_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "evidence_exports",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_evidence_exports_object_key", "evidence_exports", ["object_key"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_evidence_exports_object_key", table_name="evidence_exports")
    op.drop_column("evidence_exports", "expires_at")
    op.drop_column("evidence_exports", "checksum_sha256")
    op.drop_column("evidence_exports", "file_size_bytes")
    op.drop_column("evidence_exports", "content_type")
    op.drop_column("evidence_exports", "object_key")
    op.drop_column("evidence_exports", "storage_backend")
