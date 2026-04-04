"""Backfill articles from archive sitemaps for all portals that support it.

Usage:
    python -m backfill --since 2026-01-01
    python -m backfill --since 2026-01-01 --portal dnevnik.hr
    python -m backfill --since 2026-01-01 --skip-content   # URLs + titles only, no page fetch
    python -m backfill --since 2026-01-01 --skip-ner       # fetch content but skip NER
"""

import argparse
import asyncio
import gzip
import io
import logging
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import httpx
import urllib3
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Article, Portal
from app.scraper.content_fetcher import fetch_articles_content_batch
from app.scraper.ner_pipeline import process_article_ner
from app.scraper.rss_parser import parse_rss_date

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("backfill")

# Suppress urllib3 connection pool warnings — trafilatura uses requests/urllib3
# with a small default pool, and our concurrent fetches exceed it. The discarded
# connections are harmless (new ones are created), just noisy.
logging.getLogger("urllib3.connectionpool").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
_NEWS_NS = "http://www.google.com/schemas/sitemap-news/0.9"
_IMAGE_NS = "http://www.google.com/schemas/sitemap-image/1.1"

# URL path segments that indicate non-article pages
_SKIP_SEGMENTS = {"tag", "tags", "author", "authors", "category", "categories", "page", "search", "video-strana"}

# Archive index URLs for portals that have them
ARCHIVE_INDEXES = {
    "dnevnik.hr":     "https://dnevnik.hr/services/sitemaps/archive",
    "24sata.hr":      "https://www.24sata.hr/sitemaps/sitemap-index.xml",
    "index.hr":       "https://www.index.hr/sitemap.xml",
    "jutarnji.hr":    "https://www.jutarnji.hr/sitemapindex-jutarnji.xml.gz",
    "n1info.hr":      "https://n1info.hr/sitemap.xml",
    "net.hr":         "https://net.hr/sitemap.xml",
    "vijesti.hrt.hr": "https://vijesti.hrt.hr/sitemaps/sitemap-index.xml",
}

_client = httpx.AsyncClient(
    timeout=30,
    headers={"User-Agent": "Mozilla/5.0"},
    follow_redirects=True,
)

CONTENT_BATCH_SIZE = 10
BATCH_DELAY = 2.0        # seconds between content batches
RETRY_DELAY = 30         # seconds to wait after a 429
MAX_RETRIES = 3          # retry attempts per batch on 429


# ── Fetch helpers ────────────────────────────────────────


async def _fetch_xml(url: str) -> bytes | None:
    """Fetch a URL and return raw bytes, handling gzip transparently."""
    try:
        resp = await _client.get(url)
        resp.raise_for_status()
        content = resp.content
        if url.endswith(".gz") or resp.headers.get("content-type", "").startswith("application/gzip"):
            content = gzip.decompress(content)
        return content
    except Exception as e:
        log.warning(f"Failed to fetch {url}: {e}")
        return None


# ── Sitemap index parsing ────────────────────────────────


def _infer_date_from_url(url: str) -> tuple[int | None, int | None]:
    """Try to extract (year, month) from a sitemap URL. Returns (year, month) or (year, None)."""
    # Pattern: year=YYYY&month=MM or month=MM&year=YYYY
    m = re.search(r"year=(\d{4})", url)
    y = int(m.group(1)) if m else None
    m2 = re.search(r"month=(\d{1,2})", url)
    mo = int(m2.group(1)) if m2 else None
    if y:
        return y, mo

    # Pattern: YYYY-MM or YYYY_MM in path
    m = re.search(r"(\d{4})[-_](\d{1,2})", url)
    if m:
        return int(m.group(1)), int(m.group(2))

    # Pattern: just a year like archive-2026 or articles_2026
    m = re.search(r"[-_](\d{4})(?:[-_.]|$)", url)
    if m:
        return int(m.group(1)), None

    return None, None


