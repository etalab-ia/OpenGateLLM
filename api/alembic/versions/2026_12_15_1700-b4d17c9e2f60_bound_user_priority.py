"""bound user priority

Revision ID: b4d17c9e2f60
Revises: ec25b02dc103
Create Date: 2026-12-15 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4d17c9e2f60'
down_revision: Union[str, None] = 'ec25b02dc103'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Bounds the priority of a user from 1, the highest, to 10, the lowest. Every existing priority becomes 5: they were
    set when a higher value meant a higher priority, and nothing read them.

    Run it with the previous release stopped, as ec25b02dc103: that release creates users with a priority of 0, which
    the constraint rejects.
    """
    op.alter_column("user", "priority", existing_type=sa.Integer(), existing_nullable=False, server_default="5")
    op.execute('UPDATE "user" SET priority = 5 WHERE priority <> 5')
    op.create_check_constraint("user_priority_check", "user", "priority BETWEEN 1 AND 10")


def downgrade() -> None:
    """Downgrade schema.

    The priorities set before the upgrade are lost: they keep the value they have now.
    """
    op.drop_constraint("user_priority_check", "user", type_="check")
    op.alter_column("user", "priority", existing_type=sa.Integer(), existing_nullable=False, server_default="0")
