"""add financial_statements

Revision ID: f7a1c2d3e4b5
Revises: b1c2d3e4f5a6
Create Date: 2026-12-02 16:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f7a1c2d3e4b5'
down_revision: Union[str, Sequence[str], None] = 'b1c2d3e4f5a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Si la table a déjà été créée à la main en local, on ne la recrée pas.
    if sa.inspect(op.get_bind()).has_table('financial_statements'):
        return
    op.create_table(
        'financial_statements',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('asset_id', sa.Integer(), nullable=False),
        sa.Column('fiscal_year', sa.Integer(), nullable=False),
        sa.Column('sector', sa.String(length=60), nullable=False),
        sa.Column('revenue', sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column('net_income', sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column('total_equity', sa.Numeric(precision=20, scale=2), nullable=False),
        sa.Column('total_debt', sa.Numeric(precision=20, scale=2), nullable=True),
        sa.Column('shares_outstanding', sa.BigInteger(), nullable=False),
        sa.Column('dividend_per_share', sa.Numeric(precision=12, scale=4), nullable=True),
        sa.ForeignKeyConstraint(['asset_id'], ['assets.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('asset_id', 'fiscal_year', name='uq_statement_asset_year'),
    )
    op.create_index(op.f('ix_financial_statements_asset_id'), 'financial_statements', ['asset_id'], unique=False)
    op.create_index(op.f('ix_financial_statements_sector'), 'financial_statements', ['sector'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_financial_statements_sector'), table_name='financial_statements')
    op.drop_index(op.f('ix_financial_statements_asset_id'), table_name='financial_statements')
    op.drop_table('financial_statements')