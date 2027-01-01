"""alertes de prix : table price_alerts (alertes, protection manuelle, notifications)

Revision ID: c3d4e5f6a7b8
Revises: a1b2c3d4e5f6
Create Date: 2026-12-29 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Alertes de prix one-shot + notifications de déclenchement.

    Une seule table pour trois usages (voir models.PriceAlert) : alerte libre
    depuis la page Marchés, protection manuelle d'une position (avertir au
    lieu de vendre automatiquement) et événements de clôture automatique
    écrits par le planificateur du carnet d'ordre.
    """
    op.create_table(
        'price_alerts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('direction', sa.String(length=10), nullable=False),
        sa.Column('threshold', sa.Numeric(18, 4), nullable=False),
        sa.Column('action', sa.String(length=12), nullable=False, server_default='notify'),
        sa.Column('quantity', sa.Numeric(18, 6), nullable=True),
        sa.Column('label', sa.String(length=20), nullable=False, server_default='alert'),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('seen', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('triggered_at', sa.DateTime(), nullable=True),
        sa.Column('triggered_price', sa.Numeric(18, 4), nullable=True),
        sa.Column('executed_quantity', sa.Numeric(18, 6), nullable=True),
        sa.Column('note', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_price_alerts_user_id', 'price_alerts', ['user_id'])
    op.create_index(
        'ix_price_alerts_user_active',
        'price_alerts',
        ['user_id', 'active'],
    )


def downgrade() -> None:
    """Supprime la table des alertes."""
    op.drop_index('ix_price_alerts_user_active', table_name='price_alerts')
    op.drop_index('ix_price_alerts_user_id', table_name='price_alerts')
    op.drop_table('price_alerts')
