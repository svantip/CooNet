"""Re-clean article content and re-run NER with the current pipeline rules.

Usage (inside the backend container):
    python -m reprocess_ner
    python -m reprocess_ner --batch-size 200
    python -m reprocess_ner --dry-run              # show what would change, don't write
    python -m reprocess_ner --ner-only             # skip content re-cleaning, only redo NER
    python -m reprocess_ner --full                 # re-run NER on ALL articles (old behaviour)
    python -m reprocess_ner --content-pattern '%Oglas%'   # only process matching articles
"""

import argparse
import asyncio
import logging
import time

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn, TimeRemainingColumn, MofNCompleteColumn

from sqlalchemy import select, delete, func, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models import Article, EntityMention, EntityTerm, JunkPattern
from app.scraper.content_fetcher import clean_article_text, compile_extra_patterns
from app.scraper.ner_pipeline import extract_entities

console = Console()
logger = logging.getLogger("reprocess_ner")


async def reclean_content(
    db: AsyncSession,
    batch_size: int,
    dry_run: bool,
    content_filter: str | None = None,
) -> tuple[int, int, list[int]]:
    """Re-apply clean_article_text() to stored article content.

    Returns (total_scanned, articles_changed, changed_ids).
    """
    # Load user-defined junk patterns from DB
    junk_result = await db.execute(
        select(JunkPattern.pattern, JunkPattern.action_type)
    )
    extra_patterns = compile_extra_patterns(
        [(r.pattern, r.action_type) for r in junk_result]
    )

    count_q = select(func.count()).select_from(Article).where(
        Article.content.isnot(None), Article.content != ""
    )
    if content_filter:
        count_q = count_q.where(Article.content.ilike(content_filter))

    total = (await db.execute(count_q)).scalar() or 0

    console.print(f"\n[bold]Phase 1: Re-cleaning article content[/bold]")
    console.print(f"  DB junk patterns:  {len(extra_patterns)}")
    if content_filter:
        console.print(f"  Filter:            {content_filter}")
    console.print(f"  Articles to scan:  {total:,}")

    changed = 0
    changed_ids: list[int] = []
    offset = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=40),
        MofNCompleteColumn(),
        TextColumn("*"),
        TimeElapsedColumn(),
        TextColumn("*"),
        TimeRemainingColumn(),
        TextColumn("* [yellow]{task.fields[changed]}[/yellow] changed"),
        console=console,
    ) as progress:
        task = progress.add_task("Cleaning", total=total, changed="0")

        while offset < total:
            q = (
                select(Article)
                .where(Article.content.isnot(None), Article.content != "")
                .order_by(Article.id)
                .offset(offset)
                .limit(batch_size)
            )
            if content_filter:
                q = q.where(Article.content.ilike(content_filter))

            result = await db.execute(q)
            articles = result.scalars().all()
            if not articles:
                break

            for article in articles:
                cleaned = clean_article_text(article.content, extra_patterns=extra_patterns)
                if cleaned != article.content:
                    changed += 1
                    changed_ids.append(article.id)
                    if not dry_run:
                        article.content = cleaned

                progress.update(task, advance=1, changed=f"{changed:,}")

            if not dry_run:
                await db.flush()

            offset += batch_size

    if not dry_run:
        await db.commit()

    console.print(f"  [green]Done.[/green] {changed:,} / {total:,} articles had content changes\n")
    return total, changed, changed_ids


