import os
import time

import psycopg2

from backend.src.database.connection import get_conn, release_conn


DEADLOCK_RETRIES = 3
DEADLOCK_BACKOFF = 0.5


def sample_path(filename: str) -> str:
    base = os.environ.get("TEST_DATA_DIR")
    if not base:
        raise RuntimeError(
            "TEST_DATA_DIR is not set; tests expect generated dataset to be available via the seeded fixture"
        )
    return os.path.join(base, filename)


def clear_core_tables() -> None:
    """Best-effort truncation for core app tables used in tests.
    Retries on deadlock detection to handle concurrent TestClient sessions."""
    for attempt in range(DEADLOCK_RETRIES):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    TRUNCATE TABLE
                        anomalies,
                        metrics,
                        events,
                        ingestion_errors,
                        users,
                        atms,
                        retention_config
                    RESTART IDENTITY CASCADE
                    """
                )
            conn.commit()
            return  # success
        except psycopg2.errors.DeadlockDetected:
            conn.rollback()
            if attempt < DEADLOCK_RETRIES - 1:
                time.sleep(DEADLOCK_BACKOFF * (2**attempt))
                continue
            raise  # exhausted retries
        finally:
            release_conn(conn)


def seed_test_defaults() -> None:
    """Re-seed minimal required rows after a truncate.

    Tests log in as admin/admin, so the fixture writes that account directly
    instead of going through the production bootstrap path (which requires
    ADMIN_BOOTSTRAP_PASSWORD). Bootstrap seeding is covered by its own tests.
    """
    import bcrypt

    from backend.src.database.init_db import seed_atms, seed_retention_config

    conn = get_conn()
    try:
        seed_atms(conn)
        with conn.cursor() as cur:
            password_hash = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode()
            cur.execute(
                "INSERT INTO users (username, password_hash, role) "
                "VALUES (%s, %s, %s) ON CONFLICT (username) DO NOTHING",
                ("admin", password_hash, "admin"),
            )
        seed_retention_config(conn)
        conn.commit()
    finally:
        release_conn(conn)


def reset_test_db() -> None:
    clear_core_tables()
    seed_test_defaults()
