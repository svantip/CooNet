"""Settings API — GET/PUT runtime configuration + test endpoints."""

import re
import logging

import httpx
import aiosmtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.runtime_settings import (
    CONFIGURABLE_KEYS,
    get_all_settings,
    get_setting_raw,
    set_setting,
    get_setting,
)

router = APIRouter()
logger = logging.getLogger("coonet.settings")


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class SettingsOut(BaseModel):
    scrape_cron_hour: str = ""
    scrape_cron_minute: str = ""
    discord_webhook_url: str = ""
    smtp_email: str = ""
    smtp_password: str = ""
    smtp_to: str = ""
    entity_min_articles: int = 2


class SettingsUpdate(BaseModel):
    scrape_cron_hour: str | None = None
    scrape_cron_minute: str | None = None
    discord_webhook_url: str | None = None
    smtp_email: str | None = None
    smtp_password: str | None = None
    smtp_to: str | None = None
    entity_min_articles: int | None = Field(None, ge=1, le=10)


class TestResult(BaseModel):
    ok: bool
    message: str


class TestDiscordBody(BaseModel):
    webhook_url: str | None = None


class TestEmailBody(BaseModel):
    smtp_email: str | None = None
    smtp_password: str | None = None
    smtp_to: str | None = None


# ---------------------------------------------------------------------------
# GET / PUT settings
# ---------------------------------------------------------------------------

def _coerce_settings_payload(data: dict[str, str]) -> dict[str, object]:
    """Coerce string-stored settings into the typed shape `SettingsOut` expects."""
    out: dict[str, object] = dict(data)
    raw = out.get("entity_min_articles")
    try:
        out["entity_min_articles"] = int(raw) if raw not in (None, "") else 2
    except (TypeError, ValueError):
        out["entity_min_articles"] = 2
    return out


@router.get("", response_model=SettingsOut)
async def read_settings(db: AsyncSession = Depends(get_db)):
    """Return all configurable settings (sensitive values masked)."""
    data = await get_all_settings(db, mask_sensitive=True)
    return SettingsOut(**_coerce_settings_payload(data))


@router.put("", response_model=SettingsOut)
async def update_settings(body: SettingsUpdate, db: AsyncSession = Depends(get_db)):
    """Update settings. Only provided (non-null) fields are changed.
    Reschedules the scraper if cron settings changed; refreshes the
    `entity_canonical` materialized view if the entity threshold changed."""
    changed_keys: list[str] = []
    payload = body.model_dump(exclude_none=True)

    for key, value in payload.items():
        if key not in CONFIGURABLE_KEYS:
            continue
        # The DB stores everything as a string. Sensitive masked placeholders
        # arrive as "••••…" — only strings can have that prefix, so the check
        # only applies to text fields.
        if isinstance(value, str) and value.startswith("••••"):
            continue
        await set_setting(db, key, str(value))
        changed_keys.append(key)

    # Validate cron BEFORE committing so bad values never persist
    cron_keys = {"scrape_cron_hour", "scrape_cron_minute"}
    cron_changed = bool(cron_keys & set(changed_keys))
    if cron_changed:
        hour = await get_setting(db, "scrape_cron_hour")
        minute = await get_setting(db, "scrape_cron_minute")
        _validate_cron(hour, minute)

    await db.commit()

    if cron_changed:
        _reschedule(hour, minute)  # noqa: F821 — guarded by same condition

    if "entity_min_articles" in changed_keys:
        # Refresh the view so the new threshold takes effect everywhere.
        # REFRESH MATERIALIZED VIEW CONCURRENTLY must run outside an open
        # transaction, mirroring `_refresh_canonical` in `entities.py`.
        await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical"))
        await db.commit()

    data = await get_all_settings(db, mask_sensitive=True)
    return SettingsOut(**_coerce_settings_payload(data))


# ---------------------------------------------------------------------------
# Test Discord
# ---------------------------------------------------------------------------

_DISCORD_WEBHOOK_RE = re.compile(
    r"^https://discord(?:app)?\.com/api/webhooks/\d+/.+$"
)


@router.post("/test-discord", response_model=TestResult)
async def test_discord(body: TestDiscordBody, db: AsyncSession = Depends(get_db)):
    """Validate and ping a Discord webhook. Uses saved URL if none provided."""
    url = body.webhook_url
    # If caller sent the masked placeholder (or nothing), resolve from DB
    if not url or url.startswith("••••"):
        url = await get_setting_raw(db, "discord_webhook_url")

    if not url:
        return TestResult(ok=False, message="Webhook URL is empty. Please enter a URL and save first.")

    if not _DISCORD_WEBHOOK_RE.match(url):
        return TestResult(
            ok=False,
            message="Invalid webhook URL format. Expected: https://discord.com/api/webhooks/…",
        )

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json={
                "content": "🔔 **CooNet** — Test notification. Your Discord webhook is working!"
            })
        if resp.status_code in (200, 204):
            return TestResult(ok=True, message="Test message sent! Check your Discord channel.")
        return TestResult(ok=False, message=f"Discord returned HTTP {resp.status_code}: {resp.text[:200]}")
    except httpx.TimeoutException:
        return TestResult(ok=False, message="Request timed out. Check the webhook URL.")
    except Exception as e:
        return TestResult(ok=False, message=f"Connection failed: {e}")


