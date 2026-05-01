"""filter entity_canonical by a runtime min-articles threshold

Revision ID: 009
Revises: 008
Create Date: 2026-04-12

What this migration does, and why
---------------------------------
The NER pipeline emits a long tail of one-mention surface forms. Each one
becomes an `entity_terms` row that bleeds into Articles, Trends, the Entity
Graph, and worst of all the curation queue — where the operator has to manually
block thousands of junk rows that will never be seen again.

This migration introduces a runtime-tunable lower bound on article count by:

  1. Creating a SQL function `get_entity_min_articles()` that reads from
     `app_settings` (key `entity_min_articles`), falling back to 2.

  2. Recreating the `entity_canonical` materialized view with a HAVING clause
     that calls the function. Because the function is STABLE, it is re-evaluated
     every time the view is REFRESHed — so changing the setting + refreshing
     instantly reshapes what every read path sees, with no schema change.

The `entity_terms` table is left untouched, so curation can still read
sub-threshold rows directly when the operator explicitly asks for them.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_GET_MIN_ARTICLES_FN = """
CREATE OR REPLACE FUNCTION get_entity_min_articles() RETURNS integer
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        (SELECT value::integer FROM app_settings WHERE key = 'entity_min_articles'),
        2
    )
$$
"""

_ENTITY_CANONICAL_VIEW_FILTERED = """
CREATE MATERIALIZED VIEW entity_canonical AS
WITH resolved AS (
    SELECT
        m.article_id,
        COALESCE(c.id,          t.id)          AS canonical_term_id,
        COALESCE(c.entity_type, t.entity_type) AS entity_type,
        COALESCE(c.entity_text, t.entity_text) AS entity_text
    FROM entity_mentions m
    JOIN entity_terms t      ON t.id = m.term_id
    LEFT JOIN entity_terms c ON c.id = t.canonical_id
    WHERE NOT t.blocked
      AND (c.id IS NULL OR NOT c.blocked)
)
SELECT
    entity_type,
    entity_text,
    COUNT(*)                    AS mention_count,
    COUNT(DISTINCT article_id)  AS article_count,
    CASE
        WHEN COUNT(DISTINCT article_id) < 3 THEN 0.0
        ELSE LEAST(1.0,
            0.4 * LEAST(COUNT(DISTINCT article_id) / 20.0, 1.0) +
            0.4 +
            0.2 * CASE
                WHEN entity_text LIKE '%% %%' THEN 1.0
                WHEN entity_type != 'PER'     THEN 0.5
                ELSE 0.0
            END
        )
    END AS quality_score
FROM resolved
GROUP BY entity_type, entity_text
HAVING COUNT(DISTINCT article_id) >= get_entity_min_articles()
"""

_ENTITY_CANONICAL_VIEW_UNFILTERED = """
CREATE MATERIALIZED VIEW entity_canonical AS
WITH resolved AS (
    SELECT
        m.article_id,
        COALESCE(c.id,          t.id)          AS canonical_term_id,
        COALESCE(c.entity_type, t.entity_type) AS entity_type,
        COALESCE(c.entity_text, t.entity_text) AS entity_text
    FROM entity_mentions m
    JOIN entity_terms t      ON t.id = m.term_id
    LEFT JOIN entity_terms c ON c.id = t.canonical_id
    WHERE NOT t.blocked
      AND (c.id IS NULL OR NOT c.blocked)
)
SELECT
    entity_type,
    entity_text,
    COUNT(*)                    AS mention_count,
    COUNT(DISTINCT article_id)  AS article_count,
    CASE
        WHEN COUNT(DISTINCT article_id) < 3 THEN 0.0
        ELSE LEAST(1.0,
            0.4 * LEAST(COUNT(DISTINCT article_id) / 20.0, 1.0) +
            0.4 +
            0.2 * CASE
                WHEN entity_text LIKE '%% %%' THEN 1.0
                WHEN entity_type != 'PER'     THEN 0.5
                ELSE 0.0
            END
        )
    END AS quality_score
FROM resolved
GROUP BY entity_type, entity_text
"""


def upgrade() -> None:
    op.execute(_GET_MIN_ARTICLES_FN)
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_canonical")
    op.execute(_ENTITY_CANONICAL_VIEW_FILTERED)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_canonical_pk "
        "ON entity_canonical (entity_type, entity_text)"
    )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_canonical")
    op.execute(_ENTITY_CANONICAL_VIEW_UNFILTERED)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_canonical_pk "
        "ON entity_canonical (entity_type, entity_text)"
    )
    op.execute("DROP FUNCTION IF EXISTS get_entity_min_articles()")
