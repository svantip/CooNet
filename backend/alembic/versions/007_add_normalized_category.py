"""Add normalized_category column to articles

Maps 230+ raw categories into ~14 meaningful classes. The raw category
column is preserved; normalized_category is used for filtering/display.

Revision ID: 007
Revises: 006
Create Date: 2026-04-10
"""
from collections import defaultdict
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("normalized_category", sa.String(50), nullable=True))
    op.create_index("idx_articles_normalized_category", "articles", ["normalized_category"])

    # Backfill existing articles using the category_normalizer mapping
    from app.category_normalizer import CATEGORY_MAP, normalize_category

    conn = op.get_bind()

    # Group raw categories by their normalized value for batch UPDATEs
    norm_to_raws: dict[str | None, list[str]] = defaultdict(list)
    for raw, norm in CATEGORY_MAP.items():
        norm_to_raws[norm].append(raw)

    for norm_value, raw_values in norm_to_raws.items():
        placeholders = ", ".join(f":r{i}" for i in range(len(raw_values)))
        params: dict[str, str | None] = {f"r{i}": v for i, v in enumerate(raw_values)}
        params["norm"] = norm_value
        conn.execute(
            sa.text(f"UPDATE articles SET normalized_category = :norm WHERE category IN ({placeholders})"),
            params,
        )

    # Any raw categories not in the mapping get "Ostalo"
    conn.execute(
        sa.text(
            "UPDATE articles SET normalized_category = 'Ostalo' "
            "WHERE normalized_category IS NULL "
            "AND category IS NOT NULL AND category != ''"
        )
    )


def downgrade() -> None:
    op.drop_index("idx_articles_normalized_category", "articles")
    op.drop_column("articles", "normalized_category")
