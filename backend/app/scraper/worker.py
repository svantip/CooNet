"""Scrape orchestrator — runs a full scrape cycle, writes to PostgreSQL."""

import io
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, Portal, ScrapeRun, ScrapeRunPortal
from app.scraper.content_fetcher import fetch_articles_content_batch
from app.scraper.feed_discovery import discover_feed, verify_feed
from app.scraper.rss_parser import fetch_articles_from_feed

logger = logging.getLogger("scraper.worker")


async def run_scrape(
    db: AsyncSession,
    portal_name: str | None = None,
    fetch_all: bool = False,
    trigger: str = "manual",
) -> ScrapeRun:
    """Execute a scrape run. Returns the ScrapeRun record."""

    # Get portals to scrape
    q = select(Portal).where(Portal.is_active == True)
    if portal_name:
        q = q.where(Portal.name == portal_name)
    result = await db.execute(q)
    portals = list(result.scalars().all())

    if not portals:
        raise ValueError(f"No active portals found{f' matching {portal_name}' if portal_name else ''}")

    # Create run record
    run = ScrapeRun(
        status="running",
        trigger=trigger,
        total_portals=len(portals),
    )
    db.add(run)
    await db.flush()

    total_new = 0
    total_errors = 0

    for portal in portals:
        log_buffer = io.StringIO()
        handler = logging.StreamHandler(log_buffer)
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
        portal_logger = logging.getLogger(f"scraper.portal.{portal.name}")
        portal_logger.addHandler(handler)
        portal_logger.setLevel(logging.INFO)

        rp = ScrapeRunPortal(run_id=run.id, portal_id=portal.id)

        try:
            feed_url = portal.feed_url

            # Health check
            if not await verify_feed(feed_url):
                portal_logger.warning(f"Feed URL not responding, re-discovering...")
                new_feed, method = await discover_feed(portal.base_url)
                if new_feed:
                    feed_url = new_feed
                    portal.feed_url = new_feed
                    portal_logger.info(f"New feed URL: {new_feed} (via {method})")
                else:
                    portal_logger.error("Feed unavailable, skipping")
                    rp.status = "failed"
                    rp.error_message = "Feed URL not responding and re-discovery failed"
                    rp.log_output = log_buffer.getvalue()
                    db.add(rp)
                    total_errors += 1
                    continue

            # Determine since timestamp
            since = None
            if not fetch_all and portal.last_scraped:
                since = portal.last_scraped

            portal_logger.info(
                f"Fetching articles" + (f" since {since}" if since else " (all)")
            )

            # Fetch RSS
            feed_articles = await fetch_articles_from_feed(feed_url, since=since)
            rp.articles_found = len(feed_articles)
            portal_logger.info(f"Feed returned {len(feed_articles)} articles")

            # Deduplicate against existing DB articles
            if feed_articles:
                urls = [a["url"] for a in feed_articles]
                existing = await db.execute(
                    select(Article.url).where(Article.url.in_(urls))
                )
                existing_urls = {row[0] for row in existing}
                new_articles = [a for a in feed_articles if a["url"] not in existing_urls]
            else:
                new_articles = []

            rp.articles_new = len(new_articles)
            portal_logger.info(f"{len(new_articles)} new articles after dedup")

            # Fetch content
            if new_articles:
                content_map = await fetch_articles_content_batch(
                    [a["url"] for a in new_articles]
                )
                content_count = sum(1 for v in content_map.values() if v)
                rp.content_fetched = content_count
                portal_logger.info(f"Got content for {content_count}/{len(new_articles)}")

                # Insert articles and run NER
                for a in new_articles:
                    article = Article(
                        portal_id=portal.id,
                        title=a["title"],
                        url=a["url"],
                        published=a.get("published"),
                        category=a.get("category"),
                        summary=a.get("summary"),
                        content=content_map.get(a["url"], ""),
                    )
                    db.add(article)
                    await db.flush()

                    # Best-effort NER
                    if article.content:
                        try:
                            from app.scraper.ner_pipeline import process_article_ner
                            await process_article_ner(db, article)
                        except Exception:
                            pass

                # Update last_scraped
                newest = max(new_articles, key=lambda a: a.get("published") or datetime.min.replace(tzinfo=timezone.utc))
                if newest.get("published"):
                    portal.last_scraped = newest["published"]

            total_new += len(new_articles)
            rp.status = "success"

        except Exception as e:
            portal_logger.exception(f"Error scraping portal: {e}")
            rp.status = "failed"
            rp.error_message = str(e)
            total_errors += 1

        finally:
            rp.log_output = log_buffer.getvalue()
            db.add(rp)
            portal_logger.removeHandler(handler)

    # Finalize run
    run.finished_at = datetime.now(timezone.utc)
    run.total_articles = total_new
    run.total_errors = total_errors
    run.status = "failed" if total_errors == len(portals) else (
        "partial" if total_errors > 0 else "success"
    )
    run.summary = f"{total_new} new articles from {len(portals)} portals ({total_errors} errors)"

    await db.commit()

    logger.info(f"Run #{run.id} complete: {run.summary}")
    return run
