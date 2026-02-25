"""add remediation terminal metadata fields

Revision ID: c1d2e3f4a5b6
Revises: b2c3d4e5f6a7
Create Date: 2026-02-24
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c1d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "remediation_playbook_runs",
        sa.Column("terminal_reason", sa.String(length=96), nullable=True),
    )
    op.add_column(
        "remediation_playbook_runs",
        sa.Column(
            "human_action_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "remediation_playbook_runs",
        sa.Column("human_action_hint", sa.Text(), nullable=True),
    )
    op.add_column(
        "remediation_playbook_runs",
        sa.Column("last_transition_at", sa.DateTime(timezone=True), nullable=True),
    )
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        op.alter_column(
            "remediation_playbook_runs",
            "human_action_required",
            server_default=None,
        )


def downgrade() -> None:
    op.drop_column("remediation_playbook_runs", "last_transition_at")
    op.drop_column("remediation_playbook_runs", "human_action_hint")
    op.drop_column("remediation_playbook_runs", "human_action_required")
    op.drop_column("remediation_playbook_runs", "terminal_reason")
