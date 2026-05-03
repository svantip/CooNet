"""Tests for the bulk article import service.

Covers the row-level validators (pure functions) plus the end-to-end
``validate_upload`` and ``_run_import_job`` flows against an in-memory
SQLite database.  The Postgres-only NER pipeline is stubbed out — these
tests focus on parsing, validation, dedup and progress accounting.
"""

import asyncio
import gzip
import io
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from starlette.datastructures import UploadFile

from app.models import Article, ArticleImportJob, Base, Portal
from app.services import article_imports as import_service
from tests.conftest import _TESTABLE_TABLES, make_portal


# ── Shared fixture ───────────────────────────────────────────────────────


@pytest.fixture
async def patched_service(monkeypatch, tmp_path):
    """Wire the import service to a fresh in-memory DB and a tmp staging dir.

    Mirrors the pattern used in ``test_curation_apply.engine_factory`` —
    swaps the module-level ``async_session`` symbol the service imported
    so its private workers operate against the test database.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(sync, tables=_TESTABLE_TABLES)
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    monkeypatch.setattr(import_service, "async_session", factory)
    monkeypatch.setattr(
        import_service.settings, "import_storage_dir", str(tmp_path)
    )

    # NER uses Postgres ON CONFLICT semantics — stub to a no-op so the
    # SQLite test DB does not need to reproduce them.
    async def _noop_ner(db, article):
        return None

    monkeypatch.setattr(import_service, "process_article_ner", _noop_ner)

    yield factory
    await engine.dispose()


def _ndjson(rows: list[dict]) -> bytes:
    return ("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8")


def _make_upload(payload: bytes, filename: str = "import.ndjson") -> UploadFile:
    return UploadFile(filename=filename, file=io.BytesIO(payload))


# ── _validate_row ────────────────────────────────────────────────────────


def test_validate_row_happy_path():
    raw = json.dumps({
        "url": "https://example.hr/a",
        "title": "Naslov",
        "published": "2026-04-01T08:30:00+02:00",
        "category": "Politika",
        "content": "Tekst clanka.",
    }).encode()
    row, issues = import_service._validate_row(1, raw)
    assert row is not None
    assert row["url"] == "https://example.hr/a"
    assert row["title"] == "Naslov"
    assert row["category"] == "Politika"
    assert isinstance(row["published"], datetime)
    assert row["published"].tzinfo is not None
    assert issues == []


def test_validate_row_missing_url():
    raw = json.dumps({"title": "x", "content": "y"}).encode()
    row, issues = import_service._validate_row(7, raw)
    assert row is None
    assert len(issues) == 1
    assert issues[0].severity == "error"
    assert issues[0].line_number == 7
    assert "url" in issues[0].reason


def test_validate_row_missing_title():
    raw = json.dumps({"url": "https://x.hr/a"}).encode()
    row, issues = import_service._validate_row(1, raw)
    assert row is None
    assert issues[0].severity == "error"
    assert "title" in issues[0].reason


def test_validate_row_invalid_json():
    raw = b"{not json"
    row, issues = import_service._validate_row(3, raw)
    assert row is None
    assert issues[0].severity == "error"
    assert "JSON" in issues[0].reason


def test_validate_row_bad_published():
    raw = json.dumps({
        "url": "https://x.hr/a",
        "title": "x",
        "published": "yesterday",
    }).encode()
    row, issues = import_service._validate_row(1, raw)
    assert row is None
    assert issues[0].severity == "error"
    assert "published" in issues[0].reason


def test_validate_row_missing_content_is_warning():
    raw = json.dumps({"url": "https://x.hr/a", "title": "x"}).encode()
    row, issues = import_service._validate_row(1, raw)
    assert row is not None  # row still imported
    assert any(i.severity == "warning" and "content" in i.reason for i in issues)


def test_validate_row_url_too_long():
    raw = json.dumps({"url": "https://x.hr/" + "a" * 1100, "title": "x"}).encode()
    row, issues = import_service._validate_row(1, raw)
    assert row is None
    assert any("1000" in i.reason for i in issues)


def test_validate_row_top_level_must_be_object():
    row, issues = import_service._validate_row(1, b"[1,2,3]")
    assert row is None
    assert "object" in issues[0].reason


# ── _parse_published ─────────────────────────────────────────────────────


def test_parse_published_handles_z_suffix():
    parsed = import_service._parse_published("2026-04-01T08:30:00Z")
    assert parsed == datetime(2026, 4, 1, 8, 30, tzinfo=timezone.utc)


def test_parse_published_attaches_utc_to_naive():
    parsed = import_service._parse_published("2026-04-01T08:30:00")
    assert parsed.tzinfo == timezone.utc


def test_parse_published_passthrough_none():
    assert import_service._parse_published(None) is None
    assert import_service._parse_published("") is None


def test_parse_published_rejects_garbage():
    with pytest.raises(ValueError):
        import_service._parse_published("not-a-date")


# ── gzip helpers ─────────────────────────────────────────────────────────


def test_iter_lines_handles_gzip(tmp_path):
    payload = _ndjson([
        {"url": "https://x.hr/1", "title": "a"},
        {"url": "https://x.hr/2", "title": "b"},
    ])
    path = tmp_path / "import.ndjson.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(payload)

    assert import_service._is_gzipped(path) is True
    lines = list(import_service._iter_lines(path))
    assert len(lines) == 2
    assert lines[0][0] == 1


def test_iter_lines_skips_blank_lines(tmp_path):
    path = tmp_path / "import.ndjson"
    path.write_bytes(b'{"url":"https://x.hr/1","title":"a"}\n\n\n{"url":"https://x.hr/2","title":"b"}\n')
    lines = list(import_service._iter_lines(path))
    assert len(lines) == 2


# ── validate_upload (integration) ────────────────────────────────────────


async def test_validate_upload_full_report(patched_service):
    factory = patched_service
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.commit()
        portal_id = portal.id

        # Pre-seed an existing article so we can verify dedup detection.
        db.add(Article(
            portal_id=portal_id,
            title="Existing",
            url="https://x.hr/exists",
        ))
        await db.commit()

    payload = _ndjson([
        {"url": "https://x.hr/new-1", "title": "n1", "content": "c1"},
        {"url": "https://x.hr/exists", "title": "dup", "content": "c2"},
        {"url": "https://x.hr/new-2", "title": "n2"},  # warning: no content
        {"url": "https://x.hr/new-1", "title": "in-file dup"},  # in-file dup
        {"title": "no url"},  # error
    ])
    report = await import_service.validate_upload(
        _make_upload(payload), portal_id
    )

    assert report.total_rows == 5
    assert report.valid_rows == 4  # all but the "no url" row
    assert report.duplicate_count == 2  # 1 DB hit + 1 in-file dup
    assert report.error_count == 1
    assert report.warning_count >= 1
    assert report.file_token  # uuid hex
    assert any(i.severity == "error" for i in report.error_sample)


async def test_validate_upload_rejects_unknown_portal(patched_service):
    payload = _ndjson([{"url": "https://x.hr/a", "title": "a"}])
    with pytest.raises(ValueError, match="Portal"):
        await import_service.validate_upload(_make_upload(payload), 99999)


async def test_validate_upload_enforces_row_cap(monkeypatch, patched_service):
    monkeypatch.setattr(import_service.settings, "import_max_rows", 3)
    factory = patched_service
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.commit()
        portal_id = portal.id

    payload = _ndjson(
        [{"url": f"https://x.hr/{i}", "title": str(i)} for i in range(5)]
    )
    with pytest.raises(ValueError, match="row import cap"):
        await import_service.validate_upload(_make_upload(payload), portal_id)


async def test_validate_upload_rejects_empty_file(patched_service):
    factory = patched_service
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.commit()
        portal_id = portal.id

    with pytest.raises(ValueError, match="empty"):
        await import_service.validate_upload(_make_upload(b""), portal_id)


# ── enqueue_import + _run_import_job (integration) ──────────────────────


async def test_run_import_job_inserts_and_skips_duplicates(patched_service):
    factory = patched_service
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.commit()
        portal_id = portal.id

        db.add(Article(
            portal_id=portal_id,
            title="Existing",
            url="https://x.hr/exists",
            content="old",
        ))
        await db.commit()

    payload = _ndjson([
        {"url": "https://x.hr/new-1", "title": "n1", "content": "fresh body 1"},
        {"url": "https://x.hr/exists", "title": "dup", "content": "would-overwrite"},
        {"url": "https://x.hr/new-2", "title": "n2", "content": "fresh body 2"},
    ])
    report = await import_service.validate_upload(
        _make_upload(payload), portal_id
    )

    job_id = await import_service.enqueue_import(report.file_token, portal_id)

    # Wait for the background task to finish (cap at ~3s of polling).
    for _ in range(60):
        async with factory() as db:
            job = await db.get(ArticleImportJob, job_id)
            if job and job.status in ("succeeded", "failed", "cancelled"):
                break
        await asyncio.sleep(0.05)

    async with factory() as db:
        job = await db.get(ArticleImportJob, job_id)
        assert job is not None
        assert job.status == "succeeded", job.error_message
        assert job.inserted == 2
        assert job.skipped_duplicates == 1
        assert job.error_count == 0
        assert job.phase == "finished"

        rows = (
            await db.execute(select(Article).where(Article.portal_id == portal_id))
        ).scalars().all()
        urls = {a.url for a in rows}
        assert urls == {
            "https://x.hr/exists",
            "https://x.hr/new-1",
            "https://x.hr/new-2",
        }
        # The duplicate row must NOT have overwritten the existing article.
        existing = next(a for a in rows if a.url == "https://x.hr/exists")
        assert existing.content == "old"


async def test_enqueue_import_rejects_missing_token(patched_service):
    factory = patched_service
    async with factory() as db:
        portal = make_portal()
        db.add(portal)
        await db.commit()
        portal_id = portal.id

    with pytest.raises(ValueError, match="Staged file not found"):
        await import_service.enqueue_import("deadbeef" * 4, portal_id)
