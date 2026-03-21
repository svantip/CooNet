"""Tests for runtime settings — DB-backed overrides with env fallback.

Settings control critical behavior (cron schedule, notification config).
A bug here can silently disable all scheduled scraping or notifications.
"""

import pytest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import select

from app.models import AppSetting
from app.runtime_settings import (
    _env_default,
    get_setting,
    set_setting,
    get_all_settings,
    SENSITIVE_KEYS,
)


# ═══════════════════════════════════════════════════════════════════════
# Setting priority: DB value > env default
# ═══════════════════════════════════════════════════════════════════════


class TestSettingPriorityShould:

    async def test_should_return_db_value_when_it_exists(self, db):
        db.add(AppSetting(key="scrape_cron_hour", value="*/5"))
        await db.flush()

        value = await get_setting(db, "scrape_cron_hour")
        assert value == "*/5"

    async def test_should_fallback_to_env_default_when_no_db_value(self, db):
        mock_env = SimpleNamespace(scrape_cron_hour="*/1")
        with patch("app.runtime_settings.env_settings", mock_env):
            value = await get_setting(db, "scrape_cron_hour")
        assert value == "*/1"

    async def test_should_prefer_db_value_over_env_default(self, db):
        db.add(AppSetting(key="scrape_cron_hour", value="*/10"))
        await db.flush()

        mock_env = SimpleNamespace(scrape_cron_hour="*/1")
        with patch("app.runtime_settings.env_settings", mock_env):
            value = await get_setting(db, "scrape_cron_hour")
        assert value == "*/10"

    async def test_should_return_empty_for_unknown_key(self, db):
        value = await get_setting(db, "nonexistent_key")
        assert value == ""


# ═══════════════════════════════════════════════════════════════════════
# Upsert behavior — set_setting must create or update
# ═══════════════════════════════════════════════════════════════════════


class TestSetSettingShould:

    async def test_should_insert_new_setting(self, db):
        await set_setting(db, "smtp_email", "test@example.com")
        await db.flush()

        result = await db.execute(
            select(AppSetting.value).where(AppSetting.key == "smtp_email")
        )
        assert result.scalar_one() == "test@example.com"

    async def test_should_update_existing_setting(self, db):
        db.add(AppSetting(key="smtp_email", value="old@example.com"))
        await db.flush()

        await set_setting(db, "smtp_email", "new@example.com")
        await db.flush()

        result = await db.execute(
            select(AppSetting.value).where(AppSetting.key == "smtp_email")
        )
        assert result.scalar_one() == "new@example.com"

    async def test_should_not_create_duplicate_keys_on_upsert(self, db):
        await set_setting(db, "discord_webhook_url", "https://first")
        await db.flush()

        await set_setting(db, "discord_webhook_url", "https://second")
        await db.flush()

        result = await db.execute(
            select(AppSetting).where(AppSetting.key == "discord_webhook_url")
        )
        rows = list(result.scalars().all())
        assert len(rows) == 1
        assert rows[0].value == "https://second"


# ═══════════════════════════════════════════════════════════════════════
# Sensitive value masking — don't leak secrets to the frontend
# ═══════════════════════════════════════════════════════════════════════


class TestMaskingShould:

    async def test_should_mask_sensitive_values_by_default(self, db):
        db.add(AppSetting(key="smtp_password", value="super_secret_password"))
        await db.flush()

        all_settings = await get_all_settings(db, mask_sensitive=True)

        assert all_settings["smtp_password"] != "super_secret_password"
        assert "••••" in all_settings["smtp_password"]
        assert all_settings["smtp_password"].endswith("word")

    async def test_should_not_mask_non_sensitive_values(self, db):
        db.add(AppSetting(key="scrape_cron_hour", value="*/2"))
        await db.flush()

        all_settings = await get_all_settings(db)
        assert all_settings["scrape_cron_hour"] == "*/2"

    async def test_should_show_full_value_when_masking_disabled(self, db):
        db.add(AppSetting(key="smtp_password", value="super_secret_password"))
        await db.flush()

        all_settings = await get_all_settings(db, mask_sensitive=False)
        assert all_settings["smtp_password"] == "super_secret_password"

    async def test_should_mask_discord_webhook_url(self, db):
        db.add(AppSetting(key="discord_webhook_url", value="https://discord.com/api/webhooks/12345/abcdef"))
        await db.flush()

        all_settings = await get_all_settings(db)
        assert "••••" in all_settings["discord_webhook_url"]

    async def test_should_handle_short_sensitive_values(self, db):
        """Values shorter than 4 chars should still be fully masked."""
        db.add(AppSetting(key="smtp_password", value="abc"))
        await db.flush()

        all_settings = await get_all_settings(db)
        assert all_settings["smtp_password"] == "••••"


# ═══════════════════════════════════════════════════════════════════════
# Env default helper
# ═══════════════════════════════════════════════════════════════════════


class TestEnvDefaultShould:

    def test_should_return_env_value_for_known_key(self):
        mock_env = SimpleNamespace(scrape_cron_hour="*/3")
        with patch("app.runtime_settings.env_settings", mock_env):
            assert _env_default("scrape_cron_hour") == "*/3"

    def test_should_return_empty_for_unknown_key(self):
        assert _env_default("totally_unknown_setting") == ""
