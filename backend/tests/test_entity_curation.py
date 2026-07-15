"""Tests for entity-term curation: retype/merge/unmerge with chain flattening.

Covers:
  - Retype that collides with an existing typed twin reports applied="merge".
  - After a chain like Gvardiol(ORG) → Gvardiol(PER) → Joško Gvardiol(PER),
    the ORG term is re-pointed directly at Joško Gvardiol — never one hop
    short, so the one-level entity_canonical view resolves correctly.
  - The curated tab returns one row per canonical group with absorbed
    aliases nested under it, never as their own rows.
  - The merge picker still surfaces aliased terms so they can be retargeted.

The Postgres-only `REFRESH MATERIALIZED VIEW CONCURRENTLY` call is patched
out — these tests focus on the canonical_id graph, not the view itself.
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.api import entities as entities_api
from app.models import EntityMention, EntityTerm
from tests.conftest import make_article, make_portal


@pytest.fixture(autouse=True)
def _stub_refresh(monkeypatch):
    """The materialized-view refresh is Postgres-only; skip it under SQLite."""
    async def _noop(db):
        await db.commit()

    monkeypatch.setattr(entities_api, "_refresh_canonical", _noop)


async def _seed_term(db, *, entity_type: str, entity_text: str, **overrides) -> EntityTerm:
    term = EntityTerm(
        entity_type=entity_type,
        entity_text=entity_text,
        created_at=datetime.now(timezone.utc),
        **overrides,
    )
    db.add(term)
    await db.flush()
    return term


async def _seed_mention(db, *, article_id: int, term_id: int) -> None:
    db.add(EntityMention(article_id=article_id, term_id=term_id))
    await db.flush()


_portal_counter = {"n": 0}


async def _make_article_with_mention(db, term: EntityTerm) -> int:
    _portal_counter["n"] += 1
    n = _portal_counter["n"]
    portal = make_portal(
        name=f"test-portal-{n}",
        base_url=f"https://test-portal-{n}.hr",
        feed_url=f"https://test-portal-{n}.hr/rss",
    )
    db.add(portal)
    await db.flush()
    article = make_article(
        portal.id, url=f"https://x.hr/{term.id}-{n}"
    )
    db.add(article)
    await db.flush()
    await _seed_mention(db, article_id=article.id, term_id=term.id)
    return article.id


class TestRetypeShould:

    async def test_change_type_in_place_when_no_collision(self, db):
        gvardiol_org = await _seed_term(db, entity_type="ORG", entity_text="Gvardiol")
        await db.commit()

        resp = await entities_api.patch_term(
            term_id=gvardiol_org.id,
            body=entities_api.PatchTermRequest(action="retype", target_type="PER"),
            db=db,
        )

        assert resp.requested == "retype"
        assert resp.applied == "retype"
        assert resp.canonical_id is None
        await db.refresh(gvardiol_org)
        assert gvardiol_org.entity_type == "PER"
        assert gvardiol_org.canonical_id is None

    async def test_collapse_into_existing_twin_and_report_merge(self, db):
        gvardiol_org = await _seed_term(db, entity_type="ORG", entity_text="Gvardiol")
        gvardiol_per = await _seed_term(db, entity_type="PER", entity_text="Gvardiol")
        await db.commit()

        resp = await entities_api.patch_term(
            term_id=gvardiol_org.id,
            body=entities_api.PatchTermRequest(action="retype", target_type="PER"),
            db=db,
        )

        # The operator asked for a retype but the system collapsed into the
        # existing twin — the response surfaces that the applied action was
        # actually a merge.
        assert resp.requested == "retype"
        assert resp.applied == "merge"
        assert resp.canonical_id == gvardiol_per.id
        assert resp.canonical_text == "Gvardiol"
        assert resp.canonical_type == "PER"

    async def test_walk_to_root_when_existing_twin_is_already_an_alias(self, db):
        # Set up a chain: a typed twin already exists but is itself aliased
        # to something else. The retype must point at the root, never a
        # mid-chain alias.
        josko = await _seed_term(db, entity_type="PER", entity_text="Joško Gvardiol")
        gvardiol_per = await _seed_term(
            db, entity_type="PER", entity_text="Gvardiol", canonical_id=josko.id
        )
        gvardiol_org = await _seed_term(db, entity_type="ORG", entity_text="Gvardiol")
        await db.commit()

        resp = await entities_api.patch_term(
            term_id=gvardiol_org.id,
            body=entities_api.PatchTermRequest(action="retype", target_type="PER"),
            db=db,
        )

        assert resp.applied == "merge"
        assert resp.canonical_id == josko.id


class TestMergeShould:

    async def test_flatten_chain_when_target_is_an_alias(self, db):
        josko = await _seed_term(db, entity_type="PER", entity_text="Joško Gvardiol")
        gvardiol_per = await _seed_term(
            db, entity_type="PER", entity_text="Gvardiol", canonical_id=josko.id
        )
        new_term = await _seed_term(db, entity_type="PER", entity_text="J. Gvardiol")
        await db.commit()

        # Merge into an alias — the system walks to the root rather than
        # erroring, so new_term ends up pointing directly at josko.
        resp = await entities_api.patch_term(
            term_id=new_term.id,
            body=entities_api.PatchTermRequest(
                action="merge", target_term_id=gvardiol_per.id
            ),
            db=db,
        )

        assert resp.applied == "merge"
        assert resp.canonical_id == josko.id
        await db.refresh(new_term)
        assert new_term.canonical_id == josko.id

    async def test_repoint_existing_dependents_to_new_root(self, db):
        # Three-step chain that exercises the dependent-flattening sweep:
        #   1) Gvardiol(ORG) merges into Gvardiol(PER).
        #   2) Gvardiol(PER) then merges into Joško Gvardiol(PER).
        # After (2), Gvardiol(ORG).canonical_id must follow to Joško, not
        # stay one hop short at Gvardiol(PER).
        gvardiol_org = await _seed_term(db, entity_type="ORG", entity_text="Gvardiol")
        gvardiol_per = await _seed_term(db, entity_type="PER", entity_text="Gvardiol")
        josko = await _seed_term(db, entity_type="PER", entity_text="Joško Gvardiol")
        await db.commit()

        await entities_api.patch_term(
            term_id=gvardiol_org.id,
            body=entities_api.PatchTermRequest(action="retype", target_type="PER"),
            db=db,
        )
        await entities_api.patch_term(
            term_id=gvardiol_per.id,
            body=entities_api.PatchTermRequest(
                action="merge", target_term_id=josko.id
            ),
            db=db,
        )

        await db.refresh(gvardiol_org)
        await db.refresh(gvardiol_per)
        assert gvardiol_per.canonical_id == josko.id
        assert gvardiol_org.canonical_id == josko.id, (
            "ORG term must follow to the new root, not stay one hop behind"
        )

    async def test_reject_self_merge(self, db):
        term = await _seed_term(db, entity_type="PER", entity_text="X")
        await db.commit()

        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc:
            await entities_api.patch_term(
                term_id=term.id,
                body=entities_api.PatchTermRequest(
                    action="merge", target_term_id=term.id
                ),
                db=db,
            )
        assert exc.value.status_code == 400


class TestUnmergeShould:

    async def test_detach_term_and_release_its_dependents(self, db):
        # If a term has its own dependents, an unmerge releases all of them.
        # Otherwise dependents would be stranded pointing at a non-canonical.
        josko = await _seed_term(db, entity_type="PER", entity_text="Joško Gvardiol")
        gvardiol_per = await _seed_term(
            db, entity_type="PER", entity_text="Gvardiol", canonical_id=josko.id
        )
        gvardiol_org = await _seed_term(
            db, entity_type="ORG", entity_text="Gvardiol", canonical_id=josko.id
        )
        await db.commit()

        await entities_api.patch_term(
            term_id=gvardiol_per.id,
            body=entities_api.PatchTermRequest(action="unmerge"),
            db=db,
        )
        await db.refresh(gvardiol_per)
        await db.refresh(gvardiol_org)
        # Detached term itself.
        assert gvardiol_per.canonical_id is None
        # ORG term was pointing at josko directly (already flat) so it stays.
        assert gvardiol_org.canonical_id == josko.id


class TestSearchTermsShould:

    async def test_include_aliased_terms_so_they_can_be_retargeted(self, db):
        josko = await _seed_term(db, entity_type="PER", entity_text="Joško Gvardiol")
        await _seed_term(
            db, entity_type="PER", entity_text="Gvardiol", canonical_id=josko.id
        )
        await db.commit()

        resp = await entities_api.search_terms(
            search="Gvardiol", limit=20, entity_type=None, db=db
        )
        texts = {item.entity_text for item in resp.items}
        assert "Gvardiol" in texts, "aliased term must remain pickable"
        assert "Joško Gvardiol" in texts


class TestListCuratedTermsShould:

    async def test_collapse_aliases_under_canonical_row(self, db):
        josko = await _seed_term(
            db,
            entity_type="PER",
            entity_text="Joško Gvardiol",
            curated_at=datetime.now(timezone.utc),
        )
        await _seed_term(
            db,
            entity_type="ORG",
            entity_text="Gvardiol",
            canonical_id=josko.id,
            curated_at=datetime.now(timezone.utc),
        )
        await _seed_term(
            db,
            entity_type="PER",
            entity_text="Gvardiol",
            canonical_id=josko.id,
            curated_at=datetime.now(timezone.utc),
        )
        await db.commit()

        resp = await entities_api.list_curated_terms(
            limit=100, offset=0, entity_type=None, search=None, sort="curated_at", db=db
        )

        # Exactly one canonical row, with two absorbed aliases under it.
        assert resp.total == 1
        assert len(resp.items) == 1
        group = resp.items[0]
        assert group.entity_text == "Joško Gvardiol"
        alias_texts = sorted(a.entity_text for a in group.aliases)
        assert alias_texts == ["Gvardiol", "Gvardiol"]
        # Absorbed aliases must NOT appear as their own rows.
        canonical_only = [item.entity_text for item in resp.items]
        assert canonical_only == ["Joško Gvardiol"]

    async def test_roll_up_mention_counts_across_aliases(self, db):
        josko = await _seed_term(
            db,
            entity_type="PER",
            entity_text="Joško Gvardiol",
            curated_at=datetime.now(timezone.utc),
        )
        gvardiol_per = await _seed_term(
            db,
            entity_type="PER",
            entity_text="Gvardiol",
            canonical_id=josko.id,
            curated_at=datetime.now(timezone.utc),
        )
        await db.commit()

        # Two mentions on the canonical, one on the alias — expect 3 total.
        await _make_article_with_mention(db, josko)
        await _make_article_with_mention(db, josko)
        await _make_article_with_mention(db, gvardiol_per)
        await db.commit()

        resp = await entities_api.list_curated_terms(
            limit=100, offset=0, entity_type=None, search=None, sort="curated_at", db=db
        )
        assert resp.items[0].mention_count == 3
        assert resp.items[0].article_count == 3
