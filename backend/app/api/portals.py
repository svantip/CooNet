from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import require_admin_key, require_read_key
from app.database import get_db
from app.models import Article, Portal
from app.schemas import PortalCreate, PortalOut, PortalToggle
from app.scraper.feed_discovery import discover_all

router = APIRouter()


@router.get("", response_model=list[PortalOut], dependencies=[Depends(require_read_key)])
async def list_portals(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Portal).order_by(Portal.name))
    return result.scalars().all()


@router.post(
    "",
    response_model=PortalOut,
    status_code=201,
    dependencies=[Depends(require_admin_key)],
)
async def add_portal(body: PortalCreate, db: AsyncSession = Depends(get_db)):
    parsed = urlparse(body.url)
    base_url = f"{parsed.scheme}://{parsed.netloc}"
    portal_name = parsed.netloc.replace("www.", "")

    # Check if already exists
    existing = await db.execute(select(Portal).where(Portal.name == portal_name))
    if existing.scalar_one_or_none():
        raise HTTPException(400, f"Portal '{portal_name}' already exists")

    # Discover feed sources (sitemap first, then RSS)
    sources = await discover_all(base_url)
    if sources["feed_type"] == "none":
        raise HTTPException(
            422,
            f"Could not discover sitemap or RSS feed for {base_url}. "
            "You can add manually via PATCH with a feed_url or sitemap_url.",
        )

    portal = Portal(
        name=portal_name,
        base_url=base_url,
        feed_url=sources["feed_url"],
        sitemap_url=sources["sitemap_url"],
        feed_type=sources["feed_type"],
    )
    db.add(portal)
    await db.commit()
    await db.refresh(portal)
    return portal


@router.patch(
    "/{portal_id}",
    response_model=PortalOut,
    dependencies=[Depends(require_admin_key)],
)
async def update_portal(
    portal_id: int,
    body: PortalToggle,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Portal).where(Portal.id == portal_id))
    portal = result.scalar_one_or_none()
    if not portal:
        raise HTTPException(404, "Portal not found")

    portal.is_active = body.is_active
    await db.commit()
    await db.refresh(portal)
    return portal


@router.delete(
    "/{portal_id}",
    status_code=204,
    dependencies=[Depends(require_admin_key)],
)
async def delete_portal(portal_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Portal)
        .where(Portal.id == portal_id)
        .options(
            selectinload(Portal.articles).selectinload(Article.mentions),
            selectinload(Portal.run_portals),
        )
    )
    portal = result.scalar_one_or_none()
    if not portal:
        raise HTTPException(404, "Portal not found")

    await db.delete(portal)
    await db.commit()
