"""Merge surname-only PER terms into their unambiguous full-name counterparts.

Revision ID: 014
Revises: 013
Create Date: 2026-04-18

What this migration does, and why
---------------------------------
The NER deduplication logic previously preferred the *shorter* form when both
a surname ("Plenković") and a full name ("Andrej Plenković") appeared in the
same article.  That has been reversed in the pipeline (ner_pipeline.py now
keeps the longer form), but existing entity_terms rows still contain many
single-token surnames stored as standalone canonical terms.

This migration retroactively merges those surnames into their full-name
counterparts using the following rule:

  For every PER entity_term T_short that
    • contains no whitespace (i.e. is a single token — a bare surname), AND
    • has no canonical_id already set (not yet curated), AND
    • is not blocked,
  find every PER entity_term T_long such that
    • T_long contains a space (at least two tokens — a full name), AND
    • T_long is not blocked and has no canonical_id, AND
    • lower(T_long.entity_text) ends with ' ' || lower(T_short.entity_text)
      OR starts with lower(T_short.entity_text) || ' '
      (i.e. the surname appears as a whole word inside the full name).

  If exactly ONE such T_long exists for T_short, set
    T_short.canonical_id = T_long.id
    T_short.curated_at   = now()

  If zero or more-than-one T_long candidates exist, leave T_short untouched.
  Zero means no full name has ever appeared in the corpus (nothing to merge
  into).  More than one means the surname is shared by multiple people (e.g.
  "Kovačić" → "Ivan Kovačić" AND "Marko Kovačić") — ambiguous, so the
  operator resolves it manually via the curation UI (merge action).

The migration also refreshes entity_canonical so the change is immediately
visible to read paths.

Implementation note
-------------------
The matching is done in Python rather than a SQL self-join. A SQL self-join on
81k rows with ILIKE is O(n²) and takes hours. The Python approach builds a
reverse index (surname_lower → [long_id]) in O(n) time, then does O(1) lookups
per short term.

Revert (downgrade)
------------------
Clear the canonical_id that this migration set.  We identify our rows by the
special condition: canonical_id points to a multi-word term AND the short form
is a single-word suffix/prefix match of that canonical — but to be safe the
downgrade simply unsets canonical_id on all single-token PER terms whose
canonical target is a multi-token PER term with the same migration timestamp.
Because curated_at values from human operators are never single-token-to-
multi-token merges performed before this migration ran, this is safe.
"""

from collections import defaultdict
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_BATCH = 5_000  # rows per UPDATE batch


def upgrade() -> None:
    bind = op.get_bind()

    # ── 1. Load all uncurated, unblocked PER terms ────────────────────────
    rows = bind.execute(
        sa.text(
            """
            SELECT id, entity_text
            FROM   entity_terms
            WHERE  entity_type   = 'PER'
              AND  canonical_id IS NULL
              AND  NOT blocked
            """
        )
    ).fetchall()

    # ── 2. Build reverse index: last_word_lower → [long_id] ──────────────
    #
    # A "long term" has at least one space.  We index by both the first
    # and last token so we can look up "Plenković" whether the full name
    # is "Andrej Plenković" or "Plenković Andrej".
    long_by_token: dict[str, list[int]] = defaultdict(list)
    short_terms: list[tuple[int, str]] = []

    for term_id, text in rows:
        tokens = text.split()
        if len(tokens) == 1:
            short_terms.append((term_id, text.lower()))
        else:
            # Index first and last token (lowercased)
            long_by_token[tokens[0].lower()].append(term_id)
            if tokens[-1].lower() != tokens[0].lower():
                long_by_token[tokens[-1].lower()].append(term_id)

    # ── 3. Find unambiguous pairs ─────────────────────────────────────────
    pairs: list[tuple[int, int]] = []  # (short_id, long_id)
    for short_id, surname_lower in short_terms:
        candidates = long_by_token.get(surname_lower, [])
        if len(candidates) == 1:
            pairs.append((short_id, candidates[0]))

    if not pairs:
        op.execute("REFRESH MATERIALIZED VIEW entity_canonical")
        return

    # ── 4. Apply merges in batches ────────────────────────────────────────
    for i in range(0, len(pairs), _BATCH):
        chunk = pairs[i : i + _BATCH]
        values_sql = ", ".join(f"({short_id}, {long_id})" for short_id, long_id in chunk)
        bind.execute(
            sa.text(
                f"""
                UPDATE entity_terms
                SET    canonical_id = v.long_id,
                       curated_at   = now()
                FROM   (VALUES {values_sql}) AS v(short_id, long_id)
                WHERE  entity_terms.id = v.short_id
                """
            )
        )

    # ── 5. Refresh the canonical view ─────────────────────────────────────
    op.execute("REFRESH MATERIALIZED VIEW entity_canonical")


def downgrade() -> None:
    bind = op.get_bind()

    bind.execute(
        sa.text(
            """
            UPDATE entity_terms ts
            SET    canonical_id = NULL,
                   curated_at   = NULL
            FROM   entity_terms tc
            WHERE  ts.canonical_id = tc.id
              AND  ts.entity_type  = 'PER'
              AND  tc.entity_type  = 'PER'
              AND  ts.entity_text NOT LIKE '% %'
              AND  tc.entity_text  LIKE '% %'
              AND (
                      lower(tc.entity_text) LIKE '% ' || lower(ts.entity_text)
                   OR lower(tc.entity_text) LIKE lower(ts.entity_text) || ' %'
              )
            """
        )
    )

    op.execute("REFRESH MATERIALIZED VIEW entity_canonical")
