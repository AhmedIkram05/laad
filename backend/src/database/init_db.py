from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import bcrypt

from backend.src.database.connection import get_conn, release_conn

logger = logging.getLogger(__name__)
THIS_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = THIS_DIR / "migrations"

# Session-level advisory lock serialising startup DDL/migrations/seeds across
# uvicorn workers (API-23). Key is arbitrary but fixed for this application.
INIT_DB_LOCK_KEY = 727272001

# Bootstrap admin policy. The password is supplied by the operator through
# ADMIN_BOOTSTRAP_PASSWORD; there is deliberately no hard-coded fallback.
MIN_ADMIN_PASSWORD_BYTES = 12
MAX_ADMIN_PASSWORD_BYTES = 72  # bcrypt ignores everything after 72 bytes


def _read_schema(schema_path: str = "schema.sql") -> str:
    full_schema_path = THIS_DIR / schema_path
    with open(full_schema_path, "r", encoding="utf-8") as fh:
        return fh.read()


def _acquire_init_lock(conn) -> None:
    """Block until this process holds the init advisory lock (API-23)."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (INIT_DB_LOCK_KEY,))
        cur.fetchone()


def _release_init_lock(conn) -> None:
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (INIT_DB_LOCK_KEY,))
            cur.fetchone()
    except Exception:
        logger.warning("Failed to release init advisory lock", exc_info=True)


def _apply_migrations(conn, migrations_dir: Path | None = None) -> list[str]:
    """Apply pending numbered migrations in filename order (API-22).

    Records each applied version in ``schema_migrations`` and skips versions
    already recorded, so re-running startup is a no-op. Must be called
    under the init advisory lock; the caller commits. Migration files are
    written to be idempotent (IF NOT EXISTS / dedup-first) because a
    database created from schema.sql may already contain their effects.
    Returns the versions applied by this call.
    """
    directory = migrations_dir or MIGRATIONS_DIR
    applied_now: list[str] = []
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cur.execute("SELECT version FROM schema_migrations")
        already = {row[0] for row in cur.fetchall() or []}
        for path in sorted(directory.glob("*.sql")):
            version = path.name
            if version in already:
                continue
            sql = path.read_text(encoding="utf-8")
            cur.execute(sql)
            cur.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s) "
                "ON CONFLICT (version) DO NOTHING",
                (version,),
            )
            applied_now.append(version)
            logger.info("Applied migration %s", version)
    return applied_now


def seed_atms(conn) -> None:
    atms = [
        (f"ATM-GB-{str(i).zfill(4)}", "linux-5.19", f"LOC-{str(i).zfill(4)}")
        for i in range(1, 11)
    ]
    servers = [
        ("ATM-SERVER-001", "Windows-Server-2019", "SRV-001"),
        ("ATM-SERVER-002", "Windows-Server-2019", "SRV-002"),
        ("ATM-SERVER-003", "Windows-Server-2019", "SRV-003"),
    ]
    all_entities = atms + servers
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO atms (atm_id, os_version, location_code) VALUES (%s, %s, %s) ON CONFLICT (atm_id) DO NOTHING",
            all_entities,
        )
        affected = cur.rowcount
        if affected > 0:
            logger.info(
                f"Seeded {affected} entities: ATM-GB-0001 through ATM-GB-0010, ATM-SERVER-001 through ATM-SERVER-003"
            )
        else:
            logger.info("Entities already exist, skipping")


def seed_atm_fleet() -> None:
    """Standalone ATM fleet seeder — manages its own DB connection.

    Called by the generator before backfill to ensure all ATM records
    exist (required for FK constraints on the anomalies table).
    """
    conn = get_conn()
    try:
        seed_atms(conn)
        conn.commit()
    finally:
        release_conn(conn)


def seed_default_admin(conn) -> None:
    """Create the initial administrator from ADMIN_BOOTSTRAP_PASSWORD.

    No credential is ever hard-coded. A fresh production database without the
    bootstrap password fails closed (RuntimeError) instead of starting with a
    publicly known login; non-production environments skip the seed and log a
    warning so local developers can supply the variable when they want an admin.
    """
    username = (os.environ.get("ADMIN_BOOTSTRAP_USERNAME") or "admin").strip()
    if not username:
        username = "admin"

    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM users WHERE username = %s", (username,))
        if cur.fetchone() is not None:
            logger.info("Admin user already exists, skipping")
            return

    password = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD") or ""
    if not password:
        message = (
            "ADMIN_BOOTSTRAP_PASSWORD is not set; no admin account was seeded. "
            "Set it to a strong password before the first start."
        )
        if os.environ.get("LAAD_ENV") == "production":
            raise RuntimeError(message)
        logger.warning(message)
        return

    password_bytes = password.encode("utf-8")
    if len(password_bytes) < MIN_ADMIN_PASSWORD_BYTES:
        raise RuntimeError(
            f"ADMIN_BOOTSTRAP_PASSWORD must be at least "
            f"{MIN_ADMIN_PASSWORD_BYTES} bytes (got {len(password_bytes)})"
        )
    if len(password_bytes) > MAX_ADMIN_PASSWORD_BYTES:
        raise RuntimeError(
            f"ADMIN_BOOTSTRAP_PASSWORD must be at most "
            f"{MAX_ADMIN_PASSWORD_BYTES} bytes because bcrypt truncates "
            f"longer input (got {len(password_bytes)})"
        )

    password_hash = bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (username, password_hash, role, created_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (username) DO NOTHING
            """,
            (username, password_hash, "admin", datetime.now(timezone.utc)),
        )
        affected = cur.rowcount
    if affected > 0:
        logger.info("Seeded bootstrap admin user: %s (role=admin)", username)
    else:
        logger.info("Admin user already exists, skipping")


