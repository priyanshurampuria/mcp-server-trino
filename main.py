"""Trino POI MCP server.

Creates the FastMCP server and attaches the tools defined under `tools/`:

  1. get_poi_schema  — discover POI table/column names from Trino (the "eyes")
  2. run_sql_query   — safely execute read-only Trino SQL          (the "hands")

The LLM writes the SQL; this server only shows it the schema and runs its
queries under read-only, row-capped, timeout-bounded guards.

Run over stdio (default):   uv run main.py
"""

from mcp.server.fastmcp import FastMCP

from config import settings
from tools import register_all

# host/port only matter for the HTTP transports; ignored for stdio.
mcp = FastMCP("trino-poi", host=settings.mcp_host, port=settings.mcp_port)

# Attach every tool module in tools/ to this server.
register_all(mcp)


if __name__ == "__main__":
    # Transport is chosen via MCP_TRANSPORT env var (default: stdio).
    #   stdio           → local subprocess (Claude Desktop default)
    #   streamable-http → hosted HTTP service at http://<host>:<port>/mcp
    #   sse             → legacy HTTP/SSE at http://<host>:<port>/sse
    mcp.run(transport=settings.transport)