def _date_overlaps(year: int | None, month: int | None, since: date, until: date) -> bool:
    """Check if a sitemap's inferred date range overlaps the requested range."""
    if year is None:
        return True  # Unknown date — must fetch to check

    if month is not None:
        # Monthly sitemap: check if this month overlaps [since, until]
        sitemap_start = date(year, month, 1)
        if month == 12:
            sitemap_end = date(year + 1, 1, 1)
        else:
            sitemap_end = date(year, month + 1, 1)
        return sitemap_start < until and sitemap_end > since
    else:
        # Yearly sitemap
        sitemap_start = date(year, 1, 1)
        sitemap_end = date(year + 1, 1, 1)
        return sitemap_start < until and sitemap_end > since


async def _get_sub_sitemaps(index_url: str, since: date, until: date) -> list[str]:
    """Fetch a sitemap index and return sub-sitemap URLs that overlap the date range."""
    content = await _fetch_xml(index_url)
    if not content:
        return []

    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        log.warning(f"Failed to parse sitemap index: {index_url}")
        return []

    urls = []
    for sitemap_el in root.findall("sm:sitemap", _NS):
        loc_el = sitemap_el.find("sm:loc", _NS)
        if loc_el is None or not loc_el.text:
            continue

        url = loc_el.text.strip()

        # Skip news sitemaps (we use those for ongoing scraping, not backfill)
        if "news" in url.lower() and "archive" not in url.lower():
            continue
        # Skip video sitemaps
        if "video" in url.lower():
            continue

        year, month = _infer_date_from_url(url)
        if _date_overlaps(year, month, since, until):
            urls.append(url)

    log.info(f"  Found {len(urls)} sub-sitemaps covering {since} to {until}")
    return urls


# ── Article extraction from archive sitemaps ─────────────


