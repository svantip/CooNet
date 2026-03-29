import asyncio

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select, func, case, cast, Date
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session
from app.models import Article, Entity, Portal, ScrapeRun
from app.schemas import HealthResponse, ScrapeRequest
from app.scraper.worker import run_scrape
from app.scraper.ner_pipeline import reprocess_all_entities

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health(db: AsyncSession = Depends(get_db)):
    portals = (await db.execute(select(func.count(Portal.id)))).scalar() or 0
    articles = (await db.execute(select(func.count(Article.id)))).scalar() or 0
    return HealthResponse(status="ok", portals=portals, articles=articles)


@router.get("/stats/articles-by-portal")
async def articles_by_portal(db: AsyncSession = Depends(get_db)):
    """Article counts per portal for bar chart."""
    q = (
        select(Portal.name, func.count(Article.id).label("count"))
        .join(Article, Article.portal_id == Portal.id)
        .group_by(Portal.name)
        .order_by(func.count(Article.id).desc())
    )
    result = await db.execute(q)
    return [{"portal": row[0], "articles": row[1]} for row in result]


@router.get("/stats/articles-by-day")
async def articles_by_day(days: int = 14, db: AsyncSession = Depends(get_db)):
    """Article counts per day for area chart."""
    q = (
        select(
            cast(Article.published, Date).label("date"),
            func.count(Article.id).label("count"),
        )
        .where(Article.published.isnot(None))
        .group_by(cast(Article.published, Date))
        .order_by(cast(Article.published, Date).desc())
        .limit(days)
    )
    result = await db.execute(q)
    rows = [{"date": str(row[0]), "articles": row[1]} for row in result]
    rows.reverse()
    return rows


@router.get("/stats/categories-top")
async def top_categories(limit: int = 10, db: AsyncSession = Depends(get_db)):
    """Top categories by article count."""
    q = (
        select(Article.category, func.count(Article.id).label("count"))
        .where(Article.category.isnot(None), Article.category != "")
        .group_by(Article.category)
        .order_by(func.count(Article.id).desc())
        .limit(limit)
    )
    result = await db.execute(q)
    return [{"category": row[0], "articles": row[1]} for row in result]


@router.get("/stats/entity-trends")
async def entity_trends(
    days: int = Query(30, ge=1, le=90),
    entity_type: str | None = None,
    limit: int = Query(8, ge=1, le=20),
    entities: str | None = None,  # comma-separated specific entity names to plot
    db: AsyncSession = Depends(get_db),
):
    """Top entity mention counts per day for trend charts."""
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    _ALLOWED = ("PER", "ORG", "LOC")

    # Step 1: resolve which entity names to plot
    if entities:
        # Caller supplied specific names — use them directly (max 8)
        top_names = [e.strip() for e in entities.split(",") if e.strip()][:8]
    else:
        # Find the top N entities by total mentions in the period
        top_q = (
            select(Entity.entity_text, func.count().label("total"))
            .join(Article, Entity.article_id == Article.id)
            .where(Article.published >= cutoff)
            .where(Entity.entity_type.in_(_ALLOWED))
        )
        if entity_type:
            top_q = top_q.where(Entity.entity_type == entity_type)
        top_q = top_q.group_by(Entity.entity_text).order_by(
            func.count().desc()).limit(limit)

        top_rows = (await db.execute(top_q)).all()
        top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"entities": [], "series": []}

    # Step 2: get daily counts for those entities
    series_q = (
        select(
            cast(Article.published, Date).label("date"),
            Entity.entity_text,
            func.count().label("count"),
        )
        .join(Article, Entity.article_id == Article.id)
        .where(Article.published >= cutoff, Entity.entity_text.in_(top_names))
    )
    if entity_type:
        series_q = series_q.where(Entity.entity_type == entity_type)
    series_q = series_q.group_by(
        cast(Article.published, Date), Entity.entity_text
    ).order_by(cast(Article.published, Date))

    rows = (await db.execute(series_q)).all()

    # Step 3: reshape into {date, entity1: count, entity2: count, ...}
    date_map: dict[str, dict[str, int]] = {}
    for date_val, entity_text, count in rows:
        d = str(date_val)
        if d not in date_map:
            date_map[d] = {name: 0 for name in top_names}
        date_map[d][entity_text] = count

    series = [{"date": d, **counts} for d, counts in sorted(date_map.items())]

    return {"entities": top_names, "series": series}


async def _background_scrape(portal_name: str | None, fetch_all: bool):
    import logging
    logger = logging.getLogger("scraper.api")
    try:
        async with async_session() as db:
            await run_scrape(db, portal_name=portal_name, fetch_all=fetch_all, trigger="manual")
    except Exception:
        logger.exception("Background scrape failed")


async def _background_reprocess_ner():
    import logging
    logger = logging.getLogger("scraper.api")
    try:
        async with async_session() as db:
            count = await reprocess_all_entities(db)
            logger.info(f"NER reprocessing complete: {count} articles")
    except Exception:
        logger.exception("NER reprocessing failed")


@router.post("/scrape")
async def trigger_scrape(
    body: ScrapeRequest,
    background_tasks: BackgroundTasks,
):
    background_tasks.add_task(
        _background_scrape, body.portal_name, body.fetch_all)
    return {"message": "Scrape started", "portal": body.portal_name or "all"}


@router.post("/reprocess-ner")
async def trigger_reprocess_ner(background_tasks: BackgroundTasks):
    """Re-run NER with lemmatization on all articles. Runs in background."""
    background_tasks.add_task(_background_reprocess_ner)
    return {"message": "NER reprocessing started. This may take a few minutes."}
