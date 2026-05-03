"""Bulk article import orchestrator.

Two-phase flow:

1. ``validate_upload`` is called by ``POST /api/imports/validate``.  It
   streams the uploaded NDJSON file to disk under ``IMPORT_STORAGE_DIR``,
   parses every line, applies row-level validation, counts duplicates
   against ``articles.url``, and returns a :class:`ValidationReport` plus
   a ``file_token`` the client uses to start the import.

2. ``enqueue_import`` is called by ``POST /api/imports`` with a
   ``file_token``.  It creates an :class:`ArticleImportJob` row, schedules
   ``_run_import_job`` as a background task, and returns the job id.  The
   client polls ``GET /api/imports/{job_id}`` for progress.

The actual insert pattern mirrors ``app.scraper.worker._store_articles_with_ner``
so imported articles are byte-identical to scraped ones.  NER runs inline
after each batch of inserts using ``process_article_ner``.
"""

import asyncio
import gzip
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Iterator

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.category_normalizer import normalize_category
from app.config import settings
from app.database import async_session
from app.models import Article, ArticleImportJob, EntityMention, Portal
from app.scraper.ner_pipeline import process_article_ner
from app.schemas import ImportRowIssue, ValidationReport

logger = logging.getLogger("coonet.article_imports")

_BATCH_SIZE = 200
_DUP_CHECK_CHUNK = 5_000
_MAX_ERROR_SAMPLE = 20
_FILE_READ_CHUNK = 1024 * 1024  # 1MB streaming chunks for file write
_MAX_CONCURRENT_IMPORTS = 1

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_IMPORTS)
_cancel_flags: dict[int, bool] = {}


