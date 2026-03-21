"""Tests for notification formatting and routing logic.

Notifications alert operators when scrapes fail.  Incorrect formatting
makes alerts confusing; incorrect routing means missed failures or spam.
"""

from types import SimpleNamespace
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from app.scraper.notifier import _format_run_summary, notify_run_result


def _make_run(**overrides):
    """Create a ScrapeRun-like object for notifier tests."""
    defaults = dict(
        id=42,
        status="success",
        trigger="scheduled",
        started_at=datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
        finished_at=datetime(2024, 1, 15, 10, 5, 0, tzinfo=timezone.utc),
        total_portals=5,
        total_articles=120,
        total_errors=0,
        summary="120 new articles from 5 portals (0 errors)",
        portal_results=[],
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


# ═══════════════════════════════════════════════════════════════════════
# Notification formatting — human-readable scrape summaries
# ═══════════════════════════════════════════════════════════════════════


class TestFormatRunSummaryShould:

    def test_should_include_check_emoji_for_success(self):
        run = _make_run(status="success")
        subject, body = _format_run_summary(run)
        assert "✅" in subject

    def test_should_include_warning_emoji_for_partial(self):
        run = _make_run(status="partial", total_errors=2)
        subject, body = _format_run_summary(run)
        assert "⚠️" in subject

    def test_should_include_x_emoji_for_failed(self):
        run = _make_run(status="failed", total_errors=5)
        subject, body = _format_run_summary(run)
        assert "❌" in subject

    def test_should_include_run_id_in_subject(self):
        run = _make_run(id=99)
        subject, body = _format_run_summary(run)
        assert "#99" in subject

    def test_should_include_status_in_uppercase(self):
        run = _make_run(status="partial")
        subject, body = _format_run_summary(run)
        assert "PARTIAL" in subject

    def test_should_include_all_key_metrics_in_body(self):
        run = _make_run(total_portals=5, total_articles=120, total_errors=1)
        subject, body = _format_run_summary(run)
        assert "5" in body
        assert "120" in body
        assert "1" in body

    def test_should_include_portal_details_when_available(self):
        portal_result = SimpleNamespace(
            portal=SimpleNamespace(name="Index.hr"),
            portal_id=1,
            status="success",
            articles_new=30,
            content_fetched=28,
            error_message=None,
        )
        run = _make_run(portal_results=[portal_result])
        subject, body = _format_run_summary(run)
        assert "Index.hr" in body
        assert "30 new" in body

    def test_should_show_error_message_for_failed_portal(self):
        portal_result = SimpleNamespace(
            portal=SimpleNamespace(name="Broken.hr"),
            portal_id=2,
            status="failed",
            articles_new=0,
            content_fetched=0,
            error_message="Connection timed out",
        )
        run = _make_run(portal_results=[portal_result])
        subject, body = _format_run_summary(run)
        assert "Connection timed out" in body

    def test_should_fallback_to_portal_id_when_portal_object_missing(self):
        portal_result = SimpleNamespace(
            portal=None,
            portal_id=7,
            status="failed",
            articles_new=0,
            content_fetched=0,
            error_message=None,
        )
        run = _make_run(portal_results=[portal_result])
        subject, body = _format_run_summary(run)
        assert "Portal #7" in body


# ═══════════════════════════════════════════════════════════════════════
# Notification routing — only alert on failures, not success spam
# ═══════════════════════════════════════════════════════════════════════


class TestNotifyRoutingShould:

    async def test_should_send_notifications_on_failure(self):
        run = _make_run(status="failed")

        with (
            patch("app.scraper.notifier.send_discord", new_callable=AsyncMock) as discord,
            patch("app.scraper.notifier.send_email", new_callable=AsyncMock) as email,
        ):
            await notify_run_result(run)
            discord.assert_called_once_with(run)
            email.assert_called_once_with(run)

    async def test_should_send_notifications_on_partial_failure(self):
        run = _make_run(status="partial")

        with (
            patch("app.scraper.notifier.send_discord", new_callable=AsyncMock) as discord,
            patch("app.scraper.notifier.send_email", new_callable=AsyncMock) as email,
        ):
            await notify_run_result(run)
            discord.assert_called_once()
            email.assert_called_once()

    async def test_should_skip_notifications_on_success(self):
        run = _make_run(status="success")

        with (
            patch("app.scraper.notifier.send_discord", new_callable=AsyncMock) as discord,
            patch("app.scraper.notifier.send_email", new_callable=AsyncMock) as email,
        ):
            await notify_run_result(run)
            discord.assert_not_called()
            email.assert_not_called()

    async def test_should_skip_notifications_when_still_running(self):
        run = _make_run(status="running")

        with (
            patch("app.scraper.notifier.send_discord", new_callable=AsyncMock) as discord,
            patch("app.scraper.notifier.send_email", new_callable=AsyncMock) as email,
        ):
            await notify_run_result(run)
            discord.assert_not_called()
            email.assert_not_called()
