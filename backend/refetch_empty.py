"""Re-fetch content for articles that have empty content (e.g. after ad cleanup).

Usage:
    python -m refetch_empty                       # dry-run (shows count)
    python -m refetch_empty --apply               # re-fetch and update
    python -m refetch_empty --apply --portal dnevnik.hr
"""

import argparse
import asyncio
import logging

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Article, Portal
from app.scraper.content_fetcher import fetch_articles_content_batch

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("refetch_empty")

BATCH_SIZE = 10
BATCH_DELAY = 2.0


async def main(apply: bool, portal_name: str | None):
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as db:
        q = select(func.count(Article.id)).where(Article.content == "")
        if portal_name:
            portal = (await db.execute(
                select(Portal).where(Portal.name == portal_name)
            )).scalar_one_or_none()
            if not portal:
                log.error(f"Portal '{portal_name}' not found")
                return
            q = q.where(Article.portal_id == portal.id)

        total = (await db.execute(q)).scalar() or 0
        log.info(f"Found {total} articles with empty content")

        if not apply:
            log.info("Run with --apply to re-fetch")
            await engine.dispose()
            return

        fetched = 0
        still_empty = 0
        last_id = 0

        while True:
            fetch_q = (
                select(Article)
                .where(Article.content == "", Article.id > last_id)
                .order_by(Article.id)
                .limit(BATCH_SIZE)
            )
            if portal_name:
                fetch_q = fetch_q.where(Article.portal_id == portal.id)

            result = await db.execute(fetch_q)
            articles = result.scalars().all()
            if not articles:
                break

            urls = [a.url for a in articles]
            article_map = {a.url: a for a in articles}
            last_id = articles[-1].id

            content_map = await fetch_articles_content_batch(urls, max_concurrent=4)

            for url, content in content_map.items():
                article = article_map[url]
                if content:
                    article.content = content
                    fetched += 1
                else:
                    still_empty += 1

            await db.commit()
            log.info(
                f"  Processed {fetched + still_empty}/{total} — "
                f"{fetched} fetched, {still_empty} still empty"
            )
            await asyncio.sleep(BATCH_DELAY)

        log.info(f"Done: {fetched} re-fetched, {still_empty} still empty")

    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Re-fetch empty article content")
    parser.add_argument("--apply", action="store_true", help="Actually re-fetch (default is dry-run)")
    parser.add_argument("--portal", default=None, help="Limit to a specific portal name")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.portal))
