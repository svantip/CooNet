import asyncio

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, case, cast, Date
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db, async_session
from app.events import event_bus
from app.models import Article, Entity, Portal, ScrapeRun
from app.quality import quality_subquery
from app.schemas import HealthResponse, ScrapeRequest
from app.scraper.worker import run_scrape
router = APIRouter()

_scrape_lock = asyncio.Lock()


@router.get("/health", response_model=HealthResponse)
async def health(db: AsyncSession = Depends(get_db)):
    portals = (await db.execute(select(func.count(Portal.id)))).scalar() or 0
    articles = (await db.execute(select(func.count(Article.id)))).scalar() or 0
    return HealthResponse(status="ok", portals=portals, articles=articles)


@router.get("/events")
async def sse_events(request: Request):
    """Server-Sent Events stream for real-time dashboard updates."""
    queue = event_bus.subscribe()

    async def stream():
        try:
            # Initial heartbeat so the client knows the connection is alive
            yield "event: connected\ndata: {}\n\n"
            while True:
                # Check if client disconnected
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield msg
                except asyncio.TimeoutError:
                    # Send keepalive comment to prevent proxy/browser timeout
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
async def articles_by_day(days: int = Query(14, ge=1, le=730), db: AsyncSession = Depends(get_db)):
    """Article counts per day (or week for long ranges) for area chart."""
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    date_expr = cast(Article.published, Date).label("date")

    q = (
        select(date_expr, func.count(Article.id).label("count"))
        .where(Article.published.isnot(None), Article.published >= cutoff)
        .group_by(date_expr)
        .order_by(date_expr)
    )
    result = await db.execute(q)
    count_map = {str(row[0]): row[1] for row in result}

    # Build complete date range so days with zero articles show as 0
    today = datetime.now(timezone.utc).date()
    all_dates = [
        str(cutoff.date() + timedelta(days=i))
        for i in range((today - cutoff.date()).days + 1)
    ]

    rows_out = [{"date": d, "articles": count_map.get(d, 0)} for d in all_dates]
    return rows_out


@router.get("/stats/categories-top")
async def top_categories(limit: int = 10, db: AsyncSession = Depends(get_db)):
    """Top categories by article count."""
    q = (
        select(Article.normalized_category, func.count(Article.id).label("count"))
        .where(Article.normalized_category.isnot(None), Article.normalized_category != "")
        .group_by(Article.normalized_category)
        .order_by(func.count(Article.id).desc())
        .limit(limit)
    )
    result = await db.execute(q)
    return [{"category": row[0], "articles": row[1]} for row in result]


