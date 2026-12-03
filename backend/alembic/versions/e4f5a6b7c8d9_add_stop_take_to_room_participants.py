"""add stop_loss_price and take_profit_price to room_participants

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-12-03 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e4f5a6b7c8d9'
down_revision: Union[str, Sequence[str], None] = 'd3e4f5a6b7c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('room_participants', sa.Column('stop_loss_price', sa.Float(), nullable=True))
    op.add_column('room_participants', sa.Column('take_profit_price', sa.Float(), nullable=True))
    op.add_column('room_trade_events', sa.Column('note', sa.String(length=40), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('room_trade_events', 'note')
    op.drop_column('room_participants', 'take_profit_price')
    op.drop_column('room_participants', 'stop_loss_price')
