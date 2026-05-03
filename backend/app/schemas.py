from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


# ── Portal schemas ───────────────────────────────────

class PortalCreate(BaseModel):
    url: str


class PortalOut(BaseModel):
    id: int
    name: str
    base_url: str
    feed_url: str | None
    sitemap_url: str | None
    feed_type: str
    is_active: bool
    last_scraped: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class PortalToggle(BaseModel):
    is_active: bool


# ── Article schemas ──────────────────────────────────

class EntityOut(BaseModel):
    entity_type: str
    entity_text: str

    model_config = {"from_attributes": True}


class ArticleOut(BaseModel):
    id: int
    portal_id: int
    portal_name: str | None = None
    title: str
    url: str
    published: datetime | None
    category: str | None
    normalized_category: str | None = None
    summary: str | None
    content: str | None
    scraped_at: datetime
    entities: list[EntityOut] = []

    model_config = {"from_attributes": True}


class ArticleList(BaseModel):
    items: list[ArticleOut]
    total: int
    page: int
    page_size: int


# ── Scrape run schemas ──────────────────────────────

class ScrapeRunPortalOut(BaseModel):
    id: int
    portal_id: int
    portal_name: str | None = None
    status: str | None
    articles_found: int
    articles_new: int
    content_fetched: int
    error_message: str | None
    log_output: str | None

    model_config = {"from_attributes": True}


class ScrapeRunOut(BaseModel):
    id: int
    started_at: datetime
    finished_at: datetime | None
    status: str
    trigger: str
    total_portals: int
    total_articles: int
    total_errors: int
    summary: str | None
    portal_results: list[ScrapeRunPortalOut] = []

    model_config = {"from_attributes": True}


class ScrapeRunList(BaseModel):
    items: list[ScrapeRunOut]
    total: int
    page: int
    page_size: int


# ── Entity facets ────────────────────────────────────

class EntityFacet(BaseModel):
    entity_type: str
    entity_text: str
    count: int


class EntityFacetList(BaseModel):
    facets: list[EntityFacet]


# ── System ───────────────────────────────────────────

class ScrapeRequest(BaseModel):
    portal_name: str | None = None
    fetch_all: bool = False


class HealthResponse(BaseModel):
    status: str
    portals: int
    articles: int


# ── Junk pattern schemas ─────────────────────────────

JunkPatternActionType = Literal["literal_remove", "cut_from_marker"]


class JunkPatternCreate(BaseModel):
    pattern: str
    description: str | None = None
    action_type: JunkPatternActionType = "literal_remove"


class JunkPatternOut(BaseModel):
    id: int
    pattern: str
    description: str | None
    action_type: JunkPatternActionType
    created_at: datetime
    last_applied_at: datetime | None
    articles_cleaned: int

    model_config = {"from_attributes": True}


class JunkPatternPreviewItem(BaseModel):
    id: int
    title: str
    url: str
    portal_name: str | None
    published: datetime | None
    snippet: str


class JunkPatternPreview(BaseModel):
    total: int
    items: list[JunkPatternPreviewItem]


class JunkPatternBulkCreate(BaseModel):
    patterns: list[str] = Field(..., max_length=100)
    description: str | None = None
    action_type: JunkPatternActionType = "literal_remove"


class JunkPatternBulkResultItem(BaseModel):
    pattern: str
    status: Literal["created", "duplicate", "too_short"]
    id: int | None = None


class JunkPatternBulkResult(BaseModel):
    created: list[JunkPatternOut]
    skipped: list[JunkPatternBulkResultItem]
    total_created: int
    total_skipped: int


class JunkPatternUpdate(BaseModel):
    pattern: str | None = None
    description: str | None = None
    action_type: JunkPatternActionType | None = None


class JunkPatternSuggestion(BaseModel):
    portal_name: str
    lines: list[str]
    article_count: int
    score: float
    avg_position: float
    suggested_action: JunkPatternActionType
    tail_preview: list[str] = Field(default_factory=list)
    mid_article_warning: bool = False


class JunkPatternSuggestionsResponse(BaseModel):
    """Wrapper that pairs the cached suggestion list with freshness metadata."""
    suggestions: list[JunkPatternSuggestion]
    computed_at: datetime | None = None
    status: Literal["idle", "running", "failed"] = "idle"
    count: int = 0
    last_error: str | None = None


# ── Curation job schemas ─────────────────────────────

CurationJobKind = Literal["apply", "restore", "bulk_apply"]
CurationJobStatus = Literal["queued", "running", "complete", "failed", "cancelled"]
CurationJobPhase = Literal["scanning", "cleaning", "ner", "finalizing", "done"]


class CurationJobOut(BaseModel):
    id: int
    kind: CurationJobKind
    pattern_ids: list[int]
    status: CurationJobStatus
    phase: CurationJobPhase | None
    processed: int
    total: int
    changed_article_count: int
    new_entity_count: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class CurationJobList(BaseModel):
    items: list[CurationJobOut]
    total: int


class CurationJobAck(BaseModel):
    job_id: int | None = None


class BulkApplyRequest(BaseModel):
    pattern_ids: list[int] = Field(..., min_length=1, max_length=100)


class CurationApplicationOut(BaseModel):
    id: int
    job_id: int
    article_id: int
    article_title: str | None = None
    article_url: str | None = None
    portal_name: str | None = None
    pattern_id: int | None
    pattern_version_id: int | None
    pattern_text_at_apply: str | None = None
    action_type_at_apply: str | None = None
    content_before: str
    content_after: str
    bytes_removed: int
    created_at: datetime

    model_config = {"from_attributes": True}


class CurationApplicationList(BaseModel):
    items: list[CurationApplicationOut]
    total: int


# ── Article import schemas ─────────────────────────────

ImportJobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
ImportJobPhase = Literal["parsing", "inserting", "ner", "finished"]
ImportRowSeverity = Literal["error", "warning"]


class ImportRowIssue(BaseModel):
    """A single row-level validation issue, surfaced in the wizard."""
    line_number: int
    severity: ImportRowSeverity
    reason: str
    url: str | None = None


class ValidationReport(BaseModel):
    """Pre-import validation summary returned by POST /api/imports/validate."""
    file_token: str
    total_rows: int
    valid_rows: int
    duplicate_count: int
    error_count: int
    warning_count: int
    error_sample: list[ImportRowIssue]


class ImportRequest(BaseModel):
    file_token: str = Field(..., min_length=1, max_length=64)
    portal_id: int


class ImportJobAck(BaseModel):
    job_id: int


class ImportJobOut(BaseModel):
    id: int
    portal_id: int
    status: ImportJobStatus
    phase: ImportJobPhase | None
    total_rows: int
    processed: int
    inserted: int
    skipped_duplicates: int
    error_count: int
    new_entity_count: int
    error_sample: list[ImportRowIssue]
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class ImportJobList(BaseModel):
    items: list[ImportJobOut]
    total: int
