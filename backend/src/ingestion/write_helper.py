"""Resilient write helper for Postgres batch writes.

Uses psycopg2's execute_values for efficient bulk inserts. Retries on
transient operational errors (deadlocks/serialization failures) with
exponential backoff.

This module is the ingestion-layer DB write seam: callers that only write
(the Kafka handlers) obtain their cursor from here rather than importing
``backend.src.database.connection`` directly, keeping the DB layer behind
one module.
"""

from __future__ import annotations

import time
import logging
from typing import Iterable

import psycopg2
import psycopg2.extras

from backend.src.database.connection import get_cursor

logger = logging.getLogger(__name__)

__all__ = ["write_batch", "get_cursor"]

# SQLSTATEs that are safe to retry: serialization failure (40001),
# deadlock detected (40P01), lock not available (55P03) and query
# canceled (57014), plus the whole connection-exception class 08xxx.
# Classification is by pgcode/diag.sqlstate only (audit KAF-39) -- never
# by English message substrings, which are locale/version brittle and
# can misclassify permanent errors as transient.
TRANSIENT_SQLSTATES = frozenset({"40001", "40P01", "55P03", "57014"})


def _is_transient(exc: BaseException) -> bool:
    code = getattr(exc, "pgcode", None)
    if not code:
        diag = getattr(exc, "diag", None)
        code = getattr(diag, "sqlstate", None) if diag is not None else None
    if not code:
        return False
    code = str(code)
    return code in TRANSIENT_SQLSTATES or code.startswith("08")


def write_batch(
    conn: psycopg2.extensions.connection,
    sql: str,
    rows: Iterable[tuple],
    retries: int = 5,
    backoff_base: float = 0.1,
    backoff_max: float = 2.0,
) -> None:
    """Write a batch of rows using provided psycopg2 connection with retry/backoff.

    - `conn` must be a psycopg2 connection (obtained from database.connection.get_conn()).
    - `sql` is the parameterised insert SQL using %s placeholders.
    - `rows` is an iterable of parameter tuples.
    """
    attempt = 0
    rows = list(rows)
    # Attempt to use execute_values for best performance; requires the SQL to
    # end with a VALUES placeholder that execute_values can replace.
    while True:
        try:
            with conn.cursor() as cur:
                # psycopg2.extras.execute_values expects a template with a single %s
                # placeholder for the values. Example: "INSERT INTO t (a,b) VALUES %s"
                if "%s" in sql and sql.strip().upper().startswith("INSERT"):
                    psycopg2.extras.execute_values(cur, sql, rows, template=None)
                else:
                    cur.executemany(sql, rows)
            conn.commit()
            return
        except (psycopg2.OperationalError, psycopg2.DatabaseError) as e:
            transient = _is_transient(e)
            if transient and attempt < retries:
                try:
                    conn.rollback()
                except Exception:
                    pass
                wait = min(backoff_max, backoff_base * (2**attempt))
                logger.warning(
                    "Transient DB error during write; retrying in %.3fs (attempt %d): %s",
                    wait,
                    attempt + 1,
                    e,
                )
                time.sleep(wait)
                attempt += 1
                continue
            logger.exception("Write batch failed: %s", e)
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        except Exception:
            logger.exception("Unexpected error during write_batch")
            try:
                conn.rollback()
            except Exception:
                pass
            raise
