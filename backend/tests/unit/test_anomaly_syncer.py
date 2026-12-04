"""Tests for backend.kafka.anomaly_syncer."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def sample_anomaly():
    return {
        "id": 1,
        "atm_id": "ATM-GB-0001",
        "anomaly_type": "A1",
        "title": "Network Timeout Cascade",
        "severity": "CRITICAL",
        "explanation": '{"signals": ["NETWORK_DISCONNECT"]}',
        "detected_at": datetime(2026, 3, 5, 9, 15, tzinfo=timezone.utc),
    }


class TestAnomalySyncerInit:
    def test_init_sets_empty_synced_ids(self):
        with patch("backend.kafka.anomaly_syncer.ChromaBuffer") as mock_buffer:  # noqa: F841
            from backend.kafka.anomaly_syncer import AnomalySyncer  # noqa: E402

            syncer = AnomalySyncer()
        assert syncer._synced_ids == set()

    def test_init_chroma_failure_graceful(self):
        with patch(
            "backend.kafka.anomaly_syncer.ChromaBuffer",
            side_effect=Exception("Chroma unavailable"),
        ):
            from backend.kafka.anomaly_syncer import AnomalySyncer

            syncer = AnomalySyncer()
        assert syncer._chroma_buffer is None


class TestFormatAnomalyText:
    def test_format_includes_type_and_atm(self, sample_anomaly):
        with patch("backend.kafka.anomaly_syncer.ChromaBuffer"):
            from backend.kafka.anomaly_syncer import AnomalySyncer

            syncer = AnomalySyncer()
            text = syncer._format_anomaly_text(sample_anomaly)

        assert "[A1]" in text
        assert "ATM-GB-0001" in text
        assert "Network Timeout Cascade" in text


class TestGetUnsyncedAnomalies:
    def test_returns_list_of_anomalies(self):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "id": 1,
                "detected_at": "2026-03-05T09:15:00+00:00",
                "anomaly_type": "A1",
                "atm_id": "ATM-GB-0001",
                "severity": "CRITICAL",
                "title": "Test",
                "explanation": "{}",
            }
        ]
        mock_cursor.description = [("id",)]

        with patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor:
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            with (
                patch(
                    "backend.kafka.anomaly_syncer.get_redis_client", return_value=None
                ),
                patch("backend.kafka.anomaly_syncer.ChromaBuffer"),
            ):
                from backend.kafka.anomaly_syncer import AnomalySyncer

                syncer = AnomalySyncer()
                anomalies = syncer._get_unsynced_anomalies()

        assert len(anomalies) == 1


class TestSyncOnce:
    def test_sync_once_no_new_anomalies(self):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_cursor.description = [("id",)]

        with patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor:
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            with patch("backend.kafka.anomaly_syncer.ChromaBuffer"):
                from backend.kafka.anomaly_syncer import AnomalySyncer

                syncer = AnomalySyncer()
                result = syncer.sync_once()

        assert result["status"] == "no_new_anomalies"

    def test_sync_once_with_anomalies(self):
        mock_cursor = MagicMock()
        ts = datetime(2026, 3, 5, 9, 15, tzinfo=timezone.utc)
        mock_cursor.fetchall.return_value = [
            {
                "id": 1,
                "detected_at": ts,
                "anomaly_type": "A1",
                "atm_id": "ATM-GB-0001",
                "severity": "CRITICAL",
                "title": "Test",
                "explanation": "{}",
            }
        ]
        mock_cursor.description = [
            ("id",),
            ("detected_at",),
            ("anomaly_type",),
            ("atm_id",),
            ("severity",),
            ("title",),
            ("explanation",),
        ]

        with patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor:
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            with (
                patch(
                    "backend.kafka.anomaly_syncer.get_redis_client", return_value=None
                ),
                patch("backend.kafka.anomaly_syncer.ChromaBuffer") as mock_cls,
            ):
                mock_buffer = MagicMock()
                mock_cls.return_value = mock_buffer
                from backend.kafka.anomaly_syncer import AnomalySyncer

                syncer = AnomalySyncer()
                result = syncer.sync_once()

        assert result["status"] == "success"
        assert result["synced"] >= 1

    def test_sync_once_chroma_unavailable(self):
        ts = datetime(2026, 3, 5, 9, 15, tzinfo=timezone.utc)
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [
            {
                "id": 1,
                "detected_at": ts,
                "anomaly_type": "A1",
                "atm_id": "ATM-GB-0001",
                "severity": "CRITICAL",
                "title": "Test",
                "explanation": "{}",
            }
        ]
        mock_cursor.description = [
            ("id",),
            ("detected_at",),
            ("anomaly_type",),
            ("atm_id",),
            ("severity",),
            ("title",),
            ("explanation",),
        ]

        with patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor:
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            with (
                patch(
                    "backend.kafka.anomaly_syncer.get_redis_client", return_value=None
                ),
                patch("backend.kafka.anomaly_syncer.ChromaBuffer") as mock_cls,
            ):
                mock_buffer = MagicMock()
                mock_buffer.add_event.side_effect = Exception("Chroma error")
                mock_cls.return_value = mock_buffer
                from backend.kafka.anomaly_syncer import AnomalySyncer

                syncer = AnomalySyncer()
                result = syncer.sync_once()

        assert result["status"] == "retrying"


class _FakeRedis:
    """Minimal stand-in for the redis client used by the syncer."""

    def __init__(self):
        self.keys = {}
        self.sets = {}
        self.counters = {}

    def exists(self, key):
        return 1 if key in self.keys else 0

    def get(self, key):
        return self.keys.get(key)

    def set(self, key, value, ex=None):
        self.keys[key] = str(value)
        return True

    def sadd(self, key, *members):
        self.sets.setdefault(key, set()).update(str(m) for m in members)

    def smembers(self, key):
        return self.sets.get(key, set())

    def srem(self, key, *members):
        bucket = self.sets.get(key, set())
        for member in members:
            bucket.discard(str(member))

    def incr(self, key):
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    def expire(self, key, seconds):
        return True

    def delete(self, key):
        self.counters.pop(key, None)


def _row(anomaly_id=1, atm_id="ATM-GB-0001"):
    return {
        "id": anomaly_id,
        "detected_at": datetime(2026, 3, 5, 9, 15, tzinfo=timezone.utc),
        "anomaly_type": "A1",
        "atm_id": atm_id,
        "severity": "CRITICAL",
        "title": "Test",
        "explanation": "{}",
    }


class TestSyncStatePersistence:
    """Audit finding #5: None-ATM rows never synced; sync state survives
    restarts via Redis (no duplicate re-syncs); no unbounded NOT IN clause."""

    @staticmethod
    @contextmanager
    def _syncer_with_rows(redis_client, rows):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = rows
        mock_cursor.description = [("id",)]
        with (
            patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor,
            patch(
                "backend.kafka.anomaly_syncer.get_redis_client",
                return_value=redis_client,
            ),
            patch("backend.kafka.anomaly_syncer.ChromaBuffer") as mock_cls,
        ):
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            mock_cls.return_value = MagicMock()
            from backend.kafka.anomaly_syncer import AnomalySyncer

            yield AnomalySyncer(), mock_cls.return_value

    def test_query_excludes_null_atm_and_drops_not_in(self):
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_cursor.description = [("id",)]
        with (
            patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor,
            patch("backend.kafka.anomaly_syncer.get_redis_client", return_value=None),
            patch("backend.kafka.anomaly_syncer.ChromaBuffer"),
        ):
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            from backend.kafka.anomaly_syncer import AnomalySyncer

            syncer = AnomalySyncer()
            syncer._get_unsynced_anomalies()

        sql = mock_cursor.execute.call_args[0][0]
        assert "atm_id IS NOT NULL" in sql
        assert "NOT IN" not in sql

    def test_restart_reuses_redis_state_no_duplicate_resync(self):
        fake_redis = _FakeRedis()
        rows = [_row(1), _row(2)]

        with self._syncer_with_rows(fake_redis, rows) as (syncer_a, buffer_a):
            result_a = syncer_a.sync_once()
        assert result_a["synced"] == 2
        assert buffer_a.add_event.call_count == 2

        # Fresh process: empty in-memory set, but Redis still has the keys.
        with self._syncer_with_rows(fake_redis, rows) as (syncer_b, buffer_b):
            result_b = syncer_b.sync_once()
        assert result_b["synced"] == 0
        buffer_b.add_event.assert_not_called()

    def test_redis_unavailable_falls_back_to_in_memory(self):
        rows = [_row(1)]
        with self._syncer_with_rows(None, rows) as (syncer, buffer):
            assert syncer.sync_once()["synced"] == 1
            # Same process, Redis still down: in-memory set prevents re-sync.
            assert syncer.sync_once()["synced"] == 0
        assert buffer.add_event.call_count == 1

    def test_sync_state_keys_use_retention_sized_ttl(self):
        from backend.kafka.anomaly_syncer import SYNC_STATE_TTL_SECONDS

        fake_redis = _FakeRedis()
        with self._syncer_with_rows(fake_redis, [_row(9)]) as (syncer, _buffer):
            syncer.sync_once()
        assert "anomaly:synced:9" in fake_redis.keys
        # 7 days matches the default anomaly retention (retention_config).
        assert SYNC_STATE_TTL_SECONDS == 7 * 24 * 3600

    def test_failed_sync_not_marked_but_queued(self):
        fake_redis = _FakeRedis()
        with self._syncer_with_rows(fake_redis, [_row(1)]) as (syncer, buffer):
            buffer.add_event.side_effect = Exception("Chroma error")
            result = syncer.sync_once()
        assert result["synced"] == 0
        assert result["status"] == "retrying"
        assert fake_redis.keys["anomaly:sync:cursor"] == "1"
        assert fake_redis.sets["anomaly:sync:pending"] == {"1"}
        assert syncer._synced_ids == set()

    def test_query_uses_keyset_cursor_and_ascending_order(self):
        fake_redis = _FakeRedis()
        fake_redis.set("anomaly:sync:cursor", 4)
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = [_row(5)]
        mock_cursor.description = [("id",)]

        with (
            patch("backend.kafka.anomaly_syncer.get_cursor") as mock_get_cursor,
            patch(
                "backend.kafka.anomaly_syncer.get_redis_client",
                return_value=fake_redis,
            ),
            patch("backend.kafka.anomaly_syncer.ChromaBuffer"),
        ):
            mock_get_cursor.return_value.__enter__.return_value = mock_cursor
            from backend.kafka.anomaly_syncer import SYNC_BATCH_SIZE, AnomalySyncer

            syncer = AnomalySyncer()
            syncer._get_unsynced_anomalies()

        sql, params = mock_cursor.execute.call_args[0]
        assert "id > %s" in sql
        assert "ORDER BY id ASC" in sql
        assert params == (4, SYNC_BATCH_SIZE)
        assert syncer._last_batch_max_id == 5

    def test_flush_failure_queues_pending_and_discards_buffer(self):
        fake_redis = _FakeRedis()
        with self._syncer_with_rows(fake_redis, [_row(7)]) as (syncer, buffer):
            buffer.flush_atm.return_value = False
            result = syncer.sync_once()

        assert result == {"synced": 0, "status": "retrying"}
        assert fake_redis.keys["anomaly:sync:cursor"] == "7"
        assert fake_redis.sets["anomaly:sync:pending"] == {"7"}
        buffer.add_event.assert_called_once()
        assert buffer.add_event.call_args.kwargs["flush"] is False
        buffer.discard_atm.assert_called_once_with("ATM-GB-0001")
        assert syncer._synced_ids == set()

    def test_already_synced_batch_advances_cursor(self):
        fake_redis = _FakeRedis()
        fake_redis.set("anomaly:synced:1", 1)
        with self._syncer_with_rows(fake_redis, [_row(1)]) as (syncer, buffer):
            result = syncer.sync_once()

        assert result["status"] == "no_new_anomalies"
        assert fake_redis.keys["anomaly:sync:cursor"] == "1"
        buffer.add_event.assert_not_called()


class _RoutingCursor:
    def __init__(self, rows):
        self.rows = rows
        self.result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        if "id = ANY" in sql:
            ids = set(params[0])
            self.result = [row for row in self.rows if row["id"] in ids]
        else:
            cursor, limit = params
            self.result = [row for row in self.rows if row["id"] > cursor][:limit]

    def fetchall(self):
        return self.result


def test_poison_row_does_not_starve_newer_batches(monkeypatch):
    """A persistently failing row must not pin the scan window forever."""
    import backend.kafka.anomaly_syncer as sync_mod

    rows = [_row(1, "ATM-1"), _row(101, "ATM-101")]
    fake_redis = _FakeRedis()
    fake_redis.set("anomaly:synced:0", 1)
    buffer = MagicMock()
    buffer._ready = True
    buffer.flush_atm.side_effect = lambda atm_id, force=True: atm_id == "ATM-101"

    monkeypatch.setattr(sync_mod, "SYNC_BATCH_SIZE", 1)
    with (
        patch.object(sync_mod, "get_cursor", return_value=_RoutingCursor(rows)),
        patch.object(sync_mod, "get_redis_client", return_value=fake_redis),
        patch.object(sync_mod, "ChromaBuffer"),
    ):
        syncer = sync_mod.AnomalySyncer()
        syncer._chroma_buffer = buffer
        first = syncer.sync_once()
        second = syncer.sync_once()

    assert first == {"synced": 0, "status": "retrying"}
    assert second["status"] == "retrying"
    assert second["synced"] == 1
    assert "anomaly:synced:101" in fake_redis.keys
    assert fake_redis.keys["anomaly:sync:cursor"] == "101"
    assert fake_redis.sets["anomaly:sync:pending"] == {"1"}


def test_persistent_failure_is_dead_lettered(monkeypatch):
    import backend.kafka.anomaly_syncer as sync_mod

    fake_redis = _FakeRedis()
    monkeypatch.setattr(sync_mod, "MAX_SYNC_ATTEMPTS", 2)
    with (
        patch.object(sync_mod, "get_cursor", return_value=_RoutingCursor([_row(1)])),
        patch.object(sync_mod, "get_redis_client", return_value=fake_redis),
        patch.object(sync_mod, "ChromaBuffer") as mock_cls,
    ):
        buffer = MagicMock()
        buffer._ready = True
        buffer.flush_atm.return_value = False
        mock_cls.return_value = buffer
        syncer = sync_mod.AnomalySyncer()
        first = syncer.sync_once()
        second = syncer.sync_once()

    assert first["status"] == "retrying"
    assert second == {"synced": 0, "status": "success"}
    assert "anomaly:synced:1" in fake_redis.keys
    assert fake_redis.sets.get("anomaly:sync:pending", set()) == set()


def test_deleted_pending_rows_are_cleared():
    import backend.kafka.anomaly_syncer as sync_mod

    fake_redis = _FakeRedis()
    fake_redis.sadd("anomaly:sync:pending", 9)
    with (
        patch.object(sync_mod, "get_cursor", return_value=_RoutingCursor([])),
        patch.object(sync_mod, "get_redis_client", return_value=fake_redis),
        patch.object(sync_mod, "ChromaBuffer"),
    ):
        syncer = sync_mod.AnomalySyncer()
        result = syncer.sync_once()

    assert result == {"synced": 0, "status": "no_new_anomalies"}
    assert fake_redis.sets["anomaly:sync:pending"] == set()


def test_pending_query_error_does_not_clear_pending():
    import backend.kafka.anomaly_syncer as sync_mod

    fake_redis = _FakeRedis()
    fake_redis.sadd("anomaly:sync:pending", 1)
    with (
        patch.object(
            sync_mod, "get_cursor", side_effect=RuntimeError("database unavailable")
        ),
        patch.object(sync_mod, "get_redis_client", return_value=fake_redis),
        patch.object(sync_mod, "ChromaBuffer"),
    ):
        syncer = sync_mod.AnomalySyncer()
        assert syncer._get_pending_anomalies() is None
        with patch.object(syncer, "_get_unsynced_anomalies", return_value=[]):
            result = syncer.sync_once()

    assert result == {"synced": 0, "status": "no_new_anomalies"}
    assert fake_redis.sets["anomaly:sync:pending"] == {"1"}
