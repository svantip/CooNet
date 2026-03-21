"""
CooNet — Smart multi-portal news scraper.

Discovers RSS feeds automatically (with LLM assist via Ollama), then uses
them for fast incremental scraping based on timestamps. Full article text
is extracted using trafilatura.

Usage:
    python3 scraper.py add <url>                — auto-discover RSS feed and save config
    python3 scraper.py scrape [portal]           — scrape new articles since last run
    python3 scraper.py scrape --all [portal]     — scrape all articles (ignore last timestamp)
    python3 scraper.py list                      — show configured portals

Examples:
    python3 scraper.py add https://www.index.hr
    python3 scraper.py add https://www.jutarnji.hr
    python3 scraper.py scrape
    python3 scraper.py scrape index.hr
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
import trafilatura
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

CONFIG_FILE = Path(__file__).parent / "portals.json"
OUTPUT_FILE = Path(__file__).parent / "articles.json"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3:8b"

# Extensions that are media files, not scrapable articles
MEDIA_EXTENSIONS = {".mp4", ".mp3", ".wav",
                    ".avi", ".mov", ".pdf", ".jpg", ".png", ".gif"}

COMMON_FEED_PATHS = [
    "/rss",
    "/feed",
    "/rss.xml",
    "/feed.xml",
    "/feeds/rss",
    "/feeds/najnovije.xml",
    "/feeds/latest",
    "/atom.xml",
    "/index.xml",
]


# ── Resilient HTTP session ────────────────────────────────────────────

def _make_session() -> requests.Session:
    """Create a requests session with automatic retries and backoff."""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1,            # 1s, 2s, 4s
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(
        max_retries=retry, pool_connections=10, pool_maxsize=10)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    session.headers.update({"User-Agent": "NewsBot/1.0"})
    return session


SESSION = _make_session()


# ── Safe file I/O ─────────────────────────────────────────────────────

def atomic_write_json(path: Path, data):
    """Write JSON atomically: write to temp file, then rename."""
    dir_ = path.parent
    try:
        fd, tmp = tempfile.mkstemp(dir=dir_, suffix=".tmp", prefix=path.stem)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        # Clean up temp file on failure
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            # Try backup
            bak = CONFIG_FILE.with_suffix(".json.bak")
            if bak.exists():
                print(f"  ⚠ Config corrupted, restoring from backup")
                with open(bak, encoding="utf-8") as f:
                    return json.load(f)
            print(f"  ⚠ Config corrupted and no backup: {e}")
    return {"portals": {}}


def save_config(config: dict):
    # Back up current config before overwriting
    if CONFIG_FILE.exists():
        shutil.copy2(CONFIG_FILE, CONFIG_FILE.with_suffix(".json.bak"))
    atomic_write_json(CONFIG_FILE, config)


def load_articles() -> list[dict]:
    if OUTPUT_FILE.exists():
        try:
            with open(OUTPUT_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            bak = OUTPUT_FILE.with_suffix(".json.bak")
            if bak.exists():
                print(f"  ⚠ Articles file corrupted, restoring from backup")
                with open(bak, encoding="utf-8") as f:
                    return json.load(f)
    return []


def save_articles(articles: list[dict]):
    if OUTPUT_FILE.exists():
        shutil.copy2(OUTPUT_FILE, OUTPUT_FILE.with_suffix(".json.bak"))
    atomic_write_json(OUTPUT_FILE, articles)


# ── Feed discovery ────────────────────────────────────────────────────

def _is_valid_rss(text: str) -> bool:
    return bool(text.strip()) and ("<rss" in text[:500] or "<feed" in text[:500] or "<atom" in text[:500])


def _try_feed_url(url: str) -> str | None:
    try:
        resp = SESSION.get(url, timeout=10)
        if resp.status_code == 200 and _is_valid_rss(resp.text):
            return url
    except Exception:
        pass
    return None


def discover_feed_from_html(base_url: str) -> str | None:
    try:
        resp = SESSION.get(base_url, timeout=10, headers={
                           "User-Agent": "Mozilla/5.0"})
        for match in re.finditer(
            r'<link[^>]+type=["\']application/(rss|atom)\+xml["\'][^>]*>',
            resp.text, re.IGNORECASE
        ):
            tag = match.group(0)
            href_match = re.search(r'href=["\']([^"\']+)["\']', tag)
            if href_match:
                feed_url = urljoin(base_url, href_match.group(1))
                if _try_feed_url(feed_url):
                    return feed_url
    except Exception:
        pass
    return None


def discover_feed_with_llm(base_url: str, html_snippet: str) -> str | None:
    prompt = f"""I need the RSS or Atom feed URL for this news website: {base_url}

