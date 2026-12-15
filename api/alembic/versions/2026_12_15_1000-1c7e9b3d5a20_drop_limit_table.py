"""drop limit table

Revision ID: 1c7e9b3d5a20
Revises: ec25b02dc103
Create Date: 2026-12-15 10:00:00.000000

Contract migration: role limits were copied into `plan` / `plan_policy` by
`ec25b02dc103`, and nothing reads or writes `limit` anymore. The table and the
`limittype` enum go.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "1c7e9b3d5a20"
down_revision: str | None = "ec25b02dc103"
branch_labels = None
depends_on = None

limittype_enum = sa.Enum("TPM", "TPD", "RPM", "RPD", name="limittype")


def upgrade() -> None:
    op.drop_table("limit")
    limittype_enum.drop(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """Recreates the `limit` table empty. Role limits are lost: they live in plans (`plan_policy`) since `ec25b02dc103`."""
    limittype_enum.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "limit",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("router_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.Enum("TPM", "TPD", "RPM", "RPD", name="limittype", create_type=False), nullable=False),
        sa.Column("value", sa.Integer(), nullable=True),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["role.id"], name=op.f("limit_role_id_fkey"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["router_id"], ["router.id"], name=op.f("limit_router_id_fkey"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("limit_pkey")),
        sa.UniqueConstraint("role_id", "router_id", "type", name="unique_rate_limit_per_role"),
    )
