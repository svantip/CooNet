import asyncio
import html
import logging
import re
from urllib.parse import urljoin, urlparse

import httpx

logger = logging.getLogger(__name__)

COMMON_FEED_PATHS = [
    "/rss", "/feed", "/rss.xml", "/feed.xml", "/feeds/rss",
    "/feeds/najnovije.xml", "/feeds/latest", "/atom.xml", "/index.xml",
]

_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "NewsBot/1.0"},
    follow_redirects=True,
)


def _is_valid_rss(text: str) -> bool:
    return bool(text.strip()) and (
        "<rss" in text[:500] or "<feed" in text[:500] or "<atom" in text[:500]
    )


def _is_valid_news_sitemap(text: str) -> bool:
    """Check if the response looks like a Google News sitemap."""
    snippet = text[:1000]
    return "<urlset" in snippet and "news" in snippet.lower()


async def _is_network_available(timeout: float = 3.0) -> bool:
    """TCP probe to 1.1.1.1:80 — no DNS needed. Returns False if network is down."""
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection("1.1.1.1", 80), timeout=timeout
        )
        writer.close()
        await writer.wait_closed()
        return True
    except Exception:
        return False


async def _try_feed_url(url: str) -> str | None:
    try:
        resp = await _client.get(url)
        if resp.status_code == 200 and _is_valid_rss(resp.text):
            return url
    except Exception as exc:
        logger.debug("Feed check failed for %s: %s", url, exc)
    return None


async def _try_sitemap_url(url: str) -> str | None:
    """Check if a URL returns a valid Google News sitemap."""
    try:
        resp = await _client.get(url)
        if resp.status_code == 200 and _is_valid_news_sitemap(resp.text):
            return url
    except Exception as exc:
        logger.debug("Sitemap check failed for %s: %s", url, exc)
    return None


# ── Sitemap discovery ────────────────────────────────────


async def discover_sitemap_from_robots(base_url: str) -> str | None:
    """Parse robots.txt for Sitemap: directives and find a news sitemap."""
    try:
        resp = await _client.get(f"{base_url.rstrip('/')}/robots.txt")
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    # Extract all Sitemap: URLs
    sitemap_urls = re.findall(r"^Sitemap:\s*(.+)$", resp.text, re.MULTILINE | re.IGNORECASE)

    # Prefer URLs that look like news sitemaps
    for url in sitemap_urls:
        url = url.strip()
        if "news" in url.lower():
            result = await _try_sitemap_url(url)
            if result:
                return result

    # If no news-specific sitemap, check if any sitemap is a news sitemap
    for url in sitemap_urls:
        url = url.strip()
        if "archive" in url.lower() or "video" in url.lower():
            continue
        result = await _try_sitemap_url(url)
        if result:
            return result

    return None


COMMON_SITEMAP_PATHS = [
    "/news-sitemap.xml", "/sitemap-news.xml",
    "/sitemap/sitemap_news_1.xml", "/sitemaps/articles-news.xml",
]


async def discover_sitemap(base_url: str) -> tuple[str | None, str]:
    """Discover a Google News sitemap. Returns (sitemap_url, discovery_method)."""
    # Strategy 1: robots.txt
    sitemap = await discover_sitemap_from_robots(base_url)
    if sitemap:
        return sitemap, "robots_txt"

    # Strategy 2: common paths
    for path in COMMON_SITEMAP_PATHS:
        url = f"{base_url.rstrip('/')}{path}"
        result = await _try_sitemap_url(url)
        if result:
            return result, f"common_path:{path}"

    return None, "not_found"


# ── RSS discovery (existing) ────────────────────────────


async def discover_feed_from_html(base_url: str) -> str | None:
    try:
        resp = await _client.get(base_url, headers={"User-Agent": "Mozilla/5.0"})
        for match in re.finditer(
            r'<link[^>]+type=["\']application/(rss|atom)\+xml["\'][^>]*>',
            resp.text, re.IGNORECASE,
        ):
            href_match = re.search(r'href=["\']([^"\']+)["\']', match.group(0))
            if href_match:
                feed_url = urljoin(base_url, html.unescape(href_match.group(1)))
                if await _try_feed_url(feed_url):
                    return feed_url
    except Exception as exc:
        logger.debug("HTML feed discovery failed for %s: %s", base_url, exc)
    return None


async def discover_feed(base_url: str) -> tuple[str | None, str]:
    """Discover RSS feed URL. Returns (feed_url, discovery_method)."""
    # Strategy 1: HTML <link> tags
    feed = await discover_feed_from_html(base_url)
    if feed:
        return feed, "html_link"

    # Strategy 2: Common paths
    for path in COMMON_FEED_PATHS:
        url = f"{base_url.rstrip('/')}{path}"
        result = await _try_feed_url(url)
        if result:
            return result, f"common_path:{path}"

    return None, "not_found"


# ── Combined discovery (sitemap first, then RSS) ────────


async def discover_all(base_url: str) -> dict:
    """Discover both sitemap and RSS feed for a portal.

    Returns dict with sitemap_url, feed_url, and feed_type.
    Tries sitemap first (preferred), then RSS as fallback.
    """
    sitemap_url, sitemap_method = await discover_sitemap(base_url)
    feed_url, feed_method = await discover_feed(base_url)

    if sitemap_url:
        feed_type = "sitemap"
    elif feed_url:
        feed_type = "rss"
    else:
        feed_type = "none"

    return {
        "sitemap_url": sitemap_url,
        "feed_url": feed_url,
        "feed_type": feed_type,
    }


async def verify_feed(feed_url: str) -> bool:
    return await _try_feed_url(feed_url) is not None
