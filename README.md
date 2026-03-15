# 📰 Smart Multi-Portal News Scraper

A resilient, self-configuring news scraper for Croatian (and any RSS-enabled) news portals. Just provide a URL — the scraper automatically discovers the RSS feed, fetches articles incrementally based on timestamps, and extracts full article text.

---

## Table of Contents

- [Quick Start](#quick-start)
- [How It Works](#how-it-works)
  - [Architecture Overview](#architecture-overview)
  - [1. Feed Discovery](#1-feed-discovery)
  - [2. RSS Parsing](#2-rss-parsing)
  - [3. Full Article Extraction](#3-full-article-extraction)
  - [4. Incremental Scraping](#4-incremental-scraping)
- [CLI Reference](#cli-reference)
- [File Structure](#file-structure)
- [Data Format](#data-format)
- [Resilience Features](#resilience-features)
- [Configured Portals](#configured-portals)
- [Limitations & Known Quirks](#limitations--known-quirks)
- [Automation with Cron](#automation-with-cron)
- [Adding a New Portal](#adding-a-new-portal)
- [Dependencies](#dependencies)

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Add a news portal (auto-discovers RSS feed)
python3 scraper.py add https://www.index.hr

# 3. Scrape all configured portals
python3 scraper.py scrape

# 4. See what's configured
python3 scraper.py list
```

---

## How It Works

### Architecture Overview

```
┌──────────────┐     ┌──────────────┐     ┌──────────────────┐     ┌──────────────┐
│  User runs   │     │   RSS Feed   │     │    trafilatura    │     │ articles.json│
│  "add <url>" │────▶│  Discovery   │     │  Content Extract  │     │   (output)   │
│              │     │  (3 strategies)    │                    │     │              │
└──────────────┘     └──────┬───────┘     └────────▲──────────┘     └──────▲───────┘
                            │                      │                       │
                            ▼                      │                       │
                     ┌──────────────┐     ┌────────┴──────────┐     ┌──────┴───────┐
                     │ portals.json │     │  Parallel fetch   │     │  Atomic save │
                     │  (config)    │────▶│  (8 workers)      │────▶│  + dedup     │
                     │              │     │                   │     │              │
                     └──────────────┘     └───────────────────┘     └──────────────┘
```

The scraper operates in two phases:

1. **Setup phase** (`add` command) — discovers and saves the RSS feed URL for a portal.
2. **Scrape phase** (`scrape` command) — fetches the RSS feed, filters by timestamp, downloads full article text, and saves everything.

---

### 1. Feed Discovery

When you run `python3 scraper.py add <url>`, the scraper uses a **3-strategy fallback chain** to find the portal's RSS/Atom feed:

#### Strategy 1: HTML `<link>` Tags
Fetches the portal's homepage and looks for standard RSS autodiscovery tags:
```html
<link rel="alternate" type="application/rss+xml" href="/feed" />
```
This is the most reliable method — most news sites include these tags in their `<head>`.

#### Strategy 2: Common Feed Paths
If no `<link>` tag is found, the scraper tries common RSS URL patterns:
```
/rss, /feed, /rss.xml, /feed.xml, /feeds/rss,
/feeds/najnovije.xml, /feeds/latest, /atom.xml, /index.xml
```
Each URL is fetched and validated (must return HTTP 200 with valid RSS/Atom XML).

#### Strategy 3: LLM Fallback (Ollama)
As a last resort, the scraper sends the portal's HTML `<link>` and `<meta>` tags to a local LLM (Ollama with llama3:8b) and asks it to identify the feed URL. The LLM's response is validated before use.

> **Note:** The LLM is only used during feed *discovery* (the `add` command). Regular scraping does not use the LLM at all — it's pure RSS parsing.

**Ollama requirement:** Only needed if strategies 1 and 2 fail. If you don't have Ollama installed, the scraper still works for any portal with standard RSS links or common feed paths (which is the vast majority).

---

### 2. RSS Parsing

The scraper handles both **RSS 2.0** and **Atom** feed formats.

#### RSS 2.0 Parsing
Extracts from each `<item>`:
| Field | XML Element | Notes |
|---|---|---|
| Title | `<title>` | Required |
| URL | `<link>` | Required |
| Date | `<pubDate>` | RFC 822 format, also checks `<publication_date>` |
| Category | `<category>` | Optional |
| Summary | `<description>` | HTML stripped, truncated to 300 chars |

#### Atom Parsing
Falls back to Atom namespace (`http://www.w3.org/2005/Atom`) if no RSS 2.0 items are found.

#### Date Parsing
Handles multiple date formats that different portals use:
- **RFC 822**: `Thu, 13 Mar 2026 22:19:00 +0100` (standard RSS)
- **ISO 8601**: `2026-03-13T22:19:00+01:00` (Atom, some RSS feeds)
- **ISO variants**: with/without timezone, with/without microseconds

#### Encoding Fix
Some feeds (notably vlada.gov.hr) declare `encoding="utf-16"` in the XML header but actually serve UTF-8. The parser detects XML parse failures and retries with a forced UTF-8 encoding declaration.

#### Media URL Filtering
URLs pointing to media files (`.mp4`, `.mp3`, `.pdf`, `.jpg`, etc.) are automatically skipped — these are not scrapable article pages. This prevents failed extraction attempts on HRT's video CDN links.

---

### 3. Full Article Extraction

After collecting article metadata from RSS, the scraper downloads the **full text** of each article using [trafilatura](https://trafilatura.readthedocs.io/).

#### How trafilatura works
trafilatura is a Python library designed specifically for web article text extraction. Under the hood it:

1. **Downloads** the HTML page
2. **Identifies** the main content area using a combination of:
   - DOM structure analysis (finds `<article>`, `<main>`, content `<div>`s)
   - Text density scoring (paragraphs with more text are more likely content)
   - Boilerplate removal (navigation, footers, sidebars, ads)
   - Comparison against known templates
3. **Extracts** clean text with optional metadata (author, date, categories)

It works universally across news sites without needing site-specific CSS selectors — this is why it achieves ~98%+ success rate across all 8 configured portals.

#### Two-attempt extraction
Each article gets two chances:
1. **Primary**: trafilatura's own fetcher (`trafilatura.fetch_url()` → `trafilatura.extract()`)
2. **Fallback**: If the primary fails, re-fetch with the scraper's resilient HTTP session (which has retries and backoff), then pass the HTML to `trafilatura.extract()`

#### Parallel fetching
Content is fetched using a `ThreadPoolExecutor` with **8 workers** by default. This means 8 articles are downloaded simultaneously, dramatically reducing total scrape time (e.g., 383 articles in ~30 seconds vs ~5 minutes sequentially).

---

### 4. Incremental Scraping

The scraper tracks the **last scraped timestamp** per portal in `portals.json`:

```json
{
  "portals": {
    "index.hr": {
      "base_url": "https://www.index.hr",
      "feed_url": "https://www.index.hr/rss",
      "last_scraped": "2026-03-13T22:27:00+01:00"
    }
  }
}
```

On each run:
1. The RSS feed is fetched
2. Articles with `pubDate` ≤ `last_scraped` are skipped
3. Only new articles are processed and added to `articles.json`
4. `last_scraped` is updated to the newest article's timestamp
5. Articles are **deduplicated by URL** — the same article is never stored twice

Use `--all` to ignore timestamps and re-fetch everything:
```bash
python3 scraper.py scrape --all
```

---

## CLI Reference

### `add <url>`
Auto-discover and register a new news portal.

```bash
python3 scraper.py add https://www.index.hr
```

- Discovers the RSS feed URL using the 3-strategy chain
- Validates by fetching a sample of articles
- Saves to `portals.json`
- Does **not** scrape articles (run `scrape` separately)

### `scrape [portal] [--all]`
Fetch new articles from configured portals.

```bash
# Scrape all portals (incremental — only new articles)
python3 scraper.py scrape

# Scrape a specific portal
python3 scraper.py scrape index.hr

# Ignore timestamps, fetch everything
python3 scraper.py scrape --all

# Combine: all articles from one portal
python3 scraper.py scrape index.hr --all
```

### `list`
Show all configured portals with their feed URLs and last scrape timestamps.

```bash
python3 scraper.py list
```

---

## File Structure

```
.
├── scraper.py          # Main scraper script (all logic in one file)
├── portals.json        # Portal configuration (feed URLs, timestamps)
├── portals.json.bak    # Automatic backup of config (updated each save)
├── articles.json       # Scraped articles output
├── articles.json.bak   # Automatic backup of articles (updated each save)
├── requirements.txt    # Python dependencies
└── README.md           # This file
```

---

## Data Format

### portals.json
```json
{
  "portals": {
    "index.hr": {
      "base_url": "https://www.index.hr",
      "feed_url": "https://www.index.hr/rss",
      "last_scraped": "2026-03-13T22:27:00+01:00"
    }
  }
}
```

### articles.json
Articles are sorted newest-first. Each article has:
```json
{
  "title": "Naslov članka",
  "url": "https://www.index.hr/vijesti/clanak/...",
  "published": "2026-03-13T22:27:00+01:00",
  "category": "Vijesti",
  "summary": "First 300 characters of the RSS description...",
  "portal": "index.hr",
  "content": "Full article text extracted by trafilatura. Can be several thousand characters long..."
}
```

| Field | Source | Notes |
|---|---|---|
| `title` | RSS `<title>` | Always present |
| `url` | RSS `<link>` | Always present, used for deduplication |
| `published` | RSS `<pubDate>` | ISO 8601 format |
| `category` | RSS `<category>` | May be empty |
| `summary` | RSS `<description>` | HTML stripped, max 300 chars |
| `portal` | Derived from domain | e.g. `index.hr` |
| `content` | trafilatura extraction | Full article text, empty string if extraction failed |

---

## Resilience Features

The scraper is designed to run unattended (e.g., via cron) without data loss or silent failures.

### Network Resilience
| Feature | Detail |
|---|---|
| **Automatic retries** | All HTTP requests retry 3× with exponential backoff (1s → 2s → 4s) |
| **Retry on server errors** | Retries on HTTP 429, 500, 502, 503, 504 |
| **Connection pooling** | Shared `requests.Session` with 10 pooled connections |
| **Timeouts** | All requests have explicit timeouts (10–15s) |
| **Two-attempt content fetch** | trafilatura fetcher → fallback to resilient session |

### Feed Resilience
| Feature | Detail |
|---|---|
| **Feed health check** | Before scraping, verifies the saved feed URL still works |
| **Auto re-discovery** | If a feed URL stops responding, re-runs the 3-strategy discovery |
| **Encoding auto-fix** | Handles feeds that declare wrong encoding (utf-16 → utf-8) |
| **Media URL filtering** | Automatically skips `.mp4`, `.mp3`, `.pdf`, `.jpg`, etc. |
| **Per-portal isolation** | One portal failing doesn't stop the others |

### Data Resilience
| Feature | Detail |
|---|---|
| **Atomic file writes** | Writes to temp file → `os.replace()` (no corrupt JSON on crash) |
| **Automatic backups** | Creates `.bak` of both config and articles before every save |
| **Corrupt JSON recovery** | If a JSON file is corrupted, automatically restores from `.bak` |
| **URL deduplication** | Same article URL is never stored twice |

---

## Configured Portals

The 8 currently configured Croatian news portals:

| Portal | Feed URL | Typical Feed Size |
|---|---|---|
| index.hr | `https://www.index.hr/rss` | ~150 articles |
| 24sata.hr | `https://www.24sata.hr/feeds/najnovije.xml` | ~20 articles |
| jutarnji.hr | `https://www.jutarnji.hr/feed` | ~50 articles |
| dnevnik.hr | `https://dnevnik.hr/rss` | ~10 articles |
| vijesti.hrt.hr | `https://vijesti.hrt.hr/feed.xml` | ~33 articles |
| net.hr | `https://net.hr/feed` | ~50 articles |
| n1info.hr | `https://n1info.hr/feed` | ~50 articles |
| vecernji.hr | `https://www.vecernji.hr/feeds/latest` | ~20 articles |

> **Feed window:** Most feeds contain only today's articles (rolling window). HRT goes back ~2 weeks. To capture all articles, the scraper should run at least once daily.

---

## Limitations & Known Quirks

### RSS Feed Coverage
- Most Croatian news portals only expose the **latest ~10–150 articles** in their RSS feed (rolling window).
- To build a historical archive, the scraper must run **at least once per day**. Articles that rotate out of the feed before a scrape are lost.

### Portals That Don't Work
- **nacional.hr** — Behind Cloudflare, returns HTTP 403 on all RSS/API endpoints. No feed available.
- **klik.hr** — Articles are JavaScript-rendered (SPA). trafilatura only extracts ~4% of content. Removed from config.
- **vlada.gov.hr** — Feed declares `utf-16` encoding but serves `utf-8`. The encoding fix handles it, but was removed at user request.

### Content Extraction
- trafilatura achieves **~98%+ success rate** on standard news article pages.
- It may fail on pages that are entirely JavaScript-rendered (no server-side HTML).
- Media URLs (`.mp4`, `.mp3`) in RSS feeds are filtered out since they have no article text.

### LLM (Ollama) Dependency
- Ollama is **only used as a last-resort** during feed discovery (`add` command).
- If Ollama is not running, the scraper still works — it just can't use the LLM fallback.
- Regular `scrape` operations **never** use the LLM.

---

## Automation with Cron

To scrape all portals every hour:

```bash
# Edit crontab
crontab -e

# Add this line (runs every hour at :00, logs output)
0 * * * * cd /path/to/PlaywrightTest && python3 scraper.py scrape >> scrape.log 2>&1
```

For daily scraping (sufficient for most portals):
```bash
# Run at 6 AM and 6 PM
0 6,18 * * * cd /path/to/PlaywrightTest && python3 scraper.py scrape >> scrape.log 2>&1
```

---

## Adding a New Portal

Adding a new portal is a one-command operation:

```bash
python3 scraper.py add https://www.example-news.hr
```

**What happens behind the scenes:**
1. The scraper fetches the portal's homepage
2. Looks for `<link type="application/rss+xml">` tags → tries common paths → asks LLM
3. Validates the discovered feed by parsing it
4. Saves the portal config to `portals.json`

**Requirements for a portal to work:**
- Must have a publicly accessible RSS or Atom feed
- Articles must be server-rendered HTML (not pure JavaScript SPAs)
- Must not be behind aggressive bot protection (e.g., Cloudflare challenge pages)

**If auto-discovery fails**, you can manually add a portal by editing `portals.json`:
```json
{
  "portals": {
    "my-portal.hr": {
      "base_url": "https://www.my-portal.hr",
      "feed_url": "https://www.my-portal.hr/custom/feed/path",
      "last_scraped": null
    }
  }
}
```

---

## Dependencies

| Package | Purpose |
|---|---|
| [requests](https://docs.python-requests.org/) | HTTP client with session pooling and retry support |
| [trafilatura](https://trafilatura.readthedocs.io/) | Universal article text extraction from HTML |
| [urllib3](https://urllib3.readthedocs.io/) | Retry/backoff strategy (used by requests adapter) |

All other imports (`json`, `xml.etree.ElementTree`, `concurrent.futures`, `tempfile`, etc.) are Python standard library.

**Python version:** 3.10+ required (uses `X | Y` union type syntax).

Install all dependencies:
```bash
pip install -r requirements.txt
```
