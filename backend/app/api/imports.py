"""HTTP layer for the bulk article import wizard.

All endpoints are admin-only — the router is mounted with
``Depends(require_admin_key)`` in ``app.main``.

Two-phase contract:

* ``POST /api/imports/validate``  → :class:`ValidationReport`
* ``POST /api/imports``           → :class:`ImportJobAck`     (202)
* ``GET  /api/imports/{job_id}``  → :class:`ImportJobOut`
* ``GET  /api/imports``           → :class:`ImportJobList`
* ``POST /api/imports/{job_id}/cancel`` → 202

Job orchestration lives in :mod:`app.services.article_imports`.
"""

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ArticleImportJob, Portal
from app.schemas import (
    ImportJobAck,
    ImportJobList,
    ImportJobOut,
    ImportRequest,
    ValidationReport,
)
from app.services import article_imports as import_service

router = APIRouter()
logger = logging.getLogger("coonet.imports")


@router.post("/validate", response_model=ValidationReport)
async def validate_import(
    file: UploadFile = File(...),
    portal_id: int = Form(...),
    db: AsyncSession = Depends(get_db),
):
    """Stage the upload, parse + validate, and return a wizard-ready report."""
    portal = await db.get(Portal, portal_id)
    if portal is None:
        raise HTTPException(404, "Portal not found")
    try:
        return await import_service.validate_upload(file, portal_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("", response_model=ImportJobAck, status_code=202)
async def start_import(body: ImportRequest):
    """Enqueue a background import job for a previously validated file."""
    try:
        job_id = await import_service.enqueue_import(body.file_token, body.portal_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ImportJobAck(job_id=job_id)


@router.get("/{job_id}", response_model=ImportJobOut)
async def get_import_job(
    job_id: int, db: AsyncSession = Depends(get_db)
):
    job = await db.get(ArticleImportJob, job_id)
    if job is None:
        raise HTTPException(404, "Import job not found")
    return job


@router.get("", response_model=ImportJobList)
async def list_import_jobs(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    total = (
        await db.scalar(select(func.count()).select_from(ArticleImportJob))
    ) or 0
    rows = await db.execute(
        select(ArticleImportJob)
        .order_by(desc(ArticleImportJob.created_at))
        .offset(offset)
        .limit(limit)
    )
    items = rows.scalars().all()
    return ImportJobList(
        items=[ImportJobOut.model_validate(j) for j in items], total=total
    )


@router.post("/{job_id}/cancel", status_code=202)
async def cancel_import_job(
    job_id: int, db: AsyncSession = Depends(get_db)
):
    job = await db.get(ArticleImportJob, job_id)
    if job is None:
        raise HTTPException(404, "Import job not found")
    if job.status not in ("queued", "running"):
        raise HTTPException(409, f"Job is already {job.status}")
    import_service.request_cancel(job_id)
    return {"job_id": job_id, "cancel_requested": True}
