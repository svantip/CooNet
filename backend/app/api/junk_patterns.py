"""API router for user-defined junk patterns.

Job orchestration (apply/restore/cancel) lives in
`app.services.curation_jobs`; this module is now a thin HTTP layer plus the
read-side helpers (list, bulk create, per-pattern preview, suggestions, audit
trail) and the PATCH endpoint that writes pattern version history.
"""

import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import (
    Article,
    CurationApplication,
    JunkPattern,
    JunkPatternVersion,
    Portal,
)
from app.schemas import (
    BulkApplyRequest,
    CurationApplicationList,
    CurationApplicationOut,
    CurationJobAck,
    JunkPatternBulkCreate,
    JunkPatternBulkResult,
    JunkPatternBulkResultItem,
    JunkPatternCreate,
    JunkPatternOut,
    JunkPatternPreview,
    JunkPatternPreviewItem,
    JunkPatternSuggestionsResponse,
    JunkPatternUpdate,
)
from app.services import curation_jobs as curation_service
from app.services import junk_pattern_suggestions as suggestions_service

router = APIRouter()
logger = logging.getLogger("coonet.junk_patterns")

_PREVIEW_SNIPPET_CONTEXT = 80  # chars of context on each side of match


# ── Helpers ──────────────────────────────────────────────────────────────


_TAIL_SNIPPET_MAX = 600  # cap shaded tail preview length


def _build_snippet(
    content: str, pattern: str, action_type: str = "literal_remove"
) -> str:
    """Extract a snippet around the first occurrence of pattern.

    For ``literal_remove`` the matched region is wrapped in
    ``<<MATCH>>...<</MATCH>>``.  For ``cut_from_marker`` the marker is wrapped
    in ``<<MATCH>>...<</MATCH>>`` and the trailing content (capped at
    ``_TAIL_SNIPPET_MAX`` chars) is wrapped in ``<<TAIL>>...<</TAIL>>`` so the
    UI can render it shaded/struck-through to show what would be cut.
    """
    lower_content = content.lower()
    lower_pattern = pattern.lower()
    idx = lower_content.find(lower_pattern)
    if idx == -1:
        return content[:200]

    if action_type == "cut_from_marker":
        start = max(0, idx - _PREVIEW_SNIPPET_CONTEXT)
        match_end = idx + len(pattern)
        tail_end = min(len(content), match_end + _TAIL_SNIPPET_MAX)
        return (
            content[start:idx]
            + "<<MATCH>>"
            + content[idx:match_end]
            + "<</MATCH>>"
            + "<<TAIL>>"
            + content[match_end:tail_end]
            + "<</TAIL>>"
        )

    start = max(0, idx - _PREVIEW_SNIPPET_CONTEXT)
    end = min(len(content), idx + len(pattern) + _PREVIEW_SNIPPET_CONTEXT)
    snippet = content[start:end]
    rel = idx - start
    return (
        snippet[:rel]
        + "<<MATCH>>"
        + snippet[rel : rel + len(pattern)]
        + "<</MATCH>>"
        + snippet[rel + len(pattern) :]
    )


async def _record_version(
    db: AsyncSession,
    pattern_id: int,
    pattern: str,
    description: str | None,
    action_type: str,
) -> JunkPatternVersion:
    """Append a new version row for a pattern and return it."""
    version = JunkPatternVersion(
        pattern_id=pattern_id,
        pattern=pattern,
        description=description,
        action_type=action_type,
    )
    db.add(version)
    await db.flush()
    return version


# ── Endpoints: CRUD ──────────────────────────────────────────────────────


@router.get("", response_model=list[JunkPatternOut])
async def list_patterns(
    search: str | None = Query(None),
    sort: Literal["created", "pattern", "articles_cleaned"] = Query("created"),
    direction: Literal["asc", "desc"] = Query("desc"),
    db: AsyncSession = Depends(get_db),
):
    """Return junk patterns with optional search and sort."""
    q = select(JunkPattern)
    if search:
        term = f"%{search}%"
        q = q.where(
            or_(
                JunkPattern.pattern.ilike(term),
                JunkPattern.description.ilike(term),
            )
        )

    col = {
        "created": JunkPattern.created_at,
        "pattern": JunkPattern.pattern,
        "articles_cleaned": JunkPattern.articles_cleaned,
    }[sort]
    q = q.order_by(asc(col) if direction == "asc" else desc(col))

    result = await db.execute(q)
    return result.scalars().all()


