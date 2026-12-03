"""salle 4 : marche + watchlist multi-actifs + stop/take par actif

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-12-03 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, Sequence[str], None] = 'e4f5a6b7c8d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('multiplayer_rooms', sa.Column('market', sa.String(length=20), nullable=False, server_default='stock'))
    op.add_column('multiplayer_rooms', sa.Column('watchlist', sa.JSON(), nullable=False, server_default='[]'))
    op.alter_column('multiplayer_rooms', 'market', server_default=None)
    op.alter_column('multiplayer_rooms', 'watchlist', server_default=None)

    op.add_column('room_participants', sa.Column('risk_thresholds', sa.JSON(), nullable=False, server_default='{}'))
    op.alter_column('room_participants', 'risk_thresholds', server_default=None)
    op.drop_column('room_participants', 'take_profit_price')
    op.drop_column('room_participants', 'stop_loss_price')

    op.add_column('room_trade_events', sa.Column('symbol', sa.String(length=20), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('room_trade_events', 'symbol')

    op.add_column('room_participants', sa.Column('stop_loss_price', sa.Float(), nullable=True))
    op.add_column('room_participants', sa.Column('take_profit_price', sa.Float(), nullable=True))
    op.drop_column('room_participants', 'risk_thresholds')
    op.drop_column('multiplayer_rooms', 'watchlist')
    op.drop_column('multiplayer_rooms', 'market')
