# CooNet — Comprehensive Technical Overview

## What Is CooNet?

CooNet is a **Croatian news aggregation platform** that automatically collects,
processes, and presents articles from major Croatian news portals. It scrapes
RSS/Atom feeds on a cron schedule, extracts full article content, runs Named
Entity Recognition (NER) to identify people, organizations, and locations
mentioned in each article, and exposes everything through a dashboard with
full-text search, analytics charts, and entity-based faceted browsing.

Think of it as a self-hosted, Croatia-specific Google News with built-in NLP.

---

## Architecture at a Glance

```
┌──────────────────────────────────────────────────────────────────┐
│                         Browser (React SPA)                      │
│  Dashboard │ Articles │ Portals │ Run History │ Settings         │
└──────────────┬───────────────────────────────────────────────────┘
               │  HTTP (port 9080)
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                     Nginx (reverse proxy)                        │
│  • Serves static React build                                     │
│  • Proxies /api/* → backend:8000                                 │
│  • HTTP Basic Auth gate                                          │
└──────────────┬───────────────────────────────────────────────────┘
               │  HTTP (internal Docker network)
               ▼
┌──────────────────────────────────────────────────────────────────┐
│                   FastAPI Backend (Python)                       │
│                                                                  │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │  REST API   │  │  Scheduler   │  │  Scraper Pipeline      │   │
│  │  (5 routers)│  │  (APScheduler│  │  RSS → Content → NER   │   │
│  │             │  │   cron job)  │  │  → DB → Notify         │   │
│  └──────┬──────┘  └──────┬───────┘  └────────────┬───────────┘   │
│         │                │                        │              │
│         ▼                ▼                        ▼              │
│  ┌─────────────────────────────────────────────────────────────┐ │
│  │              SQLAlchemy 2.0 Async ORM                       │ │
│  └──────────────────────────┬──────────────────────────────────┘ │
└─────────────────────────────┼────────────────────────────────────┘
                              │  asyncpg (async PostgreSQL driver)
                              ▼
                  ┌───────────────────────┐
                  │   PostgreSQL 16       │
                  │   7 tables            │
                  │   pg_trgm fuzzy search│
                  └───────────────────────┘
```

---

## Tech Stack — What and Why

### Backend: Python + FastAPI

| Technology           | Version | Problem It Solves           | Why This Over Alternatives                                                                                                                                              |
| -------------------- | ------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **FastAPI**          | 0.115   | REST API framework          | Async-native, automatic OpenAPI docs, Pydantic validation built-in. Faster than Django REST / Flask for async workloads.                                                |
| **SQLAlchemy 2.0**   | 2.0     | Database ORM                | The standard Python ORM. Version 2.0 adds native async support with `AsyncSession`, avoiding the need for sync-to-async wrappers.                                       |
| **asyncpg**          | 0.30    | PostgreSQL driver           | Fastest async PostgreSQL driver for Python. 3–5× faster than psycopg2 in benchmarks. Required for SQLAlchemy async.                                                     |
| **Pydantic**         | 2.10    | Request/response validation | Automatic type coercion, validation, and serialization. Integrated with FastAPI — one schema defines both validation rules and API docs.                                |
| **Alembic**          | 1.14    | Database migrations         | The SQLAlchemy companion for schema versioning. Generates migration scripts from model changes, runs them on startup.                                                   |
| **APScheduler**      | 3.10    | Cron scheduling             | Lightweight in-process scheduler. Avoids external dependencies (Celery + Redis/RabbitMQ). Supports live rescheduling without app restart.                               |
| **httpx**            | 0.28    | Async HTTP client           | Modern async HTTP client with connection pooling, timeouts, and redirect following. Used for RSS fetching, content downloading, and Discord webhooks.                   |
| **trafilatura**      | 2.0     | Article text extraction     | Best-in-class library for extracting main article text from HTML. Strips ads, navigation, sidebars, and boilerplate. Far more accurate than BeautifulSoup + heuristics. |
| **spaCy**            | 3.8     | Named Entity Recognition    | Industrial-strength NLP library. The `hr_core_news_lg` model is specifically trained on Croatian text — critical since this is a Croatian news aggregator.              |
| **aiosmtplib**       | 3.0     | Email notifications         | Async SMTP client. Non-blocking email sending that doesn't stall the scrape pipeline.                                                                                   |
| **python-multipart** | 0.0     | Form data parsing           | Required by FastAPI for file uploads and form-encoded request bodies.                                                                                                   |

### Frontend: React + TypeScript + Material UI

