"""Query-time entity canonicalization + quality filtering.

Reads from the `entity_canonical` materialized view created by migration 008.
The view already applies aliasing (via `canonical_id`) and blocking from the
`entity_terms` curation state, and exposes a precomputed `quality_score`.

For per-mention aggregations (daily series, portal cross-tabs, co-occurrences)
use `canonical_mentions_subquery()`, which flattens `entity_mentions` →
`entity_terms` (with canonical alias fold-in and blocked filter). Pass a
`since` cutoff so the date filter pushes into the mention scan; callers that
need quality filtering should join or semijoin against `entity_canonical`
at the outer query level, not here.
"""

from datetime import datetime

from sqlalchemy import Column, Float, Integer, MetaData, String, Table, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Article, EntityMention, EntityTerm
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
    Column("quality_score", Float),
)


def canonical_subquery(min_quality: float):
    """Return a subquery of canonical entity_text values passing the threshold."""
    return (
        select(entity_canonical_table.c.entity_text)
        .where(entity_canonical_table.c.quality_score >= min_quality)
    )


def canonical_mentions_subquery(since: datetime | None = None):
    """Subquery of (article_id, entity_type, entity_text) for non-blocked
    mentions, with aliases folded into their canonical term.

    If `since` is provided, the article-date filter is pushed into the mention
    scan via a join on `articles.published >= since`. Callers should always
    pass a cutoff when one is known — it's the single biggest win for
    entity-aware aggregations on a growing corpus.

    The quality-score / min-articles filter is NOT applied here. Callers that
    need it should join or semijoin against `entity_canonical` at the outer
    query level, so the filter runs once on aggregated rows rather than per
    mention.
    """
    t = aliased(EntityTerm)
    c = aliased(EntityTerm)
    canon_type = func.coalesce(c.entity_type, t.entity_type)
    canon_text = func.coalesce(c.entity_text, t.entity_text)
    q = (
        select(
            EntityMention.article_id.label("article_id"),
            canon_type.label("entity_type"),
            canon_text.label("entity_text"),
        )
        .select_from(EntityMention)
        .join(t, t.id == EntityMention.term_id)
        .outerjoin(c, c.id == t.canonical_id)
        .where(~t.blocked)
        .where(or_(c.id.is_(None), ~c.blocked))
    )
    if since is not None:
        q = q.join(Article, Article.id == EntityMention.article_id).where(
            Article.published >= since
        )
    return q.subquery()
