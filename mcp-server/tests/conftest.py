"""Shared test fixtures — async SQLite session factory wired into the server module."""

import pytest
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from coonet_mcp import database
from coonet_mcp.models import Base, Portal, Article, EntityTerm, EntityMention


@pytest.fixture
async def session_factory():
    """Point the module-level session factory at an in-memory SQLite DB for the
    duration of the test, then restore whatever was there before.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    previous = database._session_factory
    database._session_factory = factory
    try:
        yield factory
    finally:
        database._session_factory = previous
        await engine.dispose()


def make_portal(**overrides) -> Portal:
    defaults = dict(name="test-portal", base_url="https://test-portal.hr")
    defaults.update(overrides)
    return Portal(**defaults)


def make_article(portal_id: int, **overrides) -> Article:
    defaults = dict(
        portal_id=portal_id,
        title="Test Article",
        url="https://test-portal.hr/article-1",
        published=datetime.now(timezone.utc),
        summary="A test article summary",
        content="This is the full article content for testing purposes.",
    )
    defaults.update(overrides)
    return Article(**defaults)


async def add_mention(session: AsyncSession, article: Article, entity_type: str, entity_text: str) -> None:
    term = EntityTerm(entity_type=entity_type, entity_text=entity_text)
    session.add(term)
    await session.flush()
    session.add(EntityMention(article_id=article.id, term_id=term.id))
