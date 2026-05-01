"""Add junk_pattern_suggestions cache table.

Revision ID: 019
Revises: 018

Stores precomputed Discover-tab suggestions so the heavy line-split query
doesn't run on every page load.  Refreshed by a scheduled job (and on
demand) and read by GET /junk-patterns/suggestions.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "019"
down_revision: Union[str, None] = "018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "junk_pattern_suggestions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("portal_name", sa.String(100), nullable=False),
        sa.Column("lines", sa.JSON, nullable=False),
        sa.Column("article_count", sa.Integer, nullable=False),
        sa.Column("score", sa.Float, nullable=False),
        sa.Column("avg_position", sa.Float, nullable=False),
        sa.Column("suggested_action", sa.String(32), nullable=False),
        sa.Column("tail_preview", sa.JSON, nullable=False),
        sa.Column("mid_article_warning", sa.Boolean, nullable=False),
        sa.Column("rank", sa.Integer, nullable=False),
    )
    op.create_index(
        "ix_junk_pattern_suggestions_rank",
        "junk_pattern_suggestions",
        ["rank"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_junk_pattern_suggestions_rank",
        table_name="junk_pattern_suggestions",
    )
    op.drop_table("junk_pattern_suggestions")
