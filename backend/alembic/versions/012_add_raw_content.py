"""Add raw_content column to articles

Revision ID: 012
Revises: 011
Create Date: 2026-04-16
"""

from alembic import op
import sqlalchemy as sa

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("raw_content", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "raw_content")