@router.post("", response_model=JunkPatternOut, status_code=201)
async def create_pattern(
    body: JunkPatternCreate,
    db: AsyncSession = Depends(get_db),
):
    """Save a new junk pattern. Does NOT trigger reprocessing — use /{id}/apply for that."""
    pattern = body.pattern.strip()
    if len(pattern) < 2:
        raise HTTPException(422, "Pattern must be at least 2 characters")

    try:
        re.compile(pattern)
    except re.error as exc:
        raise HTTPException(422, f"Invalid pattern syntax: {exc}") from exc

    existing = await db.scalar(select(JunkPattern).where(JunkPattern.pattern == pattern))
    if existing:
        raise HTTPException(409, "Pattern already exists")

    jp = JunkPattern(
        pattern=pattern,
        description=body.description,
        action_type=body.action_type,
    )
    db.add(jp)
    await db.flush()
    await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
    await db.commit()
    await db.refresh(jp)
    return jp


@router.post("/bulk", response_model=JunkPatternBulkResult, status_code=201)
async def create_patterns_bulk(
    body: JunkPatternBulkCreate,
    db: AsyncSession = Depends(get_db),
):
    """Save multiple junk patterns at once, skipping duplicates and invalid lines."""
    created: list[JunkPattern] = []
    skipped: list[JunkPatternBulkResultItem] = []

    seen: set[str] = set()
    unique_lines: list[str] = []
    for raw_line in body.patterns:
        stripped = raw_line.strip()
        if not stripped:
            continue
        key = stripped.lower()
        if key in seen:
            continue
        seen.add(key)
        unique_lines.append(stripped)

    valid_lines: list[str] = []
    for line in unique_lines:
        if len(line) < 2:
            skipped.append(JunkPatternBulkResultItem(pattern=line, status="too_short"))
        else:
            valid_lines.append(line)

    if valid_lines:
        lower_candidates = [l.lower() for l in valid_lines]
        existing_result = await db.execute(
            select(func.lower(JunkPattern.pattern)).where(
                func.lower(JunkPattern.pattern).in_(lower_candidates)
            )
        )
        existing_lower = set(existing_result.scalars().all())
    else:
        existing_lower = set()

    for line in valid_lines:
        if line.lower() in existing_lower:
            skipped.append(JunkPatternBulkResultItem(pattern=line, status="duplicate"))
        else:
            jp = JunkPattern(
                pattern=line,
                description=body.description,
                action_type=body.action_type,
            )
            db.add(jp)
            created.append(jp)

    if created:
        await db.flush()
        for jp in created:
            await _record_version(
                db, jp.id, jp.pattern, jp.description, jp.action_type
            )
        await db.commit()
        for jp in created:
            await db.refresh(jp)

    return JunkPatternBulkResult(
        created=[JunkPatternOut.model_validate(jp) for jp in created],
        skipped=skipped,
        total_created=len(created),
        total_skipped=len(skipped),
    )


