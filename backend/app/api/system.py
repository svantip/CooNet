import asyncio
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import Date, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin_key, require_read_key
from app.database import async_session, get_db
from app.events import event_bus
from app.models import Article, Portal
from app.quality import (
    canonical_mentions_subquery,
    canonical_subquery,
    entity_canonical_table,
)
from app.schemas import HealthResponse, ScrapeRequest
from app.scraper.worker import run_scrape

router = APIRouter()

_scrape_lock = asyncio.Lock()

_ALLOWED_ENTITY_TYPES = ("PER", "ORG", "LOC")

# Short-TTL cache for the /health article count. A full COUNT(*) on a growing
# `articles` table dominates dashboard mount time; 30 seconds of staleness is
# invisible to users on a counter card.
_HEALTH_COUNT_TTL_SECONDS = 30.0
_health_count_cache: tuple[float, int] | None = None


async def _get_article_count(db: AsyncSession) -> int:
    global _health_count_cache
    now = time.monotonic()
    if _health_count_cache is not None:
        cached_at, value = _health_count_cache
        if now - cached_at < _HEALTH_COUNT_TTL_SECONDS:
            return value
    result = (await db.execute(select(func.count(Article.id)))).scalar() or 0
    _health_count_cache = (now, int(result))
    return int(result)


@router.get("/health", response_model=HealthResponse)
async def health(db: AsyncSession = Depends(get_db)):
    portals = (await db.execute(select(func.count(Portal.id)))).scalar() or 0
    articles = await _get_article_count(db)
    return HealthResponse(status="ok", portals=portals, articles=articles)


@router.get("/events", dependencies=[Depends(require_read_key)])
async def sse_events(request: Request):
    """Server-Sent Events stream for real-time dashboard updates."""
    queue = event_bus.subscribe()

    async def stream():
        try:
            yield "event: connected\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield msg
                except asyncio.TimeoutError:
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


@router.get("/stats/articles-by-portal", dependencies=[Depends(require_read_key)])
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


@router.get("/stats/articles-by-day", dependencies=[Depends(require_read_key)])
async def articles_by_day(days: int = Query(14, ge=1, le=730), db: AsyncSession = Depends(get_db)):
    """Article counts per day for area chart."""
    today = datetime.now(timezone.utc).date()
    start_date = today - timedelta(days=days)
    cutoff = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)
    date_expr = cast(Article.published, Date).label("date")

    q = (
        select(date_expr, func.count(Article.id).label("count"))
        .where(Article.published.isnot(None), Article.published >= cutoff)
        .group_by(date_expr)
        .order_by(date_expr)
    )
    result = await db.execute(q)
    count_map = {str(row[0]): row[1] for row in result}

    all_dates = [
        str(start_date + timedelta(days=i))
        for i in range((today - start_date).days + 1)
    ]

    return [{"date": d, "articles": count_map.get(d, 0)} for d in all_dates]


@router.get("/stats/categories-top", dependencies=[Depends(require_read_key)])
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


@router.get("/stats/entity-trends", dependencies=[Depends(require_read_key)])
async def entity_trends(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(8, ge=1, le=20),
    entities: str | None = None,
    mode: str = Query("mentions", pattern=r"^(mentions|share_of_voice)$"),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Top entity mention counts (or share-of-voice) per day."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    cm = canonical_mentions_subquery(since=cutoff)
    ec = entity_canonical_table.c

    # Step 1: resolve which entity names to plot
    if entities:
        top_names = [e.strip() for e in entities.split(",") if e.strip()][:8]
    else:
        top_q = (
            select(ec.entity_text)
            .where(ec.entity_type.in_(_ALLOWED_ENTITY_TYPES))
            .where(ec.quality_score >= min_quality)
        )
        if entity_type:
            top_q = top_q.where(ec.entity_type == entity_type)
        top_q = top_q.order_by(ec.mention_count.desc()).limit(limit)

        top_rows = (await db.execute(top_q)).all()
        top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"entities": [], "series": []}

    # Step 2: daily counts for those entities
    date_expr = cast(Article.published, Date).label("date")

    series_q = (
        select(
            date_expr,
            cm.c.entity_text,
            func.count().label("count"),
        )
        .select_from(cm)
        .join(Article, cm.c.article_id == Article.id)
        .where(Article.published >= cutoff, cm.c.entity_text.in_(top_names))
    )
    if entity_type:
        series_q = series_q.where(cm.c.entity_type == entity_type)
    series_q = series_q.group_by(date_expr, cm.c.entity_text).order_by(date_expr)

    rows = (await db.execute(series_q)).all()

    # Step 2b: totals per day for share_of_voice
    totals_map: dict[str, int] = {}
    if mode == "share_of_voice":
        totals_q = (
            select(date_expr, func.count(Article.id).label("total"))
            .where(Article.published.isnot(None), Article.published >= cutoff)
            .group_by(date_expr)
        )
        totals_rows = (await db.execute(totals_q)).all()
        totals_map = {str(row[0]): row[1] for row in totals_rows}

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


