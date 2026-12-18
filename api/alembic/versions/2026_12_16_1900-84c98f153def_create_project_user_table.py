"""create project user table

Revision ID: 84c98f153def
Revises: 1c7e9b3d5a20
Create Date: 2026-12-16 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '84c98f153def'
down_revision: Union[str, None] = '1c7e9b3d5a20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'project_user',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.Enum('ADMIN', 'USER', name='projectuserrole'), nullable=False),
        sa.Column('created', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['project.id'], name=op.f('project_user_project_id_fkey'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], name=op.f('project_user_user_id_fkey'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('project_user_pkey')),
        sa.UniqueConstraint('project_id', 'user_id', name='unique_project_user'),
    )
    op.create_index(op.f('ix_project_user_user_id'), 'project_user', ['user_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema.

    Drops every project user, admins included.
    """
    op.drop_index(op.f('ix_project_user_user_id'), table_name='project_user')
    op.drop_table('project_user')
    op.execute("DROP TYPE projectuserrole")
