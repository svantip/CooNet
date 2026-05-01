"""MCP server — exposes CooNet articles, portals, and entities to LLMs."""

import re
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastmcp import FastMCP
from pydantic import BeforeValidator
from sqlalchemy import Column, Float, Integer, MetaData, String, Table, func, or_, select
from sqlalchemy.orm import aliased, load_only, selectinload

from coonet_mcp.database import init_database, get_session_factory
from coonet_mcp.models import Article, EntityMention, EntityTerm, Portal

# Lightweight Table binding for the entity_canonical materialized view.
# The view is owned by Alembic migration 008 — this module only reads it.
_ec_metadata = MetaData()
entity_canonical_table = Table(
    "entity_canonical",
    _ec_metadata,
    Column("entity_type", String, primary_key=True),
    Column("entity_text", String, primary_key=True),
    Column("mention_count", Integer),
    Column("article_count", Integer),
    Column("quality_score", Float),
)

# Default quality threshold — matches the dashboard's default so the MCP
# and REST read paths return the same curated set.
_DEFAULT_MIN_QUALITY = 0.3


def _canonical_mentions_subquery():
    """Return a subquery of (article_id, entity_type, entity_text) for all
    non-blocked mentions, with aliases folded into their canonical term.
    """
    t = aliased(EntityTerm)
    c = aliased(EntityTerm)
    return (
        select(
            EntityMention.article_id.label("article_id"),
            func.coalesce(c.entity_type, t.entity_type).label("entity_type"),
            func.coalesce(c.entity_text, t.entity_text).label("entity_text"),
        )
        .select_from(EntityMention)
        .join(t, t.id == EntityMention.term_id)
        .outerjoin(c, c.id == t.canonical_id)
        .where(~t.blocked)
        .where(or_(c.id.is_(None), ~c.blocked))
        .subquery()
    )


def _canonical_text_subquery(min_quality: float = _DEFAULT_MIN_QUALITY):
    """Subquery of canonical entity_text values passing the quality threshold."""
    return (
        select(entity_canonical_table.c.entity_text)
        .where(entity_canonical_table.c.quality_score >= min_quality)
    )

# MCP clients sometimes send ints/bools as strings — coerce them.
CoercedInt = Annotated[int, BeforeValidator(lambda v: int(v))]
CoercedBool = Annotated[bool, BeforeValidator(lambda v: v if isinstance(v, bool) else str(v).lower() in ("true", "1", "yes"))]

# Truncate article content to avoid blowing up the context window.
_MAX_CONTENT_CHARS = 15_000


def _parse_date(s: str) -> datetime:
    """Parse an ISO-8601 date/datetime string to a timezone-aware datetime."""
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


mcp = FastMCP(
    "CooNet News Intelligence",
    instructions=(
        "CooNet is a Croatian news aggregator with NER-tagged articles from multiple portals. "
        "Start with get_stats to understand the dataset size and recency. "
        "Use get_entity_mentions to discover who/what is in the news, then "
        "get_articles_by_entity to find articles about them. "
        "Use search_articles for keyword/date/category filtering. "
        "Only call get_article when you need the full text of a specific article. "
        "Entity types are: PER (people), ORG (organizations), LOC (locations). "
        "All dates are ISO-8601 (e.g. '2026-03-15')."
    ),
)


def create_server(database_url: str) -> FastMCP:
    """Initialize the database and return the MCP server instance."""
    init_database(database_url)
    return mcp


# ---------------------------------------------------------------------------
# Resources — static reference data the host can browse
# ---------------------------------------------------------------------------

@mcp.resource("coonet://portals")
async def portals_resource() -> str:
    """All configured news portals with their status and last scrape time."""
    import json
    async with get_session_factory()() as db:
        result = await db.execute(
            select(Portal)
            .options(load_only(Portal.id, Portal.name, Portal.base_url, Portal.feed_type, Portal.is_active, Portal.last_scraped))
            .order_by(Portal.name)
        )
        portals = [
            {
                "id": p.id,
                "name": p.name,
                "base_url": p.base_url,
                "feed_type": p.feed_type,
                "is_active": p.is_active,
                "last_scraped": p.last_scraped.isoformat() if p.last_scraped else None,
            }
            for p in result.scalars().all()
        ]
        return json.dumps(portals, ensure_ascii=False, indent=2)


