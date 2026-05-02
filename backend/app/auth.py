"""API-key auth dependency.

Hashes incoming keys with sha256 and looks them up in the ``api_keys``
table.  Accepts either ``X-API-Key: <key>`` or ``Authorization: Bearer
<key>``.  Used as a FastAPI ``Depends`` on protected routes (and at
router level for wholly-admin routers).
"""

import asyncio
import hashlib
import logging
import secrets
from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session, get_db
from app.models import ApiKey

logger = logging.getLogger("coonet.auth")

API_KEY_SCOPE_ADMIN = "admin"
API_KEY_SCOPE_READ = "read"


def hash_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def generate_api_key() -> str:
    return secrets.token_urlsafe(32)


def _extract_key(authorization: str | None, x_api_key: str | None) -> str | None:
    if x_api_key:
        return x_api_key.strip()
    if authorization:
        parts = authorization.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    return None


def extract_key(authorization: str | None, x_api_key: str | None) -> str | None:
    return _extract_key(authorization, x_api_key)


async def get_api_key_by_plaintext(db: AsyncSession, plaintext: str) -> ApiKey | None:
    digest = hash_key(plaintext)
    row = (
        await db.execute(select(ApiKey).where(ApiKey.key_hash == digest))
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        return None
    return row


async def _bump_last_used(key_id: int) -> None:
    """Background-update last_used_at without blocking the request.

    Uses its own short-lived session so it survives the caller's
    response cycle.
    """
    try:
        async with async_session() as session:
            await session.execute(
                update(ApiKey)
                .where(ApiKey.id == key_id)
                .values(last_used_at=datetime.now(timezone.utc))
            )
            await session.commit()
    except Exception:
        logger.exception("failed to update last_used_at for api_key id=%s", key_id)


async def require_api_key(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> ApiKey:
    plaintext = _extract_key(authorization, x_api_key)
    # SSE / EventSource fallback: the browser EventSource API cannot attach
    # custom headers, so SSE endpoints accept the key as a `?key=` query
    # parameter. Header forms still take precedence for everything else.
    if not plaintext:
        plaintext = request.query_params.get("key")
    if not plaintext:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    row = await get_api_key_by_plaintext(db, plaintext)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or revoked API key",
        )

    asyncio.create_task(_bump_last_used(row.id))
    return row


async def require_read_key(api_key: ApiKey = Depends(require_api_key)) -> ApiKey:
    if api_key.scope not in (API_KEY_SCOPE_ADMIN, API_KEY_SCOPE_READ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API key does not have read access",
        )
    return api_key


async def require_admin_key(api_key: ApiKey = Depends(require_api_key)) -> ApiKey:
    if api_key.scope != API_KEY_SCOPE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin API key required",
        )
    return api_key
