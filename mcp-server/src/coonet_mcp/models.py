"""Read-only SQLAlchemy models mirroring the CooNet database schema.

Schema is managed by Alembic in the main backend — these are query-only models.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Portal(Base):
    __tablename__ = "portals"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    feed_url: Mapped[str | None] = mapped_column(String(500))
    sitemap_url: Mapped[str | None] = mapped_column(String(500))
    feed_type: Mapped[str] = mapped_column(String(20), default="rss")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_scraped: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    articles: Mapped[list["Article"]] = relationship(back_populates="portal")


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    portal_id: Mapped[int] = mapped_column(ForeignKey("portals.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(String(1000), unique=True, nullable=False)
    published: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    category: Mapped[str | None] = mapped_column(String(200))
    normalized_category: Mapped[str | None] = mapped_column(String(50))
    summary: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str | None] = mapped_column(Text)
    scraped_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    portal: Mapped["Portal"] = relationship(back_populates="articles")
    mentions: Mapped[list["EntityMention"]] = relationship(back_populates="article")


class EntityTerm(Base):
    __tablename__ = "entity_terms"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(10), nullable=False)
    entity_text: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_id: Mapped[int | None] = mapped_column(
        ForeignKey("entity_terms.id", ondelete="SET NULL"), nullable=True
    )
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    curated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    canonical: Mapped["EntityTerm | None"] = relationship(
        "EntityTerm", remote_side="EntityTerm.id", foreign_keys=[canonical_id]
    )


class EntityMention(Base):
    __tablename__ = "entity_mentions"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    term_id: Mapped[int] = mapped_column(
        ForeignKey("entity_terms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_char: Mapped[int | None] = mapped_column(Integer)
    end_char: Mapped[int | None] = mapped_column(Integer)

    article: Mapped["Article"] = relationship(back_populates="mentions")
    term: Mapped["EntityTerm"] = relationship()
