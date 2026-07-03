"""Configuration for the Trino MCP server.

All values come from environment variables (loaded from a local .env file).
Nothing secret is hard-coded here — PRESTO_PASS must be supplied via the
environment. Defaults match the infiniteanalytics Trino setup.
"""

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    # --- Connection ---
    host: str = os.environ.get("PRESTO_URL", "trino.infiniteanalytics.com")
    port: int = int(os.environ.get("PRESTO_PORT", "443"))
    user: str = os.environ.get("PRESTO_USER", "application")
    password: str = os.environ.get("PRESTO_PASS", "")
    http_scheme: str = os.environ.get("PRESTO_HTTP_SCHEME", "https")

    # --- Default namespace ---
    catalog: str = os.environ.get("PRESTO_CATALOG", "delta")
    schema: str = os.environ.get("PRESTO_SCHEMA", "default")

    # --- Behaviour / safety ---
    # Result-size cap for a single query response.
    max_rows: int = int(os.environ.get("TRINO_MAX_ROWS", "100"))
    # IMPORTANT: keep this SHORT for an interactive LLM gateway. This is the
    # real backstop against a bad LLM-generated query burning the cluster.
    # (Production ETL uses 120m — do NOT copy that here.)
    query_timeout: str = os.environ.get("TRINO_QUERY_TIMEOUT", "120s")
    # Payload encoding. "json+zstd" needs a recent trino client + zstandard.
    # Set TRINO_ENCODING="" to disable if your client version doesn't support it.
    encoding: str = os.environ.get("TRINO_ENCODING", "json+zstd")

    env: str = os.environ.get("ENV", "dev")

    # --- MCP server transport (how clients reach THIS server) ---
    # stdio          → local subprocess (Claude Desktop default)
    # streamable-http→ hosted HTTP service; clients connect to a URL (/mcp)
    # sse            → legacy HTTP/SSE transport (/sse)
    transport: str = os.environ.get("MCP_TRANSPORT", "stdio")
    # 127.0.0.1 = local only (safe for testing). 0.0.0.0 = reachable from the
    # network (needed for "anybody can connect", but read the security notes!).
    mcp_host: str = os.environ.get("MCP_HOST", "127.0.0.1")
    mcp_port: int = int(os.environ.get("MCP_PORT", "8000"))

    @property
    def client_tags(self) -> list[str]:
        # Lets you find/kill LLM-generated queries in the Trino UI.
        return ["mcp", "llm-generated", self.env]

    @property
    def session_properties(self) -> dict[str, str]:
        return {
            "query_max_run_time": self.query_timeout,
            "spill_enabled": "true",
            "join_distribution_type": "automatic",
        }


settings = Settings()
