"""add user plan_id

Revision ID: ec25b02dc103
Revises: 80875d6c87ca
Create Date: 2026-12-10 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ec25b02dc103'
down_revision: Union[str, None] = '80875d6c87ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Creates one plan per role (same name, same limits) and gives every user the plan of their role. A plan whose name
    already existed before this migration is reused untouched: its policies are not rewritten. A missing limit keeps
    its meaning for roles: a missing TPM or TPD is unlimited (NULL), a missing RPM or RPD blocks (0), as the rate
    limiter treats them today.

    Expands and contracts at once (sql.mdx rule 1): run it with the previous release stopped, since that release
    inserts users without a plan.
    """
    op.add_column("user", sa.Column("plan_id", sa.Integer(), nullable=True))

    # Policies are written only for the plans this statement creates, returned by the CTE.
    op.execute(
        """
        WITH new_plan AS (
            INSERT INTO plan (name, created, updated)
            SELECT name, now(), now() FROM role WHERE name NOT IN (SELECT name FROM plan)
            RETURNING id, name
        )
        INSERT INTO plan_policy (plan_id, router_id, tpm, tpd, rpm, rpd, created)
        SELECT new_plan.id, "limit".router_id,
            max("limit".value) FILTER (WHERE "limit".type = 'TPM'),
            max("limit".value) FILTER (WHERE "limit".type = 'TPD'),
            CASE WHEN bool_or("limit".type = 'RPM') THEN max("limit".value) FILTER (WHERE "limit".type = 'RPM') ELSE 0 END,
            CASE WHEN bool_or("limit".type = 'RPD') THEN max("limit".value) FILTER (WHERE "limit".type = 'RPD') ELSE 0 END,
            now()
        FROM "limit" JOIN role ON role.id = "limit".role_id JOIN new_plan ON new_plan.name = role.name
        GROUP BY new_plan.id, "limit".router_id
        """
    )
    op.execute('UPDATE "user" SET plan_id = plan.id FROM role, plan WHERE role.id = "user".role_id AND plan.name = role.name')

    op.alter_column("user", "plan_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key("user_plan_id_fkey", "user", "plan", ["plan_id"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    """Downgrade schema.

    Drops the user plan link only; the plans and their policies are kept.
    """
    op.drop_constraint("user_plan_id_fkey", "user", type_="foreignkey")
    op.drop_column("user", "plan_id")