def _parse_archive_sitemap(content: bytes, since: date, until: date) -> list[dict]:
    """Parse a sub-sitemap and return articles within the date range."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []

    articles = []
    since_dt = datetime(since.year, since.month, since.day, tzinfo=timezone.utc)
    until_dt = datetime(until.year, until.month, until.day, 23, 59, 59, tzinfo=timezone.utc)

    for url_el in root.findall("sm:url", _NS):
        loc_el = url_el.find("sm:loc", _NS)
        if loc_el is None or not loc_el.text:
            continue

        link = loc_el.text.strip()

        # Try to get publication date from multiple sources
        pub_date = None
        title = ""

        # Source 1: news:publication_date
        news_el = url_el.find(f"{{{_NEWS_NS}}}news")
        if news_el is not None:
            date_el = news_el.find(f"{{{_NEWS_NS}}}publication_date")
            if date_el is not None and date_el.text:
                pub_date = parse_rss_date(date_el.text.strip())
            title_el = news_el.find(f"{{{_NEWS_NS}}}title")
            if title_el is not None and title_el.text:
                title = title_el.text.strip()

        # Source 2: lastmod
        if pub_date is None:
            lastmod_el = url_el.find("sm:lastmod", _NS)
            if lastmod_el is not None and lastmod_el.text:
                pub_date = parse_rss_date(lastmod_el.text.strip())

        # Source 3: image:title as fallback for title (index.hr uses this)
        if not title:
            image_el = url_el.find(f"{{{_IMAGE_NS}}}image")
            if image_el is not None:
                img_title_el = image_el.find(f"{{{_IMAGE_NS}}}title")
                if img_title_el is not None and img_title_el.text:
                    title = img_title_el.text.strip()

        # Filter by date range
        if pub_date:
            if pub_date.tzinfo is None:
                pub_date = pub_date.replace(tzinfo=timezone.utc)
            if pub_date < since_dt or pub_date > until_dt:
                continue

        # Skip non-article pages (tag, author, category pages etc.)
        path_parts = urlparse(link).path.strip("/").split("/")
        if path_parts and path_parts[0].lower() in _SKIP_SEGMENTS:
            continue
        # Skip category index pages (too few path segments to be an article)
        # e.g. /magazin/ljubimci/ or /sport-klub/ — real articles have a slug
        hostname = urlparse(link).hostname or ""
        min_depth = 2 if hostname.startswith("www.") or "." not in hostname.split("/")[0] else 2
        if len(path_parts) < min_depth:
            continue

        # Extract category from URL path
        category = ""
        if len(path_parts) >= 2:
            candidate = path_parts[0]
            if candidate and not candidate.isdigit() and len(candidate) > 1:
                category = candidate.capitalize()

        articles.append({
            "title": title,
            "url": link,
            "published": pub_date,
            "category": category,
            "summary": "",
        })

    return articles


# ── Deduplication ────────────────────────────────────────


async def _deduplicate(db: AsyncSession, articles: list[dict]) -> list[dict]:
    """Filter out articles whose URLs already exist in the DB. Handles large batches."""
    if not articles:
        return []

    # Process in chunks to avoid overly large IN clauses
    chunk_size = 500
    existing_urls: set[str] = set()

    for i in range(0, len(articles), chunk_size):
        chunk_urls = [a["url"] for a in articles[i : i + chunk_size]]
        result = await db.execute(select(Article.url).where(Article.url.in_(chunk_urls)))
        existing_urls.update(row[0] for row in result)

    return [a for a in articles if a["url"] not in existing_urls]


# ── Store articles ───────────────────────────────────────


async def _store_batch(
    db: AsyncSession,
    portal: Portal,
    articles: list[dict],
    content_map: dict[str, str],
    run_ner: bool,
) -> int:
    """Insert articles into the DB. Returns count of stored articles."""
    stored = 0
    for a in articles:
        # Skip articles without a published date — they are index/category pages
        if not a.get("published"):
            continue

        content = content_map.get(a["url"], "")
        if not content:
            continue
        title = a["title"]

        # If no title from sitemap, try extracting from content
        if not title and content:
            # Use first line/sentence as title
            first_line = content.split("\n")[0].strip()
            if first_line and len(first_line) > 10:
                title = first_line[:200]

        if not title:
            # Last resort: derive from URL
            path = urlparse(a["url"]).path
            slug = path.rstrip("/").split("/")[-1]
            title = slug.replace("-", " ").replace("_", " ").strip().title()
            if not title or len(title) < 5:
                continue  # Skip articles we can't meaningfully identify

        article = Article(
            portal_id=portal.id,
            title=title,
            url=a["url"],
            published=a.get("published"),
            category=a.get("category"),
            summary=a.get("summary"),
            content=content,
        )
        db.add(article)
        await db.flush()

        if run_ner and article.content:
            try:
                await process_article_ner(db, article)
            except Exception:
                pass  # Best effort

        stored += 1

    return stored


# ── Main backfill logic per portal ───────────────────────


async def backfill_portal(
    db: AsyncSession,
    portal: Portal,
    since: date,
    until: date,
    skip_content: bool = False,
    skip_ner: bool = False,
) -> int:
    """Backfill a single portal. Returns total new articles stored."""
    index_url = ARCHIVE_INDEXES.get(portal.name)
    if not index_url:
        log.info(f"[{portal.name}] No archive index — skipping")
        return 0

    log.info(f"[{portal.name}] Backfilling from {since} to {until}")

    # Step 1: Find relevant sub-sitemaps
    sub_urls = await _get_sub_sitemaps(index_url, since, until)
    if not sub_urls:
        log.warning(f"[{portal.name}] No sub-sitemaps found for date range")
        return 0

    total_stored = 0

    for i, sub_url in enumerate(sub_urls, 1):
        log.info(f"[{portal.name}] Fetching sub-sitemap {i}/{len(sub_urls)}: {sub_url}")

        content = await _fetch_xml(sub_url)
        if not content:
            continue

        # Step 2: Parse articles from this sub-sitemap
        articles = _parse_archive_sitemap(content, since, until)
        log.info(f"[{portal.name}]   Parsed {len(articles)} articles in date range")

        if not articles:
            continue

        # Step 3: Dedup against DB
        new_articles = await _deduplicate(db, articles)
        log.info(f"[{portal.name}]   {len(new_articles)} new after dedup")

        if not new_articles:
            continue

        # Step 4: Fetch content in batches with rate-limit handling
        content_map: dict[str, str] = {}
        if not skip_content:
            total_batches = (len(new_articles) - 1) // CONTENT_BATCH_SIZE + 1
            for batch_start in range(0, len(new_articles), CONTENT_BATCH_SIZE):
                batch = new_articles[batch_start : batch_start + CONTENT_BATCH_SIZE]
                batch_urls = [a["url"] for a in batch]
                batch_num = batch_start // CONTENT_BATCH_SIZE + 1
                log.info(
                    f"[{portal.name}]   Fetching content batch "
                    f"{batch_num}/{total_batches} "
                    f"({len(batch_urls)} articles)"
                )

                for attempt in range(1, MAX_RETRIES + 1):
                    batch_content = await fetch_articles_content_batch(
                        batch_urls, max_concurrent=4
                    )
                    empty_count = sum(1 for v in batch_content.values() if not v)
                    # If most of the batch came back empty, likely a 429
                    if empty_count > len(batch_urls) * 0.7 and len(batch_urls) > 2:
                        if attempt < MAX_RETRIES:
                            wait = RETRY_DELAY * attempt
                            log.warning(
                                f"[{portal.name}]   {empty_count}/{len(batch_urls)} empty — "
                                f"likely rate-limited, waiting {wait}s (attempt {attempt}/{MAX_RETRIES})"
                            )
                            await asyncio.sleep(wait)
                            continue
                        else:
                            log.warning(
                                f"[{portal.name}]   Still {empty_count}/{len(batch_urls)} empty "
                                f"after {MAX_RETRIES} attempts, moving on"
                            )
                    break

                content_map.update(batch_content)
                await asyncio.sleep(BATCH_DELAY)

        # Step 5: Store
        stored = await _store_batch(
            db, portal, new_articles, content_map, run_ner=not skip_ner
        )
        total_stored += stored
        await db.commit()
        log.info(f"[{portal.name}]   Stored {stored} articles")

    log.info(f"[{portal.name}] Done — {total_stored} total new articles")
    return total_stored


# ── Entry point ──────────────────────────────────────────


async def main(since: date, portal_name: str | None, skip_content: bool, skip_ner: bool):
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    until = date.today()

    async with session_factory() as db:
        q = select(Portal).where(Portal.is_active.is_(True))
        if portal_name:
            q = q.where(Portal.name == portal_name)
        result = await db.execute(q)
        portals = list(result.scalars().all())

        if not portals:
            log.error(f"No active portals found{f' matching {portal_name}' if portal_name else ''}")
            return

        grand_total = 0
        for portal in portals:
            if portal.name not in ARCHIVE_INDEXES:
                log.info(f"[{portal.name}] No archive available — skipping")
                continue
            count = await backfill_portal(db, portal, since, until, skip_content, skip_ner)
            grand_total += count

        log.info(f"\nBackfill complete: {grand_total} new articles across {len(portals)} portals")

    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill articles from archive sitemaps")
    parser.add_argument("--since", required=True, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--portal", default=None, help="Limit to a specific portal name")
    parser.add_argument("--skip-content", action="store_true", help="Don't fetch article content")
    parser.add_argument("--skip-ner", action="store_true", help="Don't run NER on articles")
    args = parser.parse_args()

    since_date = date.fromisoformat(args.since)
    asyncio.run(main(since_date, args.portal, args.skip_content, args.skip_ner))
