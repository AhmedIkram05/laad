"""Data retention cleanup module.

Deletes records older than the configured retention period using batched
deletes to avoid long WAL write-locks. No VACUUM is run here: PostgreSQL
VACUUM cannot run inside a transaction and needs suitable privileges, so
dead-tuple reclaim is left to autovacuum / DBA maintenance (API-48).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from backend.src.database.connection import get_conn, release_conn

logger = logging.getLogger(__name__)

BATCH_SIZE = 5000

# Session-level advisory lock serialising cleanup/wipe across processes
# (API-35): the hourly scheduler runs in every uvicorn worker and admin
# triggers must not overlap it. Session-level (not transaction-level)
# because batched deletes commit between batches.
CLEANUP_LOCK_KEY = 727272002


class CleanupInProgress(RuntimeError):
    """Raised when a cleanup/wipe is already running in another process."""


def _try_acquire_cleanup_lock(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (CLEANUP_LOCK_KEY,))
        row = cur.fetchone()
    return bool(row and row[0])


def _release_cleanup_lock(conn) -> None:
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (CLEANUP_LOCK_KEY,))
            cur.fetchone()
    except Exception:
        logger.warning("Failed to release cleanup advisory lock", exc_info=True)


TABLE_CONFIG = [
    ("events", "timestamp", ""),
    ("metrics", "timestamp", ""),
    ("ingestion_errors", "timestamp", ""),
    ("anomalies", "detected_at", "AND is_active = 0"),
]


def batched_delete(
    conn, table: str, col: str, cutoff: str, extra_cond: str = ""
) -> int:
    """Deletes rows older than cutoff in batches of BATCH_SIZE.
    Commits between batches to yield the WAL write-lock to ingestion workers.
    """
    valid_tables = {t[0] for t in TABLE_CONFIG}
    if table not in valid_tables:
        raise ValueError(f"Invalid table for cleanup: {table}")

    total_deleted = 0
    while True:
        with conn.cursor() as cur:
            cur.execute(
                f"""DELETE FROM {table}
                    WHERE id IN (
                        SELECT id FROM {table}
                        WHERE {col} < %s
                        AND {col} IS NOT NULL
                        {extra_cond}
                        LIMIT %s
                    )""",
                (cutoff, BATCH_SIZE),
            )
            conn.commit()
            if cur.rowcount == 0:
                break
            total_deleted += cur.rowcount
    return total_deleted


def batched_delete_all(conn, table: str, extra_cond: str = "") -> int:
    """Delete rows from `table` in batches of BATCH_SIZE until empty.
    Returns total deleted.
    """
    valid_tables = {t[0] for t in TABLE_CONFIG}
    if table not in valid_tables:
        raise ValueError(f"Invalid table for cleanup: {table}")

    total_deleted = 0
    while True:
        with conn.cursor() as cur:
            cur.execute(
                f"""DELETE FROM {table}
                    WHERE id IN (
                        SELECT id FROM {table}
                        WHERE 1=1 {extra_cond}
                        LIMIT %s
                    )""",
                (BATCH_SIZE,),
            )
            conn.commit()
            if cur.rowcount == 0:
                break
            total_deleted += cur.rowcount
    return total_deleted


def run_wipe() -> dict:
    """Permanently delete ALL rows from the cleanup tables (API-29).

    Unlike retention cleanup, a wipe ignores the ``is_active = 0``
    retention predicate: active anomalies are deleted too. No VACUUM is
    run (see module docstring). Admin-only, operator-explicit, and
    serialised against scheduled cleanup via an advisory lock (API-35);
    raises CleanupInProgress when another run holds the lock.
    """
    conn = get_conn()
    deleted = {}
    lock_held = False

    try:
        if not _try_acquire_cleanup_lock(conn):
            raise CleanupInProgress("A cleanup or wipe is already running")
        lock_held = True
        # Wipe means wipe: no retention extra condition on any table.
        for t_config in TABLE_CONFIG:
            table = t_config[0]
            count = batched_delete_all(conn, table, "")
            deleted[table] = count
            logger.info(f"  {table}: {count} rows deleted")

    finally:
        if lock_held:
            _release_cleanup_lock(conn)
        release_conn(conn)

    logger.info(f"Wipe complete: {deleted}")
    return {"action": "wipe", "deleted": deleted}


def run_cleanup() -> dict:
    """Main cleanup entry point. Opens the connection exactly once.

    Serialised via the cleanup advisory lock (API-35): a scheduled run
    that finds another cleanup/wipe in progress raises
    CleanupInProgress (logged by the scheduler; the next hourly run
    proceeds normally). No VACUUM is performed (see module docstring).
    """
    conn = get_conn()
    deleted = {}
    lock_held = False

    try:
        if not _try_acquire_cleanup_lock(conn):
            raise CleanupInProgress("A cleanup or wipe is already running")
        lock_held = True
        # Step 1: read retention config
        with conn.cursor() as cur:
            cur.execute("SELECT retention_days FROM retention_config WHERE id = 1")
            row = cur.fetchone()
            retention_days = row[0] if row else 7

        # Out-of-band writes/restores can leave a zero, negative, or huge
        # value that the old startup reseed used to overwrite. Never let such
        # a value drive deletes: fall back to the documented default.
        if (
            not isinstance(retention_days, int)
            or isinstance(retention_days, bool)
            or retention_days < 1
        ):
            logger.warning(
                "Invalid retention_days=%r in retention_config; using 7",
                retention_days,
            )
            retention_days = 7
        elif retention_days > 365:
            logger.warning(
                "retention_days=%s exceeds the 365-day maximum; clamping",
                retention_days,
            )
            retention_days = 365

        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=retention_days)
        ).isoformat()
        logger.info(f"Cleanup started: cutoff={cutoff} ({retention_days}d retention)")

        # Step 2: batched deletes
        for t_config in TABLE_CONFIG:
            table = t_config[0]
            col = t_config[1]
            extra_cond = t_config[2]
            count = batched_delete(conn, table, col, cutoff, extra_cond)
            deleted[table] = count
            logger.info(f"  {table}: {count} rows deleted")

    finally:
        if lock_held:
            _release_cleanup_lock(conn)
        release_conn(conn)

    logger.info(f"Cleanup complete: {deleted}")
    return {"cutoff": cutoff, "retention_days": retention_days, "deleted": deleted}
