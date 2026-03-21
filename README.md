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
  - [Scheduled Scraping](#5-scheduled-scraping)
  - [Notifications](#6-notifications)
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
┌─────────────────────────────────────────────────────────────┐
│                     Docker Compose                          │
│                                                             │
│  ┌──────────┐  ┌──────────────────────┐  ┌──────────────┐  │
│  │ Frontend │  │      Backend         │  │  PostgreSQL  │  │
│  │  React   │──│  FastAPI + Scheduler │──│    :5432     │  │
│  │  :3000   │  │  + NER Pipeline      │  │              │  │
│  │          │  │       :8000          │  │              │  │
│  └──────────┘  └──────────────────────┘  └──────────────┘  │
└─────────────────────────────────────────────────────────────┘
                         │
              ┌──────────┴──────────┐
              │  Notifications      │
              │  • Email (SMTP)     │
              │  • Discord webhook  │
              └─────────────────────┘
```

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Frontend | React 19 + Vite + Material UI 6 | Dashboard, portal management, article search, charts |
| Backend | FastAPI (async) | REST API, scraper orchestration, scheduling, settings |
| Database | PostgreSQL + pg_trgm | Articles, portals, runs, NER entities, full-text search |
| ORM | SQLAlchemy 2.0 + Alembic | Async sessions, schema migrations |
| Scheduler | APScheduler | In-process cron, configurable from env vars |
| NER | spaCy (hr_core_news_lg) | Croatian named entity recognition |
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

After article content is extracted, [spaCy](https://spacy.io/) with the `hr_core_news_lg` Croatian language model runs Named Entity Recognition on each article. Extracted entities (PERSON, ORG, LOC, MISC) are stored in the `entities` table and used to power the faceted filter sidebar in the Articles page.

NER is **best-effort** — if the model isn't available or extraction fails for an article, the scrape continues without entities.

---

### 5. Scheduled Scraping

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

### 6. Notifications

On `failed` or `partial` scrape runs, the system sends alerts via:

- **Discord**: Webhook POST with embedded run summary
- **Email**: SMTP with HTML body

Configure via environment variables (see [Configuration](#configuration)).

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
| `GET` | `/api/articles/entities/facets` | NER entity facets (type + count) |
| `GET` | `/api/runs` | Scrape run history |
| `GET` | `/api/runs/{id}` | Run detail with per-portal results |
| `POST` | `/api/scrape` | Trigger manual scrape |
| `POST` | `/api/reprocess-ner` | Re-run NER on all articles (background) |
| `GET` | `/api/health` | Health check |
| `GET` | `/api/stats/articles-by-portal` | Article counts per portal (bar chart) |
| `GET` | `/api/stats/articles-by-day` | Article counts per day (area chart) |
| `GET` | `/api/stats/categories-top` | Top categories by article count |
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
│   │       └── 001_initial_schema.py
│   ├── seed.py                 # Seeds 9 Croatian portals
│   └── app/
│       ├── main.py             # FastAPI entry + lifespan (scheduler)
│       ├── config.py           # Pydantic settings from env
│       ├── database.py         # SQLAlchemy async engine + sessions
│       ├── models.py           # ORM models (7 tables)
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
- Croatian NER model (`hr_core_news_lg`) is best-effort — accuracy varies
- NER failures never block the scrape pipeline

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
