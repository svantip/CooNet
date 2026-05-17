"""Parse Google News sitemaps into article dicts compatible with the RSS parser output."""

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from app.scraper.rss_parser import parse_rss_date

# URL path segments that indicate non-article pages
_SKIP_SEGMENTS = {"tag", "tags", "author", "authors", "category", "categories", "page", "search", "video-strana"}

# URL path segments for non-news content (quizzes, horoscopes, promo, etc.)
_SKIP_CONTENT_SEGMENTS = {"kvizovi", "kviz", "dnevni-horoskop", "horoskop", "promo", "nagradna-igra"}

_NS = {
    "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "news": "http://www.google.com/schemas/sitemap-news/0.9",
}

_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "NewsBot/1.0"},
    follow_redirects=True,
)


def _parse_sitemap_xml(content: bytes, since: datetime | None = None) -> list[dict]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []

    articles = []

    for url_el in root.findall("sm:url", _NS):
        loc_el = url_el.find("sm:loc", _NS)
        if loc_el is None or not loc_el.text:
            continue

        link = loc_el.text.strip()

        # Extract news:news metadata
        news_el = url_el.find("news:news", _NS)
        title = ""
        pub_date = None

        if news_el is not None:
            title_el = news_el.find("news:title", _NS)
            title = title_el.text.strip() if title_el is not None and title_el.text else ""

            date_el = news_el.find("news:publication_date", _NS)
            if date_el is not None and date_el.text:
                pub_date = parse_rss_date(date_el.text.strip())

        # Fallback: use lastmod if no news:publication_date
        if pub_date is None:
            lastmod_el = url_el.find("sm:lastmod", _NS)
            if lastmod_el is not None and lastmod_el.text:
                pub_date = parse_rss_date(lastmod_el.text.strip())

        # Filter by since
        if since and pub_date:
            if pub_date.tzinfo is None:
                pub_date = pub_date.replace(tzinfo=timezone.utc)
            since_aware = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
            if pub_date <= since_aware:
                continue

        if not title or not pub_date:
            continue

        # Skip non-article pages (tag, author, category pages etc.)
        path_parts = urlparse(link).path.strip("/").split("/")
        path_lower = {p.lower() for p in path_parts}
        if path_parts and path_parts[0].lower() in _SKIP_SEGMENTS:
            continue

        # Skip non-news content (quizzes, horoscopes, promo, etc.)
        if path_lower & _SKIP_CONTENT_SEGMENTS:
            continue

        # Extract category from URL path (e.g. /sport/2026/... → Sport)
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


async def fetch_articles_from_sitemap(
    sitemap_url: str, since: datetime | None = None
) -> list[dict] | None:
    """Fetch and parse a sitemap. Returns None on connection failure, [] for zero articles."""
    try:
        resp = await _client.get(sitemap_url)
        resp.raise_for_status()
    except Exception:
        return None

    return _parse_sitemap_xml(resp.content, since=since)


async def verify_sitemap(url: str) -> bool:
    """Check if a URL returns a valid Google News sitemap."""
    try:
        resp = await _client.get(url)
        if resp.status_code != 200:
            return False
        text = resp.text[:1000]
        return "<urlset" in text and "sitemap" in text.lower()
    except Exception:
        return False
