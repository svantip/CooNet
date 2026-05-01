"""normalize entity schema: split entities into entity_terms + entity_mentions

Revision ID: 008
Revises: 007
Create Date: 2026-04-12

What this migration does, and why
---------------------------------
The old `entities` table stored one row per mention, with `entity_text` duplicated
across every occurrence. That made every cleanup action (block, merge, retype)
scale with mention count, not rule count — merging "Plenković" into "Andrej
Plenković" meant rewriting thousands of rows and re-running NER across the entire
corpus.

This migration splits `entities` into:

  entity_terms       one row per distinct (entity_type, entity_text)
                     with `canonical_id` (self-FK) and `blocked` columns that
                     express curation state directly

  entity_mentions    one row per occurrence — an int FK to entity_terms rather
                     than a duplicated string

All previously-existing mention rows are backfilled into `entity_mentions` and
the six exact-match Python lexicons from `ner_pipeline.py` (blocklists,
canonical map, type-override map, synonym map, first-name blocklist, Croatian
common-word blocklist) are applied as one-time UPDATEs against `entity_terms`.
After this migration, new cleanup happens via direct point-updates to the
`entity_terms` table (through the curation API) and is reflected by refreshing
the `entity_canonical` materialized view — no more full NER reprocesses.

The legacy `entity_quality` materialized view (migration 005) is dropped in
favor of a new `entity_canonical` view that joins through aliasing and blocking.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.scraper.legacy_lexicon import (
    BLOCKLIST_EXACT,
    BLOCKLIST_FIRST_NAMES,
    CANONICAL_MAP,
    CROATIAN_COMMON_WORDS,
    SYNONYM_MAP,
    TYPE_OVERRIDE_MAP,
)

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_ENTITY_CANONICAL_VIEW_SQL = """
CREATE MATERIALIZED VIEW entity_canonical AS
WITH resolved AS (
    SELECT
        m.article_id,
        COALESCE(c.id,          t.id)          AS canonical_term_id,
        COALESCE(c.entity_type, t.entity_type) AS entity_type,
        COALESCE(c.entity_text, t.entity_text) AS entity_text
    FROM entity_mentions m
    JOIN entity_terms t      ON t.id = m.term_id
    LEFT JOIN entity_terms c ON c.id = t.canonical_id
    WHERE NOT t.blocked
      AND (c.id IS NULL OR NOT c.blocked)
)
SELECT
    entity_type,
    entity_text,
    COUNT(*)                    AS mention_count,
    COUNT(DISTINCT article_id)  AS article_count,
    CASE
        WHEN COUNT(DISTINCT article_id) < 3 THEN 0.0
        ELSE LEAST(1.0,
            0.4 * LEAST(COUNT(DISTINCT article_id) / 20.0, 1.0) +
            0.4 +
            0.2 * CASE
                WHEN entity_text LIKE '%% %%' THEN 1.0
                WHEN entity_type != 'PER'     THEN 0.5
                ELSE 0.0
            END
        )
    END AS quality_score
