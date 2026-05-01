"""Runtime settings — DB-backed overrides with env fallback.

Usage:
    value = await get_setting(db, "scrape_cron_hour")          # DB → env → default
    await set_setting(db, "scrape_cron_hour", "*/2")           # persists to DB
    all_settings = await get_all_settings(db)                  # full dict
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings as env_settings
from app.models import AppSetting

# Keys that are editable from the UI and their env-default field names.
CONFIGURABLE_KEYS: dict[str, str] = {
    "scrape_cron_hour": "scrape_cron_hour",
    "scrape_cron_minute": "scrape_cron_minute",
    "discord_webhook_url": "discord_webhook_url",
    "smtp_email": "smtp_email",
    "smtp_password": "smtp_password",
    "smtp_to": "smtp_to",
    "entity_min_articles": "entity_min_articles",
}

# Keys whose values should be masked in API responses
SENSITIVE_KEYS = {"smtp_password", "discord_webhook_url"}


def _env_default(key: str) -> str:
    """Get the env/default value for a setting key."""
    field = CONFIGURABLE_KEYS.get(key)
    if field and hasattr(env_settings, field):
        return str(getattr(env_settings, field))
    return ""


async def get_setting(db: AsyncSession, key: str) -> str:
    """Get a single setting value: DB override → env default."""
    row = await db.execute(select(AppSetting.value).where(AppSetting.key == key))
    val = row.scalar_one_or_none()
    if val is not None:
        return val
    return _env_default(key)


async def set_setting(db: AsyncSession, key: str, value: str) -> None:
    """Upsert a setting value into the DB."""
    existing = await db.execute(select(AppSetting).where(AppSetting.key == key))
    obj = existing.scalar_one_or_none()
    if obj:
        obj.value = value
    else:
        db.add(AppSetting(key=key, value=value))
    await db.flush()


async def get_all_settings(db: AsyncSession, mask_sensitive: bool = True) -> dict[str, str]:
    """Return all configurable settings as a dict (DB → env fallback)."""
    result = await db.execute(select(AppSetting))
    db_overrides = {row.key: row.value for row in result.scalars()}

    out: dict[str, str] = {}
    for key in CONFIGURABLE_KEYS:
        raw_value = db_overrides.get(key, _env_default(key))
        if mask_sensitive and key in SENSITIVE_KEYS and raw_value:
            # Show last 4 chars only
            out[key] = "••••" + raw_value[-4:] if len(raw_value) > 4 else "••••"
        else:
            out[key] = raw_value
    return out


async def get_setting_raw(db: AsyncSession, key: str) -> str:
    """Get raw (unmasked) setting value — for internal use by notifier/scheduler."""
    return await get_setting(db, key)
