"""Tests for the API-key auth dependency and the /api/api-keys router.

Builds a minimal FastAPI app that mirrors the production wiring (router-
level Depends for admin routers, per-endpoint for mixed ones) but skips
the MCP mount and lifespan migrations.  Uses an in-memory SQLite DB
shared between the test client and the auth dependency by monkey-
patching ``app.database.async_session``.
"""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from sqlalchemy import select

from app import auth as auth_module
from app import database as database_module
from app.api import api_keys as api_keys_router
from app.api import portals as portals_router
from app.auth import hash_key, require_admin_key
from app.models import ApiKey, Base
from tests.conftest import _TESTABLE_TABLES


# ── App + DB fixtures ─────────────────────────────────────


@pytest.fixture
async def app_and_seed(monkeypatch):
    """Build a test FastAPI app + an isolated SQLite DB, with optional bootstrap key."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(sync, tables=_TESTABLE_TABLES)
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    # Both auth.py and the routers reach for `app.database.async_session`
    # via `app.database.get_db`. Patching the symbol on the module routes
    # all sessions to our in-memory DB.
    monkeypatch.setattr(database_module, "async_session", factory)
    monkeypatch.setattr(auth_module, "async_session", factory)

    app = FastAPI()

    # Mirror main.py: per-endpoint deps on mixed routers (portals: GET
    # read-key protected, writes admin protected); router-level dep on
    # admin routers (api-keys). The article router is omitted because
    # its entity-facet handler depends on a Postgres-only materialized
    # view that the SQLite test DB doesn't expose.
    app.include_router(portals_router.router, prefix="/api/portals")
    app.include_router(
        api_keys_router.router,
        prefix="/api/api-keys",
        dependencies=[Depends(require_admin_key)],
    )

    yield app, factory
    await engine.dispose()


async def _seed_primary(factory, plaintext: str = "primary-key-plaintext-1234567890") -> str:
    """Insert a primary key row and return the plaintext."""
    async with factory() as db:
        db.add(
            ApiKey(
                name="app",
                key_hash=hash_key(plaintext),
                prefix=plaintext[:8],
                is_primary=True,
            )
        )
        await db.commit()
    return plaintext


# ── Public endpoints ──────────────────────────────────────


async def test_portal_read_requires_key(app_and_seed):
    app, factory = app_and_seed
    plaintext = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.get("/api/portals")
        assert r.status_code == 401

        r = client.get("/api/portals", headers={"X-API-Key": plaintext})
        assert r.status_code == 200
        assert r.json() == []


# ── Protected endpoints (writes) ───────────────────────────


async def test_portal_write_requires_key(app_and_seed):
    app, factory = app_and_seed
    with TestClient(app) as client:
        # No key
        r = client.post("/api/portals", json={"url": "https://example.com"})
        assert r.status_code == 401

        # Invalid key
        r = client.post(
            "/api/portals",
            json={"url": "https://example.com"},
            headers={"X-API-Key": "totally-bogus"},
        )
        assert r.status_code == 403


# ── /api/api-keys/me ────────────────────────────────────────


async def test_me_returns_caller_metadata(app_and_seed):
    app, factory = app_and_seed
    plaintext = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.get("/api/api-keys/me", headers={"X-API-Key": plaintext})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["name"] == "app"
        assert body["is_primary"] is True
        assert body["prefix"] == plaintext[:8]
        assert body["revoked_at"] is None


async def test_authorization_bearer_also_accepted(app_and_seed):
    app, factory = app_and_seed
    plaintext = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.get(
            "/api/api-keys/me",
            headers={"Authorization": f"Bearer {plaintext}"},
        )
        assert r.status_code == 200


# ── Listing & creation ─────────────────────────────────────


async def test_list_api_keys_excludes_plaintext(app_and_seed):
    app, factory = app_and_seed
    plaintext = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.get("/api/api-keys", headers={"X-API-Key": plaintext})
        assert r.status_code == 200
        body = r.json()
        assert len(body) == 1
        assert "key" not in body[0]
        assert "key_hash" not in body[0]
        assert body[0]["is_primary"] is True


async def test_create_secondary_key_returns_plaintext_once(app_and_seed):
    app, factory = app_and_seed
    primary = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.post(
            "/api/api-keys",
            json={"name": "my-cli"},
            headers={"X-API-Key": primary},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert "key" in body
        assert body["is_primary"] is False
        assert body["name"] == "my-cli"
        secondary = body["key"]

        assert body["scope"] == "read"

        # Read-only keys can consume data endpoints but cannot write.
        r = client.get("/api/portals", headers={"X-API-Key": secondary})
        assert r.status_code == 200

        r = client.post(
            "/api/portals",
            json={"url": "https://x.com"},
            headers={"X-API-Key": secondary},
        )
        assert r.status_code == 403


# ── Rotation ──────────────────────────────────────────────


async def test_rotate_primary_revokes_old_and_returns_new(app_and_seed):
    app, factory = app_and_seed
    old = await _seed_primary(factory)
    with TestClient(app) as client:
        r = client.post(
            "/api/api-keys/rotate-primary",
            headers={"X-API-Key": old},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        new = body["key"]
        assert new != old
        assert body["is_primary"] is True
        assert body["prefix"] == new[:8]

        # Old key now rejected
        r = client.get("/api/api-keys/me", headers={"X-API-Key": old})
        assert r.status_code == 403

        # New key works
        r = client.get("/api/api-keys/me", headers={"X-API-Key": new})
        assert r.status_code == 200
        assert r.json()["is_primary"] is True


# ── Revocation ────────────────────────────────────────────


async def test_cannot_delete_primary(app_and_seed):
    app, factory = app_and_seed
    primary = await _seed_primary(factory)
    with TestClient(app) as client:
        me = client.get("/api/api-keys/me", headers={"X-API-Key": primary}).json()
        r = client.delete(
            f"/api/api-keys/{me['id']}",
            headers={"X-API-Key": primary},
        )
        assert r.status_code == 400
        assert "primary" in r.json()["detail"].lower()


async def test_revoke_secondary_invalidates_it(app_and_seed):
    app, factory = app_and_seed
    primary = await _seed_primary(factory)
    with TestClient(app) as client:
        created = client.post(
            "/api/api-keys",
            json={"name": "throwaway"},
            headers={"X-API-Key": primary},
        ).json()
        secondary = created["key"]

        # Revoke
        r = client.delete(
            f"/api/api-keys/{created['id']}",
            headers={"X-API-Key": primary},
        )
        assert r.status_code == 204

        # Old secondary now rejected
        r = client.get(
            "/api/api-keys/me",
            headers={"X-API-Key": secondary},
        )
        assert r.status_code == 403


# ── Uniqueness invariant ──────────────────────────────────


async def test_only_one_active_primary_after_rotation(app_and_seed):
    """The partial unique index plus the revoke-then-insert flow must keep
    exactly one non-revoked primary at all times."""
    app, factory = app_and_seed
    plaintext = await _seed_primary(factory)
    with TestClient(app) as client:
        # Rotate twice
        r1 = client.post("/api/api-keys/rotate-primary", headers={"X-API-Key": plaintext})
        new1 = r1.json()["key"]
        r2 = client.post("/api/api-keys/rotate-primary", headers={"X-API-Key": new1})
        assert r2.status_code == 201

    # Verify DB invariant directly
    async with factory() as db:
        rows = (
            await db.execute(
                select(ApiKey).where(
                    ApiKey.is_primary.is_(True), ApiKey.revoked_at.is_(None)
                )
            )
        ).scalars().all()
        assert len(rows) == 1
