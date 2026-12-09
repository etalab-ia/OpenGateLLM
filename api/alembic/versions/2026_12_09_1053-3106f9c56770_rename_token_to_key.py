"""Rename Token to Key

Revision ID: 3106f9c56770
Revises: a837d4b78bd9
Create Date: 2026-12-09 10:53:39.977625

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '3106f9c56770'
down_revision: Union[str, None] = 'a837d4b78bd9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Expand: token is renamed to key, and a view named token keeps the previous release working during a rolling
    deployment. The view is simple, so Postgres makes it writable, and it exposes key.value under its old name token.
    The foreign key of usage follows the renamed table.
    """
    op.rename_table("token", "key")
    op.alter_column("key", "token", new_column_name="value")
    op.execute("ALTER SEQUENCE token_id_seq RENAME TO key_id_seq")
    op.execute("ALTER INDEX ix_token_id RENAME TO ix_key_id")
    op.execute("ALTER TABLE key RENAME CONSTRAINT token_pkey TO key_pkey")
    op.execute("ALTER TABLE key RENAME CONSTRAINT token_user_id_fkey TO key_user_id_fkey")
    op.execute("CREATE VIEW token AS SELECT id, user_id, name, value AS token, expires, created, revoked FROM key")

    op.alter_column("usage", "token_id", new_column_name="key_id")
    op.alter_column("usage", "token_name", new_column_name="key_name")
    op.execute("ALTER INDEX ix_usage_token_id RENAME TO ix_usage_key_id")
    op.execute("ALTER TABLE usage RENAME CONSTRAINT usage_token_id_fkey TO usage_key_id_fkey")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE usage RENAME CONSTRAINT usage_key_id_fkey TO usage_token_id_fkey")
    op.execute("ALTER INDEX ix_usage_key_id RENAME TO ix_usage_token_id")
    op.alter_column("usage", "key_name", new_column_name="token_name")
    op.alter_column("usage", "key_id", new_column_name="token_id")

    op.execute("DROP VIEW token")
    op.execute("ALTER TABLE key RENAME CONSTRAINT key_user_id_fkey TO token_user_id_fkey")
    op.execute("ALTER TABLE key RENAME CONSTRAINT key_pkey TO token_pkey")
    op.execute("ALTER INDEX ix_key_id RENAME TO ix_token_id")
    op.execute("ALTER SEQUENCE key_id_seq RENAME TO token_id_seq")
    op.alter_column("key", "value", new_column_name="token")
    op.rename_table("key", "token")
