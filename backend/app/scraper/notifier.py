"""Notification system — Email (SMTP) + Discord webhook."""

import logging
from datetime import datetime

import httpx
import aiosmtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from app.models import ScrapeRun

logger = logging.getLogger("scraper.notifier")


async def _get_notifier_settings() -> dict[str, str]:
    """Load notification settings from DB (with env fallback)."""
    from app.database import async_session
    from app.runtime_settings import get_setting_raw

    async with async_session() as db:
        keys = ["discord_webhook_url", "smtp_email", "smtp_password", "smtp_to"]
        return {k: await get_setting_raw(db, k) for k in keys}


def _format_run_summary(run: ScrapeRun) -> tuple[str, str]:
    """Returns (subject, body) for a notification."""
    status_emoji = {
        "success": "✅",
        "partial": "⚠️",
        "failed": "❌",
        "running": "🔄",
    }
    emoji = status_emoji.get(run.status, "❓")

    subject = f"{emoji} Scrape Run #{run.id}: {run.status.upper()}"

    lines = [
        f"**Status:** {run.status}",
        f"**Trigger:** {run.trigger}",
        f"**Started:** {run.started_at}",
        f"**Finished:** {run.finished_at or 'N/A'}",
        f"**Portals:** {run.total_portals}",
        f"**New articles:** {run.total_articles}",
        f"**Errors:** {run.total_errors}",
        "",
        f"**Summary:** {run.summary or 'N/A'}",
    ]

    # Per-portal details
    if run.portal_results:
        lines.append("")
        lines.append("**Portal details:**")
        for rp in run.portal_results:
            portal_name = rp.portal.name if rp.portal else f"Portal #{rp.portal_id}"
            status = rp.status or "unknown"
            lines.append(
                f"  • {portal_name}: {status} "
                f"({rp.articles_new} new, {rp.content_fetched} content)"
            )
            if rp.error_message:
                lines.append(f"    Error: {rp.error_message}")

    body = "\n".join(lines)
    return subject, body


async def send_discord(run: ScrapeRun):
    """Send notification to Discord webhook."""
    cfg = await _get_notifier_settings()
    webhook_url = cfg.get("discord_webhook_url", "")
    if not webhook_url:
        return

    subject, body = _format_run_summary(run)

    # Discord markdown
    content = f"# {subject}\n{body}"
    if len(content) > 2000:
        content = content[:1997] + "..."

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                webhook_url,
                json={"content": content},
                timeout=10,
            )
            if resp.status_code not in (200, 204):
                logger.warning(f"Discord webhook returned {resp.status_code}")
    except Exception as e:
        logger.error(f"Discord notification failed: {e}")


async def send_email(run: ScrapeRun):
    """Send notification via SMTP. Auto-discovers SMTP host from email domain."""
    from app.api.settings import _discover_smtp

    cfg = await _get_notifier_settings()
    email = cfg.get("smtp_email", "")
    password = cfg.get("smtp_password", "")
    to_addr = cfg.get("smtp_to", "")
    if not email or not password or not to_addr:
        return

    smtp = _discover_smtp(email)
    if not smtp:
        logger.error(f"Cannot determine SMTP server for {email}")
        return
    host, port = smtp

    subject, body = _format_run_summary(run)

    msg = MIMEMultipart()
    msg["From"] = email
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.attach(MIMEText(body.replace("**", ""), "plain"))

    try:
        await aiosmtplib.send(
            msg,
            hostname=host,
            port=port,
            username=email,
            password=password,
            start_tls=True,
        )
        logger.info(f"Email sent to {to_addr} via {host}")
    except Exception as e:
        logger.error(f"Email notification failed: {e}")


async def notify_run_result(run: ScrapeRun):
    """Send notifications based on run status. Only notifies on failure/partial by default."""
    should_notify = run.status in ("failed", "partial")

    if not should_notify:
        logger.debug(f"Run #{run.id} status={run.status}, skipping notification")
        return

    logger.info(f"Sending notifications for run #{run.id} (status={run.status})")

    await send_discord(run)
    await send_email(run)
