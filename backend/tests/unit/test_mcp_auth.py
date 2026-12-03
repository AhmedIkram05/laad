"""Bearer auth for the MCP HTTP transport (RAG-02)."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from backend.src.mcp.server import BearerAuthMiddleware


def _call(*, path="/mcp", authorization=None, token="shared-secret"):
    sent = []
    called = {"app": 0}

    async def app(scope, receive, send):
        called["app"] += 1
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    headers = []
    if authorization is not None:
        headers.append((b"authorization", authorization.encode()))

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        sent.append(message)

    middleware = BearerAuthMiddleware(app, token)
    asyncio.run(
        middleware(
            {"type": "http", "path": path, "headers": headers},
            receive,
            send,
        )
    )
    return called["app"], sent


@pytest.mark.parametrize("authorization", [None, "", "Basic abc", "Bearer wrong"])
def test_mcp_endpoint_rejects_missing_or_wrong_token(authorization):
    app_called, sent = _call(authorization=authorization)

    assert app_called == 0
    assert sent[0]["status"] == 401
    assert (b"www-authenticate", b"Bearer") in sent[0]["headers"]


def test_mcp_endpoint_accepts_correct_token():
    app_called, sent = _call(authorization="Bearer shared-secret")

    assert app_called == 1
    assert sent[0]["status"] == 200


def test_non_mcp_paths_are_not_intercepted():
    app_called, sent = _call(path="/health")

    assert app_called == 1
    assert sent[0]["status"] == 200


def test_create_app_fails_closed_in_production_without_token(monkeypatch):
    import backend.src.mcp.server as server

    monkeypatch.setattr(server, "MCP_AUTH_TOKEN", "")
    monkeypatch.setenv("LAAD_ENV", "production")

    with pytest.raises(RuntimeError, match="MCP_AUTH_TOKEN"):
        server.create_app()


def test_create_app_wraps_the_transport_when_token_is_set(monkeypatch):
    import backend.src.mcp.server as server

    app = MagicMock()
    monkeypatch.setattr(server, "MCP_AUTH_TOKEN", "shared-secret")
    monkeypatch.setattr(server.mcp, "streamable_http_app", lambda: app)

    assert server.create_app() is app
    app.add_middleware.assert_called_once_with(
        server.BearerAuthMiddleware, token="shared-secret"
    )
