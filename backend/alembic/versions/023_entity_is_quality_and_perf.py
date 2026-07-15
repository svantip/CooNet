"""Replace quality_score with a boolean is_quality gate; add analytics matview.

Revision ID: 023
Revises: 022
Create Date: 2026-07-10

What this migration does, and why
---------------------------------
The old `entity_canonical.quality_score` was a 0-1 float only ever used as
`>= 0.3` — a filter, never a ranking. It is replaced by a boolean `is_quality`
that encodes the keep/drop rule validated against the live corpus:

    K(e) = (a_e > b) AND ( g(e) -> h_e >= tau )
      g(e) = (PER single-word) OR (ORG dictionary-word)

An entity is kept if it clears the breadth gate (the view's HAVING) and, when it
is a "suspect" (a single-word person, or an organization whose name is also a
common Croatian word), it appears in enough headlines. Locations are never
gated — Croatian country names are adjectives (`hrvatska`, `njemačka`) and would
be wrongly dropped by any dictionary rule. Multiword persons always pass.

Two new inputs feed the rule:
  * `entity_terms.is_dict_word`  — the lowercased single-token form is a valid
    Croatian word (hunspell hr_HR). Pure function of entity_text; backfilled
    here, set at NER time going forward.
  * `entity_mentions.in_title`   — the entity also appears in the article title.
    Backfilled here by matching the term's last token (surname) against the
    title (the same substring method used to validate tau); set precisely at NER
    time going forward via title entity extraction.

`h_e = title_article_count / article_count` and `tau` come from the STABLE
`get_entity_headline_ratio_min()` function (app_settings, default 0.05), mirroring
`get_entity_min_articles()`.

It also adds `resolved_mentions` — an alias-folded, indexed materialized view of
non-blocked mentions — so the analytics endpoints stop re-folding ~1.5M mentions
on every call, and a partial index on `entity_canonical` for the top-N queries.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "023"
down_revision: Union[str, None] = "022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BATCH = 5_000


_HEADLINE_RATIO_FN = """
CREATE OR REPLACE FUNCTION get_entity_headline_ratio_min() RETURNS double precision
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        (SELECT value::double precision FROM app_settings WHERE key = 'entity_headline_ratio_min'),
        0.05
    )
$$
"""

# Backfill in_title using the term's last token (surname) as a substring of the
# title. entity_text is stored as a lemmatized nominative, so the nominative stem
# substring-matches its own declined title forms (needle 'plenković' hits
# 'Plenkovića'). This is the method the tau threshold was validated with.
_BACKFILL_IN_TITLE = """
UPDATE entity_mentions em
SET in_title = true
FROM entity_terms t, articles a
WHERE t.id = em.term_id
  AND a.id = em.article_id
  AND char_length(split_part(t.entity_text, ' ', -1)) >= 3
  AND a.title ILIKE '%' || lower(split_part(t.entity_text, ' ', -1)) || '%'
"""

_ENTITY_CANONICAL_V2 = """
CREATE MATERIALIZED VIEW entity_canonical AS
WITH resolved AS (
    SELECT
        m.article_id,
        m.in_title,
        COALESCE(c.entity_type,  t.entity_type)  AS entity_type,
        COALESCE(c.entity_text,  t.entity_text)  AS entity_text,
        COALESCE(c.is_dict_word, t.is_dict_word) AS is_dict_word
    FROM entity_mentions m
    JOIN entity_terms t      ON t.id = m.term_id
    LEFT JOIN entity_terms c ON c.id = t.canonical_id
    WHERE NOT t.blocked
      AND (c.id IS NULL OR NOT c.blocked)
)
SELECT
    entity_type,
    entity_text,
    COUNT(*)                                           AS mention_count,
    COUNT(DISTINCT article_id)                         AS article_count,
    COUNT(DISTINCT article_id) FILTER (WHERE in_title) AS title_article_count,
    (
        -- not a suspect: multiword PER, any LOC, non-dictionary ORG -> always keep
        NOT (
            (entity_type = 'PER' AND entity_text NOT LIKE '%% %%')
            OR (entity_type = 'ORG' AND bool_or(is_dict_word))
        )
        -- ...or a suspect that clears the headline bar h_e >= tau
        OR COUNT(DISTINCT article_id) FILTER (WHERE in_title)::float
             / NULLIF(COUNT(DISTINCT article_id), 0)
           >= get_entity_headline_ratio_min()
    ) AS is_quality
