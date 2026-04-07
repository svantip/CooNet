"""Query-time entity quality filtering via the entity_quality materialized view."""

from sqlalchemy import Column, Float, Integer, MetaData, String, Table, select

metadata = MetaData()

entity_quality_table = Table(
    "entity_quality",
    metadata,
    Column("entity_type", String, primary_key=True),
    Column("entity_text", String, primary_key=True),
    Column("mention_count", Integer),
    Column("article_count", Integer),
    Column("type_consistency", Float),
    Column("quality_score", Float),
)


def quality_subquery(min_quality: float):
    """Return a subquery of entity_text values that pass the quality threshold."""
    return (
        select(entity_quality_table.c.entity_text)
        .where(entity_quality_table.c.quality_score >= min_quality)
    )
