import asyncio
from concurrent.futures import ThreadPoolExecutor

import httpx
import trafilatura


_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "Mozilla/5.0"},
    follow_redirects=True,
)

_executor = ThreadPoolExecutor(max_workers=8)


def _extract_sync(html: str) -> str:
    """Run trafilatura extraction (CPU-bound) synchronously."""
    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    return text if text and len(text) > 50 else ""


async def fetch_article_content(url: str) -> str:
    """Extract full article text with fallback."""
    loop = asyncio.get_event_loop()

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
