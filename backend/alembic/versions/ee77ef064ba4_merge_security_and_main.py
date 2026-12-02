"""merge security and main

Revision ID: ee77ef064ba4
Revises: e548a6437867, f4c65df0d983
Create Date: 2026-11-22 00:45:57.141430

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ee77ef064ba4'
down_revision: Union[str, Sequence[str], None] = ('e548a6437867', 'f4c65df0d983')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
