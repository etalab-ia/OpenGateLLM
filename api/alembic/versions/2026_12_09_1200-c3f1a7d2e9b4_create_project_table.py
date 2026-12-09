"""create project table

Revision ID: c3f1a7d2e9b4
Revises: a837d4b78bd9
Create Date: 2026-12-09 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3f1a7d2e9b4'
down_revision: Union[str, None] = 'a837d4b78bd9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'project',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('organization_id', sa.Integer(), nullable=False),
        sa.Column('created', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organization.id'], name=op.f('project_organization_id_fkey'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('project_pkey')),
    )
    op.create_index(op.f('ix_project_organization_id'), 'project', ['organization_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema.

    Drops every project.
    """
    op.drop_index(op.f('ix_project_organization_id'), table_name='project')
    op.drop_table('project')
