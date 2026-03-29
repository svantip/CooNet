"""MCP server — exposes CooNet articles, portals, and entities to LLMs."""

import re
from datetime import datetime, timedelta, timezone

from fastmcp import FastMCP
from sqlalchemy import select, func
from sqlalchemy.orm import load_only, selectinload

from app.database import async_session
from app.models import Article, Entity, Portal


def _parse_date(s: str) -> datetime:
    """Parse an ISO-8601 date/datetime string to a timezone-aware datetime.

    Accepts plain dates ('2026-02-28'), datetimes with offset, and Z-suffix strings.
    Always returns a UTC-aware datetime so SQLAlchemy binds it as timestamptz.
    """
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

mcp = FastMCP("CooNet News Intelligence")


@mcp.tool()
async def get_stats() -> dict:
    """Get overall database statistics: total articles, portals, latest article date, and recent activity."""
    async with async_session() as db:
        total_articles = (await db.execute(select(func.count(Article.id)))).scalar() or 0
        total_portals = (await db.execute(select(func.count(Portal.id)))).scalar() or 0
        active_portals = (
            await db.execute(select(func.count(Portal.id)).where(Portal.is_active.is_(True)))
        ).scalar() or 0
        latest = (
            await db.execute(select(func.max(Article.published)))
        ).scalar()
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        articles_last_7_days = (
            await db.execute(
                select(func.count(Article.id)).where(Article.published >= week_ago)
            )
        ).scalar() or 0

        return {
            "total_articles": total_articles,
            "total_portals": total_portals,
            "active_portals": active_portals,
            "latest_article_date": latest.isoformat() if latest else None,
            "articles_last_7_days": articles_last_7_days,
        }


@mcp.tool()
async def list_portals() -> list[dict]:
    """List all configured news portals with their status and last scrape time."""
    async with async_session() as db:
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


@mcp.tool()
async def list_categories() -> list[str]:
    """List all distinct article categories. Use these values to filter search_articles."""
    async with async_session() as db:
        result = await db.execute(
            select(Article.category)
            .where(Article.category.isnot(None), Article.category != "")
            .distinct()
            .order_by(Article.category)
        )
        return [row[0] for row in result]


@mcp.tool()
async def search_articles(
    query: str | None = None,
    portal_id: int | None = None,
    category: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    limit: int = 10,
) -> dict:
    """Search articles by keyword, portal, category, or date range.

    Returns titles and summaries only — use get_article(id) for full content.
    Results are ordered newest-first. Max limit is 20.
    """
    limit = min(max(limit, 1), 20)
    page = max(page, 1)

    async with async_session() as db:
        q = (
            select(Article)
            .options(
                load_only(
                    Article.id, Article.title, Article.url,
                    Article.published, Article.category, Article.summary,
                    Article.portal_id,
                ),
                selectinload(Article.portal).load_only(Portal.name),
            )
        )

        if portal_id:
            q = q.where(Article.portal_id == portal_id)
        if category:
            q = q.where(Article.category == category)
        if query:
            pattern = f"%{query}%"
            q = q.where(Article.title.ilike(pattern) | Article.summary.ilike(pattern))
        if date_from:
            q = q.where(Article.published >= _parse_date(date_from))
        if date_to:
            q = q.where(Article.published <= _parse_date(date_to))

        total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar() or 0

        q = q.order_by(Article.published.desc()).offset((page - 1) * limit).limit(limit)
        result = await db.execute(q)
        articles = result.scalars().all()

        return {
            "items": [
                {
                    "id": a.id,
                    "title": a.title,
                    "url": a.url,
                    "published": a.published.isoformat() if a.published else None,
                    "category": a.category,
                    "summary": a.summary,
                    "portal_name": a.portal.name if a.portal else None,
                }
                for a in articles
            ],
            "total": total,
            "page": page,
            "limit": limit,
        }


@mcp.tool()
async def get_article(article_id: int, include_entities: bool = False) -> dict:
    """Get full article content by article ID.

    Set include_entities=True only if you need the NER tags (adds bulk to response).
    For sentiment analysis, leave False — you only need the content.
    """
    async with async_session() as db:
        opts = [selectinload(Article.portal).load_only(Portal.name)]
        if include_entities:
            opts.append(selectinload(Article.entities))

        result = await db.execute(
            select(Article).options(*opts).where(Article.id == article_id)
        )
        a = result.scalar_one_or_none()
        if not a:
            return {"error": f"Article {article_id} not found"}

        data: dict = {
            "id": a.id,
            "title": a.title,
            "url": a.url,
            "published": a.published.isoformat() if a.published else None,
            "category": a.category,
            "summary": a.summary,
            "content": a.content,
            "portal_name": a.portal.name if a.portal else None,
            "scraped_at": a.scraped_at.isoformat() if a.scraped_at else None,
        }
        if include_entities:
            data["entities"] = [
                {"entity_type": e.entity_type, "entity_text": e.entity_text}
                for e in a.entities
            ]
        return data


@mcp.tool()
async def get_entity_mentions(
    entity_type: str | None = None,
    limit: int = 15,
) -> list[dict]:
    """Get the most frequently mentioned entities (people, organizations, locations).

    Filter by entity_type: PER (people), ORG (organizations), LOC (locations).
    Use the returned entity_text with get_articles_by_entity to find related articles.
    """
    limit = min(max(int(limit), 1), 50)

    async with async_session() as db:
        q = (
            select(Entity.entity_type, Entity.entity_text, func.count().label("count"))
            .where(Entity.entity_type.in_(["PER", "ORG", "LOC"]))
        )
        if entity_type:
            q = q.where(Entity.entity_type == entity_type)
        q = (
            q.group_by(Entity.entity_type, Entity.entity_text)
            .order_by(func.count().desc())
            .limit(limit)
        )

        result = await db.execute(q)
        return [
            {"entity_type": row[0], "entity_text": row[1], "count": row[2]}
            for row in result
        ]


@mcp.tool()
async def get_articles_by_entity(
    entity_text: str,
    entity_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    limit: int = 10,
    include_content: bool = False,
    deduplicate: bool = False,
) -> dict:
    """Find articles mentioning a specific entity (person, organization, or location).

    More precise than keyword search because it uses NER-tagged entities.
    Uses partial matching — "Milanović" matches "Zoran Milanović", "Milanovića", etc.
    Set include_content=True to get full article text inline (avoids separate get_article calls).
    Set deduplicate=True to suppress near-duplicate articles (same story republished across portals).
    Use date_from / date_to (ISO-8601, e.g. "2026-02-28") to restrict the time window.
    """
    limit = min(max(limit, 1), 20)
    page = max(page, 1)

    async with async_session() as db:
        entity_q = select(Entity.article_id).where(
            Entity.entity_text.ilike(f"%{entity_text}%")
        )
        if entity_type:
            entity_q = entity_q.where(Entity.entity_type == entity_type)

        columns = [
            Article.id, Article.title, Article.url,
            Article.published, Article.category, Article.summary,
            Article.portal_id,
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

        q = q.order_by(Article.published.desc()).offset((page - 1) * limit).limit(limit)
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
                "category": a.category,
                "summary": a.summary,
                "portal_name": a.portal.name if a.portal else None,
            }
            if include_content:
                item["content"] = a.content
            items.append(item)

        return {
            "items": items,
            "total": total,
            "page": page,
            "limit": limit,
        }
