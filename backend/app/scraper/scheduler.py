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
    scheduler.start()
    logger.info(f"Scheduler started: hour={cron_hour}, minute={cron_minute}")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
