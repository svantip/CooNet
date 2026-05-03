"""Shared test fixtures — async SQLite session, factory helpers."""

import pytest
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import (
    Base, Portal, Article, EntityTerm, EntityMention,
    ScrapeRun, ScrapeRunPortal, AppSetting,
    JunkPattern, JunkPatternVersion, CurationJob, CurationApplication,
    ApiKey, ArticleImportJob,
)

_TESTABLE_TABLES = [
    Portal.__table__,
    Article.__table__,
    EntityTerm.__table__,
    EntityMention.__table__,
    ScrapeRun.__table__,
    ScrapeRunPortal.__table__,
    AppSetting.__table__,
    JunkPattern.__table__,
    JunkPatternVersion.__table__,
    CurationJob.__table__,
    CurationApplication.__table__,
    ApiKey.__table__,
    ArticleImportJob.__table__,
]


@pytest.fixture
async def db():
    """Provide a clean async SQLAlchemy session backed by an in-memory SQLite DB."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: Base.metadata.create_all(
                sync_conn, tables=_TESTABLE_TABLES
            )
        )

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as session:
        yield session

    await engine.dispose()


# ── Factory helpers ───────────────────────────────────────────────────


def make_portal(**overrides) -> Portal:
    """Create a Portal instance with sensible defaults."""
    defaults = dict(
        name="test-portal",
        base_url="https://test-portal.hr",
        feed_url="https://test-portal.hr/rss",
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return Portal(**defaults)


def make_article(portal_id: int, **overrides) -> Article:
    """Create an Article instance with sensible defaults."""
    defaults = dict(
        portal_id=portal_id,
        title="Test Article",
        url="https://test-portal.hr/article-1",
        published=datetime.now(timezone.utc),
        category="Test",
        summary="A test article summary",
        content="This is the full article content for testing purposes.",
        scraped_at=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return Article(**defaults)
