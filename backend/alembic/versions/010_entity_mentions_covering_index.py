"""add (term_id, article_id) covering index on entity_mentions

Revision ID: 010
Revises: 009
Create Date: 2026-04-14

Why
---
Every entity-aware stats endpoint joins `entity_mentions` → `entity_terms`
and `entity_mentions` → `articles`. The existing single-column indexes on
`article_id` and `term_id` cover one direction each; a composite index on
`(term_id, article_id)` lets Postgres satisfy both the term lookup and the
article join with one index scan, and enables index-only scans for the
aggregation queries in `canonical_mentions_subquery()`.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "010"
down_revision: Union[str, None] = "009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "idx_entity_mentions_term_article",
        "entity_mentions",
        ["term_id", "article_id"],
    )


def downgrade() -> None:
    op.drop_index("idx_entity_mentions_term_article", "entity_mentions")
