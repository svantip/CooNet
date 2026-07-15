# coonet-mcp

MCP server for querying the [CooNet](https://github.com/svantip/CooNet) Croatian news database. It
exposes 8 read-only Model Context Protocol tools that let any MCP-compatible LLM search articles and
explore canonical NER entities and their co-occurrences in natural language.

`coonet-mcp` is standalone: it does **not** call the CooNet backend or use dashboard API keys. It opens
its own async PostgreSQL connection from `DATABASE_URL` and issues only `SELECT` statements, so access
is governed entirely by database credentials and network reachability (typically Tailscale in
production).

## Install & configure

```bash
pip install coonet-mcp        # or run with: uvx coonet-mcp
```

Point your client at the package with a CooNet `DATABASE_URL`. For Claude Code put this in `.mcp.json`
at your project root (for Claude Desktop, in `claude_desktop_config.json`):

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

Use the local URL above when the CooNet stack is running via `docker compose up`; in production use the
Postgres host reachable over Tailscale. The CLI defaults to the `stdio` transport (recommended for
Claude Code and Desktop) and also supports `--transport sse` and `--transport streamable-http`.

Requires Python 3.11+ and a reachable PostgreSQL database with the CooNet schema.

## Documentation

The full tool reference, the entity-quality model the tools read from, and the rest of the platform are
documented in the **[CooNet README](../README.md) → "The MCP server"** section, which is the single
source of truth for the project.
