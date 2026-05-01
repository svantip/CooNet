"""Re-fetch articles that only contain meta-refresh redirect boilerplate.

These are net.hr pages that redirect to rtl.hr via <meta http-equiv="refresh">.
The updated content_fetcher now follows these redirects, so re-fetching will
retrieve the actual article text.

Usage (inside the backend container):
    python -m refetch_redirects
    python -m refetch_redirects --dry-run
"""

import argparse
import asyncio
import logging
import time

from sqlalchemy import select, delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.database import async_session
from app.models import Article, EntityMention, EntityTerm
from app.scraper.content_fetcher import fetch_article_content
from app.scraper.ner_pipeline import extract_entities

logger = logging.getLogger("refetch_redirects")

REDIRECT_MARKER = "If you are not redirected automatically"


async def refetch(dry_run: bool):
    async with async_session() as db:
        # Find all redirect-stub articles
        q = (
            select(Article)
            .where(Article.content.like(f"%{REDIRECT_MARKER}%"))
            .order_by(Article.id)
        )
        articles = (await db.execute(q)).scalars().all()
        total = len(articles)
        print(f"Found {total} redirect-stub articles", flush=True)

        if dry_run:
            for a in articles[:5]:
                print(f"  [{a.id}] {a.url}", flush=True)
            if total > 5:
                print(f"  ... and {total - 5} more", flush=True)
            return

        fetched = 0
        empty = 0
        errors = 0
        new_ents = 0
        start = time.time()

        for i, article in enumerate(articles):
            try:
                content = await fetch_article_content(article.url)

                if not content or REDIRECT_MARKER in content:
                    # Still a redirect or empty — clear the junk content
                    article.content = ""
                    empty += 1
                else:
                    article.content = content
                    fetched += 1

                # Delete old mentions for this article (curation state in
                # entity_terms is preserved).
                await db.execute(
                    delete(EntityMention).where(EntityMention.article_id == article.id)
                )

                # Re-run NER if we got real content
                if article.content:
                    entities = extract_entities(article.content)
                    for e in entities:
                        term_id = await db.scalar(
                            pg_insert(EntityTerm)
                            .values(
                                entity_type=e["entity_type"],
                                entity_text=e["entity_text"],
                            )
                            .on_conflict_do_update(
                                constraint="uq_entity_terms_type_text",
                                set_={"entity_type": e["entity_type"]},
                            )
                            .returning(EntityTerm.id)
                        )
                        await db.execute(
                            pg_insert(EntityMention).values(
                                article_id=article.id,
                                term_id=term_id,
                                start_char=e["start_char"],
                                end_char=e["end_char"],
                            )
                        )
                    new_ents += len(entities)

            except Exception as exc:
                errors += 1
                logger.debug(f"Article {article.id}: {exc}")

            if (i + 1) % 50 == 0:
                await db.flush()
                elapsed = time.time() - start
                print(
                    f"  {i + 1}/{total} — {fetched} fetched, {empty} empty, "
                    f"{errors} errors, {new_ents} entities ({elapsed:.0f}s)",
                    flush=True,
                )

        await db.commit()
        elapsed = time.time() - start
        print(
            f"\nDone in {elapsed:.0f}s:\n"
            f"  Fetched real content: {fetched}\n"
            f"  Still empty/redirect: {empty}\n"
            f"  Errors:              {errors}\n"
            f"  New entities:        {new_ents}",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(
        description="Re-fetch articles stuck on redirect stubs"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="List affected articles without changes"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(refetch(args.dry_run))


if __name__ == "__main__":
    main()
