"""add_provider_tokenizer_name

Revision ID: 6f3c9a1d2e47
Revises: 2b8e23234402
Create Date: 2026-11-27 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6f3c9a1d2e47'
down_revision: Union[str, None] = '2b8e23234402'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema.

    Every existing provider gets the built-in `tiktoken_gpt2` tokenizer, and `tokenizer_name` becomes NOT NULL: an admin
    switches a provider to its own tokenizer (a Hugging Face Hub name) through PATCH, and sets an hf_token for a gated one.

    Not expand-only, on purpose: the previous release inserts providers without a `tokenizer_name`, so a provider it
    creates while this release rolls out fails until that release is gone. Provider writes are rare.

    Breaking for API clients: PATCH /v1/admin/providers/{id} requires tokenizer_name and checks it on every update.
    A Hugging Face tokenizer needs the Hub unless it is in the disk cache and HF_HUB_OFFLINE=1.
    """
    op.add_column("provider", sa.Column("tokenizer_name", sa.String(), nullable=True))
    op.add_column("provider", sa.Column("hf_token", sa.String(), nullable=True))
    op.execute("UPDATE provider SET tokenizer_name = 'tiktoken_gpt2'")
    op.alter_column("provider", "tokenizer_name", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    """Downgrade schema.

    Loses the tokenizer names and the Hugging Face tokens.
    """
    op.drop_column("provider", "hf_token")
    op.drop_column("provider", "tokenizer_name")
