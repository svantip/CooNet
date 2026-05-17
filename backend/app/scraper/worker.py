"""Scrape orchestrator — runs a full scrape cycle, writes to PostgreSQL."""

import io
import logging
import re
import traceback
from datetime import datetime, timezone

from sqlalchemy import select, text as sa_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.category_normalizer import normalize_category
from app.events import event_bus
from app.models import Article, JunkPattern, Portal, ScrapeRun, ScrapeRunPortal
from app.scraper.content_fetcher import fetch_articles_content_with_raw, set_extra_patterns
from app.scraper.feed_discovery import _is_network_available, discover_feed, discover_sitemap
from app.scraper.ner_pipeline import process_article_ner
from app.scraper.rss_parser import fetch_articles_from_feed
from app.scraper.sitemap_parser import fetch_articles_from_sitemap

logger = logging.getLogger("scraper.worker")

_DATETIME_MIN_UTC = datetime.min.replace(tzinfo=timezone.utc)
_LOG_FORMAT = "%(asctime)s %(message)s"
_LOG_DATEFMT = "%H:%M:%S"


class _PortalFeedUnavailable(Exception):
    """Raised when a portal's feed cannot be reached or re-discovered."""


# ── Title-based non-news filter ─────────────────────────────────────

_NON_NEWS_TITLE_PATTERNS = [
    re.compile(r"^\s*\[KVIZ\]", re.IGNORECASE),
    re.compile(r"^(INDEX )?KVIZ\b.*pitanj", re.IGNORECASE),
    re.compile(r"^Dnevni horoskop,", re.IGNORECASE),
    re.compile(r"^Horoskop za (ponedjeljak|utorak|srijedu|četvrtak|petak|subotu|nedjelju)", re.IGNORECASE),
]


def _filter_non_news(articles: list[dict]) -> list[dict]:
    """Drop articles whose titles match known non-news patterns (quizzes, horoscopes)."""
    filtered = []
    for a in articles:
        title = a.get("title", "")
        if any(pat.search(title) for pat in _NON_NEWS_TITLE_PATTERNS):
            continue
        filtered.append(a)
    return filtered


# ── Helper: per-portal log capture ────────────────────────────────────


def _create_portal_logger(portal_name: str) -> tuple[logging.Logger, io.StringIO, logging.Handler]:
    """Create a per-portal logger that captures output to a StringIO buffer."""
    log_buffer = io.StringIO()
    handler = logging.StreamHandler(log_buffer)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATEFMT))
    portal_logger = logging.getLogger(f"scraper.portal.{portal_name}")
    portal_logger.addHandler(handler)
    portal_logger.setLevel(logging.INFO)
    return portal_logger, log_buffer, handler


# ── Helper: feed health check + re-discovery ──────────────────────────


def _pick_source(portal: Portal) -> tuple[str, str]:
    """Return the stored (url, source_type) without any HTTP round-trip.

    Prefers sitemap when available. Raises _PortalFeedUnavailable if neither
    is configured — this should not happen for active portals.
    """
    if portal.sitemap_url:
        return portal.sitemap_url, "sitemap"
    if portal.feed_url:
        return portal.feed_url, "rss"
    raise _PortalFeedUnavailable("No feed source configured for this portal")


async def _rediscover_source(
    portal: Portal,
    portal_logger: logging.Logger,
) -> tuple[str, str]:
    """Re-discover feed/sitemap URLs when a fetch failure confirms the stored URL is stale.

    Only called after a fetch failure AND a positive network check, so we know
    the problem is a dead URL rather than a transient network issue.
    Raises _PortalFeedUnavailable if re-discovery also fails.
    """
    new_sitemap, method = await discover_sitemap(portal.base_url)
    if new_sitemap:
        portal.sitemap_url = new_sitemap
        portal.feed_type = "sitemap"
        portal_logger.info(f"Re-discovered sitemap: {new_sitemap} (via {method})")
        return new_sitemap, "sitemap"

    new_feed, method = await discover_feed(portal.base_url)
    if new_feed:
        portal.feed_url = new_feed
        portal.feed_type = "rss"
        portal_logger.info(f"Re-discovered feed: {new_feed} (via {method})")
        return new_feed, "rss"

    raise _PortalFeedUnavailable("Re-discovery failed — no feed source found")


# ── Helper: deduplicate articles against DB ───────────────────────────


