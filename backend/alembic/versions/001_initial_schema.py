"""initial schema

Revision ID: 001
Revises:
Create Date: 2026-03-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # pg_trgm extension for fuzzy text search
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "portals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), unique=True, nullable=False),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("feed_url", sa.String(500)),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("last_scraped", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "articles",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("portal_id", sa.Integer, sa.ForeignKey("portals.id"), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("url", sa.String(1000), unique=True, nullable=False),
        sa.Column("published", sa.DateTime(timezone=True)),
        sa.Column("category", sa.String(200)),
        sa.Column("summary", sa.Text),
        sa.Column("content", sa.Text),
        sa.Column("scraped_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("idx_articles_published", "articles", ["published"], postgresql_using="btree")
    op.create_index("idx_articles_portal", "articles", ["portal_id"])
    op.create_index("idx_articles_title_trgm", "articles", ["title"], postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"})
    op.create_index("idx_articles_content_trgm", "articles", ["content"], postgresql_using="gin", postgresql_ops={"content": "gin_trgm_ops"})

    op.create_table(
        "entities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("article_id", sa.Integer, sa.ForeignKey("articles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_text", sa.String(500), nullable=False),
        sa.Column("start_char", sa.Integer),
        sa.Column("end_char", sa.Integer),
    )
    op.create_index("idx_entities_type_text", "entities", ["entity_type", "entity_text"])

    op.create_table(
        "scrape_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(20), default="running"),
        sa.Column("trigger", sa.String(20), default="scheduled"),
        sa.Column("total_portals", sa.Integer, default=0),
        sa.Column("total_articles", sa.Integer, default=0),
        sa.Column("total_errors", sa.Integer, default=0),
        sa.Column("summary", sa.Text),
    )

    op.create_table(
        "scrape_run_portals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("run_id", sa.Integer, sa.ForeignKey("scrape_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("portal_id", sa.Integer, sa.ForeignKey("portals.id"), nullable=False),
        sa.Column("status", sa.String(20)),
        sa.Column("articles_found", sa.Integer, default=0),
        sa.Column("articles_new", sa.Integer, default=0),
        sa.Column("content_fetched", sa.Integer, default=0),
        sa.Column("error_message", sa.Text),
        sa.Column("log_output", sa.Text),
    )

    op.create_table(
        "notification_config",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("config", JSONB, nullable=False),
        sa.Column("is_active", sa.Boolean, default=True),
        sa.Column("notify_on", ARRAY(sa.String), default=["failure"]),
    )


def downgrade() -> None:
    op.drop_table("notification_config")
    op.drop_table("scrape_run_portals")
    op.drop_table("scrape_runs")
    op.drop_table("entities")
    op.drop_table("articles")
    op.drop_table("portals")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
