import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

MEDIA_EXTENSIONS = {".mp4", ".mp3", ".wav", ".avi", ".mov", ".pdf", ".jpg", ".png", ".gif"}

# URL path segments for non-news content (quizzes, horoscopes, promo, etc.)
_SKIP_CONTENT_SEGMENTS = {"kvizovi", "kviz", "dnevni-horoskop", "horoskop", "promo", "nagradna-igra"}

_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "NewsBot/1.0"},
    follow_redirects=True,
)


def parse_rss_date(date_str: str) -> datetime | None:
    if not date_str:
        return None
    date_str = date_str.strip()

    try:
        return parsedate_to_datetime(date_str)
    except Exception:
        pass

    for fmt in [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S.%f%z",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
    ]:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_media_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in MEDIA_EXTENSIONS)


def _xml_text(parent, tag: str) -> str:
    el = parent.find(tag)
    return el.text if el is not None and el.text else ""


def _parse_feed_xml(content: bytes, since: datetime | None = None) -> list[dict]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        try:
            fixed = re.sub(rb'encoding="[^"]*"', b'encoding="utf-8"', content)
            root = ET.fromstring(fixed)
        except ET.ParseError:
            return []

    articles = []

    # RSS 2.0
    for item in root.iter("item"):
        title = _xml_text(item, "title")
        link = _xml_text(item, "link")
        description = _xml_text(item, "description")
        pub_date_str = _xml_text(item, "pubDate")
        category = _xml_text(item, "category")

        if not pub_date_str:
            for child in item:
                if "publication_date" in child.tag:
                    pub_date_str = child.text
                    break

        pub_date = parse_rss_date(pub_date_str)

        if since and pub_date:
            if pub_date.tzinfo is None:
                pub_date = pub_date.replace(tzinfo=timezone.utc)
            since_aware = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
            if pub_date <= since_aware:
                continue

        if _is_media_url(link):
            continue

        # Skip non-news content (quizzes, horoscopes, promo, etc.)
        path_parts = urlparse(link).path.strip("/").split("/")
        if {p.lower() for p in path_parts} & _SKIP_CONTENT_SEGMENTS:
            continue

        clean_desc = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", description or "", flags=re.DOTALL)
        clean_desc = re.sub(r"<[^>]+>", "", clean_desc).strip()[:300]
        category = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", category or "").strip().strip(">")

        # Fallback: extract category from URL path (e.g. /sport/2026/... → sport)
        if not category and link:
            path_parts = urlparse(link).path.strip("/").split("/")
            if len(path_parts) >= 2:
                candidate = path_parts[0]
                # Only use if it looks like a category (not a date or numeric ID)
                if candidate and not candidate.isdigit() and len(candidate) > 1:
                    category = candidate.capitalize()

        if title and link:
            articles.append({
                "title": title.strip(),
                "url": link.strip(),
                "published": pub_date,
                "category": category,
                "summary": clean_desc,
            })

    # Atom
    if not articles:
        for entry in root.iter("{http://www.w3.org/2005/Atom}entry"):
            title = _xml_text(entry, "{http://www.w3.org/2005/Atom}title")
            link_el = entry.find("{http://www.w3.org/2005/Atom}link")
            link = link_el.get("href", "") if link_el is not None else ""
            summary = (
                _xml_text(entry, "{http://www.w3.org/2005/Atom}summary")
                or _xml_text(entry, "{http://www.w3.org/2005/Atom}content")
            )
            updated = (
                _xml_text(entry, "{http://www.w3.org/2005/Atom}updated")
                or _xml_text(entry, "{http://www.w3.org/2005/Atom}published")
            )

            pub_date = parse_rss_date(updated)
            if since and pub_date:
                if pub_date.tzinfo is None:
                    pub_date = pub_date.replace(tzinfo=timezone.utc)
                since_aware = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
                if pub_date <= since_aware:
                    continue

            if _is_media_url(link):
                continue

            # Skip non-news content (quizzes, horoscopes, promo, etc.)
            atom_path_parts = urlparse(link).path.strip("/").split("/")
            if {p.lower() for p in atom_path_parts} & _SKIP_CONTENT_SEGMENTS:
                continue

            clean_summary = re.sub(r"<[^>]+>", "", summary or "").strip()[:300]

            if title and link:
                articles.append({
                    "title": title.strip(),
                    "url": link.strip(),
                    "published": pub_date,
                    "category": "",
                    "summary": clean_summary,
                })

    return articles


async def fetch_articles_from_feed(
    feed_url: str, since: datetime | None = None
) -> list[dict] | None:
    """Fetch and parse an RSS/Atom feed. Returns None on connection failure, [] for zero articles."""
    try:
        resp = await _client.get(feed_url)
        resp.raise_for_status()
    except Exception:
        return None

    return _parse_feed_xml(resp.content, since=since)
