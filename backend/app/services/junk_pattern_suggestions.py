"""Background computation and storage of Discover-tab junk-pattern suggestions.

The line-split + per-portal sample queries are too slow to run on every
page load.  This service runs the same logic on a schedule (and on demand
via ``POST /api/junk-patterns/suggestions/refresh``), persists results to
the ``junk_pattern_suggestions`` table, and tracks freshness via
``AppSetting`` keys (``suggestions_computed_at``, ``suggestions_status``,
``suggestions_count``).
"""

import asyncio
import logging
from collections import Counter
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session
from app.models import JunkPattern, JunkPatternSuggestionRow
from app.runtime_settings import get_setting, set_setting
from app.schemas import JunkPatternSuggestion

logger = logging.getLogger("coonet.junk_pattern_suggestions")

# Marker vocabulary that signals "everything below is recommendation/footer".
# Mirrors the built-in tail-cut regexes in scraper/content_fetcher.py so the
# Discover ranker prefers the same kinds of lines the scraper already strips.
TAIL_MARKER_VOCAB = {
    "najčitanije",
    "najnovije",
    "izdvojeno",
    "možda će te zanimati",
    "pročitajte još",
    "još iz rubrike",
    "još iz kategorije",
    "ne propustite",
    "jeste li znali?",
    "jeste li znali",
    "tražimo sadržaj",
    "učitavanje komentara",
    "tri vijesti o kojima se priča",
}

TAIL_POSITION_THRESHOLD = 0.6  # avg position ≥ this → tail-marker candidate
AMBIGUOUS_LOW = 0.4
AMBIGUOUS_HIGH = 0.6
TAIL_PREVIEW_LINES = 5

DEFAULT_MIN_ARTICLES = 5
DEFAULT_LIMIT = 30

# AppSetting keys for status/freshness tracking.
KEY_COMPUTED_AT = "suggestions_computed_at"
KEY_STATUS = "suggestions_status"
KEY_COUNT = "suggestions_count"
KEY_LAST_ERROR = "suggestions_last_error"

STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_FAILED = "failed"

_recompute_lock = asyncio.Lock()


# ── Status helpers ───────────────────────────────────────────────────────


async def get_status(db: AsyncSession) -> dict[str, Any]:
    """Return current freshness/state for the suggestions cache."""
    computed_at = await get_setting(db, KEY_COMPUTED_AT)
    status = await get_setting(db, KEY_STATUS) or STATUS_IDLE
    count_raw = await get_setting(db, KEY_COUNT)
    last_error = await get_setting(db, KEY_LAST_ERROR)
    try:
        count = int(count_raw) if count_raw else 0
    except ValueError:
        count = 0
    return {
        "computed_at": computed_at or None,
        "status": status,
        "count": count,
        "last_error": last_error or None,
    }


# ── Compute (pure read) ──────────────────────────────────────────────────


async def _sample_tail_preview(
    db: AsyncSession, portal_id: int, marker: str
) -> list[str]:
    """Sample one matching article and return up to N lines after the marker."""
    sample = await db.execute(
        text(
            """
            SELECT a.content
            FROM articles a
            WHERE a.portal_id = :pid AND a.content ILIKE :pattern
            LIMIT 1
            """
        ),
        {"pid": portal_id, "pattern": f"%{marker}%"},
    )
    row = sample.first()
    if not row:
        return []
    content = row[0] or ""
    lines = [l.strip() for l in content.split("\n") if l.strip()]
    marker_lower = marker.lower()
    for i, ln in enumerate(lines):
        if ln.lower() == marker_lower:
            return lines[i + 1 : i + 1 + TAIL_PREVIEW_LINES]
    return []


