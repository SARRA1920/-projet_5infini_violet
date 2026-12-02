"""add shock_day to ai_runs

Revision ID: c2d3e4f5a6b7
Revises: 1d9d88416bd1
Create Date: 2026-12-02 23:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c2d3e4f5a6b7'
down_revision: Union[str, Sequence[str], None] = '1d9d88416bd1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # server_default temporaire pour les lignes existantes (anciennes parties, choc fixe
    # au jour 31) ; nullable=False puis on retire le defaut, comme les colonnes suivantes
    # n'en ont pas besoin cote application (toujours fournie par le code).
    op.add_column('ai_runs', sa.Column('shock_day', sa.Integer(), nullable=False, server_default='31'))
    op.alter_column('ai_runs', 'shock_day', server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('ai_runs', 'shock_day')
