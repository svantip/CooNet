import asyncio
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
import trafilatura


_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "Mozilla/5.0"},
    follow_redirects=True,
)

_executor = ThreadPoolExecutor(max_workers=8)

# ── Ad / boilerplate patterns to strip from extracted text ───────────
# Each pattern is compiled with MULTILINE and IGNORECASE where needed.
_JUNK_PATTERNS: list[re.Pattern[str]] = [
    # Standalone "Oglas" lines (ad slot markers, mainly N1)
    re.compile(r"^\s*Oglas\s*$", re.MULTILINE),
    # Comment-section CTAs
    re.compile(
        r"^\s*Kakvo je tvoje mišljenje o ovome\??\s*$", re.MULTILINE
    ),
    re.compile(
        r"^\s*Pridruži se raspravi ili pročitaj komentare\s*$", re.MULTILINE
    ),
    # "Read more" / related-article headers
    re.compile(r"^\s*Pročitajte još\s*$", re.MULTILINE),
    # Footer sections — everything from these markers onward is junk
    re.compile(r"\n\s*Najčitanije\s*$.*", re.MULTILINE | re.DOTALL | re.IGNORECASE),
    re.compile(r"\n\s*Najnovije\s*$.*", re.MULTILINE | re.DOTALL),
    # Articles that start with sidebar content (no real article text)
    re.compile(r"\A\s*Najčitanije\s*\n.*", re.DOTALL | re.IGNORECASE),
    # Net.hr / Voyo paywall banners
    re.compile(
        r"^\s*NET I VOYO\s*/?\s*\n.*?bez oglasa!?\s*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    # Inline video prompts (standalone or with trailing title on same line)
    re.compile(r"^\s*POGLEDAJTE VIDEO\s*:?.*$", re.MULTILINE),
    re.compile(r"^\s*[Pp]ogledajte video\s*$", re.MULTILINE),
    # Related-articles footer (24sata etc.) — everything after is junk
    re.compile(r"\n\s*Još iz rubrike\s*$.*", re.MULTILINE | re.DOTALL),
    # Sponsored content labels
    re.compile(r"^\s*SPONZORIRANI\s+SADRŽAJ\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\s*REKLAMA\s*$", re.MULTILINE | re.IGNORECASE),
]

# Collapse 3+ consecutive newlines into 2
_EXCESS_NEWLINES = re.compile(r"\n{3,}")


def clean_article_text(text: str) -> str:
    """Remove ad markers, boilerplate footers, and CTA noise from article text."""
    for pat in _JUNK_PATTERNS:
        text = pat.sub("", text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()


def _extract_sync(html: str) -> str:
    """Run trafilatura extraction (CPU-bound) synchronously."""
    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    if not text or len(text) < 50:
        return ""
    return clean_article_text(text)


async def fetch_article_content(url: str) -> str:
    """Extract full article text with fallback."""
    loop = asyncio.get_running_loop()

    # Attempt 1: trafilatura's own fetcher (in thread pool — it's blocking)
    try:
        downloaded = await loop.run_in_executor(
            _executor, trafilatura.fetch_url, url
        )
        if downloaded:
            text = await loop.run_in_executor(_executor, _extract_sync, downloaded)
            if text:
                return text
    except Exception:
        pass

    # Attempt 2: fetch with httpx, then extract
    try:
        resp = await _client.get(url)
        if resp.status_code == 200:
            text = await loop.run_in_executor(_executor, _extract_sync, resp.text)
            if text:
                return text
    except Exception:
        pass

    return ""


async def fetch_articles_content_batch(
    urls: list[str], max_concurrent: int = 8
) -> dict[str, str]:
    """Fetch content for multiple URLs concurrently. Returns {url: content}."""
    semaphore = asyncio.Semaphore(max_concurrent)
    results: dict[str, str] = {}

    async def _fetch(url: str):
        async with semaphore:
            results[url] = await fetch_article_content(url)

    await asyncio.gather(*[_fetch(url) for url in urls])
    return results
