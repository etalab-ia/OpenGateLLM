"""add project default

Revision ID: 9e3c6a1d4b20
Revises: 80875d6c87ca
Create Date: 2026-12-11 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9e3c6a1d4b20'
down_revision: Union[str, None] = '80875d6c87ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('project', sa.Column('default', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute(
        """
        UPDATE project SET "default" = true
        WHERE id IN (SELECT DISTINCT ON (organization_id) id FROM project ORDER BY organization_id, created, id)
        """
    )
    op.create_index(
        'only_one_default_project_per_organization', 'project', ['organization_id'], unique=True, postgresql_where=sa.text('"default"')
    )


def downgrade() -> None:
    """Downgrade schema.

    Loses which project of each organization is the default one.
    """
    op.drop_index('only_one_default_project_per_organization', table_name='project', postgresql_where=sa.text('"default"'))
    op.drop_column('project', 'default')
