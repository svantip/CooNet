"""Add curation_jobs table for tracking apply/restore job lifecycle.

Revision ID: 015
Revises: 014
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "015"
down_revision: Union[str, None] = "014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "curation_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column(
            "pattern_ids",
            postgresql.ARRAY(sa.Integer),
            nullable=False,
            server_default="{}",
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("phase", sa.String(20), nullable=True),
        sa.Column("processed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "changed_article_count", sa.Integer, nullable=False, server_default="0"
        ),
        sa.Column("new_entity_count", sa.Integer, nullable=False, server_default="0"),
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
        "ix_curation_jobs_status", "curation_jobs", ["status"],
    )
    op.create_index(
        "ix_curation_jobs_created_at", "curation_jobs", [sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_curation_jobs_created_at", table_name="curation_jobs")
    op.drop_index("ix_curation_jobs_status", table_name="curation_jobs")
    op.drop_table("curation_jobs")
