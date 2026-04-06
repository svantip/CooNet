"""Re-run NER on all articles with the current pipeline rules.

Usage (inside the backend container):
    python -m reprocess_ner
    python -m reprocess_ner --batch-size 200
    python -m reprocess_ner --dry-run          # show what would change, don't write
"""

import argparse
import asyncio
import logging
import time

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn, TimeRemainingColumn, MofNCompleteColumn

from sqlalchemy import select, delete, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models import Article, Entity
from app.scraper.ner_pipeline import extract_entities

console = Console()
logger = logging.getLogger("reprocess_ner")


async def reprocess(batch_size: int, dry_run: bool):
    async with async_session() as db:
        # Count articles with content
        total = (await db.execute(
            select(func.count()).select_from(Article).where(
                Article.content.isnot(None), Article.content != ""
            )
        )).scalar() or 0

        console.print(f"\n[bold]Articles to process:[/bold] {total:,}")
        console.print(f"[bold]Batch size:[/bold] {batch_size}")
        console.print(f"[bold]Dry run:[/bold] {dry_run}\n")

        if not dry_run:
            # Count old entities
            old_count = (await db.execute(
                select(func.count()).select_from(Entity)
            )).scalar() or 0
            console.print(f"[dim]Deleting {old_count:,} old entities...[/dim]")
            await db.execute(delete(Entity))
            await db.flush()
            console.print("[dim]Done. Starting NER extraction...[/dim]\n")

        # Stream articles in batches
        processed = 0
        new_entities = 0
        errors = 0
        start = time.time()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(bar_width=40),
            MofNCompleteColumn(),
            TextColumn("•"),
            TimeElapsedColumn(),
            TextColumn("•"),
            TimeRemainingColumn(),
            TextColumn("• [cyan]{task.fields[ents]}[/cyan] entities"),
            console=console,
        ) as progress:
            task = progress.add_task("Processing", total=total, ents="0")

            offset = 0
            while offset < total:
                q = (
                    select(Article)
                    .where(Article.content.isnot(None), Article.content != "")
                    .order_by(Article.id)
                    .offset(offset)
                    .limit(batch_size)
                )
                result = await db.execute(q)
                articles = result.scalars().all()
                if not articles:
                    break

                for article in articles:
                    try:
                        entities = extract_entities(article.content)

                        if not dry_run:
                            for e in entities:
                                stmt = pg_insert(Entity).values(
                                    article_id=article.id,
                                    entity_type=e["entity_type"],
                                    entity_text=e["entity_text"],
                                    start_char=e["start_char"],
                                    end_char=e["end_char"],
                                ).on_conflict_do_nothing(constraint="uq_entity_per_article")
                                await db.execute(stmt)

                        new_entities += len(entities)
                        processed += 1
                    except Exception as exc:
                        errors += 1
                        logger.debug(f"Article {article.id}: {exc}")

                    progress.update(task, advance=1, ents=f"{new_entities:,}")

                if not dry_run:
                    await db.flush()

                offset += batch_size

        if not dry_run:
            await db.commit()

        elapsed = time.time() - start
        rate = processed / elapsed if elapsed > 0 else 0

        console.print(f"\n[bold green]Done![/bold green]")
        console.print(f"  Processed:  {processed:,} articles")
        console.print(f"  Entities:   {new_entities:,}")
        console.print(f"  Errors:     {errors:,}")
        console.print(f"  Time:       {elapsed:.0f}s ({rate:.0f} articles/s)")
        if not dry_run and 'old_count' in dir():
            diff = new_entities - old_count
            console.print(f"  Delta:      {diff:+,} entities vs before")


def main():
    parser = argparse.ArgumentParser(description="Re-run NER on all articles")
    parser.add_argument("--batch-size", type=int, default=100, help="Articles per DB flush (default: 100)")
    parser.add_argument("--dry-run", action="store_true", help="Extract entities but don't write to DB")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(reprocess(args.batch_size, args.dry_run))


if __name__ == "__main__":
    main()
