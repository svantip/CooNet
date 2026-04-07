"""entity_quality: keep only dominant type per entity_text

When an entity appears as multiple types (e.g. "Ukrajina" as LOC and PER),
only the dominant type (most mentions) is kept. The minority type is almost
always a spaCy misclassification.

Revision ID: 006
Revises: 005
Create Date: 2026-04-06
"""
from typing import Sequence, Union

from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_VIEW_SQL = """
CREATE MATERIALIZED VIEW entity_quality AS
WITH base AS (
    SELECT
        e.entity_type,
        e.entity_text,
        COUNT(*)                           AS mention_count,
        COUNT(DISTINCT e.article_id)       AS article_count
    FROM entities e
    GROUP BY e.entity_type, e.entity_text
),
type_totals AS (
    SELECT
        entity_text,
        SUM(mention_count) AS total_mentions
    FROM base
    GROUP BY entity_text
),
consistency AS (
    SELECT
        b.entity_type,
        b.entity_text,
        b.mention_count,
        b.article_count,
        b.mention_count::float / GREATEST(t.total_mentions, 1) AS type_consistency
    FROM base b
    JOIN type_totals t ON b.entity_text = t.entity_text
),
ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (
            PARTITION BY entity_text
            ORDER BY mention_count DESC
        ) AS type_rank
    FROM consistency
)
SELECT
    entity_type,
    entity_text,
    mention_count,
    article_count,
    type_consistency,
    CASE
        WHEN article_count < 3 THEN 0.0
        ELSE LEAST(1.0,
            0.4 * LEAST(article_count / 20.0, 1.0) +
            0.4 * type_consistency +
            0.2 * CASE
                WHEN entity_text LIKE '%% %%' THEN 1.0
                WHEN entity_type != 'PER'     THEN 0.5
                ELSE 0.0
            END
        )
    END AS quality_score
FROM ranked
WHERE type_rank = 1
"""

# Original view SQL from migration 005 (without dominant-type filter)
_OLD_VIEW_SQL = """
CREATE MATERIALIZED VIEW entity_quality AS
WITH base AS (
    SELECT
        e.entity_type,
        e.entity_text,
        COUNT(*)                           AS mention_count,
        COUNT(DISTINCT e.article_id)       AS article_count
    FROM entities e
    GROUP BY e.entity_type, e.entity_text
),
type_totals AS (
    SELECT
        entity_text,
        SUM(mention_count) AS total_mentions
    FROM base
    GROUP BY entity_text
),
consistency AS (
    SELECT
        b.entity_type,
        b.entity_text,
        b.mention_count,
        b.article_count,
        b.mention_count::float / GREATEST(t.total_mentions, 1) AS type_consistency
    FROM base b
    JOIN type_totals t ON b.entity_text = t.entity_text
)
SELECT
    entity_type,
    entity_text,
    mention_count,
    article_count,
    type_consistency,
    CASE
        WHEN article_count < 3 THEN 0.0
        ELSE LEAST(1.0,
            0.4 * LEAST(article_count / 20.0, 1.0) +
            0.4 * type_consistency +
            0.2 * CASE
                WHEN entity_text LIKE '%% %%' THEN 1.0
                WHEN entity_type != 'PER'     THEN 0.5
                ELSE 0.0
            END
        )
    END AS quality_score
FROM consistency
"""


def upgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_quality")
    op.execute(_VIEW_SQL)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_quality_pk "
        "ON entity_quality (entity_type, entity_text)"
    )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_quality")
    op.execute(_OLD_VIEW_SQL)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_quality_pk "
        "ON entity_quality (entity_type, entity_text)"
    )
