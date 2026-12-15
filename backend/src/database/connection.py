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

    Pool construction itself connects eagerly, so it lives inside the retry
    loop (API-26): a DB that is briefly unavailable at first checkout must
    not fail before backoff exists. Closed pooled connections are discarded
    and replaced instead of being handed to the caller.

    Raises:
        psycopg2.pool.PoolError / psycopg2.OperationalError: after retries.
    """
    import time

    max_attempts = 3
    retry_delay = 0.1  # Start with 100ms

    for attempt in range(max_attempts):
        try:
            pool = _get_pool()
            conn = pool.getconn()
        except (psycopg2.pool.PoolError, psycopg2.OperationalError):
            if attempt < max_attempts - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                raise
            continue
        closed = getattr(conn, "closed", 0)
        if isinstance(closed, int) and closed:
            try:
                pool.putconn(conn, close=True)
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
            if attempt < max_attempts - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
                continue
            raise psycopg2.OperationalError("Pooled connection is closed")
        return conn
    raise psycopg2.OperationalError("Could not obtain a database connection")


def release_conn(conn: psycopg2.extensions.connection) -> None:
    # API-46: never return a broken connection to the pool for reuse.
    # Rollback failures and closed connections are closed/discarded; a
    # putconn failure likewise discards instead of masking caller errors.
    if conn is None:
        return
    closed = getattr(conn, "closed", 0)
    broken = isinstance(closed, int) and bool(closed)
    if not broken:
        try:
            conn.rollback()
        except Exception:
            broken = True
    try:
        _get_pool().putconn(conn, close=broken)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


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
