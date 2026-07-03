"""MCP tool modules for the Trino POI server.

Each tool lives in its own file and exposes a `register(mcp)` function that
attaches it to the shared FastMCP server instance created in server.py.
"""

from tools import poi_schema, run_query


def register_all(mcp) -> None:
    """Register every tool in this package with the given FastMCP server."""
    poi_schema.register(mcp)
    run_query.register(mcp)
