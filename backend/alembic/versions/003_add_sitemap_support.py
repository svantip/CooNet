"""add sitemap_url and feed_type to portals

Revision ID: 003
Revises: 002
Create Date: 2026-03-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("portals", sa.Column("sitemap_url", sa.String(500)))
    op.add_column("portals", sa.Column("feed_type", sa.String(20), server_default="rss"))


def downgrade() -> None:
    op.drop_column("portals", "feed_type")
    op.drop_column("portals", "sitemap_url")
