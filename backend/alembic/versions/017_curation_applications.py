"""Add curation_applications audit table for per-article-per-pattern deletions.

Revision ID: 017
Revises: 016

Each row records that a specific pattern removed content from a specific
article during a specific job.  Stores full before/after snapshots so rollback
works even if raw_content is missing.  The pattern_id FK uses ON DELETE SET
NULL so that deleting the pattern itself does not remove the audit trail.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "017"
down_revision: Union[str, None] = "016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "curation_applications",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "job_id",
            sa.Integer,
            sa.ForeignKey("curation_jobs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "article_id",
            sa.Integer,
            sa.ForeignKey("articles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pattern_id",
            sa.Integer,
            sa.ForeignKey("junk_patterns.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "pattern_version_id",
            sa.Integer,
            sa.ForeignKey("junk_pattern_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("content_before", sa.Text, nullable=False),
        sa.Column("content_after", sa.Text, nullable=False),
        sa.Column("bytes_removed", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_curation_applications_article",
        "curation_applications",
        ["article_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_curation_applications_pattern",
        "curation_applications",
        ["pattern_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_curation_applications_job",
        "curation_applications",
        ["job_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_curation_applications_job", table_name="curation_applications"
    )
    op.drop_index(
        "ix_curation_applications_pattern", table_name="curation_applications"
    )
    op.drop_index(
        "ix_curation_applications_article", table_name="curation_applications"
    )
    op.drop_table("curation_applications")
