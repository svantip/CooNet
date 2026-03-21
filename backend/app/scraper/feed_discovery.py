import re
from urllib.parse import urljoin, urlparse

import httpx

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


async def _try_feed_url(url: str) -> str | None:
    try:
        resp = await _client.get(url)
        if resp.status_code == 200 and _is_valid_rss(resp.text):
            return url
    except Exception:
        pass
    return None


async def discover_feed_from_html(base_url: str) -> str | None:
    try:
        resp = await _client.get(base_url, headers={"User-Agent": "Mozilla/5.0"})
        for match in re.finditer(
            r'<link[^>]+type=["\']application/(rss|atom)\+xml["\'][^>]*>',
            resp.text, re.IGNORECASE,
        ):
            href_match = re.search(r'href=["\']([^"\']+)["\']', match.group(0))
            if href_match:
                feed_url = urljoin(base_url, href_match.group(1))
                if await _try_feed_url(feed_url):
                    return feed_url
    except Exception:
        pass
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


async def verify_feed(feed_url: str) -> bool:
    return await _try_feed_url(feed_url) is not None
