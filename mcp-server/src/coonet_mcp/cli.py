"""CLI entry point for the CooNet MCP server."""

import click

from coonet_mcp.database import init_database
from coonet_mcp.server import mcp


@click.command()
@click.option(
    "--database-url",
    envvar="DATABASE_URL",
    required=True,
    help="PostgreSQL connection string (postgresql+asyncpg://user:pass@host:5432/db)",
)
@click.option(
    "--transport",
    type=click.Choice(["stdio", "sse", "streamable-http"]),
    default="stdio",
    help="MCP transport: stdio (default), sse, or streamable-http",
)
@click.option("--host", default="0.0.0.0", help="Bind host (only for sse / streamable-http)")
@click.option("--port", default=8080, type=int, help="Bind port (only for sse / streamable-http)")
def main(database_url: str, transport: str, host: str, port: int) -> None:
    """CooNet MCP Server — Croatian news intelligence for LLMs."""
    init_database(database_url)

    if transport == "stdio":
        mcp.run(transport="stdio")
    elif transport == "sse":
        mcp.run(transport="sse", host=host, port=port)
    else:
        mcp.run(transport="streamable-http", host=host, port=port)


if __name__ == "__main__":
    main()
