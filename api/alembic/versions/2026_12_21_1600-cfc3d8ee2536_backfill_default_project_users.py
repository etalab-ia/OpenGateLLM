"""backfill default project users

Revision ID: cfc3d8ee2536
Revises: 3106f9c56770
Create Date: 2026-12-21 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'cfc3d8ee2536'
down_revision: Union[str, None] = '3106f9c56770'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    """Upgrade schema.

    Adds every user to the default project of their organization as a user, unless they already belong to it: an
    admin of the default project stays admin.
    """
    op.execute(
        """
        INSERT INTO project_user (project_id, user_id, role, created)
        SELECT project.id, "user".id, 'USER', now()
        FROM "user"
        JOIN project ON project.organization_id = "user".organization_id AND project."default"
        ON CONFLICT ON CONSTRAINT unique_project_user DO NOTHING
        """
    )


def downgrade() -> None:
    """Downgrade schema.

    Keeps the backfilled project users: nothing tells them apart from the ones added by the API.
    """
