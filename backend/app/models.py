from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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

    articles: Mapped[list["Article"]] = relationship(
        back_populates="portal", cascade="all, delete-orphan"
    )
    run_portals: Mapped[list["ScrapeRunPortal"]] = relationship(
        back_populates="portal", cascade="all, delete-orphan"
    )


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
    raw_content: Mapped[str | None] = mapped_column(Text)
    scraped_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    portal: Mapped["Portal"] = relationship(back_populates="articles")
    mentions: Mapped[list["EntityMention"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )


class EntityTerm(Base):
    """One row per distinct (entity_type, entity_text).

    Curation state (block / retype / merge) lives directly on this row,
    so every cleanup action is an O(1) point update regardless of how
    many mentions reference the term.
    """
    __tablename__ = "entity_terms"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(10), nullable=False)
    entity_text: Mapped[str] = mapped_column(String(500), nullable=False)
    canonical_id: Mapped[int | None] = mapped_column(
        ForeignKey("entity_terms.id", ondelete="SET NULL"), nullable=True
    )
    blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # True if the single-token surface form is a valid Croatian dictionary word
    # (e.g. "dinamo", "vlada", "bog"). Set at NER time; gates the headline test
    # for ORG entities in the entity_canonical view. Pure function of entity_text.
    is_dict_word: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    curated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    canonical: Mapped["EntityTerm | None"] = relationship(
        "EntityTerm", remote_side="EntityTerm.id", foreign_keys=[canonical_id]
    )
    mentions: Mapped[list["EntityMention"]] = relationship(
        back_populates="term", cascade="all, delete-orphan"
    )


class EntityMention(Base):
    """One row per occurrence of a term in an article."""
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
    # True if this entity also appears in the article's title. Aggregated into
    # the headline ratio (h_e) used by the entity_canonical quality gate.
    in_title: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    article: Mapped["Article"] = relationship(back_populates="mentions")
    term: Mapped["EntityTerm"] = relationship(back_populates="mentions")


class ScrapeRun(Base):
    __tablename__ = "scrape_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")
    trigger: Mapped[str] = mapped_column(String(20), default="scheduled")
    total_portals: Mapped[int] = mapped_column(Integer, default=0)
    total_articles: Mapped[int] = mapped_column(Integer, default=0)
    total_errors: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str | None] = mapped_column(Text)

    portal_results: Mapped[list["ScrapeRunPortal"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ScrapeRunPortal(Base):
    __tablename__ = "scrape_run_portals"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("scrape_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    portal_id: Mapped[int] = mapped_column(ForeignKey("portals.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str | None] = mapped_column(String(20))
    articles_found: Mapped[int] = mapped_column(Integer, default=0)
    articles_new: Mapped[int] = mapped_column(Integer, default=0)
    content_fetched: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    log_output: Mapped[str | None] = mapped_column(Text)

    run: Mapped["ScrapeRun"] = relationship(back_populates="portal_results")
    portal: Mapped["Portal"] = relationship(back_populates="run_portals")


class AppSetting(Base):
    """Key-value runtime settings that override env defaults."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class JunkPattern(Base):
    """User-defined junk patterns to strip from article content."""
    __tablename__ = "junk_patterns"

    id: Mapped[int] = mapped_column(primary_key=True)
    pattern: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    action_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="literal_remove"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    articles_cleaned: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)

    versions: Mapped[list["JunkPatternVersion"]] = relationship(
        back_populates="pattern_ref",
        cascade="all, delete-orphan",
        order_by="JunkPatternVersion.created_at",
    )


class JunkPatternVersion(Base):
    """Append-only version history for a junk pattern.

    Audit rows in `curation_applications` reference a specific version so the
    text-at-apply-time is preserved even if the pattern is later edited.
    """
    __tablename__ = "junk_pattern_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    pattern_id: Mapped[int] = mapped_column(
        ForeignKey("junk_patterns.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    action_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="literal_remove"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    pattern_ref: Mapped["JunkPattern"] = relationship(back_populates="versions")


class CurationJob(Base):
    """Tracks the lifecycle of an apply / restore / bulk_apply job."""
    __tablename__ = "curation_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    pattern_ids: Mapped[list[int]] = mapped_column(
        ARRAY(Integer).with_variant(JSON, "sqlite"),
        nullable=False,
        server_default="{}",
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="queued"
    )
    phase: Mapped[str | None] = mapped_column(String(20))
    processed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    changed_article_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    new_entity_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CurationApplication(Base):
    """One row per (article, pattern) content change produced by a CurationJob.

    Records full before/after content so rollback is possible even when
    `raw_content` is missing.  `pattern_id` uses ON DELETE SET NULL so the
    audit trail survives pattern deletion.
    """
    __tablename__ = "curation_applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("curation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    pattern_id: Mapped[int | None] = mapped_column(
        ForeignKey("junk_patterns.id", ondelete="SET NULL")
    )
    pattern_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("junk_pattern_versions.id", ondelete="SET NULL")
    )
    content_before: Mapped[str] = mapped_column(Text, nullable=False)
    content_after: Mapped[str] = mapped_column(Text, nullable=False)
    bytes_removed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ApiKey(Base):
    """API key for protected endpoints.

    Stores only the sha256 hash of the plaintext token.  At most one row
    has ``is_primary = True`` and is the key the SPA uses; named
    secondary keys live alongside it for external consumers.  Revoked
    keys are kept (audit trail) but rejected by the auth dependency.
    """
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    prefix: Mapped[str] = mapped_column(String(8), nullable=False)
    scope: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="admin", default="admin"
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "ix_api_keys_one_primary",
            "is_primary",
            unique=True,
            postgresql_where=text("is_primary = true AND revoked_at IS NULL"),
            sqlite_where=text("is_primary = 1 AND revoked_at IS NULL"),
        ),
    )


class ArticleImportJob(Base):
    """Tracks the lifecycle of a bulk article import.

    The uploaded NDJSON file is staged on disk under ``file_path`` and parsed
    in batches by ``app.services.article_imports``.  Inserted articles are
    indistinguishable from scraped ones; this row exists only to surface
    progress and post-import diagnostics to the wizard UI.
    """
    __tablename__ = "article_import_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    portal_id: Mapped[int] = mapped_column(
        ForeignKey("portals.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="queued"
    )
    phase: Mapped[str | None] = mapped_column(String(20))
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    processed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    inserted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    skipped_duplicates: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    new_entity_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    error_sample: Mapped[list[dict]] = mapped_column(
        JSONB().with_variant(JSON, "sqlite"),
        nullable=False,
        default=list,
    )
    file_path: Mapped[str | None] = mapped_column(String(500))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JunkPatternSuggestionRow(Base):
    """Cached Discover-tab suggestion.

    Populated by the scheduled recompute (see services/junk_pattern_suggestions.py)
    and read by GET /api/junk-patterns/suggestions.  ``rank`` mirrors the score
    ordering at write time so the read endpoint can ``ORDER BY rank`` instead of
    re-sorting.
    """
    __tablename__ = "junk_pattern_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    portal_name: Mapped[str] = mapped_column(String(100), nullable=False)
    lines: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    article_count: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    avg_position: Mapped[float] = mapped_column(Float, nullable=False)
    suggested_action: Mapped[str] = mapped_column(String(32), nullable=False)
    tail_preview: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    mid_article_warning: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
