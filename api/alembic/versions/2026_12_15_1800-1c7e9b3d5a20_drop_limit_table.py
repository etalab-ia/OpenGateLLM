"""drop limit table

Revision ID: 1c7e9b3d5a20
Revises: b4d17c9e2f60
Create Date: 2026-12-15 18:00:00.000000

Contract migration: since `ec25b02dc103`, a user's limits come from their plan (`plan_policy`), and nothing reads or
writes `limit` anymore. The table and the `limittype` enum go.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "1c7e9b3d5a20"
down_revision: str | None = "b4d17c9e2f60"
branch_labels = None
depends_on = None

limittype_enum = sa.Enum("TPM", "TPD", "RPM", "RPD", name="limittype")


def upgrade() -> None:
    op.drop_table("limit")
    limittype_enum.drop(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """Recreates the `limit` table and refills it from the plan named like each role, which `ec25b02dc103` gave its users.

    Each policy becomes one row per limit type holding the policy's value, the limits the current release reads from
    `plan_policy`: the previous release then applies the same limits. Plans named like no role are not carried back.
    """
    limittype_enum.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "limit",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("router_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.Enum("TPM", "TPD", "RPM", "RPD", name="limittype", create_type=False), nullable=False),
        sa.Column("value", sa.Integer(), nullable=True),
        sa.Column("created", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["role.id"], name=op.f("limit_role_id_fkey"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["router_id"], ["router.id"], name=op.f("limit_router_id_fkey"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("limit_pkey")),
        sa.UniqueConstraint("role_id", "router_id", "type", name="unique_rate_limit_per_role"),
    )
    op.execute(
        """
        INSERT INTO "limit" (role_id, router_id, type, value)
        SELECT role.id, plan_policy.router_id, limit_type.type::limittype,
            CASE limit_type.type
                WHEN 'TPM' THEN plan_policy.tpm
                WHEN 'TPD' THEN plan_policy.tpd
                WHEN 'RPM' THEN plan_policy.rpm
                WHEN 'RPD' THEN plan_policy.rpd
            END
        FROM role
        JOIN plan ON plan.name = role.name
        JOIN plan_policy ON plan_policy.plan_id = plan.id
        CROSS JOIN (VALUES ('TPM'), ('TPD'), ('RPM'), ('RPD')) AS limit_type(type)
        """
    )
