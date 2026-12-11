"""backfill organization default project

Revision ID: 5d2b8e4f1a7c
Revises: 9e3c6a1d4b20
Create Date: 2026-12-11 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '5d2b8e4f1a7c'
down_revision: Union[str, None] = '9e3c6a1d4b20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen: the name the API gave the default project when this migration was written.
DEFAULT_PROJECT_NAME = 'Default project'


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        f"""
        INSERT INTO project (name, organization_id, "default", created, updated)
        SELECT '{DEFAULT_PROJECT_NAME}', organization.id, true, now(), now()
        FROM organization
        WHERE NOT EXISTS (SELECT 1 FROM project WHERE project.organization_id = organization.id)
        """
    )


def downgrade() -> None:
    """Downgrade schema.

    Keeps the backfilled projects: nothing tells them apart from the projects created by the API.
    """
