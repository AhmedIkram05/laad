"""Startup seeding must never overwrite an operator's retention setting."""

from __future__ import annotations

import pytest

from backend.src.database.connection import get_conn, release_conn
from backend.src.database.init_db import seed_retention_config
from backend.tests.helpers import reset_test_db


@pytest.fixture
def conn():
    reset_test_db()
    connection = get_conn()
    try:
        yield connection
    finally:
        connection.rollback()
        release_conn(connection)
        reset_test_db()


def _retention_days(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT retention_days FROM retention_config WHERE id = 1")
        return cur.fetchone()[0]


def test_seed_inserts_default_when_absent(conn):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM retention_config")
    conn.commit()

    seed_retention_config(conn)
    conn.commit()

    assert _retention_days(conn) == 7


def test_seed_preserves_existing_operator_value(conn):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE retention_config SET retention_days = %s WHERE id = 1", (90,)
        )
    conn.commit()

    seed_retention_config(conn)
    conn.commit()

    assert _retention_days(conn) == 90


def test_seed_preserves_updated_at(conn):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE retention_config SET updated_at = %s WHERE id = 1", ("2020-01-01",)
        )
    conn.commit()

    seed_retention_config(conn)
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("SELECT updated_at FROM retention_config WHERE id = 1")
        assert str(cur.fetchone()[0]).startswith("2020-01-01")


def test_invalid_out_of_band_value_survives_seed(conn):
    """The seed no longer self-heals bad data; cleanup must sanitise it."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE retention_config SET retention_days = %s WHERE id = 1", (0,)
        )
    conn.commit()

    seed_retention_config(conn)
    conn.commit()

    assert _retention_days(conn) == 0
