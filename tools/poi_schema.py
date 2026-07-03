"""Tool 1 — get_poi_schema.

Discovers POI (point-of-interest) table and column names from Trino so the
client's LLM knows exactly what to query. This is the "eyes" of the server.
"""

import functools
from typing import Optional

import anyio

from trino_client import fetch_poi_schema, execute_query


def register(mcp) -> None:
    @mcp.tool()
    async def get_poi_schema(
        catalog: Optional[str] = None,
        schema: Optional[str] = None,
    ) -> dict:
        """Discover the schema of POI (places-of-interest) tables in the Trino warehouse.

        Call this FIRST, before writing any SQL, to learn the exact table names
        and column names/types that exist. Feed what you learn into run_sql_query.

        Args:
            catalog: Trino catalog. Defaults to the server default ("delta").
            schema: Trino schema. Defaults to the server default ("default").

        Returns a dict with the matched table names and, for each returned
        table, its columns with data types. On failure returns
        {"success": false, "error": ...}.
        """
        # Trino I/O is blocking; run it in a worker thread so the async event
        # loop stays free (otherwise the whole server stalls and clients time out).
        return await anyio.to_thread.run_sync(
            functools.partial(
                fetch_poi_schema,
                catalog=catalog,
                schema=schema,
            )
        )
