"""drop roles

Revision ID: c4a81e6f0b27
Revises: 7f4b2d9c6e13
Create Date: 2026-12-29 18:00:00.000000

Contract migration: the rights of a user are the platform relations they hold in OpenFGA, and nothing reads roles anymore.
`user.role_id`, the `permission` and `role` tables and the `permissiontype` enum go.

The OpenFGA migration `m001_platform_admins` reads `permission` to find the admins: run it before this revision, which
deletes that data.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "c4a81e6f0b27"
down_revision: str | None = "7f4b2d9c6e13"
branch_labels = None
depends_on = None

permissiontype_enum = sa.Enum("ADMIN", "READ_METRIC", "PROVIDE_MODELS", name="permissiontype")


def upgrade() -> None:
    op.drop_column("user", "role_id")
    op.drop_table("permission")
    op.drop_table("role")
    permissiontype_enum.drop(op.get_bind(), checkfirst=False)


def downgrade() -> None:
    """Recreates the roles with a single `without_role` role, without permissions, given to every user.

    The former roles and their permissions are lost. The admin rights stay in OpenFGA and are not copied back to Postgres.
    """
    op.create_table(
        "role",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("role_pkey")),
    )
    op.create_index(op.f("ix_role_name"), "role", ["name"], unique=True)
    op.create_table(
        "permission",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("permission", permissiontype_enum, nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["role.id"], name=op.f("permission_role_id_fkey"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("permission_pkey")),
        sa.UniqueConstraint("role_id", "permission", name="unique_permission_per_role"),
    )
    op.add_column("user", sa.Column("role_id", sa.Integer(), nullable=True))
    op.execute("""INSERT INTO role (name) SELECT 'without_role' WHERE EXISTS (SELECT 1 FROM "user")""")
    op.execute("""UPDATE "user" SET role_id = (SELECT id FROM role WHERE name = 'without_role')""")
    op.create_foreign_key(op.f("user_role_id_fkey"), "user", "role", ["role_id"], ["id"], ondelete="RESTRICT")
