"""add plan tables

Revision ID: 80875d6c87ca
Revises: c3f1a7d2e9b4
Create Date: 2026-12-09 15:17:21.391707

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '80875d6c87ca'
down_revision: Union[str, None] = 'c3f1a7d2e9b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('plan',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('created', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('plan_pkey'))
    )
    op.create_index(op.f('ix_plan_name'), 'plan', ['name'], unique=True)
    op.create_table('plan_policy',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('plan_id', sa.Integer(), nullable=False),
    sa.Column('router_id', sa.Integer(), nullable=False),
    sa.Column('tpm', sa.Integer(), nullable=True),
    sa.Column('tpd', sa.Integer(), nullable=True),
    sa.Column('rpm', sa.Integer(), nullable=True),
    sa.Column('rpd', sa.Integer(), nullable=True),
    sa.Column('created', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['plan_id'], ['plan.id'], name=op.f('plan_policy_plan_id_fkey'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['router_id'], ['router.id'], name=op.f('plan_policy_router_id_fkey'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('plan_policy_pkey')),
    sa.UniqueConstraint('plan_id', 'router_id', name='unique_policy_per_plan_and_router')
    )


def downgrade() -> None:
    """Downgrade schema.

    Drops the plan tables and every plan with its policies.
    """
    op.drop_table('plan_policy')
    op.drop_index(op.f('ix_plan_name'), table_name='plan')
    op.drop_table('plan')