@router.patch("/{pattern_id}", response_model=JunkPatternOut)
async def update_pattern(
    pattern_id: int,
    body: JunkPatternUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Edit a pattern's text or description. Writes a new version row for audit."""
    jp = await db.get(JunkPattern, pattern_id)
    if not jp:
        raise HTTPException(404, "Pattern not found")

    if body.pattern is not None:
        new_pattern = body.pattern.strip()
        if len(new_pattern) < 2:
            raise HTTPException(422, "Pattern must be at least 2 characters")
        try:
            re.compile(new_pattern)
        except re.error as exc:
            raise HTTPException(422, f"Invalid pattern syntax: {exc}") from exc
        if new_pattern != jp.pattern:
            clash = await db.scalar(
                select(JunkPattern).where(
                    JunkPattern.pattern == new_pattern,
                    JunkPattern.id != pattern_id,
                )
            )
            if clash:
                raise HTTPException(409, "Another pattern with that text already exists")
            jp.pattern = new_pattern

    if body.description is not None:
        jp.description = body.description

    if body.action_type is not None:
        jp.action_type = body.action_type

    await db.flush()
    await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
    await db.commit()
    await db.refresh(jp)
    return jp


@router.delete("/{pattern_id}", response_model=CurationJobAck)
async def delete_pattern(
    pattern_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Delete a junk pattern.

    If no articles were ever affected (no audit trail), the pattern is removed
    immediately and ``job_id`` is returned as ``null``.  Otherwise a restore
    job is queued to revert affected articles before the pattern is dropped.
    """
    jp = await db.get(JunkPattern, pattern_id)
    if not jp:
        raise HTTPException(404, "Pattern not found")

    app_count = await db.scalar(
        select(func.count())
        .select_from(CurationApplication)
        .where(CurationApplication.pattern_id == pattern_id)
    )

    if app_count == 0:
        await db.delete(jp)
        await db.commit()
        return CurationJobAck(job_id=None)

    job_id = await curation_service.enqueue_restore(
        pattern_id, delete_pattern_when_done=True
    )
    return CurationJobAck(job_id=job_id)


# ── Endpoints: apply ─────────────────────────────────────────────────────


@router.post("/{pattern_id}/apply", response_model=CurationJobAck, status_code=202)
async def reapply_pattern(
    pattern_id: int,
    mode: Literal["apply", "restore"] = Query("apply"),
    db: AsyncSession = Depends(get_db),
):
    """Queue an apply or restore job for a single pattern."""
    jp = await db.get(JunkPattern, pattern_id)
    if not jp:
        raise HTTPException(404, "Pattern not found")

    if mode == "restore":
        job_id = await curation_service.enqueue_restore(
            pattern_id, delete_pattern_when_done=False
        )
    else:
        job_id = await curation_service.enqueue_apply([pattern_id])
    return CurationJobAck(job_id=job_id)


@router.post("/apply-bulk", response_model=CurationJobAck, status_code=202)
async def apply_patterns_bulk(
    body: BulkApplyRequest,
    db: AsyncSession = Depends(get_db),
):
    """Queue one job that applies several patterns together — single cleaning
    + NER pass instead of N independent jobs."""
    if not body.pattern_ids:
        raise HTTPException(422, "pattern_ids must be non-empty")

    result = await db.execute(
        select(JunkPattern.id).where(JunkPattern.id.in_(body.pattern_ids))
    )
    found = set(result.scalars().all())
    missing = [pid for pid in body.pattern_ids if pid not in found]
    if missing:
        raise HTTPException(404, f"Patterns not found: {missing}")

    job_id = await curation_service.enqueue_apply(
        list(body.pattern_ids), kind="bulk_apply"
    )
    return CurationJobAck(job_id=job_id)


# ── Endpoints: previews ──────────────────────────────────────────────────


@router.get("/preview", response_model=JunkPatternPreview)
async def preview_by_text(
    pattern: str = Query(..., min_length=2),
    action_type: Literal["literal_remove", "cut_from_marker"] = Query(
        "literal_remove"
    ),
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Preview articles matching an arbitrary pattern string (for live-as-you-type)."""
    sql_pat = f"%{pattern}%"

    total = (
        await db.scalar(
            select(func.count())
            .select_from(Article)
            .where(Article.content.ilike(sql_pat))
        )
    ) or 0

    rows = await db.execute(
        select(Article, Portal.name.label("portal_name"))
        .join(Portal, Article.portal_id == Portal.id)
        .where(Article.content.ilike(sql_pat))
        .order_by(Article.published.desc().nulls_last())
        .offset(offset)
        .limit(limit)
    )

    items = [
        JunkPatternPreviewItem(
            id=article.id,
            title=article.title,
            url=article.url,
            portal_name=portal_name,
            published=article.published,
            snippet=_build_snippet(article.content or "", pattern, action_type),
        )
        for article, portal_name in rows
    ]

    return JunkPatternPreview(total=total, items=items)


@router.get("/{pattern_id}/preview", response_model=JunkPatternPreview)
async def preview_pattern(
    pattern_id: int,
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Return articles currently containing a saved pattern, with highlighted snippets."""
    jp = await db.get(JunkPattern, pattern_id)
    if not jp:
        raise HTTPException(404, "Pattern not found")

    sql_pat = f"%{jp.pattern}%"

    total = (
        await db.scalar(
            select(func.count())
            .select_from(Article)
            .where(Article.content.ilike(sql_pat))
        )
    ) or 0

    rows = await db.execute(
        select(Article, Portal.name.label("portal_name"))
        .join(Portal, Article.portal_id == Portal.id)
        .where(Article.content.ilike(sql_pat))
        .order_by(Article.published.desc().nulls_last())
        .offset(offset)
        .limit(limit)
    )

    items = [
        JunkPatternPreviewItem(
            id=article.id,
            title=article.title,
            url=article.url,
            portal_name=portal_name,
            published=article.published,
            snippet=_build_snippet(
                article.content or "", jp.pattern, jp.action_type
            ),
        )
        for article, portal_name in rows
    ]

    return JunkPatternPreview(total=total, items=items)


# ── Endpoints: audit trail ───────────────────────────────────────────────


@router.get(
    "/{pattern_id}/applications", response_model=CurationApplicationList
)
async def list_pattern_applications(
    pattern_id: int,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Audit trail: which articles this pattern removed text from, newest first."""
    jp = await db.get(JunkPattern, pattern_id)
    if not jp:
        raise HTTPException(404, "Pattern not found")

    total = (
        await db.scalar(
            select(func.count())
            .select_from(CurationApplication)
            .where(CurationApplication.pattern_id == pattern_id)
        )
    ) or 0

    rows = await db.execute(
        select(
            CurationApplication,
            Article.title,
            Article.url,
            Portal.name.label("portal_name"),
            JunkPatternVersion.pattern.label("version_text"),
            JunkPatternVersion.action_type.label("version_action_type"),
        )
        .join(Article, CurationApplication.article_id == Article.id)
        .join(Portal, Article.portal_id == Portal.id)
        .outerjoin(
            JunkPatternVersion,
            CurationApplication.pattern_version_id == JunkPatternVersion.id,
        )
        .where(CurationApplication.pattern_id == pattern_id)
        .order_by(CurationApplication.created_at.desc())
        .offset(offset)
        .limit(limit)
    )

    items: list[CurationApplicationOut] = []
    for row in rows:
        app = row[0]
        items.append(
            CurationApplicationOut(
                id=app.id,
                job_id=app.job_id,
                article_id=app.article_id,
                article_title=row.title,
                article_url=row.url,
                portal_name=row.portal_name,
                pattern_id=app.pattern_id,
                pattern_version_id=app.pattern_version_id,
                pattern_text_at_apply=row.version_text,
                action_type_at_apply=row.version_action_type,
                content_before=app.content_before,
                content_after=app.content_after,
                bytes_removed=app.bytes_removed,
                created_at=app.created_at,
            )
        )

    return CurationApplicationList(items=items, total=total)


@router.post("/applications/{application_id}/revert", status_code=200)
async def revert_application(
    application_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Revert a single audit row — undoes this pattern's change on one article."""
    try:
        app = await curation_service.revert_single_application(db, application_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if app is None:
        raise HTTPException(404, "Application not found")
    return {"application_id": application_id, "article_id": app.article_id}


# ── Endpoints: suggestions ───────────────────────────────────────────────


@router.get("/suggestions", response_model=JunkPatternSuggestionsResponse)
async def get_suggestions(
    db: AsyncSession = Depends(get_db),
) -> JunkPatternSuggestionsResponse:
    """Return cached Discover-tab suggestions plus freshness metadata.

    Suggestions are precomputed by ``services.junk_pattern_suggestions``
    (scheduled job + on-demand refresh).  This endpoint is now a fast read
    against the ``junk_pattern_suggestions`` table — empty until the first
    recompute completes.
    """
    suggestions = await suggestions_service.list_cached_suggestions(db)
    status_info = await suggestions_service.get_status(db)
    return JunkPatternSuggestionsResponse(
        suggestions=suggestions,
        computed_at=status_info["computed_at"],
        status=status_info["status"],
        count=status_info["count"],
        last_error=status_info["last_error"],
    )


@router.post("/suggestions/refresh", status_code=202)
async def refresh_suggestions() -> dict[str, str]:
    """Kick off a recompute in the background. 409 if one is already running."""
    started = suggestions_service.trigger_recompute_background()
    if not started:
        raise HTTPException(
            status_code=409, detail="A suggestions recompute is already running"
        )
    return {"status": suggestions_service.STATUS_RUNNING}