_TRENDING_ENTITIES_SQL = text(
    """
    WITH windowed AS (
        SELECT
            COALESCE(c.entity_type, t.entity_type) AS entity_type,
            COALESCE(c.entity_text, t.entity_text) AS entity_text,
            a.published
        FROM entity_mentions m
        JOIN articles a           ON a.id = m.article_id
        JOIN entity_terms t       ON t.id = m.term_id
        LEFT JOIN entity_terms c  ON c.id = t.canonical_id
        WHERE a.published >= :cutoff_9d
          AND NOT t.blocked
          AND (c.id IS NULL OR NOT c.blocked)
    ),
    agg AS (
        SELECT
            entity_type,
            entity_text,
            COUNT(*) FILTER (WHERE published >= :cutoff_2d) AS recent_count,
            COUNT(*) FILTER (WHERE published <  :cutoff_2d) AS baseline_count
        FROM windowed
        WHERE entity_type IN ('PER','ORG','LOC')
        GROUP BY entity_type, entity_text
        HAVING COUNT(*) FILTER (WHERE published >= :cutoff_2d) >= 3
           AND COUNT(*) FILTER (WHERE published <  :cutoff_2d) >= 3
    )
    SELECT
        a.entity_type,
        a.entity_text,
        a.recent_count,
        a.baseline_count / 7.0 AS avg_daily,
        a.recent_count / ((a.baseline_count / 7.0) * 2) AS spike_ratio
    FROM agg a
    JOIN entity_canonical ec
      ON ec.entity_type = a.entity_type
     AND ec.entity_text = a.entity_text
    WHERE ec.quality_score >= :min_quality
      AND a.recent_count / ((a.baseline_count / 7.0) * 2) >= 2.0
    ORDER BY (a.recent_count / ((a.baseline_count / 7.0) * 2))
             * ln(a.recent_count + 1) DESC
    LIMIT :limit
    """
)