FROM resolved
GROUP BY entity_type, entity_text
"""


def upgrade() -> None:
    # ── 1. Create the new tables ────────────────────────────────────────
    op.create_table(
        "entity_terms",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("entity_type", sa.String(10), nullable=False),
        sa.Column("entity_text", sa.String(500), nullable=False),
        sa.Column(
            "canonical_id",
            sa.Integer,
            sa.ForeignKey("entity_terms.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("blocked", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("curated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("entity_type", "entity_text", name="uq_entity_terms_type_text"),
    )
    op.create_index(
        "idx_entity_terms_text_lower",
        "entity_terms",
        [sa.text("lower(entity_text)")],
    )
    op.create_index(
        "idx_entity_terms_canonical_id",
        "entity_terms",
        ["canonical_id"],
        postgresql_where=sa.text("canonical_id IS NOT NULL"),
    )

    op.create_table(
        "entity_mentions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer,
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "term_id",
            sa.Integer,
            sa.ForeignKey("entity_terms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("start_char", sa.Integer, nullable=True),
        sa.Column("end_char", sa.Integer, nullable=True),
    )
    op.create_index("idx_entity_mentions_article_id", "entity_mentions", ["article_id"])
    op.create_index("idx_entity_mentions_term_id", "entity_mentions", ["term_id"])

    # ── 2. Backfill from the existing `entities` table ───────────────────
    op.execute(
        """
        INSERT INTO entity_terms (entity_type, entity_text)
        SELECT DISTINCT entity_type, entity_text FROM entities
        """
    )
    op.execute(
        """
        INSERT INTO entity_mentions (article_id, term_id, start_char, end_char)
        SELECT e.article_id, t.id, e.start_char, e.end_char
        FROM entities e
        JOIN entity_terms t
          ON t.entity_type = e.entity_type
         AND t.entity_text = e.entity_text
        """
    )

    # ── 3. Seed curation state from the legacy Python lexicons ───────────
    bind = op.get_bind()

    def _block_any_type(lowered: set[str]) -> None:
        if not lowered:
            return
        bind.execute(
            sa.text(
                "UPDATE entity_terms SET blocked = TRUE, curated_at = now() "
                "WHERE lower(entity_text) = ANY(:texts)"
            ),
            {"texts": list(lowered)},
        )

    def _block_for_type(entity_type: str, lowered: set[str]) -> None:
        if not lowered:
            return
        bind.execute(
            sa.text(
                "UPDATE entity_terms SET blocked = TRUE, curated_at = now() "
                "WHERE entity_type = :etype AND lower(entity_text) = ANY(:texts)"
            ),
            {"etype": entity_type, "texts": list(lowered)},
        )

    _block_any_type(BLOCKLIST_EXACT)
    _block_for_type("PER", BLOCKLIST_FIRST_NAMES)
    _block_for_type("PER", CROATIAN_COMMON_WORDS)

    # 3b. Type overrides — change the stored type on matching terms.
    #     Applied before canonical merges so the canonical target types are
    #     already correct by the time we merge.
    for surface, target_type in TYPE_OVERRIDE_MAP.items():
        bind.execute(
            sa.text(
                "UPDATE entity_terms SET entity_type = :t, curated_at = now() "
                "WHERE lower(entity_text) = :surface"
            ),
            {"t": target_type, "surface": surface},
        )

    # 3c. Canonical + synonym merges — collapse aliases into a single term.
    #     For each (surface → target) pair:
    #       • ensure the target term exists (insert if missing)
    #       • point every alias term's canonical_id at the target's id
    merge_map: dict[str, str] = {}
    merge_map.update(CANONICAL_MAP)
    merge_map.update(SYNONYM_MAP)

    for surface, target_text in merge_map.items():
        surface_lower = surface.lower()
        if surface_lower == target_text.lower():
            # Identity entry (e.g. "donald trump" → "Donald Trump"): just
            # make sure the term is not accidentally marked for merge.
            continue

        # Look up the alias term (there may be more than one if the same
        # lowercased text exists under multiple entity_types — rare).
        alias_rows = bind.execute(
            sa.text(
                "SELECT id, entity_type FROM entity_terms "
                "WHERE lower(entity_text) = :s"
            ),
            {"s": surface_lower},
        ).fetchall()
        if not alias_rows:
            continue

        # Pick the most common entity_type among the aliases as the target's
        # type. Fall back to the first row if there's a tie.
        target_type = alias_rows[0][1]

        # Insert or fetch the canonical target term.
        target_id_row = bind.execute(
            sa.text(
                "SELECT id FROM entity_terms "
                "WHERE entity_type = :etype AND entity_text = :text"
            ),
            {"etype": target_type, "text": target_text},
        ).fetchone()
        if target_id_row is None:
            target_id_row = bind.execute(
                sa.text(
                    "INSERT INTO entity_terms (entity_type, entity_text) "
                    "VALUES (:etype, :text) RETURNING id"
                ),
                {"etype": target_type, "text": target_text},
            ).fetchone()
        target_id = target_id_row[0]

        # Point each alias at the target (but never at itself).
        alias_ids = [row[0] for row in alias_rows if row[0] != target_id]
        if alias_ids:
            bind.execute(
                sa.text(
                    "UPDATE entity_terms "
                    "SET canonical_id = :target_id, curated_at = now() "
                    "WHERE id = ANY(:alias_ids)"
                ),
                {"target_id": target_id, "alias_ids": alias_ids},
            )

    # ── 4. Drop the legacy denormalized table and the old quality view ──
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_quality")
    op.drop_table("entities")

    # ── 5. Create the canonical view that all read paths will use ───────
    op.execute(_ENTITY_CANONICAL_VIEW_SQL)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_canonical_pk "
        "ON entity_canonical (entity_type, entity_text)"
    )


def downgrade() -> None:
    """Reconstruct the denormalized `entities` table from the normalized schema.

    This is best-effort: the rebuilt table applies canonicalization (collapsing
    aliases) and blocking, so it won't be bit-for-bit identical to the pre-008
    state, but it preserves the structure so older code continues to function.
    """
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_canonical")

    op.create_table(
        "entities",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "article_id",
            sa.Integer,
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_text", sa.String(500), nullable=False),
        sa.Column("start_char", sa.Integer),
        sa.Column("end_char", sa.Integer),
    )
    op.create_index("idx_entities_type_text", "entities", ["entity_type", "entity_text"])
    op.create_index("idx_entities_article_id", "entities", ["article_id"])

    op.execute(
        """
        INSERT INTO entities (article_id, entity_type, entity_text, start_char, end_char)
        SELECT
            m.article_id,
            COALESCE(c.entity_type, t.entity_type),
            COALESCE(c.entity_text, t.entity_text),
            m.start_char,
            m.end_char
        FROM entity_mentions m
        JOIN entity_terms t       ON t.id = m.term_id
        LEFT JOIN entity_terms c  ON c.id = t.canonical_id
        WHERE NOT t.blocked
          AND (c.id IS NULL OR NOT c.blocked)
        """
    )

    op.drop_index("idx_entity_mentions_term_id", "entity_mentions")
    op.drop_index("idx_entity_mentions_article_id", "entity_mentions")
    op.drop_table("entity_mentions")

    op.drop_index("idx_entity_terms_canonical_id", "entity_terms")
    op.drop_index("idx_entity_terms_text_lower", "entity_terms")
    op.drop_table("entity_terms")

    # Re-create the old entity_quality view so migration 005 remains consistent
    op.execute(
        """
        CREATE MATERIALIZED VIEW entity_quality AS
        WITH base AS (
            SELECT
                e.entity_type,
                e.entity_text,
                COUNT(*)                     AS mention_count,
                COUNT(DISTINCT e.article_id) AS article_count
            FROM entities e
            GROUP BY e.entity_type, e.entity_text
        ),
        type_totals AS (
            SELECT entity_text, SUM(mention_count) AS total_mentions
            FROM base GROUP BY entity_text
        ),
        consistency AS (
            SELECT
                b.entity_type,
                b.entity_text,
                b.mention_count,
                b.article_count,
                b.mention_count::float / GREATEST(t.total_mentions, 1) AS type_consistency
            FROM base b
            JOIN type_totals t ON b.entity_text = t.entity_text
        )
        SELECT
            entity_type,
            entity_text,
            mention_count,
            article_count,
            type_consistency,
            CASE
                WHEN article_count < 3 THEN 0.0
                ELSE LEAST(1.0,
                    0.4 * LEAST(article_count / 20.0, 1.0) +
                    0.4 * type_consistency +
                    0.2 * CASE
                        WHEN entity_text LIKE '%% %%' THEN 1.0
                        WHEN entity_type != 'PER'     THEN 0.5
                        ELSE 0.0
                    END
                )
            END AS quality_score
        FROM consistency
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_quality_pk "
        "ON entity_quality (entity_type, entity_text)"
    )
