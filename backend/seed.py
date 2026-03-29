"""Seed the 9 known Croatian news portals."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Portal

PORTALS = [
    {"name": "index.hr",       "base_url": "https://www.index.hr",      "feed_url": "https://www.index.hr/rss",                   "sitemap_url": None,                                               "feed_type": "rss"},
    {"name": "24sata.hr",      "base_url": "https://www.24sata.hr",     "feed_url": "https://www.24sata.hr/feeds/najnovije.xml",   "sitemap_url": "https://www.24sata.hr/news-sitemap.xml",           "feed_type": "sitemap"},
    {"name": "jutarnji.hr",    "base_url": "https://www.jutarnji.hr",   "feed_url": "https://www.jutarnji.hr/feed",                "sitemap_url": None,                                               "feed_type": "rss"},
    {"name": "dnevnik.hr",     "base_url": "https://dnevnik.hr",        "feed_url": "https://dnevnik.hr/rss",                      "sitemap_url": "https://dnevnik.hr/services/sitemaps/news",        "feed_type": "sitemap"},
    {"name": "vijesti.hrt.hr", "base_url": "https://vijesti.hrt.hr",    "feed_url": "https://vijesti.hrt.hr/feed.xml",             "sitemap_url": "https://vijesti.hrt.hr/sitemaps/articles-news.xml", "feed_type": "sitemap"},
    {"name": "net.hr",         "base_url": "https://net.hr",            "feed_url": "https://net.hr/feed",                         "sitemap_url": "https://net.hr/news-sitemap.xml",                  "feed_type": "sitemap"},
    {"name": "n1info.hr",      "base_url": "https://n1info.hr",         "feed_url": "https://n1info.hr/feed",                      "sitemap_url": "https://n1info.hr/sitemap/sitemap_news_1.xml",     "feed_type": "sitemap"},
    {"name": "vecernji.hr",    "base_url": "https://www.vecernji.hr",   "feed_url": "https://www.vecernji.hr/feeds/latest",        "sitemap_url": None,                                               "feed_type": "rss"},
    {"name": "glasistre.hr",   "base_url": "https://www.glasistre.hr",  "feed_url": "https://www.glasistre.hr/rss.xml",            "sitemap_url": None,                                               "feed_type": "rss"},
]


async def seed():
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as db:
        for p in PORTALS:
            result = await db.execute(select(Portal).where(Portal.name == p["name"]))
            existing = result.scalar_one_or_none()
            if not existing:
                db.add(Portal(**p))
                print(f"  ✅ Added {p['name']}")
            else:
                existing.sitemap_url = p.get("sitemap_url")
                existing.feed_type = p.get("feed_type", "rss")
                print(f"  🔄 Updated {p['name']} (feed_type={existing.feed_type})")

        await db.commit()

    await engine.dispose()
    print("\nDone! Portals seeded.")


if __name__ == "__main__":
    asyncio.run(seed())
