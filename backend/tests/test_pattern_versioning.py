"""Tests for junk pattern version history.

Covers:
  - Creating a pattern records a v1 version row
  - Editing the pattern text writes a new version row
  - Editing only the description also writes a new version
  - Editing only the action_type also writes a new version
  - `curation_applications.pattern_version_id` can point at the exact version
    that was active at apply time
"""

from sqlalchemy import select

from app.models import (
    CurationApplication,
    CurationJob,
    JunkPattern,
    JunkPatternVersion,
)
from app.api.junk_patterns import _record_version
from tests.conftest import make_article, make_portal


class TestPatternVersioningShould:

    async def test_should_write_initial_version_for_new_pattern(self, db):
        jp = JunkPattern(pattern="Foto: Reuters", description="Photo credit")
        db.add(jp)
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        versions = (
            await db.execute(
                select(JunkPatternVersion).where(
                    JunkPatternVersion.pattern_id == jp.id
                )
            )
        ).scalars().all()

        assert len(versions) == 1
        assert versions[0].pattern == "Foto: Reuters"
        assert versions[0].description == "Photo credit"
        assert versions[0].action_type == "literal_remove"

    async def test_should_append_version_when_pattern_text_changes(self, db):
        jp = JunkPattern(pattern="v1 text", description="first")
        db.add(jp)
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        jp.pattern = "v2 text"
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        versions = (
            await db.execute(
                select(JunkPatternVersion)
                .where(JunkPatternVersion.pattern_id == jp.id)
                .order_by(JunkPatternVersion.id)
            )
        ).scalars().all()

        assert [v.pattern for v in versions] == ["v1 text", "v2 text"]
        assert all(v.action_type == "literal_remove" for v in versions)

    async def test_should_append_version_when_only_description_changes(self, db):
        jp = JunkPattern(pattern="stable text", description=None)
        db.add(jp)
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        jp.description = "added later"
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        versions = (
            await db.execute(
                select(JunkPatternVersion)
                .where(JunkPatternVersion.pattern_id == jp.id)
                .order_by(JunkPatternVersion.id)
            )
        ).scalars().all()

        assert [v.description for v in versions] == [None, "added later"]

    async def test_should_append_version_when_only_action_type_changes(self, db):
        """Editing only action_type (text and description unchanged) appends a row."""
        jp = JunkPattern(pattern="Najčitanije", description=None)
        db.add(jp)
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        jp.action_type = "cut_from_marker"
        await db.flush()
        await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)
        await db.commit()

        versions = (
            await db.execute(
                select(JunkPatternVersion)
                .where(JunkPatternVersion.pattern_id == jp.id)
                .order_by(JunkPatternVersion.id)
            )
        ).scalars().all()

        assert [v.action_type for v in versions] == [
            "literal_remove",
            "cut_from_marker",
        ]
        assert {v.pattern for v in versions} == {"Najčitanije"}

    async def test_should_link_audit_row_to_version(self, db):
        """An audit row's pattern_version_id must reference an existing version."""
        portal = make_portal()
        db.add(portal)
        await db.flush()
        article = make_article(portal.id)
        db.add(article)
        await db.flush()

        jp = JunkPattern(pattern="v1 text")
        db.add(jp)
        await db.flush()
        v1 = await _record_version(db, jp.id, jp.pattern, jp.description, jp.action_type)

        job = CurationJob(kind="apply", pattern_ids=[jp.id], status="running")
        db.add(job)
        await db.flush()

        app = CurationApplication(
            job_id=job.id,
            article_id=article.id,
            pattern_id=jp.id,
            pattern_version_id=v1.id,
            content_before="before",
            content_after="after",
            bytes_removed=6,
        )
        db.add(app)
        await db.commit()

        round_trip = (
            await db.execute(
                select(CurationApplication).where(CurationApplication.id == app.id)
            )
        ).scalar_one()
        assert round_trip.pattern_version_id == v1.id