| Technology            | Version | Problem It Solves   | Why This Over Alternatives                                                                                                                                       |
| --------------------- | ------- | ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **React**             | 19      | UI framework        | Component-based architecture, massive ecosystem, excellent TypeScript support.                                                                                   |
| **TypeScript**        | 5.7     | Type safety         | Catches API contract mismatches at compile time. Every API response has a typed interface matching the backend Pydantic schema.                                  |
| **Vite**              | 6.1     | Build tool          | 10–100× faster than Webpack for development (native ESM). Sub-second hot module replacement. Production builds are optimized and tree-shaken.                    |
| **Material UI (MUI)** | 6.4     | Component library   | Comprehensive design system with 50+ components. Includes DataGrid (tables with sorting/pagination), theming, responsive grid, and accessibility out of the box. |
| **MUI DataGrid**      | 7.24    | Data tables         | Server-side pagination, column sorting, and row expansion for the Articles and Run History pages. Handles thousands of rows efficiently.                         |
| **Recharts**          | 3.8     | Charts              | Declarative React charting built on D3. Used for the Dashboard's area chart (articles over time), pie chart (categories), and bar chart (articles per portal).   |
| **Axios**             | 1.7     | HTTP client         | Promise-based HTTP client with interceptors and request/response transforms. Cleaner API than `fetch()` for typed responses.                                     |
| **React Router**      | 7.1     | Client-side routing | SPA navigation between Dashboard, Articles, Portals, Run History, and Settings pages without full page reloads.                                                  |

### Database: PostgreSQL 16

| Feature Used                  | Problem It Solves                                                                                  |
| ----------------------------- | -------------------------------------------------------------------------------------------------- |
| **JSONB columns**             | Flexible notification config storage without schema changes                                        |
| **ARRAY columns**             | Multi-value `notify_on` field (e.g., `["failure", "partial"]`)                                     |
| **pg_trgm extension**         | Fuzzy full-text search on article titles and content via GIN trigram indexes                       |
| **Foreign keys with CASCADE** | Deleting a portal automatically removes all its articles, entities, and run results                |
| **DateTime with timezone**    | All timestamps are timezone-aware (UTC) — critical for correct `since` filtering across time zones |

**Why PostgreSQL over alternatives:**

- **vs SQLite**: Need concurrent writes (scheduler + API), JSONB, ARRAY, pg_trgm
- **vs MySQL**: PostgreSQL has superior JSONB support, GIN indexes, and async driver ecosystem
- **vs MongoDB**: Relational data (portals → articles → entities) is inherently structured; SQL queries for faceting/aggregation are simpler

### Infrastructure: Docker + Nginx + GitHub Actions

| Technology                    | Problem It Solves           | Why This Over Alternatives                                                                                                          |
| ----------------------------- | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| **Docker Compose**            | Multi-service orchestration | Single command to run DB + backend + frontend. Consistent across dev/staging/prod.                                                  |
| **Nginx**                     | Production web server       | Serves static React build, reverse-proxies API, provides HTTP Basic Auth. 10× more efficient than Vite dev server for static files. |
| **GitHub Actions**            | CI/CD pipeline              | Free for public repos, native GitHub integration, no external service needed (vs Jenkins, CircleCI).                                |
| **GitHub Container Registry** | Docker image hosting        | Free with GitHub, authenticated via `GITHUB_TOKEN`, no separate Docker Hub account needed.                                          |

---

## How It Works — End to End

### 1. The Scraping Pipeline

This is the core of the application. Every hour (configurable), the scheduler
triggers a scrape cycle:

