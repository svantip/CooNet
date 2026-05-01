"""API-key management endpoints.

The router itself is mounted with ``Depends(require_api_key)`` so every
endpoint requires a valid key.  ``require_api_key`` returns the row of
the calling key, which we re-fetch via ``Depends`` on each handler so we
can show "the key you're currently authenticated with" in /me.

Plaintext keys are returned exactly once — on creation or rotation.
We only ever store the sha256 hash + an 8-char prefix for display.
"""

import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import hash_key, require_api_key
from app.database import get_db
from app.models import ApiKey

router = APIRouter()
logger = logging.getLogger("coonet.api_keys")


# ── Schemas ─────────────────────────────────────────


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    is_primary: bool
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


class ApiKeyWithPlaintext(ApiKeyOut):
    key: str = Field(description="Plaintext key — shown exactly once. Store it now.")


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


# ── Helpers ─────────────────────────────────────────


def _generate_plaintext() -> str:
    # token_urlsafe(32) → 43-char URL-safe key (256 bits of entropy)
    return secrets.token_urlsafe(32)


# ── Endpoints ───────────────────────────────────────


@router.get("/me", response_model=ApiKeyOut)
async def whoami(caller: ApiKey = Depends(require_api_key)):
    """Return the metadata of the API key used to authenticate this call."""
    return caller


@router.get("", response_model=list[ApiKeyOut])
async def list_keys(db: AsyncSession = Depends(get_db)):
    """List all non-revoked API keys (no plaintext, no hash)."""
    rows = await db.execute(
        select(ApiKey)
        .where(ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.is_primary.desc(), ApiKey.created_at.desc())
    )
    return list(rows.scalars().all())


@router.post("/rotate-primary", response_model=ApiKeyWithPlaintext, status_code=201)
async def rotate_primary(db: AsyncSession = Depends(get_db)):
    """Revoke the existing primary and mint a new one. Plaintext returned once."""
    existing = (
        await db.execute(
            select(ApiKey).where(
                ApiKey.is_primary.is_(True), ApiKey.revoked_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.revoked_at = datetime.now(timezone.utc)
        existing.is_primary = False  # free the partial unique index slot

    plaintext = _generate_plaintext()
    new_row = ApiKey(
        name="app",
        key_hash=hash_key(plaintext),
        prefix=plaintext[:8],
        is_primary=True,
    )
    db.add(new_row)
    await db.commit()
    await db.refresh(new_row)
    return ApiKeyWithPlaintext(
        **ApiKeyOut.model_validate(new_row).model_dump(),
        key=plaintext,
    )


@router.post("", response_model=ApiKeyWithPlaintext, status_code=201)
async def create_secondary_key(body: ApiKeyCreate, db: AsyncSession = Depends(get_db)):
    """Mint a named, non-primary API key for external use. Plaintext returned once."""
    plaintext = _generate_plaintext()
    row = ApiKey(
        name=body.name,
        key_hash=hash_key(plaintext),
        prefix=plaintext[:8],
        is_primary=False,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ApiKeyWithPlaintext(
        **ApiKeyOut.model_validate(row).model_dump(),
        key=plaintext,
    )


@router.delete("/{key_id}", status_code=204)
async def revoke_key(key_id: int, db: AsyncSession = Depends(get_db)):
    row = await db.get(ApiKey, key_id)
    if row is None or row.revoked_at is not None:
        raise HTTPException(404, "API key not found")
    if row.is_primary:
        raise HTTPException(
            400,
            "Cannot revoke the primary key directly — use rotate-primary instead, "
            "which atomically replaces it with a new one.",
        )
    row.revoked_at = datetime.now(timezone.utc)
    await db.commit()
