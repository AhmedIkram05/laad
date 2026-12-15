"""DB-free regression tests for the lazy connection pool initialiser."""

import threading
from unittest.mock import patch

import backend.src.database.connection as conn_mod
from backend.src.database.connection import _get_pool


def test_get_pool_concurrent_calls_share_one_pool():
    """Two threads racing _get_pool() must observe a single pool instance."""
    with (
        patch.object(conn_mod, "_pool", None),
        patch.object(conn_mod.psycopg2.pool, "ThreadedConnectionPool") as pool_cls,
    ):
        barrier = threading.Barrier(2)
        results = []

        def worker():
            barrier.wait()
            results.append(_get_pool())

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert results[0] is results[1]
        assert pool_cls.call_count == 1


def test_pool_limits_are_env_tunable(monkeypatch):
    with (
        patch.object(conn_mod, "_pool", None),
        patch.object(conn_mod.psycopg2.pool, "ThreadedConnectionPool") as pool_cls,
    ):
        monkeypatch.setenv("DB_POOL_MIN", "3")
        monkeypatch.setenv("DB_POOL_MAX", "12")
        _get_pool()

    _, kwargs = pool_cls.call_args
    assert kwargs["minconn"] == 3
    assert kwargs["maxconn"] == 12


def test_pool_max_is_clamped_up_to_min(monkeypatch):
    with (
        patch.object(conn_mod, "_pool", None),
        patch.object(conn_mod.psycopg2.pool, "ThreadedConnectionPool") as pool_cls,
    ):
        monkeypatch.setenv("DB_POOL_MIN", "20")
        monkeypatch.setenv("DB_POOL_MAX", "5")
        _get_pool()

    _, kwargs = pool_cls.call_args
    assert kwargs["minconn"] == 20
    assert kwargs["maxconn"] == 20


def test_invalid_pool_limits_fall_back(monkeypatch):
    with (
        patch.object(conn_mod, "_pool", None),
        patch.object(conn_mod.psycopg2.pool, "ThreadedConnectionPool") as pool_cls,
    ):
        monkeypatch.setenv("DB_POOL_MIN", "nope")
        monkeypatch.setenv("DB_POOL_MAX", "0")
        _get_pool()

    _, kwargs = pool_cls.call_args
    assert kwargs["minconn"] == 2
    assert kwargs["maxconn"] == 10


def test_db_config_has_connect_timeout():
    """API-26: connection attempts are time-bounded by default."""
    from backend.src.database.config import DB_CONFIG

    assert DB_CONFIG["connect_timeout"] >= 1
    assert DB_CONFIG["keepalives"] == 1


def test_get_conn_retries_pool_creation_failure():
    """API-26: _get_pool() failure is inside the retry loop, so a pool
    that fails to construct once and then succeeds still yields a conn."""
    import psycopg2

    sentinel = object()

    class _Pool:
        def getconn(self):
            return sentinel

    with (
        patch.object(
            conn_mod,
            "_get_pool",
            side_effect=[psycopg2.OperationalError("db down"), _Pool()],
        ) as get_pool,
        patch("time.sleep"),
    ):
        # sentinel has no .closed — getattr default treats it as healthy.
        result = conn_mod.get_conn()

    assert result is sentinel
    assert get_pool.call_count == 2


def test_release_conn_discards_closed_connection():
    """API-46: a closed connection is returned with close=True, never
    put back for reuse."""
    from unittest.mock import MagicMock

    conn = MagicMock()
    conn.closed = 1
    pool = MagicMock()
    with patch.object(conn_mod, "_get_pool", return_value=pool):
        conn_mod.release_conn(conn)

    pool.putconn.assert_called_once_with(conn, close=True)
    conn.rollback.assert_not_called()


def test_release_conn_healthy_connection_returned_for_reuse():
    from unittest.mock import MagicMock

    conn = MagicMock()
    conn.closed = 0
    pool = MagicMock()
    with patch.object(conn_mod, "_get_pool", return_value=pool):
        conn_mod.release_conn(conn)

    conn.rollback.assert_called_once()
    pool.putconn.assert_called_once_with(conn, close=False)


def test_release_conn_rollback_failure_discards_connection():
    from unittest.mock import MagicMock

    conn = MagicMock()
    conn.closed = 0
    conn.rollback.side_effect = RuntimeError("broken")
    pool = MagicMock()
    with patch.object(conn_mod, "_get_pool", return_value=pool):
        conn_mod.release_conn(conn)  # must not raise

    pool.putconn.assert_called_once_with(conn, close=True)
