"""Tests for the curation restore flow.

Covers:
  - `revert_single_application` reverts one article and deletes the audit row
  - revert raises ValueError if article content has diverged since apply
  - revert is a no-op when the application row is missing
"""

import pytest
from sqlalchemy import select

from app.models import Article, CurationApplication, CurationJob, JunkPattern
from app.services import curation_jobs as curation_service
from tests.conftest import make_article, make_portal


@pytest.fixture(autouse=True)
def _stub_ner(monkeypatch):
    """NER uses Postgres-only features — stub it out for revert tests."""
    async def _noop_ner(db, changed_ids, on_progress=None):
        return 0

    monkeypatch.setattr(curation_service, "_run_ner_phase", _noop_ner)


async def _seed_application(
    db,
    *,
    before: str,
    after: str,
    pattern_text: str = "Oglas",
    action_type: str = "literal_remove",
) -> CurationApplication:
    portal = make_portal()
    db.add(portal)
    await db.flush()
    article = make_article(portal.id, content=after)
    db.add(article)
    jp = JunkPattern(pattern=pattern_text, action_type=action_type)
    db.add(jp)
    await db.flush()
    job = CurationJob(kind="apply", pattern_ids=[jp.id], status="complete")
    db.add(job)
    await db.flush()
    app = CurationApplication(
        job_id=job.id,
        article_id=article.id,
        pattern_id=jp.id,
        pattern_version_id=None,
        content_before=before,
        content_after=after,
        bytes_removed=max(0, len(before) - len(after)),
    )
    db.add(app)
    await db.commit()
    return app


class TestRevertSingleApplicationShould:

    async def test_should_restore_article_content_and_delete_audit_row(self, db):
        app = await _seed_application(
            db,
            before="Full body.\nOglas\nMore body.",
            after="Full body.\nMore body.",
        )
        app_id = app.id
        article_id = app.article_id

        result = await curation_service.revert_single_application(db, app_id)
        assert result is not None

        article = await db.get(Article, article_id)
        assert article.content == "Full body.\nOglas\nMore body."

        surviving = (
            await db.execute(
                select(CurationApplication).where(CurationApplication.id == app_id)
            )
        ).scalar_one_or_none()
        assert surviving is None

    async def test_should_raise_when_article_has_diverged(self, db):
        app = await _seed_application(
            db,
            before="Original.\nOglas\nMore.",
            after="Original.\nMore.",
        )
        # Simulate another change on top of the apply.
        article = await db.get(Article, app.article_id)
        article.content = "Something else entirely."
        await db.commit()

        with pytest.raises(ValueError):
            await curation_service.revert_single_application(db, app.id)

    async def test_should_return_none_when_application_missing(self, db):
        result = await curation_service.revert_single_application(db, 9999)
        assert result is None

    async def test_should_restore_full_tail_for_cut_from_marker_pattern(self, db):
        """Reverting a cut_from_marker apply restores the marker plus its tail."""
        app = await _seed_application(
            db,
            before="body text\nNajčitanije\nrec1\nrec2",
            after="body text",
            pattern_text="Najčitanije",
            action_type="cut_from_marker",
        )
        app_id = app.id
        article_id = app.article_id

        result = await curation_service.revert_single_application(db, app_id)
        assert result is not None

        article = await db.get(Article, article_id)
        assert article.content == "body text\nNajčitanije\nrec1\nrec2"

        surviving = (
            await db.execute(
                select(CurationApplication).where(CurationApplication.id == app_id)
            )
        ).scalar_one_or_none()
        assert surviving is None
