"""merge security and main 2

Revision ID: aa520327e529
Revises: b1c2d3e4f5a6, ee77ef064ba4
Create Date: 2026-12-02 13:22:43.912291

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'aa520327e529'
down_revision: Union[str, Sequence[str], None] = ('b1c2d3e4f5a6', 'ee77ef064ba4')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
