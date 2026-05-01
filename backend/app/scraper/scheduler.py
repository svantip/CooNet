"""APScheduler integration — runs the scraper on a cron schedule."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.database import async_session

logger = logging.getLogger("scraper.scheduler")

scheduler = AsyncIOScheduler()


async def scheduled_scrape():
    """Called by APScheduler on cron schedule."""
    from app.scraper.worker import run_scrape
    from app.scraper.notifier import notify_run_result
    from app.api.system import _scrape_lock

    if _scrape_lock.locked():
        logger.info("Scheduled scrape skipped — manual scrape in progress")
        return

    async with _scrape_lock:
        logger.info("Scheduled scrape starting...")
        async with async_session() as db:
            try:
                run = await run_scrape(db, trigger="scheduled")
                await notify_run_result(run)
            except Exception as e:
                logger.exception(f"Scheduled scrape failed: {e}")


async def scheduled_suggestions_recompute():
    """Refresh the cached Discover-tab suggestions table.

    Runs after the daily scrape so suggestions reflect newly ingested content.
    """
    from app.services.junk_pattern_suggestions import recompute_and_store

    try:
        await recompute_and_store()
    except Exception as e:
        logger.exception(f"Scheduled suggestions recompute failed: {e}")


async def start_scheduler(db=None):
    """Start the APScheduler with cron trigger from DB settings (env fallback)."""
    from app.runtime_settings import get_setting

    if db is not None:
        cron_hour = await get_setting(db, "scrape_cron_hour")
        cron_minute = await get_setting(db, "scrape_cron_minute")
    else:
        async with async_session() as _db:
            cron_hour = await get_setting(_db, "scrape_cron_hour")
            cron_minute = await get_setting(_db, "scrape_cron_minute")

    trigger = CronTrigger(hour=cron_hour, minute=cron_minute)
    scheduler.add_job(
        scheduled_scrape,
        trigger=trigger,
        id="main_scrape",
        replace_existing=True,
        name="Scrape all active portals",
    )

    # Refresh the Discover-tab suggestions cache an hour after the scrape so
    # newly ingested content is reflected without recomputing on every tab open.
    suggestions_hour = (int(cron_hour) + 1) % 24 if str(cron_hour).isdigit() else 4
    scheduler.add_job(
        scheduled_suggestions_recompute,
        trigger=CronTrigger(hour=suggestions_hour, minute=cron_minute),
        id="suggestions_recompute",
        replace_existing=True,
        name="Recompute junk-pattern suggestions",
    )

    scheduler.start()
    logger.info(
        f"Scheduler started: scrape={cron_hour}:{cron_minute}, "
        f"suggestions={suggestions_hour}:{cron_minute}"
    )


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