async def rerun_ner_for_articles(
    db: AsyncSession,
    batch_size: int,
    dry_run: bool,
    article_ids: list[int] | None = None,
    content_filter: str | None = None,
) -> tuple[int, int, int, int | None]:
    """Re-run NER extraction.

    When article_ids is provided, only those articles are processed and only
    their entity mentions are deleted first (partial update, preserves all other
    entity_terms curation state).

    When article_ids is None, all articles are processed and all mentions are
    deleted (full reprocess — old behaviour, used by --full flag).

    Returns (processed, new_entities, errors, old_mention_count).
    old_mention_count is None in dry-run mode.
    """
    if article_ids is not None:
        total = len(article_ids)
    else:
        count_q = select(func.count()).select_from(Article).where(
            Article.content.isnot(None), Article.content != ""
        )
        if content_filter:
            count_q = count_q.where(Article.content.ilike(content_filter))
        total = (await db.execute(count_q)).scalar() or 0

    console.print(f"[bold]Phase 2: Re-running NER extraction[/bold]")
    if article_ids is not None:
        console.print(f"  Scope:      {len(article_ids):,} changed articles (partial update)")
    else:
        console.print(f"  Scope:      all {total:,} articles (full reprocess)")
    console.print(f"  Batch size: {batch_size}")
    console.print(f"  Dry run:    {dry_run}\n")

    old_count: int | None = None

    if not dry_run:
        if article_ids is not None:
            old_count = (
                await db.scalar(
                    select(func.count())
                    .select_from(EntityMention)
                    .where(EntityMention.article_id.in_(article_ids))
                )
            ) or 0
            console.print(
                f"[dim]Deleting {old_count:,} entity mentions for "
                f"{len(article_ids):,} changed articles...[/dim]"
            )
            await db.execute(
                delete(EntityMention).where(
                    EntityMention.article_id.in_(article_ids)
                )
            )
        else:
            old_count = (await db.execute(
                select(func.count()).select_from(EntityMention)
            )).scalar() or 0
            console.print(f"[dim]Deleting {old_count:,} old entity mentions...[/dim]")
            await db.execute(delete(EntityMention))

        await db.flush()
        console.print("[dim]Done. Starting NER extraction...[/dim]\n")

    processed = 0
    new_entities = 0
    errors = 0
    start = time.time()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=40),
        MofNCompleteColumn(),
        TextColumn("*"),
        TimeElapsedColumn(),
        TextColumn("*"),
        TimeRemainingColumn(),
        TextColumn("* [cyan]{task.fields[ents]}[/cyan] entities"),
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
            if article_ids is not None:
                q = q.where(Article.id.in_(article_ids))
            elif content_filter:
                q = q.where(Article.content.ilike(content_filter))

            result = await db.execute(q)
            articles = result.scalars().all()
            if not articles:
                break

            for article in articles:
                try:
                    entities = extract_entities(article.content)

                    if not dry_run:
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
    console.print(f"  Processed:  {processed:,} articles ({rate:.0f}/s)")
    console.print(f"  Entities:   {new_entities:,}")
    console.print(f"  Errors:     {errors:,}")

    return processed, new_entities, errors, old_count


async def reprocess(
    batch_size: int,
    dry_run: bool,
    ner_only: bool,
    full: bool = False,
    content_filter: str | None = None,
) -> None:
    async with async_session() as db:
        changed_ids: list[int] | None = None

        # ── Phase 1: Re-clean content ──
        if not ner_only:
            _total, changed, changed_ids = await reclean_content(
                db, batch_size, dry_run, content_filter=content_filter
            )
            if not full and changed == 0:
                console.print("[green]No articles changed — nothing to reprocess.[/green]")
                return
        else:
            console.print("\n[dim]Skipping content re-cleaning (--ner-only)[/dim]")

        # ── Phase 2: Re-run NER ──
        # Scope to changed_ids unless --full (re-run everything) or --ner-only
        # (no changed_ids collected since Phase 1 was skipped).
        ner_scope = None if (full or ner_only) else changed_ids
        ner_filter = content_filter if ner_only else None

        processed, new_entities, errors, old_count = await rerun_ner_for_articles(
            db,
            batch_size,
            dry_run,
            article_ids=ner_scope,
            content_filter=ner_filter,
        )

        if not dry_run:
            # Refresh canonical entity view
            try:
                await db.execute(
                    text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical")
                )
                await db.commit()
                console.print("[dim]Refreshed entity_canonical materialized view[/dim]")
            except Exception:
                console.print(
                    "[yellow]Could not refresh entity_canonical view (may not exist yet)[/yellow]"
                )

        console.print(f"\n[bold green]Done![/bold green]")
        if not dry_run and old_count is not None:
            diff = new_entities - old_count
            console.print(f"  Delta:      {diff:+,} entities vs before")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Re-clean content and re-run NER on articles"
    )
    parser.add_argument(
        "--batch-size", type=int, default=100,
        help="Articles per DB flush (default: 100)"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would change, don't write to DB"
    )
    parser.add_argument(
        "--ner-only", action="store_true",
        help="Skip content re-cleaning, only redo NER"
    )
    parser.add_argument(
        "--full", action="store_true",
        help="Re-run NER on ALL articles (old behaviour); default re-runs only changed ones"
    )
    parser.add_argument(
        "--content-pattern", type=str, default=None, metavar="PATTERN",
        help=(
            "SQL ILIKE pattern to pre-filter articles in both phases. "
            "Example: --content-pattern '%%Oglas%%'  (use %% to escape %% in shell)"
        )
    )
    args = parser.parse_args()

    if args.full and args.ner_only:
        parser.error("--full and --ner-only are mutually exclusive")

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(reprocess(
        args.batch_size,
        args.dry_run,
        args.ner_only,
        full=args.full,
        content_filter=args.content_pattern,
    ))


if __name__ == "__main__":
    main()
