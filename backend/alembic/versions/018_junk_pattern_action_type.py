"""Add action_type to junk_patterns and junk_pattern_versions.

Revision ID: 018
Revises: 017

Introduces a per-pattern action enum so user-defined patterns can express
"cut everything from this marker to end of article" in addition to literal
removal.  Stored as a free-form string column to keep new actions cheap to
add (e.g. regex_remove, cut_until_marker) without migrations.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "018"
down_revision: Union[str, None] = "017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "junk_patterns",
        sa.Column(
            "action_type",
            sa.String(20),
            nullable=False,
            server_default="literal_remove",
        ),
    )
    op.add_column(
        "junk_pattern_versions",
        sa.Column(
            "action_type",
            sa.String(20),
            nullable=False,
            server_default="literal_remove",
        ),
    )


def downgrade() -> None:
    op.drop_column("junk_pattern_versions", "action_type")
    op.drop_column("junk_patterns", "action_type")
