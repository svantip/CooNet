from datetime import datetime

from pydantic import BaseModel, HttpUrl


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
    id: int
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


# ── Notification schemas ────────────────────────────

class NotificationConfigCreate(BaseModel):
    type: str
    config: dict
    is_active: bool = True
    notify_on: list[str] = ["failure"]


class NotificationConfigOut(BaseModel):
    id: int
    type: str
    config: dict
    is_active: bool
    notify_on: list[str]

    model_config = {"from_attributes": True}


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
