"""delete token view

Revision ID: f5f9066e9fd7
Revises: cfc3d8ee2536
Create Date: 2026-12-30 11:55:42.893204

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'f5f9066e9fd7'
down_revision: Union[str, None] = 'cfc3d8ee2536'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.
    
    Contract: Delete Token view on Key Table,
    which only kept the releases before 0.9.9 working after token was renamed to key.
    """

    op.execute("DROP VIEW token")

def downgrade() -> None:
    """Downgrade schema."""

    op.execute("CREATE VIEW token AS SELECT id, user_id, name, value AS token, expires, created, revoked FROM key")
