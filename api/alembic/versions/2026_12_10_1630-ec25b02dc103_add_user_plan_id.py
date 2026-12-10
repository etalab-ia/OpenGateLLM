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
    already existed before this migration is reused untouched: its policies are not rewritten.
    """
    connection = op.get_bind()
    max_plan_id = connection.execute(sa.text("SELECT COALESCE(MAX(id), 0) FROM plan")).scalar()

    op.add_column("user", sa.Column("plan_id", sa.Integer(), nullable=True))

    connection.execute(
        sa.text(
            "INSERT INTO plan (name, created, updated) "
            "SELECT name, now(), now() FROM role WHERE name NOT IN (SELECT name FROM plan)"
        )
    )
    connection.execute(
        sa.text(
            "INSERT INTO plan_policy (plan_id, router_id, tpm, tpd, rpm, rpd, created) "
            "SELECT plan.id, \"limit\".router_id, "
            "max(\"limit\".value) FILTER (WHERE \"limit\".type = 'TPM'), "
            "max(\"limit\".value) FILTER (WHERE \"limit\".type = 'TPD'), "
            "max(\"limit\".value) FILTER (WHERE \"limit\".type = 'RPM'), "
            "max(\"limit\".value) FILTER (WHERE \"limit\".type = 'RPD'), "
            "now() "
            "FROM \"limit\" JOIN role ON role.id = \"limit\".role_id JOIN plan ON plan.name = role.name "
            "WHERE plan.id > :max_plan_id "
            "GROUP BY plan.id, \"limit\".router_id"
        ),
        {"max_plan_id": max_plan_id},
    )
    connection.execute(
        sa.text(
            'UPDATE "user" SET plan_id = plan.id FROM role, plan WHERE role.id = "user".role_id AND plan.name = role.name'
        )
    )

    op.alter_column("user", "plan_id", existing_type=sa.Integer(), nullable=False)
    op.create_foreign_key("user_plan_id_fkey", "user", "plan", ["plan_id"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    """Downgrade schema.

    Drops the user plan link only; the plans and their policies are kept.
    """
    op.drop_constraint("user_plan_id_fkey", "user", type_="foreignkey")
    op.drop_column("user", "plan_id")