@router.get("/stats/trending-entities", dependencies=[Depends(require_read_key)])
async def trending_entities(
    limit: int = Query(5, ge=1, le=10),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Entities spiking above their recent baseline (2x+ their 7-day average).

    Single-pass CTE: scans `entity_mentions` joined to `articles` once, with
    the 9-day cutoff pushed into the scan. Uses FILTER aggregates to compute
    the recent (2d) and baseline (d3–d9) counts in one GROUP BY. Quality
    filtering runs on the aggregated rows via a join to `entity_canonical`,
    not per mention.
    """
    now = datetime.now(timezone.utc)
    cutoff_2d = now - timedelta(days=2)
    cutoff_9d = now - timedelta(days=9)

    rows = (
        await db.execute(
            _TRENDING_ENTITIES_SQL,
            {
                "cutoff_9d": cutoff_9d,
                "cutoff_2d": cutoff_2d,
                "min_quality": min_quality,
                "limit": limit,
            },
        )
    ).all()

    trending = [
        {
            "entity_text": row.entity_text,
            "entity_type": row.entity_type,
            "recent_count": row.recent_count,
            "avg_daily": round(float(row.avg_daily), 2),
            "spike_ratio": round(float(row.spike_ratio), 2),
        }
        for row in rows
    ]

    return {"trending": trending}


@router.get("/stats/entity-portal-matrix", dependencies=[Depends(require_read_key)])
async def entity_portal_matrix(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(10, ge=1, le=30),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Cross-tabulation of top entities × portals for coverage heatmap."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    ec = entity_canonical_table.c

    top_q = (
        select(ec.entity_text)
        .where(ec.entity_type.in_(_ALLOWED_ENTITY_TYPES))
        .where(ec.quality_score >= min_quality)
    )
    if entity_type:
        top_q = top_q.where(ec.entity_type == entity_type)
    top_q = top_q.order_by(ec.mention_count.desc()).limit(limit)

    top_rows = (await db.execute(top_q)).all()
    top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"entities": [], "portals": [], "matrix": []}

    cm = canonical_mentions_subquery(since=cutoff)
    cross_q = (
        select(
            cm.c.entity_text,
            Portal.name.label("portal_name"),
            func.count().label("count"),
        )
        .select_from(cm)
        .join(Article, cm.c.article_id == Article.id)
        .join(Portal, Article.portal_id == Portal.id)
        .where(Article.published >= cutoff, cm.c.entity_text.in_(top_names))
    )
    if entity_type:
        cross_q = cross_q.where(cm.c.entity_type == entity_type)
    cross_q = cross_q.group_by(cm.c.entity_text, Portal.name)

    rows = (await db.execute(cross_q)).all()

    portals = sorted({row.portal_name for row in rows})
    matrix_data: dict[str, dict[str, int]] = {
        name: {p: 0 for p in portals} for name in top_names
    }
    for row in rows:
        matrix_data[row.entity_text][row.portal_name] = row.count

    matrix = [{"entity": name, **matrix_data[name]} for name in top_names]

    return {"entities": top_names, "portals": portals, "matrix": matrix}


@router.get("/stats/entity-graph", dependencies=[Depends(require_read_key)])
async def entity_graph(
    days: int = Query(30, ge=1, le=730),
    entity_type: str | None = None,
    limit: int = Query(30, ge=5, le=50),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Top entities + pairwise co-occurrence edges for a force-directed graph."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    ec = entity_canonical_table.c

    top_q = (
        select(ec.entity_text)
        .where(ec.entity_type.in_(_ALLOWED_ENTITY_TYPES))
        .where(ec.quality_score >= min_quality)
    )
    if entity_type:
        top_q = top_q.where(ec.entity_type == entity_type)
    top_q = top_q.order_by(ec.mention_count.desc()).limit(limit)

    top_rows = (await db.execute(top_q)).all()
    top_names = [row[0] for row in top_rows]

    if not top_names:
        return {"nodes": [], "edges": []}

    # Node metadata from the canonical view
    node_q = (
        select(ec.entity_type, ec.entity_text, ec.article_count)
        .where(ec.entity_text.in_(top_names))
    )
    node_rows = (await db.execute(node_q)).all()
    node_map = {
        row.entity_text: {
            "entity_type": row.entity_type,
            "article_count": row.article_count,
        }
        for row in node_rows
    }

    nodes = [
        {
            "id": f"{node_map.get(name, {}).get('entity_type', 'UNK')}::{name}",
            "entity_text": name,
            "entity_type": node_map.get(name, {}).get("entity_type", "UNK"),
            "article_count": node_map.get(name, {}).get("article_count", 0),
        }
        for name in top_names
    ]

    # Pairwise co-occurrence among selected entities. Both sides push the
    # date cutoff into the mention scan; the self-join narrows to the top set.
    e1 = canonical_mentions_subquery(since=cutoff).alias("e1")
    e2 = canonical_mentions_subquery(since=cutoff).alias("e2")

    pairs_q = (
        select(
            e1.c.entity_text.label("source_text"),
            e2.c.entity_text.label("target_text"),
            func.count(func.distinct(e1.c.article_id)).label("shared_articles"),
        )
        .select_from(e1)
        .join(e2, e1.c.article_id == e2.c.article_id)
        .where(
            e1.c.entity_text < e2.c.entity_text,
            e1.c.entity_text.in_(top_names),
            e2.c.entity_text.in_(top_names),
        )
        .group_by(e1.c.entity_text, e2.c.entity_text)
        .having(func.count(func.distinct(e1.c.article_id)) >= 2)
    )
    pair_rows = (await db.execute(pairs_q)).all()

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


@router.get("/stats/entity-co-occurrences", dependencies=[Depends(require_read_key)])
async def entity_co_occurrences(
    entity_text: str = Query(..., min_length=1),
    entity_type: str | None = None,
    limit: int = Query(15, ge=1, le=30),
    days: int = Query(30, ge=1, le=730),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    """Co-occurring entities for a given seed entity (for graph expansion)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    cm_seed = canonical_mentions_subquery(since=cutoff)
    cm_co = canonical_mentions_subquery(since=cutoff)

    target_articles = (
        select(cm_seed.c.article_id)
        .select_from(cm_seed)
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
            cm_co.c.entity_text.in_(canonical_subquery(min_quality)),
        )
        .group_by(cm_co.c.entity_type, cm_co.c.entity_text)
        .order_by(func.count(func.distinct(cm_co.c.article_id)).desc())
        .limit(limit)
    )
    result = await db.execute(q)

    co_occ_rows = result.all()
    co_names = [row[1] for row in co_occ_rows]

    ac_map: dict[str, int] = {}
    if co_names:
        ec = entity_canonical_table.c
        ac_q = select(ec.entity_text, ec.article_count).where(ec.entity_text.in_(co_names))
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


@router.post("/scrape", dependencies=[Depends(require_admin_key)])
async def trigger_scrape(
    body: ScrapeRequest,
    background_tasks: BackgroundTasks,
):
    if _scrape_lock.locked():
        raise HTTPException(409, "A scrape is already running")
    background_tasks.add_task(
        _background_scrape, body.portal_name, body.fetch_all)
    return {"message": "Scrape started", "portal": body.portal_name or "all"}