async def _deduplicate_articles(
    db: AsyncSession,
    feed_articles: list[dict],
) -> list[dict]:
    """Filter out articles whose URLs already exist in the database."""
    if not feed_articles:
        return []

    urls = [a["url"] for a in feed_articles]
    result = await db.execute(select(Article.url).where(Article.url.in_(urls)))
    existing_urls = {row[0] for row in result}
    return [a for a in feed_articles if a["url"] not in existing_urls]


# ── Helper: insert articles + best-effort NER ─────────────────────────


async def _store_articles_with_ner(
    db: AsyncSession,
    portal: Portal,
    new_articles: list[dict],
    content_map: dict[str, str],
    raw_map: dict[str, tuple[str, str]],
    portal_logger: logging.Logger,
) -> list[dict]:
    """Insert articles into the DB and run best-effort NER on each.

    Returns the subset of new_articles that were actually stored (i.e. had
    fetchable content). The caller must use this list — not new_articles — to
    advance portal.last_scraped, otherwise the timestamp can leap past articles
    that were never persisted, permanently locking them out of future scrapes.
    """
    stored: list[dict] = []
    for a in new_articles:
        content = content_map.get(a["url"], "")
        if not content:
            continue
        raw, _ = raw_map.get(a["url"], ("", ""))
        article = Article(
            portal_id=portal.id,
            title=a["title"],
            url=a["url"],
            published=a.get("published"),
            category=a.get("category"),
            normalized_category=normalize_category(a.get("category")),
            summary=a.get("summary"),
            content=content,
            raw_content=raw or None,
        )
        db.add(article)
        await db.flush()

        if article.content:
            try:
                await process_article_ner(db, article)
            except Exception as e:
                portal_logger.warning(f"NER failed for article {article.id}: {e}")

        stored.append(a)
    return stored


def _update_last_scraped(portal: Portal, new_articles: list[dict]) -> None:
    """Advance the portal's last_scraped timestamp to the newest article."""
    if not new_articles:
        return
    newest = max(new_articles, key=lambda a: a.get("published") or _DATETIME_MIN_UTC)
    if newest.get("published"):
        portal.last_scraped = newest["published"]


# ── Helper: scrape a single portal ────────────────────────────────────


async def _scrape_portal(
    db: AsyncSession,
    portal: Portal,
    run: ScrapeRun,
    fetch_all: bool,
) -> tuple[int, bool]:
    """Scrape a single portal. Returns (new_article_count, success).

    Errors are isolated — a failure here never propagates to other portals.
    """
    portal_logger, log_buffer, handler = _create_portal_logger(portal.name)
    rp = ScrapeRunPortal(run_id=run.id, portal_id=portal.id)

    try:
        source_url, source_type = _pick_source(portal)

        since = None
        if not fetch_all and portal.last_scraped:
            since = portal.last_scraped
        portal_logger.info(f"Fetching articles via {source_type}{f' since {since}' if since else ' (all)'}")

        # Fetch directly — no separate verify round-trip
        if source_type == "sitemap":
            feed_articles = await fetch_articles_from_sitemap(source_url, since=since)
        else:
            feed_articles = await fetch_articles_from_feed(source_url, since=since)

        # None means connection failure (not just zero new articles)
        if feed_articles is None:
            portal_logger.warning("Fetch failed for stored URL, checking network...")
            if not await _is_network_available():
                raise _PortalFeedUnavailable("Network unavailable")
            portal_logger.warning("Network OK — stored URL is stale, re-discovering...")
            source_url, source_type = await _rediscover_source(portal, portal_logger)
            if source_type == "sitemap":
                feed_articles = await fetch_articles_from_sitemap(source_url, since=since)
            else:
                feed_articles = await fetch_articles_from_feed(source_url, since=since)
            if feed_articles is None:
                raise _PortalFeedUnavailable("Fetch failed after re-discovery")

        # Update feed_type if it changed during re-discovery
        if portal.feed_type != source_type:
            portal.feed_type = source_type

        # Filter non-news content by title patterns
        feed_articles = _filter_non_news(feed_articles)
        rp.articles_found = len(feed_articles)
        portal_logger.info(f"{source_type.capitalize()} returned {len(feed_articles)} articles")

        # Deduplicate
        new_articles = await _deduplicate_articles(db, feed_articles)
        rp.articles_new = len(new_articles)
        portal_logger.info(f"{len(new_articles)} new articles after dedup")

        # Fetch content & store
        if new_articles:
            raw_map = await fetch_articles_content_with_raw(
                [a["url"] for a in new_articles]
            )
            content_map = {url: cleaned for url, (_, cleaned) in raw_map.items()}
            content_count = sum(1 for v in content_map.values() if v)
            rp.content_fetched = content_count
            portal_logger.info(f"Got content for {content_count}/{len(new_articles)}")

            stored_articles = await _store_articles_with_ner(db, portal, new_articles, content_map, raw_map, portal_logger)
            _update_last_scraped(portal, stored_articles)

        rp.status = "success"
        return len(new_articles), True

    except _PortalFeedUnavailable as e:
        portal_logger.error(str(e))
        rp.status = "failed"
        rp.error_message = str(e)
        return 0, False

    except Exception as e:
        portal_logger.exception(f"Error scraping portal: {e}")
        rp.status = "failed"
        rp.error_message = traceback.format_exc()
        return 0, False

    finally:
        rp.log_output = log_buffer.getvalue()
        db.add(rp)
        portal_logger.removeHandler(handler)