```
                    ┌──────────────┐
                    │  APScheduler │
                    │  cron trigger│
                    └──────┬───────┘
                           │
                           ▼
              ┌────────────────────────┐
              │  run_scrape()          │
              │  Load active portals   │
              │  Create ScrapeRun      │
              └────────────┬───────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
         ┌─────────┐ ┌─────────┐ ┌─────────┐
         │Portal A │ │Portal B │ │Portal C │  ← Error isolation:
         │(Index)  │ │(24sata) │ │(N1)     │    each runs independently
         └────┬────┘ └────┬────┘ └────┬────┘
              │            │            │
              ▼            ▼            ▼
    ┌──────────────────────────────────────────┐
    │  Per-portal pipeline:                     │
    │                                           │
    │  1. verify_feed() — is RSS URL alive?     │
    │     └→ discover_feed() if stale           │
    │                                           │
    │  2. fetch_articles_from_feed()            │
    │     └→ Parse RSS/Atom XML                 │
    │     └→ Filter by last_scraped date        │
    │     └→ Skip media URLs (.mp4, .pdf)       │
    │                                           │
    │  3. _deduplicate_articles()               │
    │     └→ Query DB for existing URLs         │
    │     └→ Keep only new articles             │
    │                                           │
    │  4. fetch_articles_content_batch()        │
    │     └→ Download full HTML (8 concurrent)  │
    │     └→ Extract text via trafilatura       │
    │                                           │
    │  5. _store_articles_with_ner()            │
    │     └→ INSERT article to DB               │
    │     └→ extract_entities() via spaCy       │
    │     └→ INSERT entities (best-effort)      │
    │                                           │
    │  6. Update portal.last_scraped            │
    └──────────────────────────────────────────┘
              │
              ▼
    ┌──────────────────────┐
    │  Finalize ScrapeRun  │
    │  status: success /   │
    │    partial / failed  │
    └──────────┬───────────┘
               │
               ▼
    ┌──────────────────────┐
    │  notify_run_result() │
    │  Discord + Email     │
    │  (only on failure)   │
    └──────────────────────┘
```

**Key design decisions in the pipeline:**

| Decision                        | Why                                                                                                                                                                                                 |
| ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Per-portal error isolation**  | If Index.hr's feed is down, 24sata.hr must still be scraped. Exceptions are caught per-portal; the run gets status `"partial"` instead of `"failed"`.                                               |
| **Best-effort NER**             | spaCy model loading can fail, or individual articles can cause NER errors. These are logged but never prevent the article from being saved. Articles are the primary data; entities are enrichment. |
| **Incremental scraping**        | Each portal tracks `last_scraped` timestamp. Only articles newer than this are fetched, avoiding re-processing. The `fetch_all` flag overrides this for manual full re-scrapes.                     |
| **URL-based deduplication**     | Article URLs are unique in the database. Before inserting, the pipeline queries existing URLs and filters duplicates. This prevents double-counting even if feeds overlap or dates are unreliable.  |
| **Concurrent content fetching** | Full article text is fetched with a semaphore-limited pool (8 concurrent). This balances speed against overwhelming target servers.                                                                 |
| **Feed auto-recovery**          | If a portal's RSS feed URL stops responding, the worker automatically re-discovers it by parsing the portal's HTML for `<link>` tags or trying common paths (`/rss`, `/feed.xml`, etc.).            |

### 2. The API Layer

Five routers serve the frontend:

| Router     | Mount Point     | Purpose                                                                                                |
| ---------- | --------------- | ------------------------------------------------------------------------------------------------------ |
| `system`   | `/api/`         | Health check, dashboard stats (articles-by-day, by-portal, top-categories), manual scrape/NER triggers |
| `articles` | `/api/articles` | Search, filter, paginate articles. Entity facets for sidebar chips. Category listing.                  |
| `portals`  | `/api/portals`  | CRUD for news sources. Auto-discovers feed URL on create.                                              |
| `runs`     | `/api/runs`     | Scrape run history with per-portal details and log output.                                             |
| `settings` | `/api/settings` | Read/update runtime config. Test Discord webhook and SMTP connectivity.                                |

**Runtime settings architecture:**

```
Frontend Settings page
    │
    ▼ PUT /api/settings
    │
    ▼
┌─────────────────────────────────────┐
│  runtime_settings.py                │
│                                     │
│  get_setting(db, key):              │
│    1. Check app_settings table      │  ← DB override (highest priority)
│    2. Fall back to env_settings     │  ← .env / environment variable
│    3. Return "" if unknown          │  ← empty default
│                                     │
│  Sensitive keys (smtp_password,     │
│  discord_webhook_url) are masked    │
│  in API responses: "••••last4"      │
└─────────────────────────────────────┘
```

This two-tier system means you can configure the scrape schedule, Discord
webhook, and SMTP credentials from the UI without restarting the application.
When the cron schedule changes, the scheduler is live-rescheduled.

### 3. The Frontend

A single-page React application with five pages:

| Page            | What It Shows                                                                                                                      | Key Interactions                                             |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| **Dashboard**   | KPI cards (portals, articles, last run status), area chart (14-day trend), pie chart (categories), bar chart (articles per portal) | Manual "Scrape Now" button with polling for completion       |
| **Articles**    | Full-text search, filter by portal/category/entity, paginated DataGrid, article preview modal                                      | Debounced search (400ms), clickable entity chips to filter   |
| **Portals**     | Card grid of news sources with active toggle, add/delete dialogs                                                                   | Auto feed discovery on add; toggle enables/disables scraping |
| **Run History** | Expandable list of scrape runs → per-portal results → log output                                                                   | Drill-down from run → portal → raw logs                      |
| **Settings**    | Scrape schedule, Discord webhook, SMTP config, theme toggle                                                                        | Test buttons for Discord/email; live schedule update         |

