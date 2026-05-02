# CooNet MCP Server

CooNet exposes its news database over the [Model Context Protocol (MCP)](https://modelcontextprotocol.io), allowing any compatible LLM — Claude, GPT-4, Gemini, or any MCP-enabled client — to query Croatian news articles using natural language.

The MCP server ships as the standalone [`coonet-mcp`](https://pypi.org/project/coonet-mcp/) Python package. It runs locally on the client machine, talks **stdio** with the LLM, and connects directly to the CooNet PostgreSQL database via `DATABASE_URL`.

---

## Architecture

```
LLM client (Claude Desktop / Claude Code / any MCP client)
      │
      │  stdio
      ▼
coonet-mcp (pip-installed, runs on the client machine)
      │
      │  asyncpg
      ▼
PostgreSQL (CooNet DB — localhost in dev, over Tailscale in prod)
```

The CooNet FastAPI backend is **not in the loop**. The MCP server reads the same database directly. The dashboard's API keys are unrelated to MCP — Postgres reachability (firewall / Tailscale) is the access boundary.

### Key files

| File | Role |
|---|---|
| `mcp-server/src/coonet_mcp/server.py` | All 8 tool definitions |
| `mcp-server/src/coonet_mcp/cli.py` | `coonet-mcp` CLI entry point (stdio by default) |
| `mcp-server/pyproject.toml` | Package metadata; declared on PyPI as `coonet-mcp` |

---

## Install

```bash
pip install coonet-mcp
```

Or, with no install, via [`uvx`](https://docs.astral.sh/uv/):

```bash
uvx coonet-mcp --help
```

Requires Python 3.11+ and network reachability to the CooNet PostgreSQL instance.

---

## Configure your MCP client

### Claude Desktop

Edit `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://coonet:PASSWORD@HOST:5432/coonet"
      }
    }
  }
}
```

Restart Claude Desktop. The 8 tools appear automatically in conversations.

### Claude Code

Place `.mcp.json` at the project root (or use the user-level config):

```json
{
  "mcpServers": {
    "coonet": {
      "command": "coonet-mcp",
      "args": ["--transport", "stdio"],
      "env": {
        "DATABASE_URL": "postgresql+asyncpg://coonet:PASSWORD@HOST:5432/coonet"
      }
    }
  }
}
```

Verify:
```bash
claude mcp list   # coonet: stdio (coonet-mcp) - ✓ Connected
```

### With `uvx` (no install)

Replace `"command": "coonet-mcp"` with:

```json
"command": "uvx",
"args": ["coonet-mcp"],
```

---

## Picking the `DATABASE_URL`

| Environment | URL |
|---|---|
| Local dev (backend running via `docker compose up`) | `postgresql+asyncpg://coonet:coonet_dev@localhost:5432/coonet` |
| Production over Tailscale | `postgresql+asyncpg://coonet:PASSWORD@100.65.11.47:5432/coonet` |
| Production via DNS | `postgresql+asyncpg://coonet:PASSWORD@infocov-compute.uniri.hr:5432/coonet` |

Production credentials live in the server's `.env` (`POSTGRES_USER`, `POSTGRES_PASSWORD`). Postgres is exposed on port 5432 by `docker-compose.prod.yml`; Tailscale provides the network access control. Off-tailnet clients cannot reach the DB — that is the intended behavior.

---

## The 8 tools

| Tool | Description |
|---|---|
| `get_stats()` | Dataset overview — totals, portal count, latest article date. Call first to orient. |
| `list_portals()` | All news portals with IDs and status. |
| `list_categories()` | All distinct article categories. |
| `search_articles(query?, portal_id?, category?, date_from?, date_to?, page?, limit?)` | Keyword + filter search. Returns titles + summaries (never full content). |
| `get_article(id, include_entities?)` | Full article text by ID, optionally with NER tags. |
| `get_entity_mentions(entity_type?, limit?)` | Most-mentioned named entities. Types: `PER`, `ORG`, `LOC`. |
| `get_entity_co_occurrences(entity_text, entity_type?, limit?, days?)` | Entities that co-occur with a given one. |
| `get_articles_by_entity(entity_text, entity_type?, page?, limit?, include_content?)` | Articles tagged with a specific entity by NER. More precise than substring search for known people / orgs / places. |

Entities come from spaCy's `hr_core_news_lg` Croatian model.

---

## Typical query patterns

| User question | Tool calls |
|---|---|
| "Što se danas događa u vijestima?" | `get_stats()` → `search_articles(date_from="today")` |
| "Najnovije vijesti o Trumpu" | `get_articles_by_entity("Trump", "PER")` |
| "Vijesti iz sporta" | `list_categories()` → `search_articles(category="Sport")` |
| "Daj mi detalje o ovom članku" | `get_article(id)` |
| "Tko se najviše spominje u vijestima?" | `get_entity_mentions(entity_type="PER")` |
| "Vijesti s index.hr o politici" | `list_portals()` → `search_articles(portal_id=1, category="Politika")` |