@router.get("/stats/entity-trends")
async def entity_trends(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(8, ge=1, le=20),
    entities: str | None = None,  # comma-separated specific entity names to plot
    mode: str = Query("mentions", pattern=r"^(mentions|share_of_voice)$"),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Top entity mention counts (or share-of-voice percentages) per day for trend charts."""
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
            .where(Entity.entity_text.in_(quality_subquery(min_quality)))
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
    date_expr = cast(Article.published, Date).label("date")

    series_q = (
        select(
            date_expr,
            Entity.entity_text,
            func.count().label("count"),
        )
        .join(Article, Entity.article_id == Article.id)
        .where(Article.published >= cutoff, Entity.entity_text.in_(top_names))
    )
    if entity_type:
        series_q = series_q.where(Entity.entity_type == entity_type)
    series_q = series_q.group_by(
        date_expr, Entity.entity_text
    ).order_by(date_expr)

    rows = (await db.execute(series_q)).all()

    # Step 2b: if share-of-voice mode, get total articles per date bucket
    totals_map: dict[str, int] = {}
    if mode == "share_of_voice":
        totals_q = (
            select(date_expr, func.count(Article.id).label("total"))
            .where(Article.published.isnot(None), Article.published >= cutoff)
            .group_by(date_expr)
        )
        totals_rows = (await db.execute(totals_q)).all()
        totals_map = {str(row[0]): row[1] for row in totals_rows}

    # Step 3: build complete date range so days with zero mentions show as 0
    today = datetime.now(timezone.utc).date()
    all_dates = [
        str(cutoff.date() + timedelta(days=i))
        for i in range((today - cutoff.date()).days + 1)
    ]

    date_map: dict[str, dict[str, int | float]] = {
        d: {name: 0 for name in top_names} for d in all_dates
    }
    for date_val, entity_text, count in rows:
        d = str(date_val)
        if d in date_map:
            if mode == "share_of_voice":
                total = max(totals_map.get(d, 0), 1)
                date_map[d][entity_text] = round((count / total) * 100, 2)
            else:
                date_map[d][entity_text] = count

    series = [{"date": d, **counts} for d, counts in sorted(date_map.items())]

    return {"entities": top_names, "series": series, "mode": mode}


@router.get("/stats/trending-entities")
async def trending_entities(
    limit: int = Query(5, ge=1, le=10),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Entities spiking above their recent baseline (2x+ their 7-day average)."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    cutoff_2d = now - timedelta(days=2)
    cutoff_7d = now - timedelta(days=7)

    _ALLOWED = ("PER", "ORG", "LOC")

    # Recent mentions (last 2 days)
    recent_sq = (
        select(
            Entity.entity_text,
            Entity.entity_type,
            func.count().label("recent_count"),
        )
        .join(Article, Entity.article_id == Article.id)
        .where(Article.published >= cutoff_2d, Entity.entity_type.in_(_ALLOWED))
        .where(Entity.entity_text.in_(quality_subquery(min_quality)))
        .group_by(Entity.entity_text, Entity.entity_type)
        .subquery()
    )

    # Baseline: average daily mentions over the 7 days *before* the recent window
    cutoff_9d = now - timedelta(days=9)
    baseline_sq = (
        select(
            Entity.entity_text,
            func.count().label("baseline_count"),
            (func.count() / 7.0).label("avg_daily"),
        )
        .join(Article, Entity.article_id == Article.id)
        .where(
            Article.published >= cutoff_9d,
            Article.published < cutoff_2d,
            Entity.entity_type.in_(_ALLOWED),
        )
        .group_by(Entity.entity_text)
        .having(func.count() >= 3)
        .subquery()
    )

    # Join and compute spike ratio, rank by ratio * log(volume) for quality ordering
    spike_expr = (recent_sq.c.recent_count / (baseline_sq.c.avg_daily * 2)).label("spike_ratio")
    rank_expr = (spike_expr * func.log(recent_sq.c.recent_count + 1)).label("rank_score")

    q = (
        select(
            recent_sq.c.entity_text,
            recent_sq.c.entity_type,
            recent_sq.c.recent_count,
            baseline_sq.c.avg_daily,
            spike_expr,
        )
        .join(baseline_sq, recent_sq.c.entity_text == baseline_sq.c.entity_text)
        .where(recent_sq.c.recent_count >= 3)
        .order_by(rank_expr.desc())
        .limit(limit)
    )

    rows = (await db.execute(q)).all()

    trending = [
        {
            "entity_text": row.entity_text,
            "entity_type": row.entity_type,
            "recent_count": row.recent_count,
            "avg_daily": round(float(row.avg_daily), 2),
            "spike_ratio": round(float(row.spike_ratio), 2),
        }
        for row in rows
        if row.spike_ratio >= 2.0
    ]

    return {"trending": trending}


@router.get("/stats/entity-portal-matrix")
async def entity_portal_matrix(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(10, ge=1, le=30),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Cross-tabulation of top entities × portals for coverage heatmap."""
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    _ALLOWED = ("PER", "ORG", "LOC")

    # Step 1: find top N entities in period
    top_q = (
        select(Entity.entity_text, func.count().label("total"))
        .join(Article, Entity.article_id == Article.id)
        .where(Article.published >= cutoff, Entity.entity_type.in_(_ALLOWED))
        .where(Entity.entity_text.in_(quality_subquery(min_quality)))
    )
    if entity_type:
        top_q = top_q.where(Entity.entity_type == entity_type)
    top_q = top_q.group_by(Entity.entity_text).order_by(func.count().desc()).limit(limit)

    top_rows = (await db.execute(top_q)).all()
    top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"entities": [], "portals": [], "matrix": []}

    # Step 2: cross-tabulation entity × portal
    cross_q = (
        select(
            Entity.entity_text,
            Portal.name.label("portal_name"),
            func.count().label("count"),
        )
        .join(Article, Entity.article_id == Article.id)
        .join(Portal, Article.portal_id == Portal.id)
        .where(Article.published >= cutoff, Entity.entity_text.in_(top_names))
    )
    if entity_type:
        cross_q = cross_q.where(Entity.entity_type == entity_type)
    cross_q = cross_q.group_by(Entity.entity_text, Portal.name)

    rows = (await db.execute(cross_q)).all()

    # Build matrix
    portals = sorted({row.portal_name for row in rows})
    matrix_data: dict[str, dict[str, int]] = {
        name: {p: 0 for p in portals} for name in top_names
    }
    for row in rows:
        matrix_data[row.entity_text][row.portal_name] = row.count

    matrix = [
        {"entity": name, **matrix_data[name]} for name in top_names
    ]

    return {"entities": top_names, "portals": portals, "matrix": matrix}


