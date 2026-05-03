import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.auth import API_KEY_SCOPE_ADMIN, hash_key, require_admin_key
from app.config import settings
from app.database import async_session
from app.models import ApiKey, Portal
from app.api import (
    api_keys as api_keys_api,
    articles,
    auth as auth_api,
    curation_jobs as curation_jobs_api,
    entities,
    imports as imports_api,
    junk_patterns as junk_patterns_api,
    portals,
    runs,
    settings as settings_api,
    system,
)
from app.runtime_settings import get_setting
from app.scraper.scheduler import start_scheduler, stop_scheduler
from app.services.article_imports import mark_orphaned_imports_failed
from app.services.curation_jobs import mark_orphaned_jobs_failed
from app.services.junk_pattern_suggestions import (
    KEY_COMPUTED_AT,
    trigger_recompute_background,
)
from seed import seed as seed_portals

logger = logging.getLogger("coonet")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: run migrations, seed, start scheduler
    await _run_migrations()
    await _seed_portals()
    await _seed_primary_api_key()
    await mark_orphaned_jobs_failed()
    await mark_orphaned_imports_failed()
    async with async_session() as db:
        await start_scheduler(db)
    await _maybe_seed_suggestions()
    yield
    # Shutdown
    stop_scheduler()


async def _seed_primary_api_key():
    """Seed the primary API key from ADMIN_API_KEY on first boot.

    Idempotent: once a non-revoked primary exists, the env var is ignored.
    The DB row is the source of truth; rotation happens via the in-app
    ``POST /api/api-keys/rotate-primary`` endpoint.
    """
    async with async_session() as db:
        existing = (
            await db.execute(
                select(ApiKey).where(
                    ApiKey.is_primary.is_(True), ApiKey.revoked_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return

        if not settings.admin_api_key:
            logger.warning(
                "No primary API key in DB and ADMIN_API_KEY is not set — "
                "set ADMIN_API_KEY in .env and restart to bootstrap auth."
            )
            return

        plaintext = settings.admin_api_key
        db.add(
            ApiKey(
                name="app",
                key_hash=hash_key(plaintext),
                prefix=plaintext[:8],
                scope=API_KEY_SCOPE_ADMIN,
                is_primary=True,
            )
        )
        await db.commit()
        logger.info("Seeded primary API key from ADMIN_API_KEY env var")


async def _maybe_seed_suggestions():
    """If the Discover suggestions cache has never been computed, kick off a
    background recompute so the tab isn't empty on a fresh deploy."""
    async with async_session() as db:
        computed_at = await get_setting(db, KEY_COMPUTED_AT)
    if not computed_at:
        logger.info("No cached junk-pattern suggestions yet — seeding in background")
        trigger_recompute_background()


async def _run_migrations():
    """Run Alembic migrations on startup."""
    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)

    # Alembic is sync, run in thread
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, command.upgrade, alembic_cfg, "head")
    logger.info("Database migrations applied")


async def _seed_portals():
    """Seed default portals if the table is empty."""
    async with async_session() as db:
        count = (await db.execute(select(func.count(Portal.id)))).scalar()
        if count == 0:
            logger.info("No portals found — seeding defaults")
            await seed_portals()
        else:
            logger.info(f"{count} portals already in database, skipping seed")


app = FastAPI(
    title="CooNet API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)


# Mixed routers — public GETs, per-endpoint Depends on writes / admin reads
app.include_router(portals.router, prefix="/api/portals", tags=["portals"])
app.include_router(articles.router, prefix="/api/articles", tags=["articles"])
app.include_router(system.router, prefix="/api", tags=["system"])
app.include_router(auth_api.router, prefix="/api/auth", tags=["auth"])

# Wholly admin routers — every endpoint requires a key
_admin_only = [Depends(require_admin_key)]
app.include_router(entities.router, prefix="/api/entities", tags=["entities"], dependencies=_admin_only)
app.include_router(runs.router, prefix="/api/runs", tags=["runs"], dependencies=_admin_only)
app.include_router(settings_api.router, prefix="/api/settings", tags=["settings"], dependencies=_admin_only)
app.include_router(junk_patterns_api.router, prefix="/api/junk-patterns", tags=["junk-patterns"], dependencies=_admin_only)
app.include_router(curation_jobs_api.router, prefix="/api/curation-jobs", tags=["curation-jobs"], dependencies=_admin_only)
app.include_router(api_keys_api.router, prefix="/api/api-keys", tags=["api-keys"], dependencies=_admin_only)
app.include_router(imports_api.router, prefix="/api/imports", tags=["imports"], dependencies=_admin_only)