def seed_retention_config(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO retention_config (id, retention_days, updated_at)
            VALUES (1, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (7, datetime.now(timezone.utc)),
        )
        inserted = getattr(cur, "rowcount", 0) == 1
        # Only seed the default; an admin's configured retention must survive
        # restarts and rescales (the hourly cleanup acts on this value).
        if inserted:
            logger.info("Seeded default retention config: 7 days")
        else:
            logger.info("Retention config already set — preserving existing value")


def init_db(schema_path: str = "schema.sql", db_path=None, force: bool = False) -> bool:
    """Initialise PostgreSQL schema and seed default data.

    `db_path` is ignored and kept only for backwards compatibility with
    existing call sites/tests from the SQLite era.
    """
    if db_path is not None:
        logger.info(
            "init_db(db_path=...) is deprecated under PostgreSQL and is ignored"
        )

    if force and os.getenv("LAAD_ENV") == "production":
        logger.error(
            "init_db(force=True) is not allowed in production — refusing to drop tables"
        )
        return False

    schema_sql = _read_schema(schema_path)

    conn = get_conn()
    lock_held = False
    try:
        # API-23: only one worker runs DDL/migrations/seeds at a time; the
        # others block here until the leader finishes, then their own
        # idempotent DDL/seeds become no-ops.
        _acquire_init_lock(conn)
        lock_held = True
        if force:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DROP VIEW IF EXISTS v_unified_analysis;
                    DROP VIEW IF EXISTS v_metrics_flat;
                    DROP VIEW IF EXISTS v_events_flat;
                    DROP TABLE IF EXISTS anomalies;
                    DROP TABLE IF EXISTS ingestion_errors;
                    DROP TABLE IF EXISTS metrics;
                    DROP TABLE IF EXISTS events;
                    DROP TABLE IF EXISTS rag_feedback;
                    DROP TABLE IF EXISTS rag_agent_traces;
                    DROP TABLE IF EXISTS rag_queries;
                    DROP TABLE IF EXISTS users;
                    DROP TABLE IF EXISTS retention_config;
                    DROP TABLE IF EXISTS atms;
                    DROP TABLE IF EXISTS schema_migrations;
                    """
                )
            conn.commit()

        with conn.cursor() as cur:
            cur.execute(schema_sql)
        with conn.cursor() as cur:
            cur.execute("""
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'metrics' AND column_name = 'correlation_id'
                    ) THEN
                        ALTER TABLE metrics ADD COLUMN correlation_id TEXT;
                    END IF;
                    -- KAF-17: idempotency keys for existing databases whose
                    -- schema.sql CREATE TABLE IF NOT EXISTS already ran.
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'events' AND column_name = 'message_id'
                    ) THEN
                        ALTER TABLE events ADD COLUMN message_id TEXT;
                    END IF;
                    IF NOT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_name = 'metrics' AND column_name = 'message_id'
                    ) THEN
                        ALTER TABLE metrics ADD COLUMN message_id TEXT;
                    END IF;
                END $$;
            """)
            if not force:
                # Partial unique indexes (KAF-17) for pre-existing tables;
                # schema.sql already declares them for fresh databases.
                cur.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id "
                    "ON events (message_id) WHERE message_id IS NOT NULL"
                )
                cur.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_metrics_message_id "
                    "ON metrics (message_id) WHERE message_id IS NOT NULL"
                )
        # API-22: apply pending numbered migrations (existing databases get
        # 001-005; fresh ones already have most effects via schema.sql and
        # the idempotent files simply converge, 004 swapping in the
        # NULLS NOT DISTINCT dedup index).
        _apply_migrations(conn)
        conn.commit()
        seed_atms(conn)
        seed_default_admin(conn)
        seed_retention_config(conn)
        conn.commit()
        logger.info("Database initialised successfully")
        return True
    except Exception:
        conn.rollback()
        logger.exception("Failed to initialise database")
        raise
    finally:
        if lock_held:
            _release_init_lock(conn)
        release_conn(conn)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    init_db()
