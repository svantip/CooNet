import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import API_KEY_SCOPE_ADMIN, generate_api_key, hash_key, require_admin_key
from app.config import settings
from app.database import get_db
from app.models import ApiKey

router = APIRouter()

BROWSER_SESSION_KEY_NAME = "browser session"


class LoginRequest(BaseModel):
    password: str = Field(min_length=1)


class LoginKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    scope: str
    is_primary: bool
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    api_key: str
    key: LoginKeyOut


@router.post("/login", response_model=LoginResponse, status_code=201)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    configured_password = settings.admin_password or settings.admin_api_key
    if not configured_password:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ADMIN_PASSWORD is not configured",
        )
    if not secrets.compare_digest(body.password, configured_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password",
        )

    # At most one active browser session at a time: revoke any prior
    # unrevoked session keys before minting a new one. Otherwise the
    # api_keys table accumulates a row per login.
    await db.execute(
        update(ApiKey)
        .where(
            ApiKey.name == BROWSER_SESSION_KEY_NAME,
            ApiKey.is_primary.is_(False),
            ApiKey.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )

    plaintext = generate_api_key()
    row = ApiKey(
        name=BROWSER_SESSION_KEY_NAME,
        key_hash=hash_key(plaintext),
        prefix=plaintext[:8],
        scope=API_KEY_SCOPE_ADMIN,
        is_primary=False,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return LoginResponse(api_key=plaintext, key=LoginKeyOut.model_validate(row))


@router.post("/logout", status_code=204)
async def logout(caller: ApiKey = Depends(require_admin_key), db: AsyncSession = Depends(get_db)):
    caller.revoked_at = datetime.now(timezone.utc)
    await db.commit()
