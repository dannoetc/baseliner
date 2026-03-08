"""merge migration heads

Revision ID: 9e41e25906a8
Revises: e6f7a8b9c0d1, faf2d2b0c123
Create Date: 2026-03-08 02:24:37.648651

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9e41e25906a8'
down_revision: Union[str, None] = ('e6f7a8b9c0d1', 'faf2d2b0c123')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
