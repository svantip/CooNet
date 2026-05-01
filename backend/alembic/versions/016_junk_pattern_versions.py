"""Add junk_pattern_versions table and backfill a v1 row for each existing pattern.

Revision ID: 016
Revises: 015

Append-only version history for junk patterns.  Audit rows in
curation_applications reference the specific version of the pattern that was
applied, so edits to a pattern's text never rewrite history.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "016"
down_revision: Union[str, None] = "015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "junk_pattern_versions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "pattern_id",
            sa.Integer,
            sa.ForeignKey("junk_patterns.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("pattern", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    # Backfill one version row per existing junk_patterns row so foreign keys
    # from curation_applications can land cleanly.
    op.execute(
        """
        INSERT INTO junk_pattern_versions (pattern_id, pattern, description, created_at)
        SELECT id, pattern, description, created_at FROM junk_patterns
        """
    )


def downgrade() -> None:
    op.drop_table("junk_pattern_versions")