# ---------------------------------------------------------------------------
# SMTP auto-discovery from email domain
# ---------------------------------------------------------------------------

_SMTP_PROVIDERS: dict[str, tuple[str, int]] = {
    "gmail.com": ("smtp.gmail.com", 587),
    "googlemail.com": ("smtp.gmail.com", 587),
    "outlook.com": ("smtp.office365.com", 587),
    "hotmail.com": ("smtp.office365.com", 587),
    "live.com": ("smtp.office365.com", 587),
    "yahoo.com": ("smtp.mail.yahoo.com", 587),
    "icloud.com": ("smtp.mail.me.com", 587),
    "me.com": ("smtp.mail.me.com", 587),
    "mac.com": ("smtp.mail.me.com", 587),
    "aol.com": ("smtp.aol.com", 587),
    "zoho.com": ("smtp.zoho.com", 587),
    "protonmail.com": ("smtp.protonmail.com", 587),
    "proton.me": ("smtp.protonmail.com", 587),
}


def _discover_smtp(email: str) -> tuple[str, int] | None:
    """Auto-discover SMTP host and port from email domain."""
    if "@" not in email:
        return None
    domain = email.rsplit("@", 1)[1].lower()
    if domain in _SMTP_PROVIDERS:
        return _SMTP_PROVIDERS[domain]
    # Fallback: try smtp.<domain>
    return (f"smtp.{domain}", 587)


# ---------------------------------------------------------------------------
# Test Email
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.post("/test-email", response_model=TestResult)
async def test_email(body: TestEmailBody, db: AsyncSession = Depends(get_db)):
    """Validate SMTP settings and send a test email. Auto-discovers SMTP host from email domain."""
    async def _resolve(key: str, provided: str | None) -> str:
        if provided and not provided.startswith("••••"):
            return provided
        return await get_setting_raw(db, key)

    email = await _resolve("smtp_email", body.smtp_email)
    password = await _resolve("smtp_password", body.smtp_password)
    to_addr = await _resolve("smtp_to", body.smtp_to)

    # Validate
    errors: list[str] = []
    if not email:
        errors.append("Sender email is required")
    elif not _EMAIL_RE.match(email):
        errors.append(f"'{email}' is not a valid email address")
    if not password:
        errors.append("App password is required")
    if not to_addr:
        errors.append("Recipient email is required")
    elif not _EMAIL_RE.match(to_addr):
        errors.append(f"'{to_addr}' is not a valid email address")

    if errors:
        return TestResult(ok=False, message="; ".join(errors))

    # Auto-discover SMTP host
    smtp = _discover_smtp(email)
    if not smtp:
        return TestResult(ok=False, message="Could not determine SMTP server from email address")
    host, port = smtp

    msg = MIMEMultipart()
    msg["From"] = email
    msg["To"] = to_addr
    msg["Subject"] = "🔔 CooNet — Test Email"
    msg.attach(MIMEText(
        "This is a test email from CooNet.\n\n"
        "If you received this, your email notifications are configured correctly!",
        "plain",
    ))

    try:
        await aiosmtplib.send(
            msg,
            hostname=host,
            port=port,
            username=email,
            password=password,
            start_tls=True,
        )
        return TestResult(ok=True, message=f"Test email sent to {to_addr} via {host}!")
    except aiosmtplib.SMTPAuthenticationError:
        return TestResult(ok=False, message="Authentication failed. Check your app password.")
    except aiosmtplib.SMTPConnectError:
        return TestResult(ok=False, message=f"Could not connect to {host}:{port}.")
    except Exception as e:
        return TestResult(ok=False, message=f"SMTP error: {e}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _validate_cron(hour: str, minute: str):
    """Validate cron values before persisting. Raises 422 if invalid."""
    from apscheduler.triggers.cron import CronTrigger

    try:
        CronTrigger(hour=hour, minute=minute)
    except Exception as e:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid schedule: {e}",
        )


def _reschedule(hour: str, minute: str):
    """Live-reschedule the APScheduler cron job."""
    from app.scraper.scheduler import scheduler
    from apscheduler.triggers.cron import CronTrigger

    try:
        trigger = CronTrigger(hour=hour, minute=minute)
        scheduler.reschedule_job("main_scrape", trigger=trigger)
        logger.info(f"Rescheduled scraper: hour={hour}, minute={minute}")
    except Exception as e:
        logger.warning(f"Could not reschedule: {e}")
