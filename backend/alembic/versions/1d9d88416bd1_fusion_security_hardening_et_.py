"""fusion security-hardening et fundamental-analysis

Revision ID: 1d9d88416bd1
Revises: aa520327e529, f7a1c2d3e4b5
Create Date: 2026-12-02 22:23:04.613952

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1d9d88416bd1'
down_revision: Union[str, Sequence[str], None] = ('aa520327e529', 'f7a1c2d3e4b5')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