# ── Main entry point ──────────────────────────────────────────────────


async def _get_active_portals(
    db: AsyncSession,
    portal_name: str | None = None,
) -> list[Portal]:
    """Load active portals to scrape, optionally filtered by name."""
    q = select(Portal).where(Portal.is_active.is_(True))
    if portal_name:
        q = q.where(Portal.name == portal_name)
    result = await db.execute(q)
    portals = list(result.scalars().all())

    if not portals:
        filter_msg = f" matching '{portal_name}'" if portal_name else ""
        raise ValueError(f"No active portals found{filter_msg}")

    return portals


def _determine_run_status(total_portals: int, total_errors: int) -> str:
    """Derive overall run status from error counts."""
    if total_errors >= total_portals:
        return "failed"
    if total_errors > 0:
        return "partial"
    return "success"


async def run_scrape(
    db: AsyncSession,
    portal_name: str | None = None,
    fetch_all: bool = False,
    trigger: str = "manual",
) -> ScrapeRun:
    """Execute a full scrape run across all active portals.

    Each portal is scraped in isolation — one portal failing never blocks the
    others. NER is best-effort and never blocks the pipeline. Returns the
    persisted ScrapeRun record.
    """
    # Load user-defined junk patterns from DB so new articles are cleaned with them
    junk_result = await db.execute(
        select(JunkPattern.pattern, JunkPattern.action_type)
    )
    set_extra_patterns([(r.pattern, r.action_type) for r in junk_result])

    portals = await _get_active_portals(db, portal_name)

    # Fast-fail if the network is down — avoids 15+ minutes of timeouts per portal
    if not await _is_network_available():
        run = ScrapeRun(
            status="failed",
            trigger=trigger,
            total_portals=len(portals),
            total_articles=0,
            total_errors=len(portals),
            summary=f"Network unavailable — aborted all {len(portals)} portals",
            finished_at=datetime.now(timezone.utc),
        )
        db.add(run)
        await db.commit()
        logger.warning("Run aborted: network unavailable (DNS/connectivity outage)")
        return run

    run = ScrapeRun(
        status="running",
        trigger=trigger,
        total_portals=len(portals),
    )
    db.add(run)
    await db.commit()

    event_bus.publish("scrape_started", {
        "run_id": run.id,
        "trigger": trigger,
        "total_portals": len(portals),
    })

    total_new = 0
    total_errors = 0
    completed_count = 0

    for portal in portals:
        new_count, success = await _scrape_portal(db, portal, run, fetch_all)
        total_new += new_count
        if not success:
            total_errors += 1
        completed_count += 1
        await db.commit()

        # Notify connected clients about portal progress
        event_bus.publish("portal_complete", {
            "run_id": run.id,
            "portal_id": portal.id,
            "portal_name": portal.name,
            "success": success,
            "articles_new": new_count,
            "completed": completed_count,
            "total": len(portals),
        })

    # Refresh the canonical entity view so curation + new mentions are visible
    if total_new > 0:
        try:
            await db.execute(sa_text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical"))
            logger.info("Refreshed entity_canonical materialized view")
        except Exception:
            logger.warning("Could not refresh entity_canonical view (may not exist yet)")

    # Finalize
    run.finished_at = datetime.now(timezone.utc)
    run.total_articles = total_new
    run.total_errors = total_errors
    run.status = _determine_run_status(len(portals), total_errors)
    run.summary = f"{total_new} new articles from {len(portals)} portals ({total_errors} errors)"

    await db.commit()

    event_bus.publish("scrape_complete", {
        "run_id": run.id,
        "status": run.status,
        "total_articles": total_new,
        "total_errors": total_errors,
        "summary": run.summary,
    })

    logger.info(f"Run #{run.id} complete: {run.summary}")
    return run