@mcp.resource("coonet://categories")
async def categories_resource() -> str:
    """All distinct article categories — use these values to filter search_articles."""
    import json
    async with get_session_factory()() as db:
        result = await db.execute(
            select(Article.normalized_category)
            .where(Article.normalized_category.isnot(None), Article.normalized_category != "")
            .distinct()
            .order_by(Article.normalized_category)
        )
        return json.dumps([row[0] for row in result], ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tools — model-controlled actions
# ---------------------------------------------------------------------------

@mcp.tool(annotations={"readOnlyHint": True})
async def get_stats() -> dict:
    """Get database statistics: total articles, portals, date range, and recent activity.

    Call this first to understand the dataset before running queries.
    """
    async with get_session_factory()() as db:
        total_articles = (await db.execute(select(func.count(Article.id)))).scalar() or 0
        total_portals = (await db.execute(select(func.count(Portal.id)))).scalar() or 0
        active_portals = (
            await db.execute(select(func.count(Portal.id)).where(Portal.is_active.is_(True)))
        ).scalar() or 0
        latest = (
            await db.execute(select(func.max(Article.published)))
        ).scalar()
        earliest = (
            await db.execute(select(func.min(Article.published)))
        ).scalar()
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        articles_last_7_days = (
            await db.execute(
                select(func.count(Article.id)).where(
                    Article.published >= week_ago)
            )
        ).scalar() or 0
        total_entities = (await db.execute(select(func.count(EntityMention.id)))).scalar() or 0

        return {
            "total_articles": total_articles,
            "total_portals": total_portals,
            "active_portals": active_portals,
            "total_entities": total_entities,
            "earliest_article_date": earliest.isoformat() if earliest else None,
            "latest_article_date": latest.isoformat() if latest else None,
            "articles_last_7_days": articles_last_7_days,
        }


@mcp.tool(annotations={"readOnlyHint": True})
async def list_portals() -> list[dict]:
    """List all news portals with their ID, name, and status.

    Use the returned portal IDs to filter search_articles by portal.
    """
    async with get_session_factory()() as db:
        result = await db.execute(
            select(Portal)
            .options(load_only(Portal.id, Portal.name, Portal.base_url, Portal.feed_type, Portal.is_active, Portal.last_scraped))
            .order_by(Portal.name)
        )
        return [
            {
                "id": p.id,
                "name": p.name,
                "base_url": p.base_url,
                "feed_type": p.feed_type,
                "is_active": p.is_active,
                "last_scraped": p.last_scraped.isoformat() if p.last_scraped else None,
            }
            for p in result.scalars().all()
        ]


@mcp.tool(annotations={"readOnlyHint": True})
async def list_categories() -> list[str]:
    """List all distinct article categories.

    Use these exact values to filter search_articles by category.
    """
    async with get_session_factory()() as db:
        result = await db.execute(
            select(Article.normalized_category)
            .where(Article.normalized_category.isnot(None), Article.normalized_category != "")
            .distinct()
            .order_by(Article.normalized_category)
        )
        return [row[0] for row in result]


@mcp.tool(annotations={"readOnlyHint": True})
async def search_articles(
    query: str = "",
    portal_id: CoercedInt = 0,
    category: str = "",
    date_from: str = "",
    date_to: str = "",
    page: CoercedInt = 1,
    limit: CoercedInt = 10,
) -> dict:
    """Search articles by keyword, portal, category, or date range.

    Returns titles and summaries — use get_article(id) for full content.
    For entity-based lookup use get_articles_by_entity instead (more precise).
    Results are newest-first. Max 20 per page.
    """
    limit = min(max(limit, 1), 20)
    page = max(page, 1)

    async with get_session_factory()() as db:
        q = (
            select(Article)
            .options(
                load_only(
                    Article.id, Article.title, Article.url,
                    Article.published, Article.category, Article.normalized_category,
                    Article.summary, Article.portal_id,
                ),
                selectinload(Article.portal).load_only(Portal.name),
            )
        )

        if portal_id:
            q = q.where(Article.portal_id == portal_id)
        if category:
            q = q.where(Article.normalized_category == category)
        if query:
            pattern = f"%{query}%"
            q = q.where(Article.title.ilike(pattern) |
                        Article.summary.ilike(pattern))
        if date_from:
            q = q.where(Article.published >= _parse_date(date_from))
        if date_to:
            q = q.where(Article.published <= _parse_date(date_to))

        total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0

        q = q.order_by(Article.published.desc()).offset(
            (page - 1) * limit).limit(limit)
        result = await db.execute(q)
        articles = result.scalars().all()

        return {
            "items": [
                {
                    "id": a.id,
                    "title": a.title,
                    "url": a.url,
                    "published": a.published.isoformat() if a.published else None,
                    "category": a.normalized_category,
                    "summary": a.summary,
                    "portal_name": a.portal.name if a.portal else None,
                }
                for a in articles
            ],
            "total": total,
            "page": page,
            "limit": limit,
        }


@mcp.tool(annotations={"readOnlyHint": True})
async def get_article(article_id: CoercedInt, include_entities: CoercedBool = False) -> dict:
    """Get full article content by ID.

    Content is truncated to ~15,000 characters. Use search_articles or
    get_articles_by_entity to find article IDs first.
    Set include_entities=True only when you need the NER tags.
    """
    async with get_session_factory()() as db:
        opts = [selectinload(Article.portal).load_only(Portal.name)]
        if include_entities:
            opts.append(
                selectinload(Article.mentions)
                .selectinload(EntityMention.term)
                .selectinload(EntityTerm.canonical)
            )

        result = await db.execute(
            select(Article).options(*opts).where(Article.id == article_id)
        )
        a = result.scalar_one_or_none()
        if not a:
            return {"error": f"Article {article_id} not found. Use search_articles to find valid IDs."}

        content = a.content or ""
        truncated = len(content) > _MAX_CONTENT_CHARS
        if truncated:
            content = content[:_MAX_CONTENT_CHARS]

        data: dict = {
            "id": a.id,
            "title": a.title,
            "url": a.url,
            "published": a.published.isoformat() if a.published else None,
            "category": a.normalized_category,
            "summary": a.summary,
            "content": content,
            "content_truncated": truncated,
            "portal_name": a.portal.name if a.portal else None,
            "scraped_at": a.scraped_at.isoformat() if a.scraped_at else None,
        }
        if include_entities:
            seen: set[tuple[str, str]] = set()
            canonical_entities: list[dict] = []
            for m in a.mentions:
                term = m.term
                if term.blocked:
                    continue
                canon = term.canonical
                if canon is not None and canon.blocked:
                    continue
                etype = canon.entity_type if canon else term.entity_type
                etext = canon.entity_text if canon else term.entity_text
                key = (etype, etext)
                if key in seen:
                    continue
                seen.add(key)
                canonical_entities.append({"entity_type": etype, "entity_text": etext})
            data["entities"] = canonical_entities
        return data


@mcp.tool(annotations={"readOnlyHint": True})
async def get_entity_mentions(
    entity_type: str = "",
    limit: CoercedInt = 15,
) -> list[dict]:
    """Get the most frequently mentioned entities across all articles.

    Filter by entity_type: PER (people), ORG (organizations), LOC (locations).
    Pass empty string to get all types mixed.
    Use the returned entity_text values with get_articles_by_entity to drill down.
    """
    limit = min(max(int(limit), 1), 50)

    async with get_session_factory()() as db:
        ec = entity_canonical_table.c
        q = (
            select(ec.entity_type, ec.entity_text, ec.mention_count.label("count"))
            .where(ec.entity_type.in_(["PER", "ORG", "LOC"]))
            .where(ec.quality_score >= _DEFAULT_MIN_QUALITY)
        )
        if entity_type:
            q = q.where(ec.entity_type == entity_type)
        q = q.order_by(ec.mention_count.desc()).limit(limit)

        result = await db.execute(q)
        return [
            {"entity_type": row[0], "entity_text": row[1], "count": row[2]}
            for row in result
        ]


@mcp.tool(annotations={"readOnlyHint": True})
async def get_entity_co_occurrences(
    entity_text: str,
    entity_type: str = "",
    limit: CoercedInt = 15,
) -> list[dict]:
    """Find entities that frequently appear in the same articles as the given entity.

    Useful for discovering relationships — e.g. which people are mentioned
    alongside "HDZ", or which locations co-occur with "Plenković".
    """
    limit = min(max(int(limit), 1), 30)

    async with get_session_factory()() as db:
        cm_seed = _canonical_mentions_subquery()
        cm_co = _canonical_mentions_subquery()

        target_articles = (
            select(cm_seed.c.article_id)
            .where(cm_seed.c.entity_text.ilike(f"%{entity_text}%"))
        )
        if entity_type:
            target_articles = target_articles.where(cm_seed.c.entity_type == entity_type)

        q = (
            select(
                cm_co.c.entity_type,
                cm_co.c.entity_text,
                func.count(func.distinct(cm_co.c.article_id)).label("shared_articles"),
            )
            .where(
                cm_co.c.article_id.in_(target_articles),
                ~cm_co.c.entity_text.ilike(f"%{entity_text}%"),
                cm_co.c.entity_text.in_(_canonical_text_subquery()),
            )
            .group_by(cm_co.c.entity_type, cm_co.c.entity_text)
            .order_by(func.count(func.distinct(cm_co.c.article_id)).desc())
            .limit(limit)
        )

        result = await db.execute(q)
        return [
            {"entity_type": row[0], "entity_text": row[1], "shared_articles": row[2]}
            for row in result
        ]


@mcp.tool(annotations={"readOnlyHint": True})
async def get_articles_by_entity(
    entity_text: str,
    entity_type: str = "",
    date_from: str = "",
    date_to: str = "",
    page: CoercedInt = 1,
    limit: CoercedInt = 10,
    include_content: CoercedBool = False,
    deduplicate: CoercedBool = False,
) -> dict:
    """Find articles mentioning a specific entity (person, organization, or location).

    More precise than search_articles because it uses NER-tagged entities, not keyword matching.
    Uses partial matching — "Milanovic" matches "Zoran Milanovic", "Milanovica", etc.
    Set deduplicate=True to suppress the same story republished across portals.
    Set include_content=True to get full text inline (avoids separate get_article calls).
    """
    limit = min(max(limit, 1), 20)
    page = max(page, 1)

    async with get_session_factory()() as db:
        cm = _canonical_mentions_subquery()
        entity_q = select(cm.c.article_id).where(
            cm.c.entity_text.ilike(f"%{entity_text}%")
        )
        if entity_type:
            entity_q = entity_q.where(cm.c.entity_type == entity_type)

        columns = [
            Article.id, Article.title, Article.url,
            Article.published, Article.category, Article.normalized_category,
            Article.summary, Article.portal_id,
        ]
        if include_content:
            columns.append(Article.content)

        q = (
            select(Article)
            .options(
                load_only(*columns),
                selectinload(Article.portal).load_only(Portal.name),
            )
            .where(Article.id.in_(entity_q))
        )

        if date_from:
            q = q.where(Article.published >= _parse_date(date_from))
        if date_to:
            q = q.where(Article.published <= _parse_date(date_to))

        total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0

        q = q.order_by(Article.published.desc()).offset(
            (page - 1) * limit).limit(limit)
        result = await db.execute(q)
        articles = result.scalars().all()

        def _jaccard(a: str, b: str) -> float:
            wa = set(re.sub(r"[^\w\s]", "", a.lower()).split())
            wb = set(re.sub(r"[^\w\s]", "", b.lower()).split())
            return len(wa & wb) / len(wa | wb) if (wa | wb) else 0.0

        items = []
        seen_bodies: list[str] = []
        for a in articles:
            if deduplicate:
                body = a.content or a.summary or a.title or ""
                if any(_jaccard(body, s) > 0.6 for s in seen_bodies):
                    continue
                seen_bodies.append(body)
            item: dict = {
                "id": a.id,
                "title": a.title,
                "url": a.url,
                "published": a.published.isoformat() if a.published else None,
                "category": a.normalized_category,
                "summary": a.summary,
                "portal_name": a.portal.name if a.portal else None,
            }
            if include_content:
                content = a.content or ""
                if len(content) > _MAX_CONTENT_CHARS:
                    content = content[:_MAX_CONTENT_CHARS]
                    item["content_truncated"] = True
                item["content"] = content
            items.append(item)

        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
        }
