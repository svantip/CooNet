"""API router for the curation job registry — list/detail/cancel."""

import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import CurationJob
from app.schemas import CurationJobList, CurationJobOut
from app.services import curation_jobs as curation_service

router = APIRouter()
logger = logging.getLogger("coonet.curation_jobs")


@router.get("", response_model=CurationJobList)
async def list_jobs(
    status: Literal["queued", "running", "complete", "failed", "cancelled"] | None
    = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Return curation jobs, most-recent first. Optionally filter by status."""
    q = select(CurationJob)
    count_q = select(func.count()).select_from(CurationJob)
    if status is not None:
        q = q.where(CurationJob.status == status)
        count_q = count_q.where(CurationJob.status == status)

    total = (await db.scalar(count_q)) or 0
    rows = await db.execute(
        q.order_by(CurationJob.created_at.desc()).offset(offset).limit(limit)
    )
    items = list(rows.scalars().all())
    return CurationJobList(items=items, total=total)


@router.get("/{job_id}", response_model=CurationJobOut)
async def get_job(job_id: int, db: AsyncSession = Depends(get_db)):
    job = await db.get(CurationJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.post("/{job_id}/cancel", status_code=202)
async def cancel_job(job_id: int, db: AsyncSession = Depends(get_db)):
    """Cooperative cancel — the worker checks the flag between batches."""
    job = await db.get(CurationJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status not in ("queued", "running"):
        raise HTTPException(409, f"Cannot cancel job in status={job.status}")
    curation_service.request_cancel(job_id)
    return {"job_id": job_id, "cancelling": True}
