"""Add api_keys table for X-API-Key auth.

Revision ID: 020
Revises: 019

Stores hashes of API keys (never plaintext).  One row carries
``is_primary = true`` and is the key the SPA uses by default; additional
rows are named secondary keys minted for external use (CLI scripts,
MCP clients, etc.).  A partial unique index enforces "at most one
non-revoked primary at any time".
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "020"
down_revision: Union[str, None] = "019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("prefix", sa.String(8), nullable=False),
        sa.Column(
            "is_primary",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"])
    op.create_index(
        "ix_api_keys_one_primary",
        "api_keys",
        ["is_primary"],
        unique=True,
        postgresql_where=sa.text("is_primary = true AND revoked_at IS NULL"),
        sqlite_where=sa.text("is_primary = 1 AND revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_api_keys_one_primary", table_name="api_keys")
    op.drop_index("ix_api_keys_key_hash", table_name="api_keys")
    op.drop_table("api_keys")
