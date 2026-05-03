"""Add article_import_jobs table for the bulk-import wizard.

Revision ID: 022
Revises: 021
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "022"
down_revision: Union[str, None] = "021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "article_import_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "portal_id",
            sa.Integer,
            sa.ForeignKey("portals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("phase", sa.String(20), nullable=True),
        sa.Column("total_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("processed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("inserted", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "skipped_duplicates", sa.Integer, nullable=False, server_default="0"
        ),
        sa.Column("error_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "new_entity_count", sa.Integer, nullable=False, server_default="0"
        ),
        sa.Column(
            "error_sample",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("file_path", sa.String(500), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_article_import_jobs_status", "article_import_jobs", ["status"]
    )
    op.create_index(
        "ix_article_import_jobs_created_at",
        "article_import_jobs",
        [sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_article_import_jobs_created_at", table_name="article_import_jobs"
    )
    op.drop_index("ix_article_import_jobs_status", table_name="article_import_jobs")
    op.drop_table("article_import_jobs")
