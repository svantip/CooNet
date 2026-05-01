"""Add junk_patterns table for user-defined content cleaning patterns.

Revision ID: 011
Revises: 010
"""
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "junk_patterns",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("pattern", sa.Text, nullable=False, unique=True),
        sa.Column("description", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_applied_at", sa.DateTime(timezone=True)),
        sa.Column(
            "articles_cleaned",
            sa.Integer,
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_table("junk_patterns")
