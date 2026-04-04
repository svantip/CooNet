"""add missing FK indexes, drop unused notification_config table

Revision ID: 004
Revises: 003
Create Date: 2026-03-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("idx_entities_article_id", "entities", ["article_id"])
    op.create_index("idx_scrape_run_portals_run_id", "scrape_run_portals", ["run_id"])
    op.create_index("idx_scrape_run_portals_portal_id", "scrape_run_portals", ["portal_id"])
    op.drop_table("notification_config")


def downgrade() -> None:
    op.create_table(
        "notification_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("config", JSONB, nullable=False),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("notify_on", ARRAY(sa.String), default=["failure"]),
    )
    op.drop_index("idx_scrape_run_portals_portal_id", "scrape_run_portals")
    op.drop_index("idx_scrape_run_portals_run_id", "scrape_run_portals")
    op.drop_index("idx_entities_article_id", "entities")
