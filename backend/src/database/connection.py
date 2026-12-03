from __future__ import annotations

import os

import psycopg2
import psycopg2.pool
import psycopg2.extras
import threading
from contextlib import contextmanager
from typing import Optional

from backend.src.database.config import DB_CONFIG

# Thread-safe connection pool (lazy initialisation)
_pool: Optional[psycopg2.pool.ThreadedConnectionPool] = None
_pool_lock = threading.Lock()


def _pool_limit(name: str, default: int) -> int:
    """Read a positive pool size from the environment, falling back safely."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _get_pool() -> psycopg2.pool.ThreadedConnectionPool:
    global _pool
    if _pool is None:
        # Double-checked lock: two threads racing past the outer check must
        # not each construct a pool (the loser leaks its connections).
        with _pool_lock:
            if _pool is None:
                # Each process owns one pool. With 4 uvicorn workers plus the
                # consumer, generator, and MCP server, 10 each keeps the
                # worst case at 70 connections (< PostgreSQL's default 100).
                minconn = _pool_limit("DB_POOL_MIN", 2)
                maxconn = _pool_limit("DB_POOL_MAX", 10)
                if maxconn < minconn:
                    maxconn = minconn
                _pool = psycopg2.pool.ThreadedConnectionPool(
                    minconn=minconn, maxconn=maxconn, **DB_CONFIG
                )
    return _pool


def get_conn() -> psycopg2.extensions.connection:
    """Check out a raw connection from the pool with retry logic.

    Implements exponential backoff to handle temporary pool exhaustion.

    Raises:
        psycopg2.pool.PoolError: If pool exhausted after retries.
    """
    import time

    pool = _get_pool()
    max_attempts = 3
    retry_delay = 0.1  # Start with 100ms

    for attempt in range(max_attempts):
        try:
            return pool.getconn()
        except psycopg2.pool.PoolError:
            if attempt < max_attempts - 1:
                # Exponential backoff: 0.1s, 0.2s before final attempt
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                # Final attempt failed, raise
                raise


def release_conn(conn: psycopg2.extensions.connection) -> None:
    # Ensure pooled connections are returned in a clean transaction state.
    try:
        conn.rollback()
    except Exception:
        # If rollback fails (e.g. bad/closed connection), still return it and
        # let the pool/client lifecycle handle replacement when needed.
        pass
    _get_pool().putconn(conn)


@contextmanager
def get_cursor(commit: bool = False):
    """Context manager yielding a RealDictCursor.

    Yields a cursor that returns rows as dicts. If `commit` is True the
    connection will be committed after the block; exceptions will rollback.
    """
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
            if commit:
                conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        release_conn(conn)
