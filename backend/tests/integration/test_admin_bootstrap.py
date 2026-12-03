"""Bootstrap admin seeding: no hard-coded credentials, fail closed in prod."""

from __future__ import annotations

import bcrypt
import pytest

from backend.src.database.connection import get_conn, release_conn
from backend.src.database.init_db import (
    MAX_ADMIN_PASSWORD_BYTES,
    MIN_ADMIN_PASSWORD_BYTES,
    seed_default_admin,
)
from backend.tests.helpers import reset_test_db

BOOTSTRAP_PASSWORD = "bootstrap-admin-password"


@pytest.fixture
def conn():
    connection = get_conn()
    with connection.cursor() as cur:
        cur.execute("TRUNCATE TABLE users CASCADE")
    connection.commit()
    try:
        yield connection
    finally:
        connection.rollback()
        release_conn(connection)
        # Restore the suite's standard admin/admin fixture for other modules.
        reset_test_db()


def _admin_rows(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT username, password_hash, role FROM users ORDER BY username")
        return cur.fetchall()


def test_missing_password_skips_in_non_production(monkeypatch, conn):
    monkeypatch.delenv("ADMIN_BOOTSTRAP_PASSWORD", raising=False)
    monkeypatch.setenv("LAAD_ENV", "test")

    seed_default_admin(conn)
    conn.commit()

    assert _admin_rows(conn) == []


def test_missing_password_fails_closed_in_production(monkeypatch, conn):
    monkeypatch.delenv("ADMIN_BOOTSTRAP_PASSWORD", raising=False)
    monkeypatch.setenv("LAAD_ENV", "production")

    with pytest.raises(RuntimeError, match="ADMIN_BOOTSTRAP_PASSWORD"):
        seed_default_admin(conn)


def test_short_password_rejected(monkeypatch, conn):
    monkeypatch.setenv("LAAD_ENV", "test")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", "s" * (MIN_ADMIN_PASSWORD_BYTES - 1))

    with pytest.raises(RuntimeError, match="at least"):
        seed_default_admin(conn)


def test_over_bcrypt_limit_rejected(monkeypatch, conn):
    monkeypatch.setenv("LAAD_ENV", "test")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", "s" * (MAX_ADMIN_PASSWORD_BYTES + 1))

    with pytest.raises(RuntimeError, match="at most"):
        seed_default_admin(conn)


def test_creates_admin_with_configured_password(monkeypatch, conn):
    monkeypatch.setenv("LAAD_ENV", "test")
    monkeypatch.delenv("ADMIN_BOOTSTRAP_USERNAME", raising=False)
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", BOOTSTRAP_PASSWORD)

    seed_default_admin(conn)
    conn.commit()

    rows = _admin_rows(conn)
    assert len(rows) == 1
    username, password_hash, role = rows[0]
    assert username == "admin"
    assert role == "admin"
    assert bcrypt.checkpw(BOOTSTRAP_PASSWORD.encode(), password_hash.encode())


def test_custom_bootstrap_username(monkeypatch, conn):
    monkeypatch.setenv("LAAD_ENV", "test")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_USERNAME", "ops-admin")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", BOOTSTRAP_PASSWORD)

    seed_default_admin(conn)
    conn.commit()

    assert [row[0] for row in _admin_rows(conn)] == ["ops-admin"]


def test_existing_admin_is_not_reset(monkeypatch, conn):
    original_hash = bcrypt.hashpw(b"original-password", bcrypt.gensalt()).decode()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)",
            ("admin", original_hash, "admin"),
        )
    conn.commit()

    monkeypatch.setenv("LAAD_ENV", "test")
    monkeypatch.setenv("ADMIN_BOOTSTRAP_PASSWORD", BOOTSTRAP_PASSWORD)

    seed_default_admin(conn)
    conn.commit()

    rows = _admin_rows(conn)
    assert len(rows) == 1
    assert rows[0][1] == original_hash
