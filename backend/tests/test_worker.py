"""Tests for the scrape orchestrator — the most critical backend module.

The worker is responsible for:
  - Deduplication: never insert the same article URL twice
  - Error isolation: one portal failing must not block others
  - NER resilience: NER failures must not prevent articles from being saved
  - Run status: correctly summarize the outcome of a scrape cycle
  - Timestamp tracking: advance last_scraped to avoid re-processing old articles

Each of these guarantees is tested independently below.
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import select

from app.models import Portal, Article, ScrapeRun, ScrapeRunPortal
from app.scraper.worker import (
    _deduplicate_articles,
    _determine_run_status,
    _update_last_scraped,
    _get_active_portals,
    _store_articles_with_ner,
    run_scrape,
)
from tests.conftest import make_portal, make_article


# ═══════════════════════════════════════════════════════════════════════
# Deduplication — the #1 data integrity guarantee
# ═══════════════════════════════════════════════════════════════════════


class TestDeduplicationShould:

    async def test_should_not_insert_articles_that_already_exist(self, db):
        """Core invariant: an article URL must never appear twice in the DB."""
        portal = make_portal()
        db.add(portal)
        await db.flush()

        existing = make_article(portal.id, url="https://news.hr/existing-article")
        db.add(existing)
        await db.flush()

        feed_articles = [
            {"url": "https://news.hr/existing-article", "title": "Duplicate"},
            {"url": "https://news.hr/brand-new-article", "title": "New"},
        ]

        result = await _deduplicate_articles(db, feed_articles)

        assert len(result) == 1
        assert result[0]["url"] == "https://news.hr/brand-new-article"

    async def test_should_keep_all_articles_when_none_exist_in_db(self, db):
        feed_articles = [
            {"url": "https://news.hr/a1", "title": "First"},
            {"url": "https://news.hr/a2", "title": "Second"},
        ]

        result = await _deduplicate_articles(db, feed_articles)
        assert len(result) == 2

    async def test_should_return_empty_when_all_articles_are_duplicates(self, db):
        portal = make_portal()
        db.add(portal)
        await db.flush()

        for url in ["https://news.hr/a1", "https://news.hr/a2"]:
            db.add(make_article(portal.id, url=url))
        await db.flush()

        feed_articles = [
            {"url": "https://news.hr/a1", "title": "Dup 1"},
            {"url": "https://news.hr/a2", "title": "Dup 2"},
        ]

        result = await _deduplicate_articles(db, feed_articles)
        assert result == []

    async def test_should_return_empty_for_empty_feed(self, db):
        result = await _deduplicate_articles(db, [])
        assert result == []


# ═══════════════════════════════════════════════════════════════════════
# Run status determination — correct status reporting to UI & notifier
# ═══════════════════════════════════════════════════════════════════════


class TestRunStatusShould:

    def test_should_report_success_when_no_errors(self):
        assert _determine_run_status(total_portals=5, total_errors=0) == "success"

    def test_should_report_partial_when_some_portals_fail(self):
        assert _determine_run_status(total_portals=5, total_errors=2) == "partial"

    def test_should_report_failed_when_all_portals_fail(self):
        assert _determine_run_status(total_portals=5, total_errors=5) == "failed"

    def test_should_report_failed_when_errors_exceed_portals(self):
        """Edge case: should never happen, but must not crash."""
        assert _determine_run_status(total_portals=3, total_errors=5) == "failed"

    def test_should_report_failed_for_single_portal_that_fails(self):
        assert _determine_run_status(total_portals=1, total_errors=1) == "failed"

    def test_should_report_success_for_single_portal_that_succeeds(self):
        assert _determine_run_status(total_portals=1, total_errors=0) == "success"


# ═══════════════════════════════════════════════════════════════════════
# Timestamp tracking — prevents re-scraping already-seen articles
# ═══════════════════════════════════════════════════════════════════════


class TestLastScrapedShould:

    def test_should_advance_to_newest_article_date(self):
        portal = make_portal()
        old = datetime(2024, 1, 1, tzinfo=timezone.utc)
        new = datetime(2024, 1, 15, tzinfo=timezone.utc)

        articles = [
            {"published": old, "url": "https://news.hr/old"},
            {"published": new, "url": "https://news.hr/new"},
        ]

        _update_last_scraped(portal, articles)
        assert portal.last_scraped == new

    def test_should_not_update_when_no_articles(self):
        portal = make_portal(last_scraped=datetime(2024, 1, 1, tzinfo=timezone.utc))
        _update_last_scraped(portal, [])
        assert portal.last_scraped == datetime(2024, 1, 1, tzinfo=timezone.utc)

    def test_should_not_update_when_articles_have_no_published_date(self):
        portal = make_portal()
        articles = [
            {"published": None, "url": "https://news.hr/no-date"},
        ]
        _update_last_scraped(portal, articles)
        assert portal.last_scraped is None


# ═══════════════════════════════════════════════════════════════════════
# Active portal loading
# ═══════════════════════════════════════════════════════════════════════


class TestGetActivePortalsShould:

    async def test_should_return_only_active_portals(self, db):
        db.add(make_portal(name="active", is_active=True))
        db.add(make_portal(name="inactive", is_active=False))
        await db.flush()

        portals = await _get_active_portals(db)
        assert len(portals) == 1
        assert portals[0].name == "active"

    async def test_should_filter_by_name_when_specified(self, db):
        db.add(make_portal(name="portal-a", is_active=True))
        db.add(make_portal(name="portal-b", is_active=True))
        await db.flush()

        portals = await _get_active_portals(db, portal_name="portal-a")
        assert len(portals) == 1
        assert portals[0].name == "portal-a"

    async def test_should_raise_when_no_portals_found(self, db):
        with pytest.raises(ValueError, match="No active portals found"):
            await _get_active_portals(db)

    async def test_should_raise_with_filter_hint_when_name_not_found(self, db):
        db.add(make_portal(name="other", is_active=True))
        await db.flush()

        with pytest.raises(ValueError, match="matching 'nonexistent'"):
            await _get_active_portals(db, portal_name="nonexistent")


# ═══════════════════════════════════════════════════════════════════════
# NER resilience — NER failure must never block article persistence
# ═══════════════════════════════════════════════════════════════════════


class TestNerResilienceShould:

    async def test_should_save_articles_even_when_ner_fails(self, db):
        """Articles are the primary data; NER is an enrichment that may fail."""
        portal = make_portal()
        db.add(portal)
        await db.flush()

        articles = [
            {
                "title": "Article With NER Failure",
                "url": "https://news.hr/ner-fail",
                "published": datetime.now(timezone.utc),
                "category": "Test",
                "summary": "Test summary",
            }
        ]
        content_map = {"https://news.hr/ner-fail": "Content that triggers NER"}
        raw_map = {
            "https://news.hr/ner-fail": (
                "Raw content that triggers NER",
                "Content that triggers NER",
            )
        }

        import logging
        portal_logger = logging.getLogger("test.ner_resilience")

        with patch(
            "app.scraper.worker.process_article_ner",
            new_callable=AsyncMock,
            side_effect=RuntimeError("spaCy model not loaded"),
        ):
            await _store_articles_with_ner(
                db, portal, articles, content_map, raw_map, portal_logger
            )
            await db.flush()

        result = await db.execute(select(Article))
        saved = list(result.scalars().all())
        assert len(saved) == 1
        assert saved[0].title == "Article With NER Failure"

    async def test_should_still_run_ner_for_subsequent_articles_after_failure(self, db):
        """One article's NER failure must not skip NER for the rest."""
        portal = make_portal()
        db.add(portal)
        await db.flush()

        articles = [
            {"title": "Fails NER", "url": "https://news.hr/fail", "published": None, "category": "", "summary": ""},
            {"title": "Succeeds NER", "url": "https://news.hr/ok", "published": None, "category": "", "summary": ""},
        ]
        content_map = {
            "https://news.hr/fail": "content a",
            "https://news.hr/ok": "content b",
        }
        raw_map = {
            "https://news.hr/fail": ("raw a", "content a"),
            "https://news.hr/ok": ("raw b", "content b"),
        }

        ner_mock = AsyncMock(side_effect=[RuntimeError("boom"), None])
        import logging
        portal_logger = logging.getLogger("test.ner_multi")

        with patch("app.scraper.worker.process_article_ner", ner_mock):
            await _store_articles_with_ner(
                db, portal, articles, content_map, raw_map, portal_logger
            )

        assert ner_mock.call_count == 2