@router.get("/stats/entity-graph")
async def entity_graph(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(30, ge=5, le=50),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Top entities and their pairwise co-occurrence edges for a force-directed graph."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy.orm import aliased

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    _ALLOWED = ("PER", "ORG", "LOC")

    # Step 1: top N entities by mention count in period
    top_q = (
        select(Entity.entity_text, func.count().label("total"))
        .join(Article, Entity.article_id == Article.id)
        .where(Article.published >= cutoff, Entity.entity_type.in_(_ALLOWED))
        .where(Entity.entity_text.in_(quality_subquery(min_quality)))
    )
    if entity_type:
        top_q = top_q.where(Entity.entity_type == entity_type)
    top_q = top_q.group_by(Entity.entity_text).order_by(func.count().desc()).limit(limit)

    top_rows = (await db.execute(top_q)).all()
    top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"nodes": [], "edges": []}

    # Step 2: get entity_type and article_count from quality view
    from app.quality import entity_quality_table as eq
    node_q = (
        select(eq.c.entity_type, eq.c.entity_text, eq.c.article_count)
        .where(eq.c.entity_text.in_(top_names))
    )
    node_rows = (await db.execute(node_q)).all()
    node_map = {row.entity_text: {"entity_type": row.entity_type, "article_count": row.article_count} for row in node_rows}

    nodes = [
        {
            "id": f"{node_map.get(name, {}).get('entity_type', 'UNK')}::{name}",
            "entity_text": name,
            "entity_type": node_map.get(name, {}).get("entity_type", "UNK"),
            "article_count": node_map.get(name, {}).get("article_count", 0),
        }
        for name in top_names
    ]

    # Step 3: pairwise co-occurrence among selected entities
    e1 = aliased(Entity)
    e2 = aliased(Entity)
    pairs_q = (
        select(
            e1.entity_text.label("source_text"),
            e2.entity_text.label("target_text"),
            func.count(func.distinct(e1.article_id)).label("shared_articles"),
        )
        .join(e2, e1.article_id == e2.article_id)
        .join(Article, e1.article_id == Article.id)
        .where(
            e1.entity_text < e2.entity_text,
            e1.entity_text.in_(top_names),
            e2.entity_text.in_(top_names),
            Article.published >= cutoff,
        )
        .group_by(e1.entity_text, e2.entity_text)
        .having(func.count(func.distinct(e1.article_id)) >= 2)
    )
    pair_rows = (await db.execute(pairs_q)).all()

    # Build id lookup
    id_map = {n["entity_text"]: n["id"] for n in nodes}
    edges = [
        {
            "source": id_map[row.source_text],
            "target": id_map[row.target_text],
            "shared_articles": row.shared_articles,
        }
        for row in pair_rows
        if row.source_text in id_map and row.target_text in id_map
    ]

    return {"nodes": nodes, "edges": edges}


@router.get("/stats/entity-co-occurrences")
async def entity_co_occurrences(
    entity_text: str = Query(..., min_length=1),
    entity_type: str | None = None,
    limit: int = Query(15, ge=1, le=30),
    days: int = Query(30, ge=1, le=730),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Co-occurring entities for a given seed entity (for graph expansion)."""
    from datetime import datetime, timedelta, timezone

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Find article IDs containing the target entity within time window
    target_articles = (
        select(Entity.article_id)
        .join(Article, Entity.article_id == Article.id)
        .where(Entity.entity_text.ilike(f"%{entity_text}%"), Article.published >= cutoff)
    )
    if entity_type:
        target_articles = target_articles.where(Entity.entity_type == entity_type)

    # Find other entities in those articles
    q = (
        select(
            Entity.entity_type,
            Entity.entity_text,
            func.count(func.distinct(Entity.article_id)).label("shared_articles"),
        )
        .where(
            Entity.article_id.in_(target_articles),
            ~Entity.entity_text.ilike(f"%{entity_text}%"),
            Entity.entity_text.in_(quality_subquery(min_quality)),
        )
        .group_by(Entity.entity_type, Entity.entity_text)
        .order_by(func.count(func.distinct(Entity.article_id)).desc())
        .limit(limit)
    )
    result = await db.execute(q)

    # Get article counts from quality view
    from app.quality import entity_quality_table as eq

    co_occ_rows = result.all()
    co_names = [row[1] for row in co_occ_rows]

    ac_map: dict[str, int] = {}
    if co_names:
        ac_q = select(eq.c.entity_text, eq.c.article_count).where(eq.c.entity_text.in_(co_names))
        ac_rows = (await db.execute(ac_q)).all()
        ac_map = {row.entity_text: row.article_count for row in ac_rows}

    return {
        "seed": {"entity_text": entity_text, "entity_type": entity_type or ""},
        "co_occurrences": [
            {
                "entity_text": row[1],
                "entity_type": row[0],
                "shared_articles": row[2],
                "article_count": ac_map.get(row[1], 0),
            }
            for row in co_occ_rows
        ],
    }


async def _background_scrape(portal_name: str | None, fetch_all: bool):
    import logging
    logger = logging.getLogger("scraper.api")
    async with _scrape_lock:
        try:
            async with async_session() as db:
                await run_scrape(db, portal_name=portal_name, fetch_all=fetch_all, trigger="manual")
        except Exception:
            logger.exception("Background scrape failed")


@router.post("/scrape")
async def trigger_scrape(
    body: ScrapeRequest,
    background_tasks: BackgroundTasks,
):
    if _scrape_lock.locked():
        raise HTTPException(409, "A scrape is already running")
    background_tasks.add_task(
        _background_scrape, body.portal_name, body.fetch_all)
    return {"message": "Scrape started", "portal": body.portal_name or "all"}


