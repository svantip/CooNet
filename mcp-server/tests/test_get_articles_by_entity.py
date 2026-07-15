"""Regression tests for get_articles_by_entity, notably the deduplicate=True path."""

from coonet_mcp import server
from conftest import add_mention, make_article, make_portal

get_articles_by_entity = server.get_articles_by_entity.fn


async def test_deduplicate_without_include_content_does_not_raise(session_factory):
    """deduplicate=True used to trigger a lazy-load of Article.content outside the
    async context (SQLAlchemy's "greenlet_spawn has not been called" error) whenever
    include_content was left at its default of False.
    """
    async with session_factory() as session:
        portal = make_portal()
        session.add(portal)
        await session.flush()

        article = make_article(portal.id, url="https://test-portal.hr/a1")
        session.add(article)
        await session.flush()
        await add_mention(session, article, "PER", "Zoran Milanović")
        await session.commit()

    result = await get_articles_by_entity(
        entity_text="Milanović", deduplicate=True, include_content=False
    )

    assert result["total"] == 1
    assert len(result["items"]) == 1
    assert "content" not in result["items"][0]


async def test_deduplicate_suppresses_near_identical_articles(session_factory):
    shared_content = "Predsjednik je danas izjavio da ce sutra biti sjednica vlade."

    async with session_factory() as session:
        portal = make_portal()
        session.add(portal)
        await session.flush()

        a1 = make_article(portal.id, url="https://test-portal.hr/a1", content=shared_content)
        a2 = make_article(portal.id, url="https://test-portal.hr/a2", content=shared_content)
        session.add_all([a1, a2])
        await session.flush()
        await add_mention(session, a1, "PER", "Zoran Milanović")
        await add_mention(session, a2, "PER", "Zoran Milanović")
        await session.commit()

    deduped = await get_articles_by_entity(entity_text="Milanović", deduplicate=True)
    assert deduped["total"] == 2
    assert len(deduped["items"]) == 1

    not_deduped = await get_articles_by_entity(entity_text="Milanović", deduplicate=False)
    assert len(not_deduped["items"]) == 2
