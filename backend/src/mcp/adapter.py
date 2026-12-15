"""Adapter: expose the LAAD MCP server's tools to LangChain/LangGraph.

Transport resolution:
  - MCP_SERVER_URL set (compose prod): connect over the wire via streamable_http_client.
  - MCP_SERVER_URL unset/empty (tests, local dev): in-process connection
    through mcp.shared.memory — same ClientSession API, no network.

Both paths return langchain tools bound to a long-lived ClientSession.
"""

from __future__ import annotations

import asyncio
import os

import httpx
from langchain_mcp_adapters.tools import convert_mcp_tool_to_langchain_tool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.memory import create_connected_server_and_client_session

from backend.src.mcp.server import mcp as _mcp

# (session, tools, context_manager) — the CM must stay referenced or GC
# finalizes it and cancels the in-process server task mid-call.
_shared: tuple[ClientSession, list, object] | None = None
# RAG-29: init lock + owning loop; the session/task-group is bound to the
# loop that created it, so a different loop must rebuild instead of reuse.
_shared_lock: asyncio.Lock | None = None
_shared_loop: asyncio.AbstractEventLoop | None = None


def _get_lock(loop: asyncio.AbstractEventLoop) -> asyncio.Lock:
    global _shared_lock, _shared_loop
    if _shared_lock is None or _shared_loop is not loop:
        _shared_lock = asyncio.Lock()
        _shared_loop = loop
    return _shared_lock


async def get_langchain_tools() -> list:
    """Return the LAAD MCP tools as LangChain tools (cached singleton)."""
    global _shared
    loop = asyncio.get_running_loop()
    if _shared is not None and _shared_loop is loop:
        return _shared[1]
    async with _get_lock(loop):
        if _shared is not None and _shared_loop is loop:
            return _shared[1]
        # Stale singleton from another loop: drop it (its CM belongs to a
        # dead loop and cannot be closed safely from here).
        _shared = None
        url = os.getenv("MCP_SERVER_URL", "")
        if url:
            token = os.getenv("MCP_AUTH_TOKEN", "").strip()
            http_client = (
                httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"})
                if token
                else None
            )
            cm = streamable_http_client(url, http_client=http_client)
            read, write, _ = await cm.__aenter__()
            session = await ClientSession(read, write).__aenter__()
            await session.initialize()
        else:
            cm = create_connected_server_and_client_session(_mcp._mcp_server)
            session = await cm.__aenter__()
        result = await session.list_tools()
        tools = [convert_mcp_tool_to_langchain_tool(session, t) for t in result.tools]
        _shared = (session, tools, cm)
        return tools


def reset_tools() -> None:
    """Drop the cached singleton (tests only)."""
    global _shared, _shared_lock, _shared_loop
    _shared = None
    _shared_lock = None
    _shared_loop = None
