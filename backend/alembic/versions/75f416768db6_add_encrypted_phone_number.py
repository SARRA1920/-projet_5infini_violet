
"""add encrypted phone_number

Revision ID: 75f416768db6
Revises: 2e4a809d8117
Create Date: 2026-11-17 17:53:53.707924

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.encryption import EncryptedString


# revision identifiers, used by Alembic.
revision: str = '75f416768db6'
down_revision: Union[str, Sequence[str], None] = '2e4a809d8117'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'users',
        sa.Column('phone_number', EncryptedString(length=255), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'phone_number')
