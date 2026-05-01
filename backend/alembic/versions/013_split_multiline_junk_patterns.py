"""Split existing multiline junk patterns into individual per-line patterns.

Revision ID: 013
Revises: 012
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()

    # Find all multiline patterns
    rows = conn.execute(
        sa.text(
            "SELECT id, pattern, description, last_applied_at, articles_cleaned "
            "FROM junk_patterns WHERE pattern LIKE :pat"
        ),
        {"pat": "%\n%"},
    ).fetchall()

    for row_id, pattern, description, last_applied_at, articles_cleaned in rows:
        lines = [line.strip() for line in pattern.split("\n")]
        lines = [line for line in lines if len(line) >= 2]

        for line in lines:
            # Skip if already exists (case-insensitive)
            exists = conn.execute(
                sa.text("SELECT 1 FROM junk_patterns WHERE lower(pattern) = lower(:p)"),
                {"p": line},
            ).fetchone()
            if not exists:
                conn.execute(
                    sa.text(
                        "INSERT INTO junk_patterns "
                        "(pattern, description, last_applied_at, articles_cleaned) "
                        "VALUES (:pattern, :description, :last_applied_at, :articles_cleaned)"
                    ),
                    {
                        "pattern": line,
                        "description": description,
                        "last_applied_at": last_applied_at,
                        "articles_cleaned": articles_cleaned,
                    },
                )

        # Delete the original multiline pattern
        conn.execute(
            sa.text("DELETE FROM junk_patterns WHERE id = :id"),
            {"id": row_id},
        )


def downgrade() -> None:
    # Cannot reconstruct original multiline chunks
    pass
