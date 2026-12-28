"""make user role_id nullable

Revision ID: 7f4b2d9c6e13
Revises: cfc3d8ee2536
Create Date: 2026-12-28 10:00:00.000000

Users created through the API no longer have a role: their rights are the platform relations they hold in OpenFGA.
The roles already assigned are kept until the `role` table goes.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "7f4b2d9c6e13"
down_revision: str | None = "cfc3d8ee2536"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("user", "role_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    """Gives the users without a role a `without_role` role, created without permissions if there are any such users.

    Their rights are not copied back to Postgres: they stay in OpenFGA.
    """
    op.execute(
        """
        INSERT INTO role (name, created, updated)
        SELECT 'without_role', now(), now() WHERE EXISTS (SELECT 1 FROM "user" WHERE role_id IS NULL)
        ON CONFLICT (name) DO NOTHING
        """
    )
    op.execute("""UPDATE "user" SET role_id = (SELECT id FROM role WHERE name = 'without_role') WHERE role_id IS NULL""")
    op.alter_column("user", "role_id", existing_type=sa.Integer(), nullable=False)