# ═══════════════════════════════════════════════════════════════════════
# Full scrape integration — error isolation across portals
# ═══════════════════════════════════════════════════════════════════════


def _patch_worker_network(monkeypatch, fetch_side_effect=None):
    """Patch all network calls out of the worker for integration tests."""

    default_articles = [
        {
            "title": "Article 1",
            "url": "placeholder",
            "published": datetime.now(timezone.utc),
            "category": "Test",
            "summary": "Sum",
        }
    ]

    async def mock_is_network_available(timeout=3.0):
        return True

    async def mock_fetch_articles(url, since=None):
        if fetch_side_effect:
            return await fetch_side_effect(url, since)
        arts = [dict(a) for a in default_articles]
        arts[0]["url"] = f"{url}/article-1"
        return arts

    async def mock_fetch_content_with_raw(urls, max_concurrent=8):
        body = "Full article content text here"
        return {url: (body, body) for url in urls}

    async def mock_process_ner(db, article):
        pass

    monkeypatch.setattr("app.scraper.worker._is_network_available", mock_is_network_available)
    monkeypatch.setattr("app.scraper.worker.fetch_articles_from_feed", mock_fetch_articles)
    monkeypatch.setattr(
        "app.scraper.worker.fetch_articles_content_with_raw",
        mock_fetch_content_with_raw,
    )
    monkeypatch.setattr("app.scraper.worker.process_article_ner", mock_process_ner)


