"""add edenai type

Revision ID: a837d4b78bd9
Revises: 2b8e23234402
Create Date: 2026-12-02 12:16:54.924958

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a837d4b78bd9'
down_revision: Union[str, None] = '2b8e23234402'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TYPE providertype ADD VALUE IF NOT EXISTS 'EDENAI';")


def downgrade() -> None:
    """Downgrade schema."""
    # PostgreSQL keeps a value once added to an enum, and the rows holding it stay valid.
    pass
