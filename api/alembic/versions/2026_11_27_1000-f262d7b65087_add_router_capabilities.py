"""add_router_capabilities

Revision ID: f262d7b65087
Revises: 2b8e23234402
Create Date: 2026-11-27 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f262d7b65087'
down_revision: Union[str, None] = '2b8e23234402'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Expand: the router declares the capabilities its providers must match. The provider columns stay, the previous
    release reads them during a rolling deployment.
    """
    op.add_column("router", sa.Column("vector_size", sa.Integer(), nullable=True))
    op.add_column("router", sa.Column("max_context_length", sa.Integer(), nullable=True))

    op.execute("""
        DO $$
        DECLARE inconsistent_routers text;
        BEGIN
            SELECT string_agg(router.name, ', ' ORDER BY router.name) INTO inconsistent_routers
            FROM router
            WHERE router.id IN (
                SELECT router_id FROM provider
                GROUP BY router_id
                HAVING count(DISTINCT coalesce(vector_size, -1)) > 1 OR count(DISTINCT coalesce(max_context_length, -1)) > 1
            );
            IF inconsistent_routers IS NOT NULL THEN
                RAISE EXCEPTION 'The providers of the following routers have inconsistent vector_size or max_context_length: %', inconsistent_routers;
            END IF;
        END $$;
    """)

    op.execute("""
        UPDATE router
        SET vector_size = first_provider.vector_size, max_context_length = first_provider.max_context_length
        FROM (
            SELECT DISTINCT ON (router_id) router_id, vector_size, max_context_length
            FROM provider
            ORDER BY router_id, id
        ) AS first_provider
        WHERE router.id = first_provider.router_id
    """)


def downgrade() -> None:
    """Downgrade schema.

    Loses the capabilities declared on routers that have no provider yet: upgraded again, these routers take them from
    their first provider.
    """
    op.drop_column("router", "max_context_length")
    op.drop_column("router", "vector_size")
