"""add is_blocked to users

Revision ID: f4c65df0d983
Revises: 75f416768db6
Create Date: 2026-11-20 21:43:07.674977

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f4c65df0d983'
down_revision: Union[str, Sequence[str], None] = '75f416768db6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('is_blocked', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'is_blocked')