class TestRunScrapeShould:

    async def test_should_create_scrape_run_record(self, db, monkeypatch):
        db.add(make_portal(name="test-portal"))
        await db.flush()
        _patch_worker_network(monkeypatch)

        run = await run_scrape(db, trigger="test")

        assert run.id is not None
        assert run.trigger == "test"
        assert run.total_portals == 1

    async def test_should_store_new_articles_from_successful_scrape(self, db, monkeypatch):
        db.add(make_portal(name="portal-ok"))
        await db.flush()
        _patch_worker_network(monkeypatch)

        run = await run_scrape(db, trigger="test")

        assert run.status == "success"
        assert run.total_articles >= 1

        result = await db.execute(select(Article))
        articles = list(result.scalars().all())
        assert len(articles) >= 1

    async def test_should_isolate_portal_errors_from_each_other(self, db, monkeypatch):
        """One portal failing must not prevent other portals from being scraped."""
        db.add(make_portal(name="good-portal", feed_url="https://good.hr/rss"))
        db.add(make_portal(name="bad-portal", feed_url="https://bad.hr/rss"))
        await db.flush()

        async def failing_fetch(url, since=None):
            if "bad" in url:
                return None  # simulate connection failure
            return [
                {
                    "title": "Good Article",
                    "url": "https://good.hr/article-1",
                    "published": datetime.now(timezone.utc),
                    "category": "News",
                    "summary": "Works",
                }
            ]

        _patch_worker_network(monkeypatch, fetch_side_effect=failing_fetch)

        run = await run_scrape(db, trigger="test")

        assert run.status == "partial"
        assert run.total_errors == 1
        assert run.total_articles == 1

        result = await db.execute(select(Article))
        saved = list(result.scalars().all())
        assert len(saved) == 1
        assert saved[0].title == "Good Article"

    async def test_should_report_failed_when_all_portals_error(self, db, monkeypatch):
        db.add(make_portal(name="fail-a", feed_url="https://fail-a.hr/rss"))
        db.add(make_portal(name="fail-b", feed_url="https://fail-b.hr/rss"))
        await db.flush()

        async def all_fail(url, since=None):
            raise ConnectionError("Network down")

        _patch_worker_network(monkeypatch, fetch_side_effect=all_fail)

        run = await run_scrape(db, trigger="test")

        assert run.status == "failed"
        assert run.total_errors == 2
        assert run.total_articles == 0

    async def test_should_log_per_portal_results(self, db, monkeypatch):
        db.add(make_portal(name="logged-portal"))
        await db.flush()
        _patch_worker_network(monkeypatch)

        run = await run_scrape(db, trigger="test")

        result = await db.execute(select(ScrapeRunPortal))
        portal_results = list(result.scalars().all())
        assert len(portal_results) == 1
        assert portal_results[0].status == "success"
        assert portal_results[0].log_output is not None
        assert len(portal_results[0].log_output) > 0

    async def test_should_not_duplicate_articles_across_scrape_runs(self, db, monkeypatch):
        """Running scrape twice with the same feed must not create duplicates."""
        portal = make_portal(name="dedup-portal", feed_url="https://dedup.hr/rss")
        db.add(portal)
        await db.flush()

        _patch_worker_network(monkeypatch)

        run1 = await run_scrape(db, trigger="test")
        assert run1.total_articles >= 1

        run2 = await run_scrape(db, trigger="test")
        assert run2.total_articles == 0

        result = await db.execute(select(Article))
        all_articles = list(result.scalars().all())
        assert len(all_articles) == 1

    async def test_should_set_summary_with_article_and_error_counts(self, db, monkeypatch):
        db.add(make_portal(name="summary-portal"))
        await db.flush()
        _patch_worker_network(monkeypatch)

        run = await run_scrape(db, trigger="test")

        assert "new articles" in run.summary
        assert "portals" in run.summary

    async def test_should_set_finished_at_timestamp(self, db, monkeypatch):
        db.add(make_portal(name="time-portal"))
        await db.flush()
        _patch_worker_network(monkeypatch)

        run = await run_scrape(db, trigger="test")

        assert run.finished_at is not None
