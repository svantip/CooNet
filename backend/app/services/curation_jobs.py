"""Curation job orchestrator.

Replaces the single-global-lock background job system in
`app.api.junk_patterns` with a per-job model backed by the `curation_jobs`
table.  Each apply / restore run creates a row whose status can be polled or
streamed, and concurrency is capped by a semaphore (not a mutex) so multiple
jobs may run in parallel.

Audit rows are written to `curation_applications` for every pattern/article
content change, enabling precise rollback even when `raw_content` is missing.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import and_, delete, func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.events import event_bus
from app.models import (
    Article,
    CurationApplication,
    CurationJob,
    EntityMention,
    EntityTerm,
    JunkPattern,
    JunkPatternVersion,
)
from app.scraper.content_fetcher import clean_article_text, compile_extra_patterns
from app.scraper.ner_pipeline import extract_entities

logger = logging.getLogger("coonet.curation")

_BATCH_SIZE = 200
_MAX_CONCURRENT_JOBS = 2

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_JOBS)
_cancel_flags: dict[int, bool] = {}


# ── Helpers ──────────────────────────────────────────────────────────────


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def _latest_version_ids(
    db: AsyncSession, pattern_ids: list[int]
) -> dict[int, int | None]:
    """Return the most recent junk_pattern_versions.id per pattern_id."""
    if not pattern_ids:
        return {}
    rows = await db.execute(
        text(
            """
            SELECT DISTINCT ON (pattern_id) pattern_id, id
            FROM junk_pattern_versions
            WHERE pattern_id = ANY(:ids)
            ORDER BY pattern_id, created_at DESC, id DESC
            """
        ),
        {"ids": pattern_ids},
    )
    return {row.pattern_id: row.id for row in rows}


async def _run_ner_phase(
    db: AsyncSession,
    changed_ids: list[int],
    on_progress: Callable[[int, int], None] | None = None,
) -> int:
    """Delete mentions for changed articles and re-run NER. Returns new entity count."""
    if not changed_ids:
        return 0

    total = len(changed_ids)
    await db.execute(
        delete(EntityMention).where(EntityMention.article_id.in_(changed_ids))
    )
    await db.flush()

    new_entities = 0
    for i in range(0, len(changed_ids), _BATCH_SIZE):
        chunk = changed_ids[i : i + _BATCH_SIZE]
        result = await db.execute(
            select(Article).where(Article.id.in_(chunk)).order_by(Article.id)
        )
        for article in result.scalars().all():
            if not article.content:
                continue
            try:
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
                new_entities += len(entities)
            except Exception as exc:
                logger.debug("NER failed for article %d: %s", article.id, exc)
        await db.flush()
        if on_progress:
            on_progress(min(i + len(chunk), total), total)

    await db.commit()

    try:
        await db.execute(
            text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical")
        )
        await db.commit()
    except Exception:
        logger.warning("Could not refresh entity_canonical view")

    return new_entities


def _check_cancelled(job_id: int) -> bool:
    return _cancel_flags.get(job_id, False)


async def _mark_running(db: AsyncSession, job_id: int) -> CurationJob | None:
    job = await db.get(CurationJob, job_id)
    if job is None:
        return None
    job.status = "running"
    job.started_at = _utcnow()
    job.phase = "scanning"
    await db.commit()
    return job


async def _mark_failed(job_id: int, message: str) -> None:
    async with async_session() as db:
        job = await db.get(CurationJob, job_id)
        if job is None:
            return
        job.status = "failed"
        job.error_message = message[:500]
        job.finished_at = _utcnow()
        await db.commit()


def _publish(event: str, payload: dict) -> None:
    event_bus.publish(event, payload)


# ── Apply worker ─────────────────────────────────────────────────────────


async def _run_apply_worker(job_id: int, pattern_ids: list[int]) -> None:
    """Apply one or more patterns across all matching articles, writing audit rows."""
    async with _semaphore:
        try:
            async with async_session() as db:
                job = await _mark_running(db, job_id)
                if job is None:
                    logger.warning("Job %d disappeared before worker started", job_id)
                    return

                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": pattern_ids,
                        "processed": 0,
                        "total": 0,
                        "mode": "apply",
                        "phase": "scanning",
                    },
                )

                # Load every saved pattern so `clean_article_text` produces
                # globally-correct output, not just output for the target set.
                all_rows = await db.execute(
                    select(
                        JunkPattern.id,
                        JunkPattern.pattern,
                        JunkPattern.action_type,
                    )
                )
                all_patterns: dict[int, tuple[str, str]] = {
                    row.id: (row.pattern, row.action_type) for row in all_rows
                }
                compiled_all = compile_extra_patterns(list(all_patterns.values()))

                target_ids = [pid for pid in pattern_ids if pid in all_patterns]
                if not target_ids:
                    await _finalize_job(
                        db, job, changed=0, total=0, new_entities=0,
                        published_event={
                            "job_id": job_id,
                            "pattern_ids": pattern_ids,
                            "changed": 0,
                            "total": 0,
                            "mode": "apply",
                        },
                    )
                    return

                version_ids = await _latest_version_ids(db, target_ids)

                # Narrow candidate articles with ILIKE across target patterns.
                conditions = []
                for pid in target_ids:
                    pat = f"%{all_patterns[pid][0]}%"
                    conditions.append(Article.raw_content.ilike(pat))
                    conditions.append(Article.content.ilike(pat))
                candidate_filter = or_(*conditions)

                total = (
                    await db.scalar(
                        select(func.count())
                        .select_from(Article)
                        .where(candidate_filter)
                    )
                ) or 0
                job.total = total
                await db.commit()

                _publish(
                    "junk_reprocess_started",
                    {
                        "job_id": job_id,
                        "pattern_ids": pattern_ids,
                        "total": total,
                        "mode": "apply",
                    },
                )
                logger.info(
                    "Curation apply job %d started: patterns=%s total=%d",
                    job_id, target_ids, total,
                )

                job.phase = "cleaning"
                await db.commit()
                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": pattern_ids,
                        "processed": 0,
                        "total": total,
                        "mode": "apply",
                        "phase": "cleaning",
                    },
                )

                changed_ids: list[int] = []
                per_pattern_changes: dict[int, int] = {pid: 0 for pid in target_ids}
                processed = 0
                last_article_id = 0

                while True:
                    if _check_cancelled(job_id):
                        logger.info("Job %d cancelled mid-cleaning", job_id)
                        job.status = "cancelled"
                        job.finished_at = _utcnow()
                        await db.commit()
                        _publish(
                            "junk_reprocess_complete",
                            {
                                "job_id": job_id,
                                "pattern_ids": pattern_ids,
                                "changed": len(changed_ids),
                                "total": total,
                                "mode": "apply",
                                "cancelled": True,
                            },
                        )
                        return

                    result = await db.execute(
                        select(Article)
                        .where(and_(candidate_filter, Article.id > last_article_id))
                        .order_by(Article.id)
                        .limit(_BATCH_SIZE)
                    )
                    articles = result.scalars().all()
                    if not articles:
                        break
                    last_article_id = articles[-1].id

                    for article in articles:
                        source = article.raw_content or article.content
                        if not source:
                            continue
                        cleaned_full = clean_article_text(
                            source, extra_patterns=compiled_all
                        )
                        if cleaned_full == article.content:
                            continue

                        previous_content = article.content or ""

                        # Attribute the change to each target pattern that
                        # individually removes something from the current content.
                        for tid in target_ids:
                            single_compiled = compile_extra_patterns(
                                [all_patterns[tid]]
                            )
                            cleaned_single = clean_article_text(
                                previous_content, extra_patterns=single_compiled
                            )
                            if cleaned_single != previous_content:
                                db.add(
                                    CurationApplication(
                                        job_id=job_id,
                                        article_id=article.id,
                                        pattern_id=tid,
                                        pattern_version_id=version_ids.get(tid),
                                        content_before=previous_content,
                                        content_after=cleaned_full,
                                        bytes_removed=max(
                                            0,
                                            len(previous_content) - len(cleaned_full),
                                        ),
                                    )
                                )
                                per_pattern_changes[tid] += 1

                        article.content = cleaned_full
                        changed_ids.append(article.id)

                    await db.flush()
                    processed += len(articles)
                    job.processed = processed
                    await db.commit()
                    _publish(
                        "junk_reprocess_progress",
                        {
                            "job_id": job_id,
                            "pattern_ids": pattern_ids,
                            "processed": processed,
                            "total": total,
                            "mode": "apply",
                            "phase": "cleaning",
                        },
                    )

                # NER phase
                new_entities = 0
                if changed_ids:
                    job.phase = "ner"
                    job.processed = 0
                    job.total = len(changed_ids)
                    await db.commit()
                    _publish(
                        "junk_reprocess_progress",
                        {
                            "job_id": job_id,
                            "pattern_ids": pattern_ids,
                            "processed": 0,
                            "total": len(changed_ids),
                            "mode": "apply",
                            "phase": "ner",
                        },
                    )

                    def _ner_progress(done: int, ner_total: int) -> None:
                        _publish(
                            "junk_reprocess_progress",
                            {
                                "job_id": job_id,
                                "pattern_ids": pattern_ids,
                                "processed": done,
                                "total": ner_total,
                                "mode": "apply",
                                "phase": "ner",
                            },
                        )

                    new_entities = await _run_ner_phase(
                        db, changed_ids, on_progress=_ner_progress
                    )

                # Per-pattern counters
                job.phase = "finalizing"
                await db.commit()
                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": pattern_ids,
                        "processed": 0,
                        "total": len(per_pattern_changes),
                        "mode": "apply",
                        "phase": "finalizing",
                    },
                )

                now = _utcnow()
                for tid, delta in per_pattern_changes.items():
                    if delta == 0:
                        continue
                    jp = await db.get(JunkPattern, tid)
                    if jp:
                        jp.last_applied_at = now
                        jp.articles_cleaned = delta

                await _finalize_job(
                    db, job,
                    changed=len(changed_ids),
                    total=total,
                    new_entities=new_entities,
                    published_event={
                        "job_id": job_id,
                        "pattern_ids": pattern_ids,
                        "changed": len(changed_ids),
                        "total": total,
                        "mode": "apply",
                    },
                )
                logger.info(
                    "Curation apply job %d complete: changed=%d", job_id, len(changed_ids)
                )
        except Exception as exc:
            logger.exception("Curation apply job %d failed", job_id)
            await _mark_failed(job_id, str(exc))
            _publish(
                "junk_reprocess_complete",
                {
                    "job_id": job_id,
                    "pattern_ids": pattern_ids,
                    "changed": 0,
                    "total": 0,
                    "mode": "apply",
                    "error": str(exc)[:200],
                },
            )
        finally:
            _cancel_flags.pop(job_id, None)


async def _finalize_job(
    db: AsyncSession,
    job: CurationJob,
    *,
    changed: int,
    total: int,
    new_entities: int,
    published_event: dict,
) -> None:
    job.status = "complete"
    job.phase = "done"
    job.finished_at = _utcnow()
    job.changed_article_count = changed
    job.new_entity_count = new_entities
    await db.commit()
    _publish("junk_reprocess_complete", published_event)


# ── Restore worker ───────────────────────────────────────────────────────


async def _run_restore_worker(
    job_id: int, pattern_id: int, delete_pattern_when_done: bool
) -> None:
    """Revert a pattern's effects using the audit trail (primary) and
    raw_content fallback for articles lacking audit rows.

    When `delete_pattern_when_done` is True, the pattern row and its version
    history are dropped at the end (used by the DELETE /junk-patterns/{id}
    endpoint).
    """
    async with _semaphore:
        try:
            async with async_session() as db:
                job = await _mark_running(db, job_id)
                if job is None:
                    return

                jp = await db.get(JunkPattern, pattern_id)
                if jp is None:
                    await _mark_failed(job_id, "Pattern not found")
                    return
                pattern_text = jp.pattern

                _publish(
                    "junk_reprocess_started",
                    {
                        "job_id": job_id,
                        "pattern_ids": [pattern_id],
                        "total": 0,
                        "mode": "restore",
                    },
                )
                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": [pattern_id],
                        "processed": 0,
                        "total": 0,
                        "mode": "restore",
                        "phase": "scanning",
                    },
                )

                changed_ids: list[int] = []

                # Path A: audit-backed revert ─────────────────────────────
                apps_result = await db.execute(
                    select(CurationApplication)
                    .where(CurationApplication.pattern_id == pattern_id)
                    .order_by(CurationApplication.created_at.desc())
                )
                apps = apps_result.scalars().all()

                job.total = len(apps)
                await db.commit()

                job.phase = "cleaning"
                await db.commit()
                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": [pattern_id],
                        "processed": 0,
                        "total": len(apps),
                        "mode": "restore",
                        "phase": "cleaning",
                    },
                )

                processed = 0
                skipped = 0
                restored_article_ids: set[int] = set()
                for app in apps:
                    if _check_cancelled(job_id):
                        job.status = "cancelled"
                        job.finished_at = _utcnow()
                        await db.commit()
                        _publish(
                            "junk_reprocess_complete",
                            {
                                "job_id": job_id,
                                "pattern_ids": [pattern_id],
                                "changed": len(changed_ids),
                                "total": len(apps),
                                "mode": "restore",
                                "cancelled": True,
                            },
                        )
                        return

                    article = await db.get(Article, app.article_id)
                    if article is None:
                        processed += 1
                        continue

                    # Conflict detection: if something else changed the
                    # article after this application, skip it.
                    if (article.content or "") != (app.content_after or ""):
                        skipped += 1
                    else:
                        article.content = app.content_before
                        restored_article_ids.add(article.id)
                        changed_ids.append(article.id)
                        await db.delete(app)

                    processed += 1
                    if processed % _BATCH_SIZE == 0:
                        await db.flush()
                        job.processed = processed
                        await db.commit()
                        _publish(
                            "junk_reprocess_progress",
                            {
                                "job_id": job_id,
                                "pattern_ids": [pattern_id],
                                "processed": processed,
                                "total": len(apps),
                                "mode": "restore",
                                "phase": "cleaning",
                            },
                        )

                await db.flush()
                job.processed = processed
                await db.commit()

                # Path B: raw_content fallback for articles not covered by
                # the audit (pre-migration articles) ────────────────────────
                sql_pat = f"%{pattern_text}%"
                remaining_result = await db.execute(
                    select(JunkPattern.pattern, JunkPattern.action_type).where(
                        JunkPattern.id != pattern_id
                    )
                )
                remaining_compiled = compile_extra_patterns(
                    [(r.pattern, r.action_type) for r in remaining_result]
                )

                fallback_filter = and_(
                    Article.raw_content.ilike(sql_pat),
                    Article.id.notin_(restored_article_ids)
                    if restored_article_ids
                    else text("TRUE"),
                )
                last_article_id = 0
                while True:
                    if _check_cancelled(job_id):
                        break
                    rows = await db.execute(
                        select(Article)
                        .where(
                            and_(fallback_filter, Article.id > last_article_id)
                        )
                        .order_by(Article.id)
                        .limit(_BATCH_SIZE)
                    )
                    articles = rows.scalars().all()
                    if not articles:
                        break
                    last_article_id = articles[-1].id
                    for article in articles:
                        if not article.raw_content:
                            continue
                        restored = clean_article_text(
                            article.raw_content, extra_patterns=remaining_compiled
                        )
                        if restored != article.content:
                            article.content = restored
                            changed_ids.append(article.id)
                    await db.flush()
                    await db.commit()

                # NER phase
                new_entities = 0
                if changed_ids:
                    job.phase = "ner"
                    job.processed = 0
                    job.total = len(changed_ids)
                    await db.commit()
                    _publish(
                        "junk_reprocess_progress",
                        {
                            "job_id": job_id,
                            "pattern_ids": [pattern_id],
                            "processed": 0,
                            "total": len(changed_ids),
                            "mode": "restore",
                            "phase": "ner",
                        },
                    )

                    def _ner_progress(done: int, ner_total: int) -> None:
                        _publish(
                            "junk_reprocess_progress",
                            {
                                "job_id": job_id,
                                "pattern_ids": [pattern_id],
                                "processed": done,
                                "total": ner_total,
                                "mode": "restore",
                                "phase": "ner",
                            },
                        )

                    new_entities = await _run_ner_phase(
                        db, changed_ids, on_progress=_ner_progress
                    )

                job.phase = "finalizing"
                await db.commit()
                _publish(
                    "junk_reprocess_progress",
                    {
                        "job_id": job_id,
                        "pattern_ids": [pattern_id],
                        "processed": 0,
                        "total": 0,
                        "mode": "restore",
                        "phase": "finalizing",
                    },
                )

                if delete_pattern_when_done:
                    jp = await db.get(JunkPattern, pattern_id)
                    if jp is not None:
                        await db.delete(jp)
                        await db.commit()

                await _finalize_job(
                    db, job,
                    changed=len(changed_ids),
                    total=job.total,
                    new_entities=new_entities,
                    published_event={
                        "job_id": job_id,
                        "pattern_ids": [pattern_id],
                        "changed": len(changed_ids),
                        "total": job.total,
                        "mode": "restore",
                        "skipped_conflicts": skipped,
                    },
                )
                logger.info(
                    "Curation restore job %d complete: reverted=%d, conflicts=%d",
                    job_id, len(changed_ids), skipped,
                )
        except Exception as exc:
            logger.exception("Curation restore job %d failed", job_id)
            await _mark_failed(job_id, str(exc))
            _publish(
                "junk_reprocess_complete",
                {
                    "job_id": job_id,
                    "pattern_ids": [pattern_id],
                    "changed": 0,
                    "total": 0,
                    "mode": "restore",
                    "error": str(exc)[:200],
                },
            )
        finally:
            _cancel_flags.pop(job_id, None)


# ── Single-application revert (per-row) ──────────────────────────────────


async def revert_single_application(
    db: AsyncSession, application_id: int
) -> CurationApplication | None:
    """Synchronously revert a single audit row. Returns the row on success,
    None if missing, or raises ValueError on conflict.
    """
    app = await db.get(CurationApplication, application_id)
    if app is None:
        return None
    article = await db.get(Article, app.article_id)
    if article is None:
        await db.delete(app)
        await db.commit()
        return app
    if (article.content or "") != (app.content_after or ""):
        raise ValueError(
            "Article content has diverged from the post-apply snapshot; "
            "manual reconciliation required."
        )
    article.content = app.content_before
    await db.delete(app)
    # Re-run NER for this single article.
    await _run_ner_phase(db, [article.id])
    await db.commit()
    return app


# ── Public enqueue API ───────────────────────────────────────────────────


async def enqueue_apply(
    pattern_ids: list[int], *, kind: str = "apply"
) -> int:
    """Create a CurationJob row and schedule the apply worker."""
    assert kind in ("apply", "bulk_apply"), f"invalid apply kind: {kind}"
    async with async_session() as db:
        job = CurationJob(kind=kind, pattern_ids=list(pattern_ids), status="queued")
        db.add(job)
        await db.commit()
        await db.refresh(job)
        job_id = job.id
    asyncio.create_task(_run_apply_worker(job_id, list(pattern_ids)))
    return job_id


async def enqueue_restore(
    pattern_id: int, *, delete_pattern_when_done: bool = False
) -> int:
    """Create a CurationJob row and schedule the restore worker."""
    async with async_session() as db:
        job = CurationJob(
            kind="restore", pattern_ids=[pattern_id], status="queued"
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        job_id = job.id
    asyncio.create_task(
        _run_restore_worker(job_id, pattern_id, delete_pattern_when_done)
    )
    return job_id


def request_cancel(job_id: int) -> None:
    """Cooperative cancel — the worker checks the flag between batches."""
    _cancel_flags[job_id] = True


# ── Lifespan helper ──────────────────────────────────────────────────────


async def mark_orphaned_jobs_failed() -> None:
    """On startup, mark any jobs left in 'queued'/'running' as failed — they
    belong to a process that is no longer alive.
    """
    async with async_session() as db:
        result = await db.execute(
            select(CurationJob).where(CurationJob.status.in_(["queued", "running"]))
        )
        orphaned = result.scalars().all()
        if not orphaned:
            return
        for job in orphaned:
            job.status = "failed"
            job.error_message = "Process restarted before job finished"
            job.finished_at = _utcnow()
        await db.commit()
        logger.info("Marked %d orphaned curation jobs as failed", len(orphaned))
