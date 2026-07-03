"""Tool 2 — run_sql_query.

Safely executes read-only Trino SQL produced by the client's LLM and returns
rows. This is the "hands" of the server: validate → cap → execute.
"""

import functools

import anyio

from trino_client import execute_query


def register(mcp) -> None:
    @mcp.tool()
    async def run_sql_query(sql: str, max_rows: int = 100) -> dict:
        """Execute a READ-ONLY Trino SQL query and return the rows.

        The SQL dialect is Trino (Presto) SQL. Call get_poi_schema first to
        learn the exact table and column names before writing the query.

        Server-enforced rules:
          - Only a single SELECT / WITH / SHOW / DESCRIBE / EXPLAIN statement is
            allowed.
          - Any write or DDL (INSERT / UPDATE / DELETE / MERGE / DROP / ALTER /
            CREATE / TRUNCATE / ...) is rejected.
          - Results are hard-capped at `max_rows` rows and the query has a short
            server-side timeout.
          - Fully-qualify tables as catalog.schema.table (default catalog is
            "delta").

        Args:
            sql: A single read-only Trino SQL statement.
            max_rows: Maximum rows to return (default 100; also the ceiling).

        Returns columns, rows, row_count, whether results were truncated, and
        the SQL actually executed. On failure returns
        {"success": false, "error": ...} — read the error message, correct the
        query, and try again.
        """
        # Trino I/O is blocking; run it in a worker thread so the async event
        # loop stays free (otherwise the whole server stalls and clients time out).
        return await anyio.to_thread.run_sync(
            functools.partial(execute_query, sql, max_rows=max_rows)
        )
