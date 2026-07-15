"""Query-time entity canonicalization + quality filtering.

Reads from two materialized views built by migration 023:

* `entity_canonical` — one row per canonical (entity_type, entity_text) with
  `mention_count`, `article_count`, `title_article_count`, and a boolean
  `is_quality` (the keep/drop gate; see the migration for the rule). Ranking is
  always `mention_count` — `is_quality` only decides visibility.

* `resolved_mentions` — non-blocked `entity_mentions` with aliases folded into
  their canonical term and the article `published` date attached, indexed for
  the analytics aggregations. `canonical_mentions_subquery()` reads it instead of
  re-folding `entity_mentions` → `entity_terms` on every call.
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    select,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.runtime_settings import get_setting

ENTITY_MIN_ARTICLES_KEY = "entity_min_articles"
_ENTITY_MIN_ARTICLES_DEFAULT = 2


async def get_entity_min_articles(db: AsyncSession) -> int:
    """Resolve the runtime entity_min_articles setting, falling back to 2."""
    try:
        raw = await get_setting(db, ENTITY_MIN_ARTICLES_KEY)
        if raw is None or raw == "":
            return _ENTITY_MIN_ARTICLES_DEFAULT
        return max(1, int(raw))
    except (ValueError, TypeError):
        return _ENTITY_MIN_ARTICLES_DEFAULT

metadata = MetaData()

entity_canonical_table = Table(
    "entity_canonical",
    metadata,
    Column("entity_type", String, primary_key=True),
    Column("entity_text", String, primary_key=True),
    Column("mention_count", Integer),
    Column("article_count", Integer),
    Column("title_article_count", Integer),
    Column("is_quality", Boolean),
)

resolved_mentions_table = Table(
    "resolved_mentions",
    metadata,
    Column("mention_id", Integer, primary_key=True),
    Column("article_id", Integer),
    Column("published", DateTime(timezone=True)),
    Column("entity_type", String),
    Column("entity_text", String),
)


async def refresh_entity_views(db: AsyncSession) -> None:
    """Refresh both entity materialized views so read paths stay consistent.

    `entity_canonical` (the quality-gated canonical set) and `resolved_mentions`
    (the alias-folded mention feed for analytics) are refreshed together after
    any curation, scrape, or setting change. `REFRESH ... CONCURRENTLY` must run
    as a lone statement outside a transaction block, so pending work is committed
    first and each refresh is bracketed by a commit.
    """
    await db.commit()
    await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical"))
    await db.commit()
    await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY resolved_mentions"))
    await db.commit()


def canonical_is_quality_subquery():
    """Subquery of canonical entity_text values that pass the quality gate."""
    return select(entity_canonical_table.c.entity_text).where(
        entity_canonical_table.c.is_quality
    )


def canonical_mentions_subquery(since: datetime | None = None):
    """Subquery of (article_id, entity_type, entity_text) for non-blocked
    mentions, with aliases already folded into their canonical term.

    Reads the pre-folded, indexed `resolved_mentions` materialized view. If
    `since` is provided, the article-date filter uses the view's indexed
    `published` column. The quality gate is NOT applied here — callers that need
    it should join or semijoin against `entity_canonical` at the outer query
    level, so it runs once on aggregated rows rather than per mention.
    """
    rm = resolved_mentions_table
    q = select(
        rm.c.article_id.label("article_id"),
        rm.c.entity_type.label("entity_type"),
        rm.c.entity_text.label("entity_text"),
    )
    if since is not None:
        q = q.where(rm.c.published >= since)
    return q.subquery()
