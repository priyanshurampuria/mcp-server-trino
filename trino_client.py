"""Trino client: connection, read-only validation, and query execution.

The MCP server never writes SQL — the client's LLM does. This module is the
"hands and eyes": it discovers schema and executes LLM-generated SQL safely.
"""

import re
from typing import Any, Optional

from trino.auth import BasicAuthentication
from trino.dbapi import connect

from config import settings

# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------


def get_connection(catalog: Optional[str] = None, schema: Optional[str] = None):
    """Open a fresh Trino connection. Mirrors the production
    create_trino_connection() but with MCP-appropriate (short) timeouts."""
    kwargs: dict[str, Any] = dict(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        catalog=catalog or settings.catalog,
        schema=schema or settings.schema,
        auth=BasicAuthentication(settings.user, settings.password),
        http_scheme=settings.http_scheme,
        session_properties=settings.session_properties,
    )
    # Only pass these if configured, for compatibility across client versions.
    if settings.encoding:
        kwargs["encoding"] = settings.encoding
    if settings.client_tags:
        kwargs["client_tags"] = settings.client_tags
    return connect(**kwargs)


# ---------------------------------------------------------------------------
# Read-only validation
# ---------------------------------------------------------------------------

_READ_ONLY_STARTERS = {"select", "with", "show", "describe", "desc", "explain"}

# Blocks write verbs anywhere in the statement. Kept deliberately tight: the
# starter-keyword check already forces the statement to BEGIN with a read verb,
# and the ';' check blocks statement chaining — so this list only needs the
# write verbs that `EXPLAIN ANALYZE <stmt>` could actually execute. Common
# column names (comment, set, start, use, ...) are intentionally NOT here;
# including them falsely rejected valid SELECTs like `SELECT comment FROM ...`.
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke)\b",
    re.IGNORECASE,
)


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return sql


def _blank_string_literals(sql: str) -> str:
    """Replace the contents of single-quoted string literals so that words
    like 'please update' inside a literal don't trip the keyword blocklist."""
    return re.sub(r"'(?:''|[^'])*'", "''", sql)


def validate_read_only(sql: str) -> str:
    """Return a cleaned, single, read-only statement or raise ValueError."""
    cleaned = _strip_comments(sql).strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty query.")

    # Scan a copy with string-literal contents blanked, so a ';' or a keyword
    # INSIDE a string (e.g. WHERE name = 'a;b') doesn't trigger a false reject.
    scan = _blank_string_literals(cleaned)

    # Reject multiple statements (statement chaining).
    if ";" in scan:
        raise ValueError(
            "Multiple statements are not allowed — submit a single query."
        )

    first = cleaned.split(None, 1)[0].lower()
    if first not in _READ_ONLY_STARTERS:
        raise ValueError(
            f"Only read-only queries are allowed "
            f"(SELECT / WITH / SHOW / DESCRIBE / EXPLAIN). Got '{first}'."
        )

    match = _FORBIDDEN.search(scan)
    if match:
        raise ValueError(
            f"Query contains a forbidden keyword '{match.group(0)}' — "
            f"only read-only statements are permitted."
        )
    return cleaned


def _has_limit(sql: str) -> bool:
    return re.search(r"\blimit\b", _blank_string_literals(sql), re.IGNORECASE) is not None


def enforce_limit(cleaned: str, first_keyword: str, max_rows: int) -> str:
    """Wrap SELECT/WITH queries that lack a LIMIT so Trino stops early."""
    if first_keyword in ("select", "with") and not _has_limit(cleaned):
        return f"SELECT * FROM (\n{cleaned}\n) AS _mcp_capped LIMIT {max_rows}"
    return cleaned


# ---------------------------------------------------------------------------
# Result handling
# ---------------------------------------------------------------------------


def _cell(value: Any) -> Any:
    """Make a Trino cell JSON-serializable."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


# ---------------------------------------------------------------------------
# Public operations (used by the MCP tools)
# ---------------------------------------------------------------------------


def _sanitize_identifier(name: str) -> str:
    """Keep only characters valid in a plain SQL identifier. Prevents
    injection when we interpolate identifiers into SHOW/DESCRIBE."""
    return re.sub(r"[^\w]", "", name or "")


def fetch_poi_schema(
    catalog: Optional[str] = None,
    schema: Optional[str] = None,
) -> dict[str, Any]:
    """Discover POI table(s) and their columns from the warehouse."""
    catalog = _sanitize_identifier(catalog or settings.catalog)
    schema = _sanitize_identifier(schema or settings.schema)

    conn = get_connection(catalog, schema)
    try:
        cur = conn.cursor()
        tables = ['poi_master']


        described: list[dict[str, Any]] = []
        for tbl in tables:
            safe_tbl = _sanitize_identifier(tbl)
            cur.execute(f'DESCRIBE "{catalog}"."{schema}"."{safe_tbl}"')
            columns = [
                {
                    "column": r[0],
                    "type": r[1],
                    "extra": r[2] if len(r) > 2 else None,
                    "comment": r[3] if len(r) > 3 else None,
                }
                for r in cur.fetchall()
            ]
            described.append({"table": tbl, "columns": columns})

        return {
            "success": True,
            "catalog": catalog,
            "schema": schema,
            "returned_tables": [t["table"] for t in described],
            "tables": described,
        }
    except Exception as exc:  # surface the real error so the LLM can adapt
        return {"success": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        conn.close()


def execute_query(sql: str, max_rows: Optional[int] = None) -> dict[str, Any]:
    """Validate, cap, and execute a read-only Trino query."""
    # settings.max_rows is a HARD ceiling: a caller can ask for fewer, never
    # more. (Previously an explicit max_rows bypassed the cap entirely.)
    requested = settings.max_rows if max_rows is None else max_rows
    cap = max(1, min(int(requested), settings.max_rows))

    try:
        cleaned = validate_read_only(sql)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}

    first = cleaned.split(None, 1)[0].lower()
    final_sql = enforce_limit(cleaned, first, cap)

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(final_sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        # Fetch one extra row to detect truncation; hard cap regardless of SQL.
        raw_rows = cur.fetchmany(cap + 1)
        truncated = len(raw_rows) > cap
        raw_rows = raw_rows[:cap]
        rows = [[_cell(v) for v in row] for row in raw_rows]

        return {
            "success": True,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
            "executed_sql": final_sql,
        }
    except Exception as exc:  # return verbatim so the LLM can self-correct
        return {
            "success": False,
            "error": f"{type(exc).__name__}: {exc}",
            "executed_sql": final_sql,
        }
    finally:
        conn.close()