FROM resolved
GROUP BY entity_type, entity_text
HAVING COUNT(DISTINCT article_id) >= get_entity_min_articles()
"""

_RESOLVED_MENTIONS = """
CREATE MATERIALIZED VIEW resolved_mentions AS
SELECT
    m.id                                    AS mention_id,
    m.article_id,
    a.published,
    COALESCE(c.entity_type, t.entity_type)  AS entity_type,
    COALESCE(c.entity_text, t.entity_text)  AS entity_text
FROM entity_mentions m
JOIN entity_terms t      ON t.id = m.term_id
LEFT JOIN entity_terms c ON c.id = t.canonical_id
JOIN articles a          ON a.id = m.article_id
WHERE NOT t.blocked
  AND (c.id IS NULL OR NOT c.blocked)
"""

# Old view definition (from migration 009) for downgrade.
_ENTITY_CANONICAL_V1 = """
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
HAVING COUNT(DISTINCT article_id) >= get_entity_min_articles()
"""


def upgrade() -> None:
    bind = op.get_bind()

    # ── 1. New columns ───────────────────────────────────────────────────────
    op.add_column(
        "entity_terms",
        sa.Column("is_dict_word", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "entity_mentions",
        sa.Column("in_title", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    # ── 2. Backfill is_dict_word (Croatian dictionary lookup, in Python) ──────
    from app.scraper.dictionary import is_dictionary_word

    rows = bind.execute(sa.text("SELECT id, entity_text FROM entity_terms")).fetchall()
    dict_ids = [r[0] for r in rows if is_dictionary_word(r[1])]
    for i in range(0, len(dict_ids), _BATCH):
        chunk = dict_ids[i : i + _BATCH]
        bind.execute(
            sa.text("UPDATE entity_terms SET is_dict_word = true WHERE id = ANY(:ids)"),
            {"ids": chunk},
        )

    # ── 3. Backfill in_title (surname substring in title) ────────────────────
    bind.execute(sa.text(_BACKFILL_IN_TITLE))

    # ── 4. Headline-ratio threshold function ─────────────────────────────────
    op.execute(_HEADLINE_RATIO_FN)

    # ── 5. Recreate entity_canonical with is_quality ─────────────────────────
    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_canonical")
    op.execute(_ENTITY_CANONICAL_V2)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_canonical_pk "
        "ON entity_canonical (entity_type, entity_text)"
    )
    op.execute(
        "CREATE INDEX idx_entity_canonical_type_quality_mentions "
        "ON entity_canonical (entity_type, mention_count DESC) WHERE is_quality"
    )

    # ── 6. resolved_mentions matview + indexes ───────────────────────────────
    op.execute(_RESOLVED_MENTIONS)
    op.execute(
        "CREATE UNIQUE INDEX idx_resolved_mentions_pk ON resolved_mentions (mention_id)"
    )
    op.execute(
        "CREATE INDEX idx_resolved_mentions_text_article "
        "ON resolved_mentions (entity_text, article_id)"
    )
    op.execute("CREATE INDEX idx_resolved_mentions_article ON resolved_mentions (article_id)")
    op.execute("CREATE INDEX idx_resolved_mentions_published ON resolved_mentions (published)")


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS resolved_mentions")

    op.execute("DROP MATERIALIZED VIEW IF EXISTS entity_canonical")
    op.execute(_ENTITY_CANONICAL_V1)
    op.execute(
        "CREATE UNIQUE INDEX idx_entity_canonical_pk "
        "ON entity_canonical (entity_type, entity_text)"
    )

    op.execute("DROP FUNCTION IF EXISTS get_entity_headline_ratio_min()")
    op.drop_column("entity_mentions", "in_title")
    op.drop_column("entity_terms", "is_dict_word")
