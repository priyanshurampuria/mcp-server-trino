# Trino POI MCP Server

An MCP server that lets a client's LLM answer natural-language questions by
querying Trino. The server does **not** write SQL — the LLM does. The server
only:

1. **Shows the LLM the schema** — `get_poi_schema` (the *eyes*)
2. **Runs the LLM's SQL safely** — `run_sql_query` (the *hands*)

```
User question
  → LLM calls get_poi_schema      (learn POI tables + columns)
  → LLM writes Trino SQL
  → LLM calls run_sql_query(sql)   (server validates → Trino → rows)
  → LLM reads rows → answers the user
```

## Layout

```
main.py            FastMCP server entry point; registers the tools
config.py          env-driven settings (connection, limits)
trino_client.py    connection + read-only validation + execution
tools/
  __init__.py      register_all(mcp)
  poi_schema.py    tool 1: get_poi_schema
  run_query.py     tool 2: run_sql_query
```

Add a new tool by creating `tools/<name>.py` with a `register(mcp)` function
and calling it from `tools/__init__.py:register_all`.

## Tools

### `get_poi_schema(table=None, search="poi", catalog=None, schema=None)`
Finds POI tables and returns their columns/types. Call it before writing SQL.
- No args → lists tables matching `%poi%` in `delta.default` and describes them.
- `table="poi_master"` → describes just that table.

### `run_sql_query(sql, max_rows=100)`
Executes one **read-only** Trino statement and returns `{columns, rows, row_count,
truncated, executed_sql}`. Guards enforced server-side:
- Only `SELECT / WITH / SHOW / DESCRIBE / EXPLAIN`; all writes/DDL rejected.
- Single statement only (no `;`-chaining).
- Results hard-capped at `max_rows`; missing `LIMIT` is auto-wrapped.
- Short server-side query timeout (`TRINO_QUERY_TIMEOUT`).

On error it returns `{"success": false, "error": ...}` verbatim so the LLM can
self-correct and retry.

## Setup

This project uses [uv](https://docs.astral.sh/uv/) for dependency and
environment management. Install uv first if you don't have it:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then create the environment and install dependencies (declared in
`pyproject.toml`):

```bash
uv sync                     # creates .venv and installs deps
cp .env.example .env        # then edit .env and set PRESTO_PASS
```

Manage dependencies with `uv add <pkg>` / `uv remove <pkg>` — never edit
`pyproject.toml` by hand.

## Run

```bash
uv run main.py              # stdio transport (Claude Desktop, MCP Inspector, ...)
```

`uv run` uses the project's `.venv` automatically — no manual `activate` needed.

Inspect interactively:

```bash
npx @modelcontextprotocol/inspector uv run main.py
```

Register with an MCP client (e.g. Claude Desktop `mcpServers` config):

```json
{
  "mcpServers": {
    "trino-poi": {
      "command": "uv",
      "args": [
        "--directory", "/home/priyanshu/mcp-server-trino",
        "run", "main.py"
      ]
    }
  }
}
```

## Security notes

- Every query runs as the shared `application` service account — no per-user
  attribution or row-level security. `client_tags=["mcp","llm-generated",ENV]`
  makes LLM queries identifiable/killable in the Trino UI.
- Keep `TRINO_QUERY_TIMEOUT` short (seconds–minutes). `LIMIT` caps rows
  returned, **not** scan cost — the timeout is the real backstop.
- `.env` is git-ignored. Rotate any password that has been shared in plaintext.