async def compute_suggestions(
    db: AsyncSession,
    min_articles: int = DEFAULT_MIN_ARTICLES,
    limit: int = DEFAULT_LIMIT,
) -> list[JunkPatternSuggestion]:
    """Compute Discover-tab suggestions from current article content.

    Extracted from the original ``GET /junk-patterns/suggestions`` handler so
    the same logic can run from the scheduler and from on-demand refresh.
    """
    sql = text("""
        WITH split AS (
            SELECT
                a.id AS article_id,
                p.id AS portal_id,
                p.name AS portal_name,
                trim(line) AS line,
                ord AS line_index,
                COUNT(*) OVER (PARTITION BY a.id) AS total_lines
            FROM articles a
            JOIN portals p ON p.id = a.portal_id
            CROSS JOIN LATERAL
                regexp_split_to_table(a.content, E'\\n')
                WITH ORDINALITY AS t(line, ord)
            WHERE a.content IS NOT NULL
        )
        SELECT
            portal_id,
            portal_name,
            line,
            COUNT(DISTINCT article_id) AS article_count,
            AVG(line_index::float / NULLIF(total_lines, 0)) AS avg_position,
            SUM(CASE WHEN line_index::float / NULLIF(total_lines, 0) < 0.5
                     THEN 1 ELSE 0 END) AS first_half_count,
            COUNT(*) AS total_occurrences
        FROM split
        WHERE length(line) >= 10 AND length(line) <= 300
        GROUP BY portal_id, portal_name, line
        HAVING COUNT(DISTINCT article_id) >= :min_articles
        ORDER BY article_count DESC
        LIMIT 300
    """)
    rows = (await db.execute(sql, {"min_articles": min_articles})).fetchall()

    if not rows:
        return []

    existing_result = await db.execute(select(JunkPattern.pattern))
    existing = {p.lower() for p in existing_result.scalars().all()}

    portal_anchors: dict[tuple[int, str], list[Any]] = {}
    cut_candidates: dict[tuple[int, str], list[Any]] = {}

    for r in rows:
        line = (r.line or "").strip()
        if not line:
            continue
        line_lower = line.lower()
        if any(line_lower.find(p) != -1 or p.find(line_lower) != -1 for p in existing):
            continue
        key = (r.portal_id, r.portal_name)
        avg_pos = float(r.avg_position or 0.0)
        is_marker = line_lower in TAIL_MARKER_VOCAB
        if is_marker or avg_pos >= TAIL_POSITION_THRESHOLD:
            cut_candidates.setdefault(key, []).append(r)
        else:
            portal_anchors.setdefault(key, []).append((line, r.article_count))

    suggestions: list[JunkPatternSuggestion] = []

    # Tail markers → one cut_from_marker suggestion each, with sampled tail.
    for (portal_id, portal_name), candidates in cut_candidates.items():
        for r in candidates:
            line = r.line.strip()
            avg_pos = float(r.avg_position or 0.0)
            tail_preview = await _sample_tail_preview(db, portal_id, line)
            position_weight = max(0.0, avg_pos - 0.5)
            score = float(r.article_count) * (1.0 + position_weight * 2.0)
            mid_warning = (
                AMBIGUOUS_LOW <= avg_pos < AMBIGUOUS_HIGH
                and r.first_half_count > 0
            )
            suggestions.append(
                JunkPatternSuggestion(
                    portal_name=portal_name,
                    lines=[line],
                    article_count=r.article_count,
                    score=score,
                    avg_position=avg_pos,
                    suggested_action="cut_from_marker",
                    tail_preview=tail_preview,
                    mid_article_warning=mid_warning,
                )
            )

    # Literal-remove candidates: co-occurring adjacent lines bundled together.
    for (portal_id, portal_name), anchors in portal_anchors.items():
        anchor_set = {a.lower() for a, _ in anchors}
        anchor_counts = {a.lower(): c for a, c in anchors}
        anchor_avg_pos = {
            r.line.strip().lower(): float(r.avg_position or 0.0)
            for r in rows
            if r.portal_id == portal_id
        }

        top_anchor = anchors[0][0]
        sample_sql = text("""
            SELECT a.content
            FROM articles a
            WHERE a.portal_id = :pid
              AND a.content ILIKE :pattern
            LIMIT 15
        """)
        sample_rows = (await db.execute(
            sample_sql, {"pid": portal_id, "pattern": f"%{top_anchor}%"}
        )).fetchall()

        if not sample_rows:
            for anchor_text, count in anchors:
                suggestions.append(
                    JunkPatternSuggestion(
                        portal_name=portal_name,
                        lines=[anchor_text],
                        article_count=count,
                        score=float(count),
                        avg_position=anchor_avg_pos.get(anchor_text.lower(), 0.0),
                        suggested_action="literal_remove",
                    )
                )
            continue

        surrounding: Counter[str] = Counter()
        for (content,) in sample_rows:
            content_lines = [l.strip() for l in content.split("\n") if l.strip()]
            for idx, cl in enumerate(content_lines):
                if cl.lower() in anchor_set:
                    surrounding[cl] += 1
                    continue
                neighbors = content_lines[max(0, idx - 1):idx + 2]
                if any(n.lower() in anchor_set for n in neighbors):
                    surrounding[cl] += 1

        threshold = max(2, len(sample_rows) // 2)
        stable = {ln for ln, cnt in surrounding.items() if cnt >= threshold}
        stable |= {a for a, _ in anchors}

        first_lines = [l.strip() for l in sample_rows[0][0].split("\n") if l.strip()]
        chunks: list[list[str]] = []
        current_chunk: list[str] = []
        for fl in first_lines:
            if fl in stable:
                current_chunk.append(fl)
            else:
                if current_chunk:
                    chunks.append(current_chunk)
                    current_chunk = []
        if current_chunk:
            chunks.append(current_chunk)

        used_anchors: set[str] = set()
        for chunk in chunks:
            chunk_anchors = [l for l in chunk if l.lower() in anchor_set]
            if not chunk_anchors:
                continue
            best_count = max(anchor_counts.get(l.lower(), 0) for l in chunk_anchors)
            chunk_avg_pos = max(
                (anchor_avg_pos.get(l.lower(), 0.0) for l in chunk_anchors),
                default=0.0,
            )
            score = float(len(chunk) * best_count)
            suggestions.append(
                JunkPatternSuggestion(
                    portal_name=portal_name,
                    lines=chunk,
                    article_count=best_count,
                    score=score,
                    avg_position=chunk_avg_pos,
                    suggested_action="literal_remove",
                )
            )
            for a in chunk_anchors:
                used_anchors.add(a.lower())

        for anchor_text, count in anchors:
            if anchor_text.lower() not in used_anchors:
                suggestions.append(
                    JunkPatternSuggestion(
                        portal_name=portal_name,
                        lines=[anchor_text],
                        article_count=count,
                        score=float(count),
                        avg_position=anchor_avg_pos.get(anchor_text.lower(), 0.0),
                        suggested_action="literal_remove",
                    )
                )

    suggestions.sort(key=lambda s: s.score, reverse=True)
    return suggestions[:limit]


# ── Recompute & persist ──────────────────────────────────────────────────


async def _replace_rows(
    db: AsyncSession, suggestions: list[JunkPatternSuggestion]
) -> None:
    """Atomically swap the cached suggestion rows for the given list."""
    await db.execute(delete(JunkPatternSuggestionRow))
    for rank, s in enumerate(suggestions):
        db.add(
            JunkPatternSuggestionRow(
                portal_name=s.portal_name,
                lines=list(s.lines),
                article_count=s.article_count,
                score=s.score,
                avg_position=s.avg_position,
                suggested_action=s.suggested_action,
                tail_preview=list(s.tail_preview or []),
                mid_article_warning=bool(s.mid_article_warning),
                rank=rank,
            )
        )
    await db.flush()


async def recompute_and_store(
    min_articles: int = DEFAULT_MIN_ARTICLES,
    limit: int = DEFAULT_LIMIT,
) -> int:
    """Run ``compute_suggestions`` and persist the result.

    Acquires an internal lock so concurrent triggers (cron + manual refresh)
    don't double-run.  Returns the number of suggestions stored.  Status
    transitions: idle → running → idle (or failed).
    """
    if _recompute_lock.locked():
        logger.info("Suggestions recompute skipped — another run in progress")
        return -1

    async with _recompute_lock:
        async with async_session() as db:
            await set_setting(db, KEY_STATUS, STATUS_RUNNING)
            await set_setting(db, KEY_LAST_ERROR, "")
            await db.commit()

        started = datetime.now(timezone.utc)
        logger.info("Recomputing junk-pattern suggestions...")
        try:
            async with async_session() as db:
                suggestions = await compute_suggestions(
                    db, min_articles=min_articles, limit=limit
                )
                await _replace_rows(db, suggestions)
                await set_setting(
                    db,
                    KEY_COMPUTED_AT,
                    datetime.now(timezone.utc).isoformat(),
                )
                await set_setting(db, KEY_COUNT, str(len(suggestions)))
                await set_setting(db, KEY_STATUS, STATUS_IDLE)
                await db.commit()
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            logger.info(
                "Stored %d suggestions in %.1fs", len(suggestions), elapsed
            )
            return len(suggestions)
        except Exception as exc:
            logger.exception("Suggestions recompute failed: %s", exc)
            async with async_session() as db:
                await set_setting(db, KEY_STATUS, STATUS_FAILED)
                await set_setting(db, KEY_LAST_ERROR, str(exc)[:500])
                await db.commit()
            raise


def trigger_recompute_background(
    min_articles: int = DEFAULT_MIN_ARTICLES,
    limit: int = DEFAULT_LIMIT,
) -> bool:
    """Kick off a recompute as a background task. Returns False if already running."""
    if _recompute_lock.locked():
        return False
    asyncio.create_task(recompute_and_store(min_articles=min_articles, limit=limit))
    return True


# ── Read (for the API endpoint) ──────────────────────────────────────────


async def list_cached_suggestions(
    db: AsyncSession,
) -> list[JunkPatternSuggestion]:
    """Read all cached suggestions ordered by their stored rank."""
    rows = (
        await db.execute(
            select(JunkPatternSuggestionRow).order_by(JunkPatternSuggestionRow.rank)
        )
    ).scalars().all()
    return [
        JunkPatternSuggestion(
            portal_name=r.portal_name,
            lines=list(r.lines or []),
            article_count=r.article_count,
            score=r.score,
            avg_position=r.avg_position,
            suggested_action=r.suggested_action,
            tail_preview=list(r.tail_preview or []),
            mid_article_warning=bool(r.mid_article_warning),
        )
        for r in rows
    ]