**Theme system:** Light/dark mode with localStorage persistence and system
preference detection. Custom MUI theme with consistent color palette across
all components.

---

## Database Schema

```
┌──────────────┐       ┌──────────────────┐       ┌──────────────┐
│   portals    │       │    articles      │       │   entities   │
├──────────────┤       ├──────────────────┤       ├──────────────┤
│ id (PK)      │◄──┐   │ id (PK)          │◄──┐   │ id (PK)      │
│ name (unique)│   │   │ portal_id (FK)───┘   │   │ article_id───┘
│ base_url     │   │   │ title                │   │ entity_type  │
│ feed_url     │   │   │ url (unique)         │   │ entity_text  │
│ is_active    │   │   │ published            │   │ start_char   │
│ last_scraped │   │   │ category             │   │ end_char     │
│ created_at   │   │   │ summary              │   └──────────────┘
└──────────────┘   │   │ content              │
                   │   │ scraped_at           │
                   │   └──────────────────────┘
                   │
┌──────────────┐   │   ┌────────────────────┐
│ scrape_runs  │   │   │ scrape_run_portals │
├──────────────┤   │   ├────────────────────┤
│ id (PK)      │◄──┼───│ run_id (FK)        │
│ started_at   │   │   │ portal_id (FK)─────┘
│ finished_at  │   │   │ status             │
│ status       │   │   │ articles_found     │
│ trigger      │   │   │ articles_new       │
│ total_portals│   │   │ content_fetched    │
│ total_articles│  │   │ error_message      │
│ total_errors │   │   │ log_output         │
│ summary      │   │   └────────────────────┘
└──────────────┘   │
                   │   ┌──────────────────┐
                   │   │  app_settings    │
                   │   ├──────────────────┤
                   │   │ key (PK)         │
                   │   │ value            │
                   │   └──────────────────┘
                   │
                   │   ┌────────────────────────┐
                   │   │ notification_config     │
                   │   ├────────────────────────┤
                   │   │ id (PK)                │
                   │   │ type                   │
                   │   │ config (JSONB)         │
                   │   │ is_active              │
                   │   │ notify_on (ARRAY)      │
                   │   └────────────────────────┘

Indexes:
  • articles.url          — UNIQUE (deduplication)
  • articles.published    — BTREE (date range queries)
  • articles.portal_id    — BTREE (portal filtering)
  • articles.title        — GIN pg_trgm (fuzzy text search)
  • articles.content      — GIN pg_trgm (full-text search)
  • entities.(type, text) — BTREE (entity faceting)
```

---

## Key Problems and How They're Solved

### Problem 1: "How do I aggregate news from many sources with different feed formats?"

**Solution:** Dual-format RSS/Atom parser (`rss_parser.py`) with fallback date
parsing (RFC 2822, ISO 8601, custom formats), CDATA stripping, HTML cleanup,
and category extraction from URL paths when feeds omit categories.

**Why XML parsing over a library like `feedparser`?** The built-in
`xml.etree.ElementTree` is faster, has no dependencies, and gives full control
over edge cases in Croatian feeds (encoding mismatches, non-standard date
formats, CDATA wrapping).

### Problem 2: "Feeds break. URLs change. Portals go down."

**Solution:** Feed health check + auto-recovery (`feed_discovery.py`). Before
scraping, the worker verifies the feed URL is alive. If not, it tries to
re-discover the feed from the portal's HTML `<link>` tags and common paths
(`/rss`, `/feed.xml`, `/feeds/najnovije.xml`). Per-portal error isolation
ensures one broken portal doesn't block the others.

### Problem 3: "RSS feeds only have summaries, not full article text."

**Solution:** trafilatura (`content_fetcher.py`) downloads each article's HTML
and extracts the main text content, stripping ads, navigation, footers, and
boilerplate. It uses a two-attempt strategy: trafilatura's own fetcher first,
then httpx + trafilatura extraction as fallback. Content fetching is
semaphore-limited to 8 concurrent requests to avoid overwhelming target servers.

### Problem 4: "I want to search articles by the people and places mentioned in them."

**Solution:** spaCy NER pipeline (`ner_pipeline.py`) with the `hr_core_news_lg`
Croatian language model. Extracts PERSON, ORGANIZATION, and LOCATION entities.
Entities are lemmatized (e.g., "hrvatskog" → "Hrvatski") and deduplicated
per-article. The frontend shows entity chips on each article and provides
entity-based faceted filtering.

