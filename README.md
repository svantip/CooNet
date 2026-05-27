# 📰 CooNet — Croatian News Aggregator

A resilient, full-stack news scraper and aggregation portal for Croatian (and any RSS-enabled) news portals. Includes a React + Material UI frontend, FastAPI backend, PostgreSQL database, NER-powered entity filters, scheduled scraping with Discord/email notifications, and Docker Compose deployment.

---

## Table of Contents

- [Quick Start (Docker)](#quick-start-docker)
- [Architecture](#architecture)
- [Web Portal Features](#web-portal-features)
- [How It Works](#how-it-works)
  - [Feed Discovery](#1-feed-discovery)
  - [RSS Parsing](#2-rss-parsing)
  - [Full Article Extraction](#3-full-article-extraction)
  - [NER Pipeline](#4-ner-pipeline)
  - [Entity Quality Scoring](#5-entity-quality-scoring)
  - [Scheduled Scraping](#6-scheduled-scraping)
  - [Notifications](#7-notifications)
- [MCP Server (LLM Integration)](#mcp-server-llm-integration)
- [API Reference](#api-reference)
- [Configuration](#configuration)
- [CLI Scraper (Legacy)](#cli-scraper-legacy)
- [Configured Portals](#configured-portals)
- [Limitations & Known Quirks](#limitations--known-quirks)
- [Development](#development)
- [Dependencies](#dependencies)

---

## Quick Start (Docker)

```bash
# 1. Copy and configure environment variables
cp .env.example .env
# Edit .env to set your Discord webhook, SMTP credentials, etc.

# 2. Start all services
docker compose up --build -d

# 3. Run database migrations
docker compose exec backend alembic upgrade head

# 4. Seed the 9 pre-configured Croatian portals
docker compose exec backend python seed.py

# 5. Open the web portal
open http://localhost:3000
```

The scraper runs automatically on a cron schedule (default: every hour). You can also trigger a scrape manually from the Dashboard.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                          Docker Compose                              │
│                                                                      │
│  ┌──────────┐  ┌──────────────────────┐  ┌──────────────┐            │
│  │ Frontend │  │      Backend         │  │  PostgreSQL  │            │
│  │  React   │──│  FastAPI + Scheduler │──│    :5432     │            │
│  │  :3000   │  │  + NER Pipeline      │  │              │            │
│  │          │  │  + MCP Server (SSE)  │  │              │            │
│  │          │  │       :8000          │  │              │            │
│  └──────────┘  └──────────────────────┘  └──────────────┘            │
└──────────────────────────────────────────────────────────────────────┘
                         │                          │
              ┌──────────┴──────────┐    ┌──────────┴─────────--─┐
              │  Notifications      │    │  MCP Clients          │
              │  • Email (SMTP)     │    │  • Claude Code/Desktop│
              │  • Discord webhook  │    │  • Any LLM agent      │
              └─────────────────────┘    └────────────────────-──┘
```

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Frontend | React 19 + Vite + Material UI 6 | Dashboard, portal management, article search, charts |
| Backend | FastAPI (async) | REST API, scraper orchestration, scheduling, settings |
| Database | PostgreSQL + pg_trgm | Articles, portals, runs, NER entities, full-text search |
| ORM | SQLAlchemy 2.0 + Alembic | Async sessions, schema migrations |
| Scheduler | APScheduler | In-process cron, configurable from env vars |
| NER | spaCy (hr_core_news_lg) | Croatian named entity recognition |
| MCP Server | FastMCP 2.x | Model Context Protocol server for LLM integration |
| Extraction | trafilatura | Universal article text extraction |
| Notifications | SMTP + Discord | Failure/partial run alerts |

---

## Web Portal Features

### Dashboard
- Total portals and articles at a glance
- Last scrape run status and timing
- "Run Scrape Now" button with live polling
- Articles over time (area chart), articles by portal (bar chart), top categories (pie chart)

### Portals Management
- Add new portals with live RSS feed discovery
- Toggle portals active/inactive
- Delete portals
- View feed URLs and last scrape timestamps

### Articles Browser
- Server-side paginated DataGrid with sortable columns
- Full-text search across titles and content (pg_trgm)
- Filter by portal, category, or NER entity
- NER entity chips (PERSON, ORG, LOC) displayed per article
- Click entity chips to filter by that entity

### Run History
- List of all scrape runs with status, timing, article counts
- Expandable per-portal logs showing success/failure details
- Error messages for failed portals

### Settings
- Edit scrape cron schedule (hour/minute) with live reschedule
- Configure Discord webhook URL with test button
- Configure SMTP email credentials with auto-detection and test button
- Dark/light theme toggle

---

## How It Works

### 1. Feed Discovery

When adding a portal (via UI or API), the system uses a **2-strategy fallback chain** to find the RSS/Atom feed:

#### Strategy 1: HTML `<link>` Tags
Fetches the portal's homepage and looks for standard RSS autodiscovery tags:
```html
<link rel="alternate" type="application/rss+xml" href="/feed" />
```

#### Strategy 2: Common Feed Paths
Tries common RSS URL patterns and validates each:
```
/rss, /feed, /rss.xml, /feed.xml, /feeds/rss,
/feeds/najnovije.xml, /feeds/latest, /atom.xml, /index.xml
```

> The original CLI scraper also has a Strategy 3: LLM fallback via Ollama. The web portal omits this since it was never needed for any of the 9 configured portals.

---

### 2. RSS Parsing

The parser handles both **RSS 2.0** and **Atom** feed formats, extracting title, URL, date, category, and summary from each entry.

**Date handling** supports multiple formats (RFC 822, ISO 8601, with/without timezones). **Encoding fix** handles feeds that declare wrong encoding (utf-16 → utf-8). **Media URL filtering** skips `.mp4`, `.mp3`, `.pdf`, `.jpg` links that aren't article pages.

---

### 3. Full Article Extraction

After collecting metadata from RSS, the scraper downloads **full article text** using [trafilatura](https://trafilatura.readthedocs.io/). trafilatura identifies the main content area using DOM structure analysis, text density scoring, and boilerplate removal — no site-specific CSS selectors needed. Achieves ~98%+ success rate across all configured portals.

Content is fetched concurrently with async HTTP (httpx with semaphore-limited concurrency of 10). If primary extraction fails, a fallback re-fetch is attempted.

---

### 4. NER Pipeline

After article content is extracted, [spaCy](https://spacy.io/) with the `hr_core_news_lg` Croatian language model runs Named Entity Recognition on each article. The pipeline extracts three entity types — **PER** (people), **ORG** (organizations), **LOC** (locations) — and applies extensive Croatian-specific post-processing:

- **Lemma-based deduplication** — groups inflected forms ("Trumpa", "Trumpu" → "Trump")
- **Canonical corrections** — fixes known spaCy lemmatizer errors (e.g. "Teslu" → "Tesla", "Osijeka" → "Osijek")
- **Entity type overrides** — corrects misclassified types (e.g. "Iran" tagged as PER → LOC, "Hamas" as PER → ORG)
- **Multi-layer blocklist** — removes portal boilerplate, social media platforms, demonyms, generic nouns, and regex-matched noise (URLs, all-caps strings, numbers)
- **Subname deduplication** — if both "Trump" and "Donald Trump" appear, keeps only the shorter canonical form
- **Frequency ranking** — keeps top 15 entities per article, ranked by mention count

Entities are stored in the `entities` table and power the faceted filter sidebar in the Articles page, the MCP server's entity tools, and trend analysis.

NER is **best-effort** — if the model isn't available or extraction fails for an article, the scrape continues without entities. Re-run NER on all articles via `POST /api/reprocess-ner`.

#### Extraction-Time Structural Heuristics

The blocklist uses category-level rules rather than individual entries wherever possible:

| Rule | What it catches |
|------|----------------|
| Demonym suffix regex (`anac`, `anka`, `anin`, ...) | All Croatian demonym forms (Amerikanac, Mađar, Švicarac, etc.) |
| Slash regex (`/`) | All attributions (V.K./HRT, Pixsell/..., Instagram/...) |
| Score regex (`\d+:\d+`) | Sports scores (7:0, 14:26, etc.) |
| Trailing period (`\.\s*$`) | Malformed entities (BiH., etc.) |
| Foto prefix (`^foto\s`) | Photo attributions (Foto Instagram, Foto AFP, etc.) |

The exact blocklist is reserved for ~40 items that can't be caught structurally: portal names, platforms, wire services, zodiac signs, and persistent spaCy misclassifications.

---

### 5. Entity Quality Scoring

The spaCy Croatian model misclassifies common nouns as proper nouns at a rate of ~2-5%. With 72k+ articles, this produces thousands of garbage entities. The extraction-time blocklist catches known categories, but novel garbage still leaks through. A **query-time quality scoring system** acts as a second filter layer.

#### How It Works

A PostgreSQL **materialized view** (`entity_quality`) pre-computes a 0.0-1.0 quality score for every unique `(entity_type, entity_text)` pair in the database. The score combines three independent signals:

| Signal | Weight | Logic |
|--------|--------|-------|
| **Article count** | 0.4 | Entities in <3 distinct articles score 0 immediately (kills the long tail of one-off misclassifications). Scales linearly up to 20 articles. |
| **Type consistency** | 0.4 | What fraction of an entity's total mentions belong to its most common type? Real entities are consistent ("Zagreb" = 95% LOC). Ambiguous words split across types score low ("Milan" = PER/ORG/LOC split). |
| **Structural bonus** | 0.2 | Multi-word entities get full bonus (almost always real). Single-word non-PER entities get half. Single-word PER entities get zero (most likely to be garbage). |

**Combined formula:**
```
quality_score = CASE
    WHEN article_count < 3 THEN 0.0
    ELSE LEAST(1.0,
        0.4 * min(article_count / 20.0, 1.0) +
        0.4 * type_consistency +
        0.2 * structural_bonus
    )
END
```

**Example scores:**

| Entity | Score | Passes 0.3? |
|--------|-------|-------------|
| Andrej Plenković (PER, 4000+ articles) | 0.98 | Yes |
| Zagreb (LOC, 7400+ articles) | 0.90 | Yes |
| HDZ (ORG, 2100+ articles) | 0.90 | Yes |
| IZNENADIT (1 article) | 0.00 | No |
| Melbourne as PER (13 articles, low consistency) | 0.29 | No |

#### API Integration

All four entity-facing endpoints accept a `min_quality` query parameter (default: `0.3`):
- `GET /api/stats/trending-entities?min_quality=0.3`
- `GET /api/stats/entity-trends?min_quality=0.3`
- `GET /api/stats/entity-portal-matrix?min_quality=0.3`
- `GET /api/articles/entities/facets?min_quality=0.3`

Set `min_quality=0` to disable filtering. Raise it (e.g. `0.5`) for stricter results.

#### View Refresh

The materialized view is refreshed automatically (with `CONCURRENTLY` to avoid blocking reads):
- After each scrape that produces new articles (`worker.py`)
- After NER reprocessing (`reprocess_ner.py`)

The unique index on `(entity_type, entity_text)` enables concurrent refresh and fast lookups.

#### Why Two Layers?

Neither layer alone is sufficient:
- **Extraction-time rules** catch high-volume systematic garbage (zodiac signs, demonyms, attributions) that would otherwise score well in the quality view.
- **Query-time scoring** catches the long tail of novel garbage that no hand-maintained blocklist can anticipate — one-off misclassifications, ambiguous words, low-frequency noise.

Together, the two layers cover both systematic and novel entity noise.

---

### 6. Scheduled Scraping

[APScheduler](https://apscheduler.readthedocs.io/) runs inside the FastAPI process with a configurable cron trigger:

```env
SCRAPE_CRON_HOUR=*/1    # Every hour (default)
SCRAPE_CRON_MINUTE=0
```

Each run creates a `scrape_runs` record with per-portal results in `scrape_run_portals`. The full pipeline per portal:
1. Health-check the saved feed URL (re-discover if stale)
2. Fetch and parse the RSS feed
3. Filter by `last_scraped` timestamp (incremental)
4. Deduplicate against existing articles by URL
5. Fetch full content via trafilatura
6. Run NER on content
7. Save articles + entities to PostgreSQL
8. Update portal's `last_scraped` timestamp

Portals are **isolated** — one portal failing doesn't stop the others.

---

### 7. Notifications

On `failed` or `partial` scrape runs, the system sends alerts via:

- **Discord**: Webhook POST with embedded run summary
- **Email**: SMTP with HTML body

Configure via environment variables (see [Configuration](#configuration)).

---

## MCP Server (LLM Integration)

CooNet exposes its news database over the **Model Context Protocol (MCP)** — an open standard that lets any compatible LLM or agent query Croatian news articles using natural language.

### Quick Start

```bash
# 1. Install the package
pip install coonet-mcp

# 2. Add config — all you need is a database connection string
```

**Claude Code** — place `.mcp.json` at your project root:

```json
{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://coonet:coonet_dev@localhost:5432/coonet"
      }
    }
  }
}
```

**Claude Desktop** — add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://coonet:coonet_dev@localhost:5432/coonet"
      }
    }
  }
}
```

That's it. The package connects directly to your database and exposes 8 tools that your LLM discovers automatically.

### Available Tools

| Tool | Description |
|------|-------------|
| `get_stats()` | Database statistics: total articles, portals, entity count, date range |
| `list_portals()` | All portals with IDs and status |
| `list_categories()` | All distinct article categories |
| `search_articles(...)` | Keyword search with portal, category, date filters |
| `get_article(id)` | Full article content by ID with optional NER entities |
| `get_entity_mentions(...)` | Most frequently mentioned entities (PER/ORG/LOC) |
| `get_entity_co_occurrences(...)` | Entities that co-occur with a given entity (relationship discovery) |
| `get_articles_by_entity(...)` | Articles mentioning a specific entity via NER tags |

See the **MCP Connect** page in the web UI for the full tool reference and example queries.

---

## API Reference

All endpoints are prefixed with `/api`. Interactive docs at `http://localhost:8000/docs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/portals` | List all portals |
| `POST` | `/api/portals` | Add portal (triggers feed discovery) |
| `PATCH` | `/api/portals/{id}` | Toggle active/inactive |
| `DELETE` | `/api/portals/{id}` | Remove a portal |
| `GET` | `/api/articles` | Search/filter/paginate articles |
| `GET` | `/api/articles/categories` | List distinct categories |
| `GET` | `/api/articles/entities/facets` | NER entity facets (type + count), filtered by `min_quality` |
| `GET` | `/api/runs` | Scrape run history |
| `GET` | `/api/runs/{id}` | Run detail with per-portal results |
| `POST` | `/api/scrape` | Trigger manual scrape |
| `POST` | `/api/reprocess-ner` | Re-run NER on all articles (background) |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/stats/articles-by-portal` | Article counts per portal (bar chart) |
| `GET` | `/api/stats/articles-by-day` | Article counts per day (area chart) |
| `GET` | `/api/stats/categories-top` | Top categories by article count |
| `GET` | `/api/stats/trending-entities` | Entities spiking above their baseline, filtered by `min_quality` |
| `GET` | `/api/stats/entity-trends` | Entity mention counts over time, filtered by `min_quality` |
| `GET` | `/api/stats/entity-portal-matrix` | Entity x portal cross-tabulation heatmap, filtered by `min_quality` |
| `GET` | `/api/settings` | Read runtime settings (masked) |
| `PUT` | `/api/settings` | Update runtime settings |
| `POST` | `/api/settings/test-discord` | Validate and ping Discord webhook |
| `POST` | `/api/settings/test-email` | Validate and send test email via SMTP |

### Article Search Parameters

| Param | Type | Description |
|-------|------|-------------|
| `search` | string | Full-text search across title and content |
| `portal_id` | int | Filter by portal |
| `category` | string | Filter by category |
| `entity_text` | string | Filter by NER entity text |
| `entity_type` | string | Filter by NER entity type (PERSON, ORG, LOC) |
| `date_from` | string | Filter articles published on or after this date |
| `date_to` | string | Filter articles published on or before this date |
| `page` | int | Page number (default 1) |
| `page_size` | int | Page size (default 20, max 100) |

---

## Configuration

All configuration is via environment variables (`.env` file):

```env
# Database
POSTGRES_USER=coonet
POSTGRES_PASSWORD=coonet_dev
POSTGRES_DB=coonet
DATABASE_URL=postgresql+asyncpg://coonet:coonet_dev@db:5432/coonet

# Backend
SECRET_KEY=change-me-in-production
CORS_ORIGINS=http://localhost:3000

# Scraper schedule (APScheduler cron)
SCRAPE_CRON_HOUR=*/1
SCRAPE_CRON_MINUTE=0
SCRAPE_MAX_WORKERS=8

# Discord notifications (optional)
DISCORD_WEBHOOK_URL=

# Email notifications (optional)
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_TO=
```

---

## Project Structure

```
coonet/
├── docker-compose.yml          # PostgreSQL + FastAPI + React
├── .env.example                # Environment variable template
├── .gitignore
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt        # FastAPI, SQLAlchemy, trafilatura, spaCy, etc.
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py              # Async migration config
│   │   └── versions/
│   │       ├── 001_initial_schema.py
│   │       ├── ...
│   │       └── 005_entity_quality_view.py
│   ├── seed.py                 # Seeds 9 Croatian portals
│   └── app/
│       ├── main.py             # FastAPI entry + lifespan (scheduler)
│       ├── config.py           # Pydantic settings from env
│       ├── database.py         # SQLAlchemy async engine + sessions
│       ├── models.py           # ORM models (7 tables)
│       ├── quality.py          # Entity quality materialized view integration
│       ├── schemas.py          # Pydantic request/response schemas
│       ├── runtime_settings.py # DB-backed settings with env fallback
│       ├── api/
│       │   ├── portals.py      # Portal CRUD + feed discovery
│       │   ├── articles.py     # Search, filter, paginate, entity facets
│       │   ├── runs.py         # Scrape run history
│       │   ├── system.py       # Health, stats, trigger scrape
│       │   └── settings.py     # Runtime settings CRUD + test endpoints
│       └── scraper/
│           ├── feed_discovery.py   # HTML link + common path strategies
│           ├── rss_parser.py       # RSS/Atom parsing with date handling
│           ├── content_fetcher.py  # Async trafilatura extraction
│           ├── ner_pipeline.py     # spaCy NER processing
│           ├── worker.py           # Main scrape orchestrator
│           ├── scheduler.py        # APScheduler cron config
│           └── notifier.py         # Discord + email alerts
│
├── mcp-server/                     # Standalone MCP server package
│   ├── pyproject.toml
│   └── src/coonet_mcp/
│       ├── server.py               # FastMCP tools, resources, instructions
│       ├── models.py               # Read-only SQLAlchemy models
│       ├── database.py             # Async session factory
│       └── cli.py                  # CLI entry point (stdio/sse/streamable-http)
│
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   ├── vite.config.ts          # Dev proxy to backend
│   ├── tsconfig.json
│   └── src/
│       ├── main.tsx            # React root + theme provider
│       ├── App.tsx             # Routes
│       ├── api/client.ts       # Typed API client
│       ├── theme/
│       │   └── ThemeContext.tsx # Dark/light mode context + MUI theme
│       ├── components/
│       │   ├── Layout.tsx      # AppBar + sidebar navigation
│       │   └── CooNetLogo.tsx  # Logo component
│       └── pages/
│           ├── Dashboard.tsx   # Overview + charts + manual scrape trigger
│           ├── Portals.tsx     # Portal management
│           ├── Articles.tsx    # DataGrid + NER filters
│           ├── RunHistory.tsx  # Run logs
│           └── Settings.tsx    # Runtime settings management
│
└── scraper.py                  # Legacy CLI scraper (standalone)
```

---

## CLI Scraper (Legacy)

The original standalone CLI scraper (`scraper.py`) is preserved for quick ad-hoc use:

```bash
pip install -r requirements.txt

python3 scraper.py add https://www.index.hr   # Discover and add portal
python3 scraper.py scrape                       # Scrape all portals
python3 scraper.py scrape --all                 # Ignore timestamps
python3 scraper.py list                         # Show configured portals
```

The CLI scraper writes to `portals.json` and `articles.json` (file-based). It includes:
- Retry with exponential backoff (3 attempts)
- Atomic file writes (no corrupt JSON on crash)
- Automatic `.bak` backups
- Corrupt JSON auto-recovery
- Feed health check with auto re-discovery
- Per-portal error isolation
- LLM fallback (Ollama) for feed discovery

---

## Configured Portals

9 pre-configured Croatian news portals (seeded via `seed.py`):

| Portal | Feed URL | Typical Feed Size |
|---|---|---|
| index.hr | `/rss` | ~150 articles |
| 24sata.hr | `/feeds/najnovije.xml` | ~20 articles |
| jutarnji.hr | `/feed` | ~50 articles |
| dnevnik.hr | `/rss` | ~10 articles |
| vijesti.hrt.hr | `/feed.xml` | ~33 articles |
| net.hr | `/feed` | ~50 articles |
| n1info.hr | `/feed` | ~50 articles |
| vecernji.hr | `/feeds/latest` | ~20 articles |
| glasistre.hr | `/rss.xml` | unknown |

> **Feed window:** Most feeds contain only today's articles (rolling window). The scraper should run at least once daily.

---

## Limitations & Known Quirks

### Portals That Don't Work
- **nacional.hr** — Cloudflare 403 on all feed paths
- **klik.hr** — JS-rendered SPA, trafilatura only ~4% success
- **vlada.gov.hr** — Wrong encoding declaration
- **hina.hr** — Blazor SPA, paid news agency, no public RSS

### Content Extraction
- trafilatura achieves ~98%+ success on standard server-rendered article pages
- Fails on pure JavaScript SPAs and media-only URLs (.mp4, .mp3)

### NER
- Croatian NER model (`hr_core_news_lg`) is best-effort — accuracy varies by portal and article style
- Two-layer quality system: extraction-time structural heuristics (demonym regex, slash/score/foto patterns, blocklist) + query-time materialized view scoring (article count, type consistency, structural bonus)
- Entity quality view is auto-refreshed after each scrape and NER reprocessing
- All entity API endpoints filter by `min_quality=0.3` by default — set to `0` to see unfiltered results
- NER failures never block the scrape pipeline
- Re-run `POST /api/reprocess-ner` after updating the NER pipeline to apply changes to existing articles

---

## Development

### Running without Docker

**Backend:**
```bash
cd backend
pip install -r requirements.txt
python -m spacy download hr_core_news_lg

# Start PostgreSQL separately, then:
export DATABASE_URL=postgresql+asyncpg://scraper:scraper_secret@localhost:5432/coonet
alembic upgrade head
python seed.py
uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev   # Proxies /api to localhost:8000
```

### Database Migrations

```bash
cd backend
alembic upgrade head       # Apply migrations
alembic downgrade -1       # Rollback last migration
alembic revision --autogenerate -m "description"  # New migration
```

---

## Dependencies

### Backend
| Package | Purpose |
|---|---|
| fastapi + uvicorn | Async web framework + ASGI server |
| sqlalchemy + asyncpg | Async ORM + PostgreSQL driver |
| alembic | Database migrations |
| trafilatura | Article text extraction |
| httpx | Async HTTP client |
| apscheduler | In-process cron scheduler |
| spacy | Named entity recognition |
| aiosmtplib | Async email sending |
| pydantic + pydantic-settings | Validation + environment-based configuration |
| python-multipart | Form data parsing for FastAPI |
| fastmcp | MCP server framework (standalone package in `mcp-server/`) |

### Frontend
| Package | Purpose |
|---|---|
| react + react-dom | UI framework |
| @mui/material + @mui/x-data-grid | Material UI components + data table |
| @mui/icons-material | Material UI icon set |
| @emotion/react + @emotion/styled | CSS-in-JS styling engine (MUI peer dep) |
| react-router-dom | Client-side routing |
| recharts | Dashboard charts (area, bar, pie) |
| axios | HTTP client |
| vite + typescript | Build tool + type checking |

**Python version:** 3.12+  
**Node version:** 20+
