from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api import articles, portals, runs, system, settings as settings_api
from coonet_mcp.server import create_server

logger = logging.getLogger("coonet")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: run migrations, seed, start scheduler
    await _run_migrations()
    await _seed_portals()
    from app.scraper.scheduler import start_scheduler, stop_scheduler
    from app.database import async_session
    async with async_session() as db:
        await start_scheduler(db)
    yield
    # Shutdown
    stop_scheduler()


async def _run_migrations():
    """Run Alembic migrations on startup."""
    import asyncio
    from alembic.config import Config
    from alembic import command
    from pathlib import Path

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
    from seed import PORTALS, seed
    from app.database import async_session
    from sqlalchemy import func, select
    from app.models import Portal

    async with async_session() as db:
        count = (await db.execute(select(func.count(Portal.id)))).scalar()
        if count == 0:
            logger.info("No portals found — seeding defaults")
            await seed()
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

mcp = create_server(settings.database_url)
app.mount("/mcp", mcp.sse_app())

app.include_router(portals.router, prefix="/api/portals", tags=["portals"])
app.include_router(articles.router, prefix="/api/articles", tags=["articles"])
app.include_router(runs.router, prefix="/api/runs", tags=["runs"])
app.include_router(system.router, prefix="/api", tags=["system"])
app.include_router(settings_api.router, prefix="/api/settings", tags=["settings"])