### Problem 5: "I want to know when scraping fails without checking the dashboard."

**Solution:** Discord webhook + SMTP email notifications (`notifier.py`).
Notifications are only sent on failure or partial failure (not success — to
avoid spam). The message includes run status, article/error counts, and
per-portal error details. SMTP auto-discovers the server from the email domain.

### Problem 6: "I need to change the scrape schedule without restarting the app."

**Solution:** Two-tier runtime settings (`runtime_settings.py`). Database
values override environment defaults. When the cron schedule is updated via the
Settings page, `APScheduler` is live-rescheduled — the cron trigger is replaced
without stopping the scheduler or restarting the app.

### Problem 7: "I need a secure deployment on a shared faculty server."

**Solution:** Production Docker Compose (`docker-compose.prod.yml`) with:

- Pre-built images from GitHub Container Registry (no source code on server)
- Nginx reverse proxy with HTTP Basic Auth
- Only one port exposed (9080) — database and backend are internal-only
- Project-scoped Docker network to avoid conflicts with other users' containers
- GitHub Actions pipeline: push to `main` → build → push → SSH deploy

---

## Default News Portals

CooNet ships with 9 pre-seeded Croatian news portals:

| Portal        | URL            | Feed Type |
| ------------- | -------------- | --------- |
| Index.hr      | index.hr       | RSS 2.0   |
| 24sata        | 24sata.hr      | RSS 2.0   |
| Jutarnji list | jutarnji.hr    | RSS 2.0   |
| Dnevnik.hr    | dnevnik.hr     | RSS 2.0   |
| HRT Vijesti   | vijesti.hrt.hr | RSS 2.0   |
| Net.hr        | net.hr         | RSS 2.0   |
| N1 Info       | n1info.hr      | RSS 2.0   |
| Večernji list | vecernji.hr    | RSS 2.0   |
| Glas Istre    | glasistre.hr   | RSS 2.0   |

Additional portals can be added through the UI — feed URLs are auto-discovered.

---

## Project Structure

```
CooNet/
├── backend/
│   ├── app/
│   │   ├── api/                  # REST endpoints
│   │   │   ├── articles.py       #   Search, filter, entity facets
│   │   │   ├── portals.py        #   CRUD + feed discovery
│   │   │   ├── runs.py           #   Scrape history
│   │   │   ├── system.py         #   Health, stats, triggers
│   │   │   └── settings.py       #   Config + notification testing
│   │   ├── scraper/              # Scraping pipeline
│   │   │   ├── worker.py         #   Orchestrator (main entry)
│   │   │   ├── rss_parser.py     #   RSS/Atom parsing
│   │   │   ├── feed_discovery.py #   Feed URL discovery
│   │   │   ├── content_fetcher.py#   Article text extraction
│   │   │   ├── ner_pipeline.py   #   spaCy NER
│   │   │   ├── notifier.py       #   Discord + email alerts
│   │   │   └── scheduler.py      #   APScheduler cron
│   │   ├── config.py             # Pydantic settings
│   │   ├── database.py           # SQLAlchemy async engine
│   │   ├── models.py             # 7 ORM models
│   │   ├── runtime_settings.py   # DB-backed config overrides
│   │   ├── schemas.py            # API request/response schemas
│   │   └── main.py               # FastAPI app + lifespan
│   ├── alembic/                  # Database migrations
│   ├── tests/                    # 95 pytest tests
│   ├── Dockerfile                # Production: non-root user, healthcheck
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/client.ts         # Typed API client
│   │   ├── pages/                # 5 pages (Dashboard, Articles, etc.)
│   │   ├── components/Layout.tsx # Sidebar + nav
│   │   └── theme/ThemeContext.tsx # Light/dark theme
│   ├── nginx.conf                # Production: proxy + basic auth
│   ├── Dockerfile                # Multi-stage: build → Nginx
│   └── package.json
├── .github/workflows/
│   ├── ci.yml                    # Tests + type-check on every push
│   └── deploy.yml                # Build → push → SSH deploy
├── docker-compose.yml            # Development (hot reload)
├── docker-compose.prod.yml       # Production (pre-built images)
├── scripts/
│   ├── db-backup.sh              # Export database
│   ├── db-restore.sh             # Import on server
│   └── deploy.sh                 # Server-side pull + restart
└── DEPLOYMENT.md                 # Step-by-step server setup guide
```
