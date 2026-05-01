"""Clean ad/boilerplate text from existing articles in the database.

Usage:
    python -m clean_articles                   # dry-run (shows stats only)
    python -m clean_articles --apply           # apply changes
    python -m clean_articles --apply --portal n1info.hr  # single portal
"""

import argparse
import asyncio
import logging

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Article, JunkPattern, Portal
from app.scraper.content_fetcher import clean_article_text, compile_extra_patterns

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("clean_articles")

BATCH_SIZE = 500


async def clean_portal_articles(
    db: AsyncSession,
    portal: Portal | None,
    dry_run: bool,
    extra_patterns: list | None = None,
) -> tuple[int, int]:
    """Clean articles for one portal (or all if portal is None).

    Returns (scanned, cleaned) counts.
    """
    q = (
        select(func.count(Article.id))
        .where(Article.content.isnot(None), Article.content != "")
    )
    if portal:
        q = q.where(Article.portal_id == portal.id)
    total = (await db.execute(q)).scalar() or 0

    label = portal.name if portal else "all portals"
    log.info(f"[{label}] Scanning {total} articles with content")

    scanned = 0
    cleaned = 0
    last_id = 0

    while True:
        fetch_q = (
            select(Article)
            .where(Article.content.isnot(None), Article.content != "", Article.id > last_id)
            .order_by(Article.id)
            .limit(BATCH_SIZE)
        )
        if portal:
            fetch_q = fetch_q.where(Article.portal_id == portal.id)

        result = await db.execute(fetch_q)
        articles = result.scalars().all()
        if not articles:
            break

        for article in articles:
            scanned += 1
            last_id = article.id
            original = article.content
            cleaned_text = clean_article_text(original, extra_patterns=extra_patterns)
            if cleaned_text != original:
                cleaned += 1
                if not dry_run:
                    article.content = cleaned_text

        if not dry_run:
            await db.commit()

        if scanned % 5000 == 0:
            log.info(f"[{label}]   {scanned}/{total} scanned, {cleaned} cleaned")

    return scanned, cleaned


async def main(apply: bool, portal_name: str | None):
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    mode = "APPLY" if apply else "DRY-RUN"
    log.info(f"Mode: {mode}")

    async with session_factory() as db:
        # Load user-defined junk patterns from DB
        junk_result = await db.execute(
            select(JunkPattern.pattern, JunkPattern.action_type)
        )
        extra_patterns = compile_extra_patterns(
            [(r.pattern, r.action_type) for r in junk_result]
        )
        log.info(f"Loaded {len(extra_patterns)} junk patterns from DB")

        portal = None
        if portal_name:
            result = await db.execute(select(Portal).where(Portal.name == portal_name))
            portal = result.scalar_one_or_none()
            if not portal:
                log.error(f"Portal '{portal_name}' not found")
                return

        scanned, cleaned = await clean_portal_articles(db, portal, dry_run=not apply, extra_patterns=extra_patterns)

        log.info(f"Done: {scanned} scanned, {cleaned} cleaned")
        if not apply and cleaned > 0:
            log.info("Run with --apply to write changes to the database")

    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Clean ad/boilerplate text from articles")
    parser.add_argument("--apply", action="store_true", help="Actually write changes (default is dry-run)")
    parser.add_argument("--portal", default=None, help="Limit to a specific portal name")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.portal))