Here are some link/meta tags from the page:
{html_snippet[:2000]}

Return ONLY the full feed URL, nothing else. If you cannot determine it, return "UNKNOWN"."""

    try:
        resp = requests.post(OLLAMA_URL, json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1, "num_predict": 256},
        }, timeout=60)
        raw = resp.json()["response"].strip()
        raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        url_match = re.search(r"https?://[^\s\"'<>]+", raw)
        if url_match:
            candidate = url_match.group(0).rstrip(".,;)")
            if _try_feed_url(candidate):
                return candidate
    except Exception:
        pass
    return None


def discover_feed(base_url: str) -> str | None:
    """Multi-strategy feed discovery: HTML → common paths → LLM."""
    print("  📡 Checking HTML for feed links...")
    feed = discover_feed_from_html(base_url)
    if feed:
        return feed

    print("  🔗 Trying common feed paths...")
    for path in COMMON_FEED_PATHS:
        url = f"{base_url.rstrip('/')}{path}"
        result = _try_feed_url(url)
        if result:
            return result

    print("  🧠 Asking LLM for feed URL...")
    try:
        resp = SESSION.get(base_url, timeout=10, headers={
                           "User-Agent": "Mozilla/5.0"})
        tags = re.findall(r'<(link|meta)[^>]+>',
                          resp.text[:10000], re.IGNORECASE)
        snippet = "\n".join(tags[:30])
        feed = discover_feed_with_llm(base_url, snippet)
        if feed:
            return feed
    except Exception:
        pass

    return None


def verify_feed(feed_url: str) -> bool:
    """Check if a saved feed URL is still responding with valid RSS."""
    return _try_feed_url(feed_url) is not None


# ── RSS parsing ───────────────────────────────────────────────────────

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
    """Check if URL points to a media file rather than an article."""
    path = urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in MEDIA_EXTENSIONS)


def fetch_articles_from_feed(feed_url: str, since: datetime | None = None) -> list[dict]:
    """Fetch and parse articles from an RSS/Atom feed, with retries."""
    try:
        resp = SESSION.get(feed_url, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        print(f"  ⚠ Failed to fetch feed: {e}")
        return []

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError:
        try:
            fixed = re.sub(rb'encoding="[^"]*"',
                           b'encoding="utf-8"', resp.content)
            root = ET.fromstring(fixed)
        except ET.ParseError as e:
            print(f"  ⚠ Failed to parse feed XML: {e}")
            return []

    articles = []

    # Handle RSS 2.0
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
            since_aware = since if since.tzinfo else since.replace(
                tzinfo=timezone.utc)
            if pub_date <= since_aware:
                continue

        # Skip media URLs
        if _is_media_url(link):
            continue

        clean_desc = re.sub(r"<!\[CDATA\[(.*?)\]\]>",
                            r"\1", description or "", flags=re.DOTALL)
        clean_desc = re.sub(r"<[^>]+>", "", clean_desc).strip()[:300]
        category = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1",
                          category or "").strip().strip(">")

        if title and link:
            articles.append({
                "title": title.strip(),
                "url": link.strip(),
                "published": pub_date.isoformat() if pub_date else "",
                "category": category,
                "summary": clean_desc,
            })

    # Handle Atom feeds
    if not articles:
        for entry in root.iter("{http://www.w3.org/2005/Atom}entry"):
            title = _xml_text(entry, "{http://www.w3.org/2005/Atom}title")
            link_el = entry.find("{http://www.w3.org/2005/Atom}link")
            link = link_el.get("href", "") if link_el is not None else ""
            summary = _xml_text(entry, "{http://www.w3.org/2005/Atom}summary") or \
                _xml_text(entry, "{http://www.w3.org/2005/Atom}content")
            updated = _xml_text(entry, "{http://www.w3.org/2005/Atom}updated") or \
                _xml_text(entry, "{http://www.w3.org/2005/Atom}published")

            pub_date = parse_rss_date(updated)
            if since and pub_date:
                if pub_date.tzinfo is None:
                    pub_date = pub_date.replace(tzinfo=timezone.utc)
                since_aware = since if since.tzinfo else since.replace(
                    tzinfo=timezone.utc)
                if pub_date <= since_aware:
                    continue

            if _is_media_url(link):
                continue

            clean_summary = re.sub(r"<[^>]+>", "", summary or "").strip()[:300]

            if title and link:
                articles.append({
                    "title": title.strip(),
                    "url": link.strip(),
                    "published": pub_date.isoformat() if pub_date else "",
                    "category": "",
                    "summary": clean_summary,
                })

    return articles


def _xml_text(parent, tag: str) -> str:
    el = parent.find(tag)
    return el.text if el is not None and el.text else ""


# ── Full article extraction ───────────────────────────────────────────

def fetch_article_content(url: str) -> str:
    """Extract full article text with retry and fallback."""
    # Attempt 1: trafilatura with its own fetcher
    try:
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(
                downloaded, include_comments=False, include_tables=False)
            if text and len(text) > 50:
                return text
    except Exception:
        pass

    # Attempt 2: fetch with our resilient session, then extract
    try:
        resp = SESSION.get(url, timeout=15, headers={
                           "User-Agent": "Mozilla/5.0"})
        if resp.status_code == 200:
            text = trafilatura.extract(
                resp.text, include_comments=False, include_tables=False)
            if text and len(text) > 50:
                return text
    except Exception:
        pass

    return ""


def fetch_articles_content_parallel(articles: list[dict], max_workers: int = 8) -> list[dict]:
    """Fetch full content for a list of articles in parallel."""
    if not articles:
        return articles

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(fetch_article_content,
                               a["url"]): i for i, a in enumerate(articles)}
        for future in as_completed(futures):
            idx = futures[future]
            try:
                articles[idx]["content"] = future.result()
            except Exception:
                articles[idx]["content"] = ""

    return articles


# ── Commands ──────────────────────────────────────────────────────────

def cmd_add(url: str):
    parsed = urlparse(url)
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    portal_name = parsed.netloc.replace("www.", "")

    print(f"\n🔍 Discovering RSS feed for {base_url}...\n")

    feed_url = discover_feed(base_url)

    if not feed_url:
        print("  ❌ Could not find an RSS/Atom feed for this portal.")
        print("  💡 You can manually add one by editing portals.json\n")
        return

    print(f"  ✅ Found feed: {feed_url}\n")

    articles = fetch_articles_from_feed(feed_url)
    print(f"  📰 Feed contains {len(articles)} articles")
    if articles:
        print(f"     Latest: {articles[0]['title'][:70]}")
        print(f"     Date:   {articles[0]['published']}")

    config = load_config()
    config["portals"][portal_name] = {
        "base_url": base_url,
        "feed_url": feed_url,
        "last_scraped": None,
    }
    save_config(config)

    print(f"\n💾 Saved portal '{portal_name}' to {CONFIG_FILE.name}")
    print(f"   Run:      scrape {portal_name}\n")


def cmd_scrape(portal_filter: str | None = None, fetch_all: bool = False):
    config = load_config()
    portals = config.get("portals", {})

    if not portals:
        print("No portals configured. Run: python3 scraper.py add <url>")
        return

    if portal_filter:
        matches = {k: v for k, v in portals.items() if portal_filter in k}
        if not matches:
            print(
                f"No portal matching '{portal_filter}'. Configured: {', '.join(portals)}")
            return
        portals = matches

    existing = load_articles()
    existing_urls = {a["url"] for a in existing}

    new_articles = []
    feed_errors = []

    for portal_name, portal_cfg in portals.items():
        feed_url = portal_cfg["feed_url"]
        last_scraped_str = portal_cfg.get("last_scraped")

        # Health check: verify feed URL still works
        if not verify_feed(feed_url):
            print(
                f"\n⚠ {portal_name} — feed URL not responding, re-discovering...")
            new_feed = discover_feed(portal_cfg["base_url"])
            if new_feed:
                feed_url = new_feed
                config["portals"][portal_name]["feed_url"] = new_feed
                print(f"   ✅ New feed URL: {new_feed}")
            else:
                print(f"   ❌ {portal_name} — skipping, feed unavailable")
                feed_errors.append(portal_name)
                continue

        since = None
        if not fetch_all and last_scraped_str:
            since = parse_rss_date(last_scraped_str)

        if since:
            print(
                f"\n📰 {portal_name} — fetching articles since {since.strftime('%Y-%m-%d %H:%M')}")
        else:
            print(f"\n📰 {portal_name} — fetching all articles")

        try:
            articles = fetch_articles_from_feed(feed_url, since=since)
        except Exception as e:
            print(f"   ❌ {portal_name} — feed parse error: {e}")
            feed_errors.append(portal_name)
            continue

        # Deduplicate against existing
        portal_new = []
        for a in articles:
            if a["url"] not in existing_urls:
                a["portal"] = portal_name
                portal_new.append(a)
                existing_urls.add(a["url"])

        new_articles.extend(portal_new)

        # Update last_scraped timestamp
        if portal_new:
            newest = max(portal_new, key=lambda a: a["published"] or "")
            config["portals"][portal_name]["last_scraped"] = newest["published"]

        print(
            f"   ✅ {len(portal_new)} new articles (feed had {len(articles)} total)")
        for a in portal_new[:10]:
            time_part = a["published"].split(
                "T")[1][:5] if "T" in a["published"] else "??:??"
            print(f"      [{time_part}] {a['title'][:65]}")
        if len(portal_new) > 10:
            print(f"      ... and {len(portal_new) - 10} more")

    # Fetch full article content in parallel
    if new_articles:
        print(
            f"\n📄 Fetching full content for {len(new_articles)} articles (parallel)...")
        fetch_articles_content_parallel(new_articles, max_workers=8)
        with_content = sum(1 for a in new_articles if a.get("content"))
        print(
            f"   ✅ Got content for {with_content}/{len(new_articles)} articles")

    # Merge and save atomically
    all_articles = existing + new_articles
    all_articles.sort(key=lambda a: a.get("published", ""), reverse=True)

    save_articles(all_articles)
    save_config(config)

    print(f"\n{'='*60}")
    print(
        f"📁 {len(new_articles)} new + {len(existing)} existing = {len(all_articles)} total")
    print(f"   Saved to {OUTPUT_FILE.name}")
    if feed_errors:
        print(f"   ⚠ Feed errors: {', '.join(feed_errors)}")
    print()


def cmd_list():
    config = load_config()
    portals = config.get("portals", {})
    if not portals:
        print("No portals configured. Run: python3 scraper.py add <url>")
        return
    print("\nConfigured portals:\n")
    for name, cfg in portals.items():
        last = cfg.get("last_scraped", "never")
        print(f"  • {name}")
        print(f"    Feed: {cfg['feed_url']}")
        print(f"    Last: {last or 'never scraped'}")
    print()


def main():
    args = sys.argv[1:]

    if not args or args[0] == "--help":
        print(__doc__)
        return

    command = args[0]

    if command == "add":
        if len(args) < 2:
            print("Usage: python3 scraper.py add <url>")
            return
        cmd_add(args[1])

    elif command == "scrape":
        fetch_all = "--all" in args
        rest = [a for a in args[1:] if a != "--all"]
        cmd_scrape(rest[0] if rest else None, fetch_all=fetch_all)

    elif command == "list":
        cmd_list()

    else:
        print(f"Unknown command: {command}\n")
        print(__doc__)


if __name__ == "__main__":
    main()
