"""add user plan_id

Revision ID: ec25b02dc103
Revises: 5d2b8e4f1a7c
Create Date: 2026-12-10 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ec25b02dc103'
down_revision: Union[str, None] = '5d2b8e4f1a7c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Creates one plan per role (same name, same limits) and gives every user the plan of their role. A plan whose name
    already existed before this migration is reused untouched: its policies are not rewritten. A created plan takes
    the id of its role, so SSO role ids carry over as plan ids, unless a plan created before this migration already
    holds that id: it then takes a sequence id above every role and plan id. A missing limit keeps
    its meaning for roles: a missing TPM or TPD is unlimited (NULL), a missing RPM or RPD blocks (0), as the rate
    limiter treats them today.

    Expands and contracts at once (sql.mdx rule 1): run it with the previous release stopped, since that release
    inserts users without a plan.
    """
    op.add_column("user", sa.Column("plan_id", sa.Integer(), nullable=True))

    # Explicit ids do not advance the sequence: move it past every role id first, so that neither the fallback ids
    # below nor the plans created later can take the id of a role's plan.
    op.execute(
        """
        SELECT setval(
            pg_get_serial_sequence('plan', 'id'),
            GREATEST(COALESCE((SELECT max(id) FROM plan), 0), COALESCE((SELECT max(id) FROM role), 0)) + 1,
            false
        )
        """
    )
    # Policies are written only for the plans this statement creates, returned by the CTE.
    op.execute(
        """
        WITH new_plan AS (
            INSERT INTO plan (id, name, created, updated)
            SELECT
                CASE WHEN role.id IN (SELECT id FROM plan) THEN nextval(pg_get_serial_sequence('plan', 'id')) ELSE role.id END,
                role.name, now(), now()
            FROM role WHERE role.name NOT IN (SELECT name FROM plan)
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
