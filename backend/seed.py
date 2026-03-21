"""Seed the 9 known Croatian news portals."""

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Portal

PORTALS = [
    {"name": "index.hr",       "base_url": "https://www.index.hr",      "feed_url": "https://www.index.hr/rss"},
    {"name": "24sata.hr",      "base_url": "https://www.24sata.hr",     "feed_url": "https://www.24sata.hr/feeds/najnovije.xml"},
    {"name": "jutarnji.hr",    "base_url": "https://www.jutarnji.hr",   "feed_url": "https://www.jutarnji.hr/feed"},
    {"name": "dnevnik.hr",     "base_url": "https://dnevnik.hr",        "feed_url": "https://dnevnik.hr/rss"},
    {"name": "vijesti.hrt.hr", "base_url": "https://vijesti.hrt.hr",    "feed_url": "https://vijesti.hrt.hr/feed.xml"},
    {"name": "net.hr",         "base_url": "https://net.hr",            "feed_url": "https://net.hr/feed"},
    {"name": "n1info.hr",      "base_url": "https://n1info.hr",         "feed_url": "https://n1info.hr/feed"},
    {"name": "vecernji.hr",    "base_url": "https://www.vecernji.hr",   "feed_url": "https://www.vecernji.hr/feeds/latest"},
    {"name": "glasistre.hr",   "base_url": "https://www.glasistre.hr",  "feed_url": "https://www.glasistre.hr/rss.xml"},
]


async def seed():
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as db:
        for p in PORTALS:
            existing = await db.execute(select(Portal).where(Portal.name == p["name"]))
            if not existing.scalar_one_or_none():
                db.add(Portal(**p))
                print(f"  ✅ Added {p['name']}")
            else:
                print(f"  ⏭  {p['name']} already exists")

        await db.commit()

    await engine.dispose()
    print("\nDone! Portals seeded.")


if __name__ == "__main__":
    asyncio.run(seed())
