from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import ScrapeRun, ScrapeRunPortal, Portal
from app.schemas import ScrapeRunList, ScrapeRunOut, ScrapeRunPortalOut

router = APIRouter()


@router.get("", response_model=ScrapeRunList)
async def list_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    count_q = select(func.count(ScrapeRun.id))
    total = (await db.execute(count_q)).scalar() or 0

    q = (
        select(ScrapeRun)
        .options(selectinload(ScrapeRun.portal_results).selectinload(ScrapeRunPortal.portal))
        .order_by(ScrapeRun.started_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(q)
    runs = result.scalars().all()

    items = []
    for r in runs:
        out = ScrapeRunOut.model_validate(r)
        out.portal_results = []
        for rp in r.portal_results:
            rp_out = ScrapeRunPortalOut.model_validate(rp)
            rp_out.portal_name = rp.portal.name if rp.portal else None
            out.portal_results.append(rp_out)
        items.append(out)

    return ScrapeRunList(items=items, total=total, page=page, page_size=page_size)


@router.get("/{run_id}", response_model=ScrapeRunOut)
async def get_run(run_id: int, db: AsyncSession = Depends(get_db)):
    q = (
        select(ScrapeRun)
        .options(selectinload(ScrapeRun.portal_results).selectinload(ScrapeRunPortal.portal))
        .where(ScrapeRun.id == run_id)
    )
    result = await db.execute(q)
    run = result.scalar_one_or_none()
    if not run:
        raise HTTPException(404, "Run not found")

    out = ScrapeRunOut.model_validate(run)
    out.portal_results = []
    for rp in run.portal_results:
        rp_out = ScrapeRunPortalOut.model_validate(rp)
        rp_out.portal_name = rp.portal.name if rp.portal else None
        out.portal_results.append(rp_out)
    return out
