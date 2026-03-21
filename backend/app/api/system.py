import asyncio

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select, func, case, cast, Date
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session
from app.models import Article, Portal, ScrapeRun
from app.schemas import HealthResponse, ScrapeRequest
from app.scraper.worker import run_scrape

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
        from app.scraper.ner_pipeline import reprocess_all_entities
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
    background_tasks.add_task(_background_scrape, body.portal_name, body.fetch_all)
    return {"message": "Scrape started", "portal": body.portal_name or "all"}


@router.post("/reprocess-ner")
async def trigger_reprocess_ner(background_tasks: BackgroundTasks):
    """Re-run NER with lemmatization on all articles. Runs in background."""
    background_tasks.add_task(_background_reprocess_ner)
    return {"message": "NER reprocessing started. This may take a few minutes."}
