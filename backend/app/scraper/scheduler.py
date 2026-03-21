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

    logger.info("Scheduled scrape starting...")
    async with async_session() as db:
        try:
            run = await run_scrape(db, trigger="scheduled")
            await notify_run_result(run)
        except Exception as e:
            logger.exception(f"Scheduled scrape failed: {e}")


def start_scheduler():
    """Start the APScheduler with cron trigger from settings."""
    trigger = CronTrigger(
        hour=settings.scrape_cron_hour,
        minute=settings.scrape_cron_minute,
    )
    scheduler.add_job(
        scheduled_scrape,
        trigger=trigger,
        id="main_scrape",
        replace_existing=True,
        name="Scrape all active portals",
    )
    scheduler.start()
    logger.info(
        f"Scheduler started: hour={settings.scrape_cron_hour}, minute={settings.scrape_cron_minute}"
    )


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
