"""Tests for the curation apply worker.

Covers:
  - Applying a pattern rewrites matching articles' content
  - An audit row is written per (article, pattern) that actually changes content
  - The per-pattern `articles_cleaned` counter is updated
  - The CurationJob reaches status='complete' with correct counters
  - Bulk apply with two patterns attributes audit rows to the right pattern
  - Articles with no match are left untouched (no audit row)

The Postgres-only NER phase is stubbed out — this test exercises the cleaning
+ audit logic only.
"""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import (
    Article,
    Base,
    CurationApplication,
    CurationJob,
    JunkPattern,
)
from app.services import curation_jobs as curation_service
from tests.conftest import make_article, make_portal, _TESTABLE_TABLES


@pytest.fixture
async def engine_factory(monkeypatch):
    """Replace `async_session` inside the service with a fresh in-memory one.

    The worker creates its own session via `async_session`, so we must patch
    the symbol it imported from `app.database`.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(sync, tables=_TESTABLE_TABLES)
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setattr(curation_service, "async_session", factory)

    # NER requires Postgres-specific upserts/materialized views — stub it out.
    async def _noop_ner(db, changed_ids, on_progress=None):
        return 0

    monkeypatch.setattr(curation_service, "_run_ner_phase", _noop_ner)

    # Latest-version lookup uses Postgres DISTINCT ON; skip to keep tests
    # focused on the apply/audit flow.
    async def _noop_versions(db, pattern_ids):
        return {pid: None for pid in pattern_ids}

    monkeypatch.setattr(curation_service, "_latest_version_ids", _noop_versions)

    yield factory
    await engine.dispose()


async def _seed(factory, *, articles, patterns):
    """Seed test data. `patterns` may be a list of strings (defaults to
    'literal_remove') or a list of (text, action_type) tuples.
    """
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.flush()
        article_rows: list[Article] = []
        for spec in articles:
            art = make_article(
                portal.id,
                url=spec["url"],
                content=spec.get("content"),
                raw_content=spec.get("raw_content"),
                title=spec.get("title", "Test"),
            )
            db.add(art)
            article_rows.append(art)
        pattern_rows: list[JunkPattern] = []
        for entry in patterns:
            if isinstance(entry, tuple):
                text, action_type = entry
            else:
                text, action_type = entry, "literal_remove"
            p = JunkPattern(pattern=text, action_type=action_type)
            db.add(p)
            pattern_rows.append(p)
        await db.commit()
        return (
            [a.id for a in article_rows],
            [p.id for p in pattern_rows],
        )


class TestCurationApplyShould:

    async def test_should_rewrite_content_and_write_audit_row(self, engine_factory):
        article_ids, pattern_ids = await _seed(
            engine_factory,
            articles=[
                {
                    "url": "https://x.hr/a1",
                    "raw_content": "real news body.\noglas\nmore text.",
                    "content": "real news body.\noglas\nmore text.",
                }
            ],
            patterns=["oglas"],
        )

        job_id = await curation_service.enqueue_apply(pattern_ids)
        # enqueue_apply spawns a task; await it via the task group.
        # Give the event loop a chance to run the worker to completion.
        import asyncio
        await asyncio.sleep(0)
        # The worker is a task; drain it by waiting for pending tasks.
        pending = [
            t
            for t in asyncio.all_tasks()
            if t is not asyncio.current_task() and not t.done()
        ]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        async with engine_factory() as db:
            article = await db.get(Article, article_ids[0])
            assert "oglas" not in (article.content or "")
            assert "real news body." in article.content

            apps = (
                await db.execute(
                    select(CurationApplication).where(
                        CurationApplication.article_id == article_ids[0]
                    )
                )
            ).scalars().all()
            assert len(apps) == 1
            assert apps[0].pattern_id == pattern_ids[0]
            assert "oglas" in apps[0].content_before
            assert "oglas" not in apps[0].content_after
            assert apps[0].bytes_removed > 0

            job = await db.get(CurationJob, job_id)
            assert job.status == "complete"
            assert job.changed_article_count == 1

            jp = await db.get(JunkPattern, pattern_ids[0])
            assert jp.articles_cleaned == 1
            assert jp.last_applied_at is not None

    async def test_should_skip_articles_without_match(self, engine_factory):
        article_ids, pattern_ids = await _seed(
            engine_factory,
            articles=[
                {
                    "url": "https://x.hr/no-match",
                    "raw_content": "Nothing to strip here.",
                    "content": "Nothing to strip here.",
                }
            ],
            patterns=["totally absent string"],
        )

        await curation_service.enqueue_apply(pattern_ids)
        import asyncio
        await asyncio.sleep(0)
        pending = [
            t
            for t in asyncio.all_tasks()
            if t is not asyncio.current_task() and not t.done()
        ]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        async with engine_factory() as db:
            article = await db.get(Article, article_ids[0])
            assert article.content == "Nothing to strip here."

            apps = (
                await db.execute(select(CurationApplication))
            ).scalars().all()
            assert apps == []

    async def test_should_attribute_bulk_apply_to_responsible_pattern(
        self, engine_factory
    ):
        article_ids, pattern_ids = await _seed(
            engine_factory,
            articles=[
                {
                    "url": "https://x.hr/both",
                    "raw_content": "start. promo-a body text. promo-b end.",
                    "content": "start. promo-a body text. promo-b end.",
                },
                {
                    "url": "https://x.hr/only-a",
                    "raw_content": "intro promo-a middle.",
                    "content": "intro promo-a middle.",
                },
            ],
            patterns=["promo-a", "promo-b"],
        )

        await curation_service.enqueue_apply(pattern_ids, kind="bulk_apply")
        import asyncio
        await asyncio.sleep(0)
        pending = [
            t
            for t in asyncio.all_tasks()
            if t is not asyncio.current_task() and not t.done()
        ]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        async with engine_factory() as db:
            apps_first = (
                await db.execute(
                    select(CurationApplication)
                    .where(CurationApplication.article_id == article_ids[0])
                )
            ).scalars().all()
            # The article contained both patterns → two audit rows, one per pattern.
            assert {a.pattern_id for a in apps_first} == set(pattern_ids)

            apps_second = (
                await db.execute(
                    select(CurationApplication)
                    .where(CurationApplication.article_id == article_ids[1])
                )
            ).scalars().all()
            # Only PromoA matched → exactly one audit row attributed to it.
            assert len(apps_second) == 1
            assert apps_second[0].pattern_id == pattern_ids[0]

    async def test_should_cut_tail_for_cut_from_marker_pattern(
        self, engine_factory
    ):
        """A `cut_from_marker` pattern removes the marker line and everything
        after it, capturing the entire tail in the audit row."""
        article_ids, pattern_ids = await _seed(
            engine_factory,
            articles=[
                {
                    "url": "https://x.hr/with-tail",
                    "raw_content": "body text\nNajčitanije\nrec1\nrec2",
                    "content": "body text\nNajčitanije\nrec1\nrec2",
                }
            ],
            patterns=[("Najčitanije", "cut_from_marker")],
        )

        await curation_service.enqueue_apply(pattern_ids)
        import asyncio
        await asyncio.sleep(0)
        pending = [
            t
            for t in asyncio.all_tasks()
            if t is not asyncio.current_task() and not t.done()
        ]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        async with engine_factory() as db:
            article = await db.get(Article, article_ids[0])
            assert article.content == "body text"

            apps = (
                await db.execute(
                    select(CurationApplication).where(
                        CurationApplication.article_id == article_ids[0]
                    )
                )
            ).scalars().all()
            assert len(apps) == 1
            audit = apps[0]
            assert audit.pattern_id == pattern_ids[0]
            assert audit.content_before == "body text\nNajčitanije\nrec1\nrec2"
            assert audit.content_after == "body text"
            # Tail removal must reclaim more than just the marker text.
            assert audit.bytes_removed >= len("\nNajčitanije\nrec1\nrec2")
