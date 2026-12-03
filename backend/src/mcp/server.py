"""LAAD MCP server: exposes RAG + structured data tools to agents via Streamable HTTP/stdio.

Run standalone:  python -m backend.src.mcp.server --transport http
"""

from __future__ import annotations

import argparse
import hmac
import logging
import os

from mcp.server.fastmcp import FastMCP

from backend.src.mcp.tools import ALL_TOOLS
from backend.src.observability.tracing import setup_tracing

log = logging.getLogger(__name__)

# Shared bearer token for the streamable-HTTP transport. The MCP tools can
# read every ATM's data, so the network transport must not be anonymous.
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "").strip()
if not MCP_AUTH_TOKEN:
    log.warning("MCP_AUTH_TOKEN is not set — MCP HTTP transport is unauthenticated")


class BearerAuthMiddleware:
    """Require `Authorization: Bearer <MCP_AUTH_TOKEN>` on the MCP endpoint.

    Pure ASGI (not BaseHTTPMiddleware) so streaming/SSE responses are not
    buffered or broken.
    """

    def __init__(self, app, token: str):
        self.app = app
        self._expected = f"Bearer {token}".encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path", "").rstrip("/") == "/mcp":
            headers = dict(scope.get("headers") or [])
            provided = headers.get(b"authorization", b"")
            if not hmac.compare_digest(provided, self._expected):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"www-authenticate", b"Bearer"),
                        ],
                    }
                )
                await send(
                    {
                        "type": "http.response.body",
                        "body": b'{"error":"unauthorized"}',
                    }
                )
                return
        await self.app(scope, receive, send)


mcp = FastMCP("laad", host="0.0.0.0", port=8001)

# After FastMCP(): its __init__ installs the root RichHandler, and handler-level
# filter attach (vs root-logger level) is what makes trace IDs land in logs.
setup_tracing("atm-mcp")

for _tool in ALL_TOOLS:
    mcp.add_tool(_tool)


def create_app():
    """Build the streamable-HTTP app, wrapped in bearer auth when configured.

    Fail closed only for the network transport: the backend also imports this
    module for the in-process adapter, which never listens on a socket.
    """
    if not MCP_AUTH_TOKEN and os.getenv("LAAD_ENV") == "production":
        raise RuntimeError(
            "MCP_AUTH_TOKEN is required in production; the MCP tools expose "
            "per-ATM data and must not be reachable anonymously"
        )
    app = mcp.streamable_http_app()
    if MCP_AUTH_TOKEN:
        app.add_middleware(BearerAuthMiddleware, token=MCP_AUTH_TOKEN)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="LAAD MCP server")
    parser.add_argument("--transport", choices=["http", "stdio"], default="http")
    args = parser.parse_args()
    if args.transport == "http":
        import uvicorn

        uvicorn.run(create_app(), host="0.0.0.0", port=8001, log_level="info")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
