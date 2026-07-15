# CooNet — Croatian News Intelligence Platform

CooNet is a self-hosted platform that aggregates Croatian news portals, extracts and cleans the full
article body, runs Croatian-specific Named Entity Recognition (NER) over every article, and turns the
result into a queryable intelligence layer. That layer is exposed three ways: a React dashboard for
humans, a REST API (plus a live event stream) for applications, and a stand-alone Model Context
Protocol (MCP) server that lets a large language model query the news database directly. On top of it
sits a sentiment-analysis skill that scores media tone toward Croatian politicians week by week.

This document is the **single source of truth** for CooNet — both what it does and how it works
internally. It is written for two audiences at once: a *user* who wants to run and operate the
platform, and a *developer* who is taking over its maintenance. It deliberately avoids source-tree
inventories and line-by-line code tours; it describes behaviour and mechanisms.

---

## Table of contents

1. [Introduction](#1-introduction)
2. [Quick start](#2-quick-start)
3. [System overview](#3-system-overview)
4. [The ingestion pipeline](#4-the-ingestion-pipeline)
5. [Entity recognition and quality](#5-entity-recognition-and-quality)
6. [Using CooNet — the web portal](#6-using-coonet--the-web-portal)
7. [REST API reference](#7-rest-api-reference)
8. [The MCP server](#8-the-mcp-server)
9. [The sentiment skill](#9-the-sentiment-skill)
10. [Configuration](#10-configuration)
11. [Deployment](#11-deployment)
12. [Operations and maintenance](#12-operations-and-maintenance)
13. [Limitations and known constraints](#13-limitations-and-known-constraints)

---

## 1. Introduction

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

The platform continuously harvests articles from a configurable set of portals, strips them down to
clean prose, and tags each article with the people (**PER**), organizations (**ORG**), and locations
(**LOC**) it mentions. Because entity tagging is only useful if it is accurate, a substantial part of
the system is dedicated to keeping the entity layer clean: structural filters at extraction time, a
quality gate at query time, and a human curation workflow for the residue. The cleaned, entity-tagged
corpus then drives trend charts, co-occurrence graphs, article search, and — through the MCP server —
open-ended analysis by an LLM.

CooNet is useful to journalists and media analysts tracking coverage and framing, to researchers who
want a structured Croatian news corpus, and to anyone building tools on top of a live entity-tagged
news feed. The screenshots throughout this document are captured against a working dataset of nine
portals and roughly one hundred thousand articles.

---

## 2. Quick start

CooNet runs as a Docker Compose stack: a PostgreSQL database, the FastAPI backend, and the React
frontend.

```bash
# 1. Copy and edit the environment file
cp .env.example .env
#   Required:
#     SECRET_KEY      – any random string of 16+ characters (placeholder values are rejected)
#     ADMIN_API_KEY   – the bootstrap admin key; also doubles as the login password
#                       when ADMIN_PASSWORD is not set
#   Optional:
#     ADMIN_PASSWORD  – preferred login password (falls back to ADMIN_API_KEY)
#     SMTP_*, DISCORD_WEBHOOK_URL – notification targets for failed scrapes

# 2. Bring the whole stack up
docker compose up -d --build

# 3. Open the dashboard
open http://localhost:3000
#   REST API:  http://localhost:8000   (interactive docs at /docs)
#   Postgres:  localhost:5432          (coonet / coonet_dev / coonet)
```

On its first boot the backend performs a fixed startup sequence: it applies all database migrations,
seeds the nine default Croatian portals if the portal table is empty, inserts the primary API key from
`ADMIN_API_KEY` (after which that variable is never read again — the database becomes the source of
truth), clears any jobs left `running` by a hard restart, and starts the scheduled scraper. Once the
stack is up, log in with your admin password and trigger a first harvest from the dashboard's
**Run scrape now** button (or `POST /api/scrape`).

---

## 3. System overview

CooNet has three moving parts around one database.

```
        Browser (React SPA) ──HTTP + SSE──►  FastAPI backend ──asyncpg──►  PostgreSQL 16
                                                   │                            ▲
                                     scheduler, scraper, NER,                   │ read-only
                                     curation & import workers                  │
                                                                        coonet-mcp (LLM client)
```

- The **backend** is an asynchronous FastAPI application. It serves the REST API and a Server-Sent
  Events stream, and it hosts the background machinery: an in-process cron scheduler, the scrape
  worker, the NER pipeline, and the curation and import job workers. It talks to PostgreSQL through
  SQLAlchemy's async ORM over the `asyncpg` driver.
- **PostgreSQL 16** holds everything: articles, entity terms and mentions, run history, settings, and
  a pair of *materialized views* (`entity_canonical` and `resolved_mentions`) that pre-compute the
  clean, alias-folded entity layer every read path consumes.
- The **frontend** is a React single-page application that talks only to the REST API and the event
  stream.
- The **MCP server** (`coonet-mcp`) is a separate, read-only process that connects straight to
  PostgreSQL and exposes the corpus to an LLM. It is not mounted inside the backend and shares no code
  path with it.

### Technology stack

| Layer | Choice | Rationale |
| --- | --- | --- |
| Backend framework | FastAPI 0.115 | Async-native, generates OpenAPI docs, validates with Pydantic in the same module that defines the route. |
| ORM & driver | SQLAlchemy 2.0 (async) + asyncpg 0.30 | Async-first ORM over the fastest Python Postgres driver. |
| Migrations | Alembic 1.14 | Applied automatically on backend startup. |
| Scheduling | APScheduler 3.10 | In-process cron with no Celery/Redis dependency; reloads its schedule from the database when settings change. |
| Article extraction | trafilatura 2.0 | Best-in-class boilerplate stripping without per-site rules. |
| Feed/content HTTP | httpx 0.28 | Async, pooled, redirect-following. |
| NER | spaCy 3.8 + `hr_core_news_lg` | The only widely available large Croatian NER model (`hr_core_news_sm` is a fallback). |
| Dictionary check | spylls 0.1 + LibreOffice `hr_HR` | Pure-Python Hunspell; decides whether an entity string is also a common Croatian word. |
| Email / chat | aiosmtplib 3.0 / httpx | Async SMTP with STARTTLS; Discord via webhook. |
| MCP framework | FastMCP 2 | Provides stdio / SSE / streamable-HTTP MCP transports. |
| Frontend | React 19 + TypeScript 5.7 + Vite 6 | Modern SPA toolchain with an ESM dev server. |
| UI / charts / graph | Material UI 6 (+ DataGrid 7), Recharts 3, `react-force-graph-2d` | Grids, line/pie/bar/heatmap charts, and a canvas force graph. |
| Database | PostgreSQL 16 | Materialized views, `STABLE` SQL functions, partial unique indexes, JSONB, arrays, trigram search. |
| Containers & CI | Docker Compose, GitHub Actions, GHCR, Watchtower | Build/publish images on push; Watchtower rolls production forward. |

---

## 4. The ingestion pipeline

A single scrape cycle harvests every active portal in turn, extracts and cleans each new article, and
runs NER over it. Failures are isolated per portal — one broken source never blocks the others.

### 4.1 What gets scraped, and with which libraries

CooNet does **not** use a heavyweight scraping framework. There is no headless browser, no
`feedparser`, and no `BeautifulSoup`. Feeds and sitemaps are XML, so they are parsed with the standard
library's `xml.etree.ElementTree`; article pages are fetched with `httpx` and reduced to clean prose
by `trafilatura`. This keeps the dependency surface small and the pipeline fast.

Each portal is harvested from one of two source types, preferring the richer one:

- **Google News sitemaps** (preferred) — parsed for the `news:` namespace (`news:title`,
  `news:publication_date`, falling back to `lastmod`). Sitemaps expose a larger window and richer
  metadata than RSS.
- **RSS / Atom feeds** (fallback) — RSS 2.0 `<item>` and Atom `<entry>` elements are read for title,
  link, summary (CDATA unwrapped and HTML-stripped, truncated to 300 characters), publication date,
  and category. Publication dates are parsed through a cascade of RFC-822 and ISO-8601 formats and
  coerced to UTC; a bad encoding declaration in the payload is patched and retried.

Both parsers drop non-article URLs up front: media files (`.mp4`, `.pdf`, `.jpg`, …) and known
non-news path segments (`kviz`, `horoskop`, `promo`, `nagradna-igra`, `tag`, `author`, `category`,
`page`, `search`). A second, title-based filter removes quizzes and daily horoscopes that slip through
as regular items. When a feed omits a category, the first path segment of the URL is used as a
fallback (`/sport/2026/...` → *Sport*), and the raw category is then mapped into one of roughly
fourteen canonical buckets.

For every surviving URL, the full body is fetched with a two-attempt strategy: first
`trafilatura.fetch_url`, then, if that fails, an `httpx` GET whose HTML is passed to
`trafilatura.extract`. Meta-refresh redirect chains are followed up to five hops (for portals such as
net.hr that bounce to rtl.hr). Content fetching is concurrent within a portal — an `asyncio` semaphore
of eight over a thread pool, since trafilatura is CPU-bound.

Each article is stored with both its cleaned `content` and the pre-cleaning `raw_content`. Keeping the
raw extraction means junk-pattern edits (§4.4) can be re-applied or reverted without re-scraping. The
stored fields per article are: portal, title, unique URL, publication date, raw and normalized
category, summary, cleaned content, raw content, and the scrape timestamp.

### 4.2 Finding new feed sources

Adding a portal requires only a base URL — CooNet discovers the feeds itself. Discovery tries a
sitemap first, then RSS, and records which method succeeded:

- **Sitemap discovery** parses the site's `robots.txt` for `Sitemap:` directives (preferring URLs
  containing *news*), and if that yields nothing, probes a list of common news-sitemap paths
  (`/news-sitemap.xml`, `/sitemap-news.xml`, `/sitemap/sitemap_news_1.xml`,
  `/sitemaps/articles-news.xml`).
- **RSS discovery** scrapes the homepage for `<link rel="alternate" type="application/rss+xml">` (or
  Atom) tags, then falls back to common feed paths (`/rss`, `/feed`, `/rss.xml`, `/feed.xml`,
  `/feeds/rss`, `/feeds/najnovije.xml`, `/feeds/latest`, `/atom.xml`, `/index.xml`).

Discovery validates *content*, not just status codes: a 200 response with no `<rss>`, `<feed>`,
`<atom>`, or `<urlset>` marker in its opening bytes is rejected. HTML autodiscovery uses a browser
User-Agent (some portals return 403 to uncommon agents on the HTML page while allowing the feed
itself). If discovery finds nothing, the portal can still be onboarded by setting its feed or sitemap
URL manually.

### 4.3 Keeping a healthy set of feed sources

Feeds rot: URLs move, portals restructure, and networks fail. Several mechanisms keep the harvesting
group healthy without constant manual intervention.

- **Fast network fail.** Before touching any portal, the worker does a three-second raw TCP probe to
  `1.1.1.1:80` (no DNS). If the machine is offline, the whole run aborts immediately as *failed*
  rather than burning fifteen-plus minutes on per-portal timeouts.
- **Automatic re-discovery.** The parsers distinguish a *connection failure* (returns nothing) from an
  *empty feed* (returns an empty list). When a portal's stored feed URL fails to connect but the
  network is up, the worker treats the URL as stale and re-runs discovery (§4.2), writing the newly
  found sitemap/feed URL back onto the portal. A source that merely moved is thus self-healing.
- **Per-portal isolation.** Each portal is scraped inside its own try/except; a failure is recorded
  and the run moves on. A run is marked *success*, *partial*, or *failed* depending on how many
  portals succeeded.
- **Health records.** Every cycle writes a run record with totals, and one child record per portal
  capturing its status, articles found / new / content-fetched, any error message, and the captured
  log output. These feed the Run History page and the failure notifications.
- **Conservative watermark.** A portal's `last_scraped` timestamp is advanced only to the newest
  *stored* article, not the newest *seen* one, so an article whose content failed to fetch is retried
  on the next cycle instead of being skipped forever.

Portals are enabled and disabled manually via an `is_active` flag; CooNet records persistent failures
but does not silently disable a source on its own.

### 4.4 Content cleaning

Even after trafilatura, article bodies carry portal-specific cruft: ad slots, "most-read" rails,
paywall banners, comment-policy boilerplate, share prompts. CooNet removes these in two layers. A set
of roughly forty built-in regular expressions strips the common offenders (many tuned to specific
portals such as N1, index.hr, 24sata, and HRT). On top of that, operators define their own **junk
patterns** through the UI: either a `literal_remove` (case-insensitive substring deletion) or a
`cut_from_marker` (delete from a boilerplate marker line to the end of the body). Because the raw
extraction is preserved, applying or reverting a pattern replays cleanly across the whole corpus, and
every change is logged article-by-article so it can be undone. A cleaned body is finally validated —
it must contain at least one real sentence and must not be a bare list of headlines — before it is
accepted.

### 4.5 Scheduling and notifications

Scraping runs on an in-process APScheduler cron, hourly by default, with the schedule read from the
database (falling back to environment defaults) so it can be changed from the Settings page and
live-reschedules without a restart. A second daily job recomputes junk-pattern suggestions an hour
after the scrape. A scrape can also be triggered on demand from the dashboard or `POST /api/scrape`; a
lock prevents a manual and a scheduled run from overlapping. Successful runs are silent by design; a
*failed* or *partial* run sends the same formatted report to both a Discord webhook and an SMTP
address, when configured.

---

## 5. Entity recognition and quality

### 5.1 The NER pipeline

Every article is passed through spaCy's `hr_core_news_lg` model, the largest publicly available
Croatian NER model. Only **PER**, **ORG**, and **LOC** entities are kept; spaCy's noisier `MISC` and
`DERIV_PER` labels are discarded. Each article contributes at most fifteen entities, ranked by how
often they occur in that article.

The same extraction is also run over the article's **title**, so each stored mention is tagged with
whether the entity also appeared in the headline (`in_title`). This headline signal is what later lets
the quality gate tell a real single-word surname apart from a common word that the model
mis-tagged — headlines name the people a story is actually about.

### 5.2 Keeping NER accurate for analytics

NER over Croatian is imperfect — the model mis-labels common nouns as proper nouns a few percent of
the time, which over a hundred thousand articles is thousands of junk rows. CooNet cleans the entity
layer at three stages.

**Structural filtering at extraction time.** Only the *categorical* junk that no hand-maintained list
could keep up with is removed in Python:

- **Demonyms** — a suffix rule drops words like *Amerikanac* or *Talijanka* (nationality words are not
  entities).
- **Structural junk** — copyright symbols, pure numbers and percentages, URLs, sports scores (`7:0`),
  photo attributions containing a slash, "Foto …" prefixes, and long all-caps strings.
- **Broken joins** — camelCase concatenations left by bad HTML (`AtlantikaNa`) are rejected, while a
  small whitelist protects legitimate ones (`SpaceX`, `YouTube`, `iPhone`, `McGregor`, …).
- **Part-of-speech** — an entity whose root is a common noun, or a single-word person name tagged as
  an adjective/adverb/verb, is dropped.

The surviving strings are normalized: Croatian case suffixes are stripped from acronyms (`NATO-a` →
`NATO`), trailing periods removed, and a longer name absorbs a shorter one it contains within the same
article (*Trump* is folded into *Donald Trump*). Each distinct `(type, text)` pair becomes one **entity
term**; each occurrence becomes one **entity mention** carrying its character offsets and the
`in_title` flag. NER runs best-effort — a failure is logged but never blocks ingestion.

**The quality gate at query time.** Curation state and quality are resolved in the `entity_canonical`
materialized view rather than baked into the data, so the rules can change without re-tagging anything.
The view keeps one row per canonical entity and computes a single boolean, `is_quality`, that every
read path filters on. The rule is:

> **K(e) = (aₑ ≥ b) ∧ ( g(e) → hₑ ≥ τ )**

where, for entity *e*:

- **aₑ** is the number of distinct articles the entity appears in, and **b** is the breadth threshold
  `entity_min_articles` (default **2**). This is a hard floor — an entity in fewer than *b* articles
  is excluded outright (the view's `HAVING`).
- **g(e)** marks a *suspect*: a **single-word person name**, or an **organization whose name is also a
  common Croatian dictionary word**. Multi-word persons, all locations, and non-dictionary
  organizations are never suspects and always pass. Locations are deliberately never gated, because
  Croatian country names are adjectives (*hrvatska*, *njemačka*) and any dictionary rule would wrongly
  drop them.
- **hₑ = titleₑ / aₑ** is the headline ratio — the fraction of the entity's articles where it also
  appeared in the title — and **τ** is `entity_headline_ratio_min` (default **0.05**). A suspect is
  kept only if it clears this bar: a genuine person or organization is named in headlines, whereas a
  mis-tagged common word almost never is.

In plain terms: *keep an entity if it appears in enough articles, and — when it looks suspicious —
only if it also shows up in headlines often enough.* The whole gate is a single expression in the
view:

```sql
(
    -- not a suspect: multiword PER, any LOC, non-dictionary ORG  → always keep
    NOT (
        (entity_type = 'PER' AND entity_text NOT LIKE '% %')
        OR (entity_type = 'ORG' AND bool_or(is_dict_word))
    )
    -- ...or a suspect that clears the headline bar  hₑ ≥ τ
    OR COUNT(DISTINCT article_id) FILTER (WHERE in_title)::float
         / NULLIF(COUNT(DISTINCT article_id), 0)
       >= get_entity_headline_ratio_min()
) AS is_quality
```

Both thresholds are `STABLE` SQL functions reading from the settings table, so raising or lowering
them and refreshing the view reshapes every dashboard and every MCP query at once, with no migration.
`is_quality` decides only *visibility*; wherever entities are ranked, the ranking is always by
mention count.

A companion view, `resolved_mentions`, holds the alias-folded, non-blocked mentions with each mention's
publication date attached, so the analytics endpoints (trends, graph, co-occurrence) never re-fold the
full mention table on every request. Both views carry a unique index and are refreshed together with
`REFRESH MATERIALIZED VIEW CONCURRENTLY` after every scrape, NER reprocess, and curation action —
readers are never blocked.

### 5.3 Human curation

Whatever survives the automated gate but is still wrong is fixed by hand through the Entity Curation
page (§6). Curation is entirely data-driven — it lives in the entity-term table, not in code — and
offers five actions per term: **block** (hide everywhere), **unblock**, **retype** (change the entity
type, merging into an existing term of the new type if one exists), **merge** (point a term at a
canonical root so its mentions fold into it, with cycle detection), and **unmerge**. The uncurated list
is ranked by a computed *suspicion score* built from heuristics — very many tokens, an internal
stop-word, punctuation, digits, a lone person token, and so on — so the likely junk surfaces first.
Curation defaults to showing exactly the `is_quality` survivors, on the principle that the automated
gate is the first line of defence and curation is the second: it exists to catch what the heuristics
still get wrong. Every curation action refreshes the materialized views so the change is visible
immediately.

---

## 6. Using CooNet — the web portal

The dashboard is a single-page application, gated behind a password login. The theme follows the
operating system's light/dark preference on first load and is remembered thereafter.

| Page | What it does |
| --- | --- |
| **Login** | Single password field; on success the backend mints a short-lived admin session key that the SPA stores in local storage. |
| **Dashboard** | Stat cards (portals, articles, last run), a **Run scrape now** button that streams portal-by-portal progress live over SSE, trending-entity chips, and charts of articles per day, top categories, and articles per portal, over a selectable time window. |
| **Portals** | Manage sources: add a portal by base URL (feed auto-discovery runs), toggle a portal active, or delete it (cascading its articles and mentions). Each row shows feed type, resolved URL, and last-scraped time. |
| **Articles** | Server-paginated, filterable article browser. Filters: portal, category, entity (type + text), date range, and free-text search. Entity filtering is *canonical* — filtering by "Plenković" also returns articles tagged "Andrej Plenković". Rows show colour-coded entity chips. |
| **Article Import** | A three-step wizard for bulk-importing articles from an NDJSON file (one JSON object per line with `title`, `url`, `published`, `category`, `content`): upload and validate, review the report, then run the import with live progress. |
| **Trends** | Multi-line charts of entity mentions — or share of voice — over time, for up to eight chosen entities, plus an entity-by-portal coverage heatmap. |
| **Entity Graph** | A force-directed graph of the top entities with edges drawn between entities that co-occur in at least two articles. Clicking a node lists its strongest co-occurring neighbours. |
| **Entity Curation** | The two-tab curation workflow of §5.3 (uncurated, ranked by suspicion; and curated canonical groups) with the block / unblock / retype / merge / unmerge actions. |
| **Article Curation** | Manage junk-cleaning patterns (§4.4): create and preview patterns, apply or revert them across the corpus with an audit trail, and review auto-discovered boilerplate suggestions. |
| **Run History** | Newest-first list of scrape runs, expandable to per-portal results including captured logs and tracebacks. |
| **API Keys** | Create read-only keys, rotate the primary admin key, and revoke keys. Plaintext is shown exactly once. |
| **Settings** | Scrape schedule, Discord and SMTP notification targets (each with a test button), and the entity breadth threshold. Sensitive values are masked in responses. |
| **MCP Connect** | A static help page with copy-paste configuration for connecting an LLM client to the MCP server, the tool list, and an example session. |

---

## 7. REST API reference

All endpoints are mounted under `/api`, with interactive OpenAPI docs at `/docs`. Authentication is by
API key, supplied as an `X-API-Key` header or an `Authorization: Bearer …` header; the SSE stream also
accepts a `?key=…` query parameter because browsers cannot set headers on an `EventSource`.

Keys carry a **scope**: `admin` (full read/write) or `read` (read-only, suitable for dashboards and
scripts). Only the plaintext hash-prefix is stored; the full key is shown once, on creation. Endpoints
require either any valid key, a read-or-admin key, or an admin key; `GET /api/health` is the only fully
public endpoint. A missing credential returns 401; an invalid or insufficiently-scoped one returns 403.

**Authentication**

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `POST` | `/api/auth/login` | public | Verify the password against `ADMIN_PASSWORD` (or `ADMIN_API_KEY`) and return a freshly minted admin session key. |
| `POST` | `/api/auth/logout` | admin | Revoke the calling key. |

**API keys**

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/api-keys/me` | admin | Metadata of the calling key. |
| `GET` | `/api/api-keys` | admin | List manageable keys (session keys hidden). |
| `POST` | `/api/api-keys` | admin | Create a named read-only key; plaintext once. |
| `POST` | `/api/api-keys/rotate-primary` | admin | Atomically revoke and replace the primary admin key. |
| `DELETE` | `/api/api-keys/{id}` | admin | Revoke a key (not the primary or the calling key). |

**Portals**

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/portals` | read | List all portals. |
| `POST` | `/api/portals` | admin | Add a portal; runs feed discovery against the supplied base URL. |
| `PATCH` | `/api/portals/{id}` | admin | Toggle `is_active`. |
| `DELETE` | `/api/portals/{id}` | admin | Delete the portal, cascading its articles and mentions. |

**Articles**

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/articles` | read | Paginated. Filters: `portal_id`, `search`, `category`, `entity_type`, `entity_text`, `entity_text_2` (co-mention), `date_from`, `date_to`, `page`, `page_size` (≤ 100). Entity filtering resolves through the canonical layer. |
| `GET` | `/api/articles/categories` | read | Distinct normalized categories. |
| `GET` | `/api/articles/entities/facets` | read | Top `is_quality` entities for autocomplete: `entity_type`, `search`, `limit` (≤ 100). |

**System, stats, and scraping** (mounted under `/api`)

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/health` | public | Liveness plus portal and article counts (cached 30 s). |
| `GET` | `/api/events` | read | SSE stream (accepts `?key=`); 30 s keepalive. |
| `POST` | `/api/scrape` | admin | Trigger a background scrape (`portal_name?`, `fetch_all?`); 409 if one is already running. |
| `GET` | `/api/stats/articles-by-portal` | read | Articles per portal. |
| `GET` | `/api/stats/articles-by-day` | read | Articles per day; `days` (1–730, default 14). |
| `GET` | `/api/stats/categories-top` | read | Top categories; `limit` (default 10). |
| `GET` | `/api/stats/entity-trends` | read | `days`, `entity_type`, `limit` (≤ 20), `entities` (CSV, ≤ 8), `mode = mentions \| share_of_voice`. |
| `GET` | `/api/stats/trending-entities` | read | Entities spiking above their recent baseline; `limit` (≤ 10). |
| `GET` | `/api/stats/entity-portal-matrix` | read | Entity × portal coverage heatmap. |
| `GET` | `/api/stats/entity-graph` | read | Force-graph nodes and co-occurrence edges (edges require ≥ 2 shared articles); `days`, `entity_type`, `limit` (5–50). |
| `GET` | `/api/stats/entity-co-occurrences` | read | Neighbours of one seed entity: `entity_text` (required), `entity_type`, `limit` (≤ 30), `days`. |

**Entity curation** (admin router)

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/api/entities/terms/uncurated` | Uncurated terms with suspicion flags. Params: `limit` (≤ 500), `offset`, `min_mentions`, `min_articles`, `entity_type`, `search`, `sort` (`mentions \| suspicion \| articles`), `direction`, `suspicious_only`, `show_all`. |
| `GET` | `/api/entities/terms/curated` | One row per curated canonical group with its aliases. |
| `GET` | `/api/entities/terms` | Type-ahead term search (merge-target picker). |
| `GET` | `/api/entities/terms/{id}/articles` | Sample articles for a term. |
| `PATCH` | `/api/entities/terms/{id}` | Curation action: `block \| unblock \| retype \| merge \| unmerge`. |

**Junk patterns** (admin router) — CRUD over cleaning patterns plus preview, apply/revert, audit
trail, and suggestions:

| Method | Path | Notes |
| --- | --- | --- |
| `GET` / `POST` | `/api/junk-patterns` | List / create a pattern (regex validated). |
| `POST` | `/api/junk-patterns/bulk` | Create many, skipping duplicates and invalid ones. |
| `PATCH` / `DELETE` | `/api/junk-patterns/{id}` | Edit (writes a version) / delete (queues a restore job). |
| `POST` | `/api/junk-patterns/{id}/apply`, `/api/junk-patterns/apply-bulk` | Queue an apply/restore job. |
| `GET` | `/api/junk-patterns/preview`, `/api/junk-patterns/{id}/preview` | Preview matches, live or for a saved pattern. |
| `GET` | `/api/junk-patterns/{id}/applications` | Audit trail of removals. |
| `POST` | `/api/junk-patterns/applications/{id}/revert` | Undo one application. |
| `GET` / `POST` | `/api/junk-patterns/suggestions`, `/api/junk-patterns/suggestions/refresh` | Cached suggestions / trigger a recompute. |

**Curation jobs** (admin router) — `GET /api/curation-jobs`, `GET /api/curation-jobs/{id}`,
`POST /api/curation-jobs/{id}/cancel`: list, inspect, and cancel background apply/restore jobs.

**Imports** (admin router) — `POST /api/imports/validate` (multipart: `file`, `portal_id`),
`POST /api/imports` (start from the validated `file_token`), `GET /api/imports` and
`GET /api/imports/{id}` (status), `POST /api/imports/{id}/cancel`.

**Runs** (admin router) — `GET /api/runs`, `GET /api/runs/{id}`: paginated scrape history and detail.

**Settings** (admin router) — `GET`/`PUT /api/settings` (read/update runtime config; changing the
schedule reschedules cron, changing the entity threshold refreshes the views), plus
`POST /api/settings/test-discord` and `POST /api/settings/test-email`.

### Server-Sent Events

`GET /api/events` is a single in-memory pub/sub with a 30-second keepalive. It emits, among others,
`scrape_started`, `portal_complete`, and `scrape_complete` from the worker; junk-reprocess and import
progress events from those workers; and curation-job updates. The dashboard uses these to drive live
progress without polling.

---

## 8. The MCP server

`coonet-mcp` is a standalone Python package (Python ≥ 3.11) that exposes the news corpus to any
MCP-aware LLM client. It is **not** part of the FastAPI application: it opens its own read-only
connection straight to PostgreSQL from a `DATABASE_URL` and issues only `SELECT` statements, so the
read-only guarantee is inherent to the code. Access is governed entirely by database credentials and
network reachability, independent of the dashboard's API keys. Its entity tools read the same
`entity_canonical`/`is_quality` layer the dashboard uses, so an LLM sees exactly the curated entities a
human does.

Install and configure it by pointing a client at the package with a database URL:

```bash
pip install coonet-mcp        # or: uvx coonet-mcp
```

```json
// Claude Code: .mcp.json   |   Claude Desktop: claude_desktop_config.json
{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": { "DATABASE_URL": "postgresql+asyncpg://coonet:coonet_dev@localhost:5432/coonet" }
    }
  }
}
```

The default transport is `stdio`; `sse` and `streamable-http` are available for non-default
deployments (`coonet-mcp --transport … --host … --port …`).

### Tools (8) and resources (2)

| Tool | Purpose | Key parameters |
| --- | --- | --- |
| `get_stats()` | Dataset overview: totals, date range, recent activity. Call it first. | — |
| `list_portals()` | All portals with id, name, status, feed type, last scrape. | — |
| `list_categories()` | Distinct normalized categories. | — |
| `search_articles(...)` | Keyword search over title/summary with filters; newest first. | `query`, `portal_id`, `category`, `date_from`, `date_to`, `page`, `limit` (≤ 20) |
| `get_article(article_id, include_entities?)` | Full article body (truncated to ~15,000 chars), optionally with its NER entities. | `article_id`, `include_entities` |
| `get_entity_mentions(entity_type?, limit?)` | Most-mentioned canonical entities (`is_quality`), by mention count. | `entity_type` (PER/ORG/LOC or all), `limit` (≤ 50) |
| `get_entity_co_occurrences(entity_text, entity_type?, limit?)` | Entities frequently appearing in the same articles as a seed. | `entity_text`, `entity_type`, `limit` (≤ 30) |
| `get_articles_by_entity(...)` | Articles tagged with an entity (partial match; more precise than keyword search). | `entity_text`, `entity_type`, `date_from`, `date_to`, `page`, `limit` (≤ 20), `include_content`, `deduplicate` (Jaccard cross-portal dedupe) |

Two resources round it out: `coonet://portals` and `coonet://categories`. The server's built-in
instructions steer the LLM through the intended flow — start with `get_stats`, discover who is in the
news with `get_entity_mentions`, drill in with `get_articles_by_entity`, and fetch full text only when
needed.

---

## 9. The sentiment skill

CooNet ships a **sentiment-analysis skill** — a Claude Code skill layered on top of the MCP server. It
is important to understand what this is *not*: there is no sentiment model, no lexicon, no
transformer, and no sentiment column anywhere in the database or the API. Sentiment is produced by an
LLM reading the actual Croatian articles and judging their tone, using the MCP tools as its data
source. The output is a self-contained interactive HTML dashboard.

The skill is invoked with a list of politicians and an optional time window:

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

## CLI Scraper (Legacy)

The original standalone CLI scraper (`scraper.py`) is preserved for quick ad-hoc use:

```bash
pip install -r requirements.txt

python3 scraper.py add https://www.index.hr   # Discover and add portal
python3 scraper.py scrape                       # Scrape all portals
python3 scraper.py scrape --all                 # Ignore timestamps
python3 scraper.py list                         # Show configured portals
```

It works by **fan-out to per-week subagents** so it can cover *every* article in the range cheaply
without the orchestrating agent ever seeing raw text. The flow:

1. **Orient** — call `get_stats()` and pick the politicians (from the arguments, or by discovering the
   top `PER` entities and filtering to Croatian political figures).
2. **Split the range into ISO weeks** and dispatch one subagent per week, in parallel batches.
3. **Each week's subagent** paginates `get_articles_by_entity` to enumerate *all* of that week's
   articles for each politician (summaries only), triages by relevance, deep-reads the top handful in
   full with `get_article`, and scores every article on a **−1.0 … +1.0 five-point scale**
   (Very Negative → Very Positive) measured *toward that politician*, weighted by how central the
   politician is to the piece. It emits a small structured weekly summary — a weighted-average score,
   dominant themes, highlight quotes, and per-portal breakdowns — never the article text itself.
4. **Assemble** — bundled scripts merge the weekly summaries (`combine_weeks.py`), compute derived
   metrics such as volatility, momentum, a portal heatmap, and surprise weeks (`aggregate.py`), and
   render everything into a standalone dashboard (`render.py` → `dashboard/sentiment.html`).

The tone scale and the weekly summary schema live in the skill's rubric file, which only the subagents
read. Because scoring is LLM judgement over Croatian prose, the skill's quality tracks the model's
reading comprehension rather than a fixed dictionary — and it can analyse months of dense coverage
because no single agent ever holds more than a week of summaries in context.

---

## 10. Configuration

Configuration comes from environment variables (read once at startup) overlaid by runtime settings
stored in the database (which the Settings page edits and which take effect on the next read). Only
`DATABASE_URL` and `SECRET_KEY` have no default.

| Variable | Default | Purpose | Editable in UI |
| --- | --- | --- | --- |
| `DATABASE_URL` | required | PostgreSQL connection (asyncpg). | no |
| `SECRET_KEY` | required | App secret; placeholder values are rejected. | no |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed browser origins. | no |
| `ADMIN_API_KEY` | `""` | Bootstrap primary key; also the login-password fallback. | rotate from UI |
| `ADMIN_PASSWORD` | `""` | Preferred login password. | no |
| `SCRAPE_CRON_HOUR` / `SCRAPE_CRON_MINUTE` | `*/1` / `0` | Scrape schedule (DB overrides). | yes |
| `SCRAPE_MAX_WORKERS` | `8` | Content-fetch concurrency. | no |
| `ENTITY_MIN_ARTICLES` | `2` | Breadth threshold *b* for `is_quality`. | yes |
| `SMTP_EMAIL` / `SMTP_PASSWORD` / `SMTP_TO` | `""` | Email notification target (host auto-discovered). | yes (masked) |
| `DISCORD_WEBHOOK_URL` | `""` | Discord notification target. | yes (masked) |
| `IMPORT_STORAGE_DIR` / `IMPORT_MAX_ROWS` | `/var/lib/coonet/imports` / `200000` | Bulk-import staging and cap. | no |
| `APP_PORT` | `9080` | Public port (production only). | no |

The headline-ratio threshold *τ* (`entity_headline_ratio_min`, default 0.05) is a database setting
with no environment variable; it, like `entity_min_articles`, is re-evaluated whenever the entity
views are refreshed.

---

## 11. Deployment

**Local / development.** `docker compose up` runs three services — `db` (PostgreSQL 16 on 5432, tuned
with a larger shared-memory allocation so the entity-graph self-join can spill to shared memory),
`backend` (FastAPI on 8000, with the source mounted for hot reload), and `frontend` (the Vite dev
server on 3000). The backend image installs the spaCy Croatian model at build time, which is the
slowest layer. Migrations run automatically on startup.

**Production.** `docker-compose.prod.yml` runs memory-limited containers on a named network: the
database, the backend and frontend as published GHCR images (`ghcr.io/svantip/coonet-{backend,frontend}`),
and a `containrrr/watchtower` sidecar. The frontend image is an Nginx server that serves the built SPA
and proxies `/api/` to the backend, with SSE-friendly timeouts and a large upload limit for imports.

**Continuous delivery.** On a push to `main`, GitHub Actions builds and pushes the backend and
frontend images to GHCR as `:latest` and `:sha`. Watchtower on the server polls GHCR every thirty
seconds and rolling-restarts the two app containers when a new `:latest` appears — so the deploy step
itself is a no-op. Continuous integration runs the backend test suite (against an in-process SQLite
database, so no Postgres is needed in CI) and a frontend type-check and build.

**Network access.** The production host sits behind a university network perimeter and is reached over
Tailscale, with a set of helper scripts maintaining Cloudflare Quick Tunnels for the app and for SSH
when the direct path is unavailable. These scripts are operational aids for that specific environment,
not part of the application. The MCP server reaches production separately, connecting to PostgreSQL
over Tailscale.

---

## 12. Operations and maintenance

**Migrations.** The schema is managed by Alembic — **23 linear revisions**, applied automatically on
backend startup. Revision **023** is the current head: it replaced the old floating-point
`quality_score` with the boolean `is_quality` gate described in §5.2, added the `is_dict_word` and
`in_title` inputs it depends on, introduced the `resolved_mentions` analytics view with its indexes,
and tuned the database for the entity-graph query. Earlier revisions built up the schema
incrementally — splitting the original single entity table into terms and mentions, adding the junk
pattern and curation machinery, the API-key model, and the bulk-import jobs.

**Maintenance tasks.** A handful of one-off scripts support corpus maintenance — most importantly a
reprocessing tool that re-cleans stored article content and re-runs NER with the current pipeline rules
(scoped to changed articles by default, or the whole corpus on request) and then refreshes the entity
views, preserving all curation state. Others backfill or re-fetch content for specific slices of the
corpus. Database backup and restore are shell scripts wrapping `pg_dump`/`pg_restore`.

**Recovering the admin key.** After first boot the primary key lives only in the database. If it is
lost, rotate it from the UI while logged in, or re-seed it directly in the database; the
`ADMIN_API_KEY` environment variable is only consulted when no live primary exists.

---

## 13. Limitations and known constraints

- **Portal coverage.** Some Croatian portals cannot be harvested end-to-end: sites that block
  non-browser agents through Cloudflare, pure JavaScript-rendered single-page sites where trafilatura
  extracts almost nothing, and paid wire services with no public feed. trafilatura recovers roughly
  98% of server-rendered article pages and close to nothing from SPAs.
- **NER precision varies by genre.** `hr_core_news_lg` is the only large Croatian model, and its
  accuracy is noticeably lower on sports recaps and opinion columns than on wire copy. The structural
  filters, the `is_quality` gate, and human curation mitigate this, but the entity layer is
  best-effort, not exact.
- **In-process scheduler.** The scheduler runs inside the backend process. If the container is killed
  mid-scrape, the run record can be left marked *running* and must be cleared manually; curation and
  import jobs are cleared automatically on the next startup.
- **Short feed windows.** Most portals expose only the last day of articles in their feeds, so the
  scraper must run at least daily to avoid permanent gaps. The default hourly schedule is well within
  that margin.