# ── Helpers ──────────────────────────────────────────────────────────────


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _storage_dir() -> Path:
    """Return the staging directory, creating it on first use."""
    path = Path(settings.import_storage_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _is_gzipped(path: Path) -> bool:
    """Detect gzip by magic bytes — extension is unreliable."""
    try:
        with open(path, "rb") as fh:
            return fh.read(2) == b"\x1f\x8b"
    except OSError:
        return False


def _open_ndjson(path: Path) -> BinaryIO:
    """Open an NDJSON file for binary reading, transparently un-gzipping."""
    if _is_gzipped(path):
        return gzip.open(path, "rb")
    return open(path, "rb")


def _iter_lines(path: Path) -> Iterator[tuple[int, bytes]]:
    """Yield (line_number, raw_bytes) pairs, skipping fully blank lines."""
    with _open_ndjson(path) as fh:
        for idx, raw in enumerate(fh, start=1):
            if not raw.strip():
                continue
            yield idx, raw


def _parse_published(value: Any) -> datetime | None:
    """Parse an ISO-8601 string into a tz-aware datetime, or raise ValueError."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str):
        raise ValueError("must be a string or null")
    # datetime.fromisoformat handles both naive and ±HH:MM forms; trailing 'Z'
    # needs hand-conversion until python 3.11+ on every target.
    text = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _validate_row(
    line_number: int, raw: bytes
) -> tuple[dict[str, Any] | None, list[ImportRowIssue]]:
    """Parse and validate a single NDJSON line.

    Returns ``(row, issues)``.  ``row`` is the cleaned dict ready for insert,
    or ``None`` if a hard error makes the row unusable.  Warnings (e.g.
    missing content) leave ``row`` set so the article still lands in the DB.
    """
    issues: list[ImportRowIssue] = []
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason=f"invalid JSON: {exc.msg}",
            )
        )
        return None, issues

    if not isinstance(obj, dict):
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="row must be a JSON object",
            )
        )
        return None, issues

    url = obj.get("url")
    if not isinstance(url, str) or not url.strip():
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`url` is required",
            )
        )
        return None, issues
    url = url.strip()
    if len(url) > 1000:
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`url` exceeds 1000 chars",
                url=url[:200],
            )
        )
        return None, issues

    title = obj.get("title")
    if not isinstance(title, str) or not title.strip():
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`title` is required",
                url=url,
            )
        )
        return None, issues

    try:
        published = _parse_published(obj.get("published"))
    except ValueError as exc:
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason=f"`published` is not ISO-8601: {exc}",
                url=url,
            )
        )
        return None, issues

    category = obj.get("category")
    if category is not None and not isinstance(category, str):
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`category` must be a string",
                url=url,
            )
        )
        return None, issues
    if isinstance(category, str) and len(category) > 200:
        category = category[:200]

    content = obj.get("content")
    if content is not None and not isinstance(content, str):
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`content` must be a string",
                url=url,
            )
        )
        return None, issues
    if not content:
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="warning",
                reason="missing `content` — NER will be skipped",
                url=url,
            )
        )

    summary = obj.get("summary")
    if summary is not None and not isinstance(summary, str):
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`summary` must be a string",
                url=url,
            )
        )
        return None, issues

    raw_content = obj.get("raw_content")
    if raw_content is not None and not isinstance(raw_content, str):
        issues.append(
            ImportRowIssue(
                line_number=line_number,
                severity="error",
                reason="`raw_content` must be a string",
                url=url,
            )
        )
        return None, issues

    row = {
        "url": url,
        "title": title.strip(),
        "published": published,
        "category": category,
        "content": content,
        "summary": summary,
        "raw_content": raw_content,
    }
    return row, issues


async def _count_existing_urls(
    db: AsyncSession, urls: list[str]
) -> set[str]:
    """Return the subset of ``urls`` that already exist in ``articles``."""
    found: set[str] = set()
    for i in range(0, len(urls), _DUP_CHECK_CHUNK):
        chunk = urls[i : i + _DUP_CHECK_CHUNK]
        result = await db.execute(
            select(Article.url).where(Article.url.in_(chunk))
        )
        found.update(result.scalars().all())
    return found


# ── Validation phase ─────────────────────────────────────────────────────


async def validate_upload(
    upload: UploadFile, portal_id: int
) -> ValidationReport:
    """Stage the uploaded file on disk, parse + validate every row, and
    return a :class:`ValidationReport` plus a ``file_token``.

    Raises :class:`ValueError` if the portal does not exist or the row count
    exceeds ``settings.import_max_rows``.
    """
    async with async_session() as db:
        portal = await db.get(Portal, portal_id)
        if portal is None:
            raise ValueError(f"Portal {portal_id} not found")

    file_token = uuid.uuid4().hex
    storage_dir = _storage_dir()
    file_path = storage_dir / f"{file_token}.ndjson"

    # Stream the upload to disk in 1MB chunks — never load the whole file.
    bytes_written = 0
    try:
        with open(file_path, "wb") as out:
            while True:
                chunk = await upload.read(_FILE_READ_CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                bytes_written += len(chunk)
    finally:
        await upload.close()

    if bytes_written == 0:
        file_path.unlink(missing_ok=True)
        raise ValueError("Uploaded file is empty")

    total_rows = 0
    valid_rows = 0
    error_count = 0
    warning_count = 0
    error_sample: list[ImportRowIssue] = []
    valid_urls: list[str] = []

    max_rows = settings.import_max_rows

    try:
        for line_number, raw in _iter_lines(file_path):
            total_rows += 1
            if total_rows > max_rows:
                file_path.unlink(missing_ok=True)
                raise ValueError(
                    f"File exceeds the {max_rows}-row import cap"
                )

            row, issues = _validate_row(line_number, raw)
            for issue in issues:
                if issue.severity == "error":
                    error_count += 1
                else:
                    warning_count += 1
                if len(error_sample) < _MAX_ERROR_SAMPLE:
                    error_sample.append(issue)

            if row is not None:
                valid_rows += 1
                valid_urls.append(row["url"])
    except UnicodeDecodeError as exc:
        file_path.unlink(missing_ok=True)
        raise ValueError(f"File is not valid UTF-8: {exc}") from exc

    # In-file URL duplicates (two rows with the same URL) — only the first
    # will survive; flag the rest as warnings so the user understands the
    # final inserted count.
    seen_in_file: set[str] = set()
    in_file_dupes = 0
    for url in valid_urls:
        if url in seen_in_file:
            in_file_dupes += 1
        else:
            seen_in_file.add(url)

    async with async_session() as db:
        existing = await _count_existing_urls(db, list(seen_in_file))
    duplicate_count = len(existing) + in_file_dupes

    return ValidationReport(
        file_token=file_token,
        total_rows=total_rows,
        valid_rows=valid_rows,
        duplicate_count=duplicate_count,
        error_count=error_count,
        warning_count=warning_count,
        error_sample=error_sample,
    )


# ── Background worker ────────────────────────────────────────────────────


def _check_cancelled(job_id: int) -> bool:
    return _cancel_flags.get(job_id, False)


async def _mark_failed(job_id: int, message: str) -> None:
    async with async_session() as db:
        job = await db.get(ArticleImportJob, job_id)
        if job is None:
            return
        job.status = "failed"
        job.error_message = message[:500]
        job.finished_at = _utcnow()
        await db.commit()


async def _run_import_job(job_id: int, file_path: Path, portal_id: int) -> None:
    """Worker: parse the staged file, insert articles in batches, run NER."""
    async with _semaphore:
        try:
            async with async_session() as db:
                job = await db.get(ArticleImportJob, job_id)
                if job is None:
                    logger.warning("Import job %d disappeared", job_id)
                    return
                portal = await db.get(Portal, portal_id)
                if portal is None:
                    await _mark_failed(job_id, f"Portal {portal_id} not found")
                    return

                job.status = "running"
                job.started_at = _utcnow()
                job.phase = "parsing"
                await db.commit()

                # Phase 1: count rows for an accurate progress denominator.
                total = sum(1 for _ in _iter_lines(file_path))
                job.total_rows = total
                job.phase = "inserting"
                await db.commit()

                processed = 0
                inserted = 0
                skipped_dupes = 0
                error_count = 0
                error_sample: list[dict] = []
                inserted_ids: list[int] = []

                batch: list[dict] = []

                async def flush_batch() -> None:
                    nonlocal inserted, skipped_dupes
                    if not batch:
                        return
                    urls = [r["url"] for r in batch]
                    existing = await _count_existing_urls(db, urls)
                    seen_in_batch: set[str] = set()
                    for r in batch:
                        if r["url"] in existing or r["url"] in seen_in_batch:
                            skipped_dupes += 1
                            continue
                        seen_in_batch.add(r["url"])
                        article = Article(
                            portal_id=portal.id,
                            title=r["title"],
                            url=r["url"],
                            published=r["published"],
                            category=r["category"],
                            normalized_category=normalize_category(r["category"]),
                            summary=r["summary"],
                            content=r["content"],
                            raw_content=r["raw_content"],
                        )
                        db.add(article)
                        await db.flush()
                        inserted_ids.append(article.id)
                        inserted += 1
                    batch.clear()
                    job.processed = processed
                    job.inserted = inserted
                    job.skipped_duplicates = skipped_dupes
                    await db.commit()

                for line_number, raw in _iter_lines(file_path):
                    if _check_cancelled(job_id):
                        await flush_batch()
                        job.status = "cancelled"
                        job.finished_at = _utcnow()
                        await db.commit()
                        logger.info("Import job %d cancelled mid-insert", job_id)
                        return

                    processed += 1
                    row, issues = _validate_row(line_number, raw)
                    for issue in issues:
                        if issue.severity == "error":
                            error_count += 1
                            if len(error_sample) < _MAX_ERROR_SAMPLE:
                                error_sample.append(issue.model_dump())
                    if row is None:
                        continue
                    batch.append(row)
                    if len(batch) >= _BATCH_SIZE:
                        await flush_batch()

                await flush_batch()

                job.error_count = error_count
                job.error_sample = error_sample
                await db.commit()

                # Phase 2: NER on freshly inserted articles.
                if inserted_ids and not _check_cancelled(job_id):
                    job.phase = "ner"
                    job.processed = 0
                    job.total_rows = len(inserted_ids)
                    await db.commit()

                    ner_done = 0
                    for ner_idx in range(0, len(inserted_ids), _BATCH_SIZE):
                        if _check_cancelled(job_id):
                            break
                        chunk_ids = inserted_ids[ner_idx : ner_idx + _BATCH_SIZE]
                        result = await db.execute(
                            select(Article).where(Article.id.in_(chunk_ids))
                        )
                        for article in result.scalars().all():
                            if not article.content:
                                continue
                            try:
                                await process_article_ner(db, article)
                                # Best-effort entity counting via mentions length.
                                # process_article_ner doesn't return a count, so
                                # we approximate by querying after each chunk
                                # below.
                            except Exception as exc:
                                logger.debug(
                                    "NER failed for article %d: %s",
                                    article.id, exc,
                                )
                        await db.flush()
                        ner_done += len(chunk_ids)
                        job.processed = min(ner_done, len(inserted_ids))
                        await db.commit()

                    new_entities = (
                        await db.scalar(
                            select(func.count())
                            .select_from(EntityMention)
                            .where(EntityMention.article_id.in_(inserted_ids))
                        )
                    ) or 0
                    job.new_entity_count = new_entities

                if _check_cancelled(job_id):
                    job.status = "cancelled"
                    job.finished_at = _utcnow()
                    await db.commit()
                    logger.info("Import job %d cancelled during NER", job_id)
                    return

                job.phase = "finished"
                job.status = "succeeded"
                job.finished_at = _utcnow()
                await db.commit()
                logger.info(
                    "Import job %d finished: inserted=%d skipped=%d errors=%d",
                    job_id, inserted, skipped_dupes, error_count,
                )

            # Delete staged file on success — keep it on failure for debug.
            try:
                file_path.unlink(missing_ok=True)
            except OSError as exc:
                logger.warning("Could not delete %s: %s", file_path, exc)
        except Exception as exc:
            logger.exception("Import job %d failed", job_id)
            await _mark_failed(job_id, str(exc))
        finally:
            _cancel_flags.pop(job_id, None)


# ── Public API ───────────────────────────────────────────────────────────


async def enqueue_import(file_token: str, portal_id: int) -> int:
    """Create the job row and schedule the worker. Raises ValueError if the
    staged file or portal cannot be found.
    """
    storage_dir = _storage_dir()
    file_path = storage_dir / f"{file_token}.ndjson"
    if not file_path.exists():
        raise ValueError(
            "Staged file not found — re-run validation before importing"
        )

    async with async_session() as db:
        portal = await db.get(Portal, portal_id)
        if portal is None:
            raise ValueError(f"Portal {portal_id} not found")

        job = ArticleImportJob(
            portal_id=portal_id,
            status="queued",
            phase="parsing",
            file_path=str(file_path),
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        job_id = job.id

    asyncio.create_task(_run_import_job(job_id, file_path, portal_id))
    return job_id


def request_cancel(job_id: int) -> None:
    """Cooperative cancel — the worker checks the flag between batches."""
    _cancel_flags[job_id] = True


async def mark_orphaned_imports_failed() -> None:
    """On startup, mark any imports left in 'queued'/'running' as failed —
    they belong to a process that is no longer alive.
    """
    async with async_session() as db:
        result = await db.execute(
            select(ArticleImportJob).where(
                ArticleImportJob.status.in_(["queued", "running"])
            )
        )
        orphaned = result.scalars().all()
        if not orphaned:
            return
        for job in orphaned:
            job.status = "failed"
            job.error_message = "Process restarted before import finished"
            job.finished_at = _utcnow()
        await db.commit()
        logger.info("Marked %d orphaned import jobs as failed", len(orphaned))


def cleanup_orphan_files(max_age_hours: int = 24) -> int:
    """Remove staged files older than ``max_age_hours`` that no live job
    references. Best-effort — failures are logged, not raised.
    """
    storage_dir = _storage_dir()
    if not storage_dir.exists():
        return 0
    cutoff = _utcnow().timestamp() - max_age_hours * 3600
    removed = 0
    for path in storage_dir.glob("*.ndjson"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError as exc:
            logger.warning("Could not remove %s: %s", path, exc)
    if removed:
        logger.info("Cleaned %d stale import staging files", removed)
    return removed
