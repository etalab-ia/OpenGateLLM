"""add router qos_max_wait_seconds

Revision ID: 5d2f8a1c7e93
Revises: cfc3d8ee2536
Create Date: 2026-12-23 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5d2f8a1c7e93'
down_revision: Union[str, None] = 'cfc3d8ee2536'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Expand: the wait of a saturated request is bounded in seconds instead of in retries spaced by 0.5 s. The API no
    longer reads router.qos_retries_before_reject, which stays for the release still running during a rolling
    deployment, and is dropped in a later release.
    """
    op.add_column('router', sa.Column('qos_max_wait_seconds', sa.Float(), nullable=True))
    op.execute("UPDATE router SET qos_max_wait_seconds = qos_retries_before_reject * 0.5 WHERE qos_retries_before_reject IS NOT NULL")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('router', 'qos_max_wait_seconds')
