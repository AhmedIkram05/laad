"""Day 10 Group B (kafka rest) audit regression tests.

Covers KAF-12 (DLQ replay), KAF-16 (DB idempotency backing deferred
dedup marks), KAF-27/28/29 (prometheus/gcp/windows parsers), KAF-31
(payload truncation), KAF-32 (syncer pipeline/bounded state), KAF-33
(health degraded state), KAF-34 (strict timestamps), KAF-36
(non-string severity), KAF-38 (parser flush retention) and KAF-39
(pgcode-based transient classification). All mocked; no broker/DB.
"""

from __future__ import annotations

import base64
import json
import time
from collections import defaultdict
from unittest.mock import MagicMock, patch

import psycopg2
import pytest


# ---------------------------------------------------------------- helpers


class _FakeFuture:
    def __init__(self, exc=None):
        self._exc = exc
        self.got_timeout = None

    def get(self, timeout=None):
        self.got_timeout = timeout
        if self._exc is not None:
            raise self._exc
        return MagicMock()


class _FakeProducer:
    def __init__(self, fail=False, return_none=False):
        self.sent = []
        self.fail = fail
        self.return_none = return_none

    def send_event(self, payload):
        self.sent.append(("atm-events", payload))
        if self.return_none:
            return None
        return _FakeFuture(RuntimeError("broker down") if self.fail else None)

    def send_metric(self, payload):
        self.sent.append(("atm-metrics", payload))
        if self.return_none:
            return None
        return _FakeFuture(RuntimeError("broker down") if self.fail else None)


class _FakeDLQClient:
    def __init__(self, entries):
        self._entries = entries
        self.deleted = []

    def xrange(self, stream, min="-", max="+", count=None):
        assert stream == "ingestion:dlq"
        return self._entries[:count] if count else self._entries

    def xdel(self, stream, entry_id):
        self.deleted.append(entry_id)
        return 1


# ---------------------------------------------------------------- KAF-12


class TestDLQReplay:
    def _entry(self, entry_id, payload, source="atm-events", topic="atm-events"):
        fields = {
            "raw_message": payload if isinstance(payload, str) else json.dumps(payload),
            "error": "boom",
            "source": source,
            "topic": topic,
            "retry_count": "0",
            "status": "pending",
        }
        return (entry_id, fields)

    def test_replays_and_deletes_only_on_ack(self):
        from backend.kafka.dlq import replay_dlq

        payload = {"message_id": "m1", "source": "ATM_APP"}
        client = _FakeDLQClient([self._entry("1-0", payload)])
        producer = _FakeProducer()

        summary = replay_dlq(producer, batch_size=10, client=client)

        assert summary == {"replayed": 1, "failed": 0, "skipped": 0}
        assert producer.sent == [("atm-events", payload)]
        assert client.deleted == ["1-0"]

    def test_failed_send_keeps_entry(self):
        from backend.kafka.dlq import replay_dlq

        client = _FakeDLQClient([self._entry("1-0", {"message_id": "m1"})])
        summary = replay_dlq(_FakeProducer(fail=True), client=client)

        assert summary == {"replayed": 0, "failed": 1, "skipped": 0}
        assert client.deleted == []

    def test_none_future_keeps_entry_counted_failed(self):
        """C1: ATMProducer._send returns None on sync KafkaError; that is
        not an ack, so replay must keep the entry and count it failed."""
        from backend.kafka.dlq import replay_dlq

        client = _FakeDLQClient([self._entry("1-0", {"message_id": "m1"})])
        summary = replay_dlq(_FakeProducer(return_none=True), client=client)

        assert summary == {"replayed": 0, "failed": 1, "skipped": 0}
        assert client.deleted == []

    def test_non_json_entry_skipped_and_kept(self):
        from backend.kafka.dlq import replay_dlq

        client = _FakeDLQClient(
            [
                self._entry(
                    "1-0",
                    "b'{\"partial': truncated repr",
                    source="KAFKA_CONSUMER",
                    topic="atm-events",
                )
            ]
        )
        summary = replay_dlq(_FakeProducer(), client=client)

        assert summary == {"replayed": 0, "failed": 0, "skipped": 1}
        assert client.deleted == []

    def test_metric_payload_routes_to_metrics_topic(self):
        from backend.kafka.dlq import replay_dlq

        payload = {"message_id": "m2", "metric_name": "cpu", "metric_value": 1.0}
        client = _FakeDLQClient(
            [self._entry("1-0", payload, source="atm-metrics", topic="atm-metrics")]
        )
        producer = _FakeProducer()
        summary = replay_dlq(producer, client=client)

        assert summary["replayed"] == 1
        assert producer.sent[0][0] == "atm-metrics"

    def test_bytes_fields_decoded(self):
        from backend.kafka.dlq import replay_dlq

        entry_id, fields = self._entry("2-0", {"message_id": "m3"})
        byte_fields = {k.encode(): v.encode() for k, v in fields.items()}
        client = _FakeDLQClient([(entry_id.encode(), byte_fields)])
        producer = _FakeProducer()

        summary = replay_dlq(producer, client=client)

        assert summary["replayed"] == 1
        assert client.deleted == [entry_id.encode()]

    def test_push_to_dlq_stores_topic(self):
        from backend.kafka.dlq import push_to_dlq

        mock_client = MagicMock()
        with patch("backend.kafka.dlq.get_redis_client", return_value=mock_client):
            assert push_to_dlq({"a": 1}, "err", "KAFKA_CONSUMER", topic="atm-metrics")
        entry = mock_client.xadd.call_args[0][1]
        assert entry["topic"] == "atm-metrics"

    def test_push_bytes_stores_base64_with_encoding(self):
        """M1: deserialise-failure bytes are stored losslessly, not as repr."""
        from backend.kafka.dlq import push_to_dlq

        raw = b'{"message_id": "raw-1", "source": "ATM_APP"}'
        mock_client = MagicMock()
        with patch("backend.kafka.dlq.get_redis_client", return_value=mock_client):
            assert push_to_dlq(raw, "err", "KAFKA_CONSUMER", topic="atm-events")
        entry = mock_client.xadd.call_args[0][1]
        assert entry["raw_message_encoding"] == "base64"
        assert base64.b64decode(entry["raw_message"]) == raw

    def test_base64_bytes_round_trip_replay(self):
        """M1: a base64 entry decodes back to the original JSON payload,
        is re-injected, and is deleted only after the send."""
        from backend.kafka.dlq import push_to_dlq, replay_dlq

        payload = {"message_id": "raw-2", "source": "ATM_APP", "severity": "INFO"}
        mock_client = MagicMock()
        with patch("backend.kafka.dlq.get_redis_client", return_value=mock_client):
            assert push_to_dlq(
                json.dumps(payload).encode("utf-8"),
                "err",
                "KAFKA_CONSUMER",
                topic="atm-events",
            )
        entry = mock_client.xadd.call_args[0][1]

        client = _FakeDLQClient([("5-0", entry)])
        producer = _FakeProducer()
        summary = replay_dlq(producer, client=client)

        assert summary == {"replayed": 1, "failed": 0, "skipped": 0}
        assert producer.sent == [("atm-events", payload)]
        assert client.deleted == ["5-0"]

    def test_base64_non_json_bytes_skipped_and_kept(self):
        from backend.kafka.dlq import replay_dlq

        entry = {
            "raw_message": base64.b64encode(b"\xff\xfe not json").decode("ascii"),
            "raw_message_encoding": "base64",
            "error": "err",
            "source": "KAFKA_CONSUMER",
            "topic": "atm-events",
            "retry_count": "0",
            "status": "pending",
        }
        client = _FakeDLQClient([("6-0", entry)])
        summary = replay_dlq(_FakeProducer(), client=client)

        assert summary == {"replayed": 0, "failed": 0, "skipped": 1}
        assert client.deleted == []


# ---------------------------------------------------------------- KAF-16


class TestDedupDBBackstop:
    def test_batch_sql_is_idempotent_on_message_id(self):
        from backend.kafka.handlers.event_handler import EVENT_BATCH_INSERT_SQL
        from backend.kafka.handlers.metric_handler import METRIC_BATCH_INSERT_SQL

        # Deferred Redis marks are safe because the sink cannot double-insert.
        assert (
            "ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING"
            in EVENT_BATCH_INSERT_SQL
        )
        assert (
            "ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING"
            in METRIC_BATCH_INSERT_SQL
        )

    def test_buffered_event_defers_side_effects_until_flush(self):
        """H1: in buffered mode with pending_effects, handle_event must not
        touch Chroma or the analytics counter; the deferred effect runs
        them (once) when the consumer replays it after a good flush."""
        from backend.kafka.handlers import event_handler as eh

        msg = {
            "message_id": "m-defer-1",
            "timestamp": "2026-05-12T10:00:00Z",
            "source": "ATM_APP",
            "severity": "INFO",
            "atm_id": "ATM-GB-0001",
            "event_type": "TRANSACTION_END",
            "message": "done",
            "payload": {},
        }
        chroma = MagicMock()
        rows: list = []
        effects: list = []
        with patch.object(eh, "increment_event_counter") as counter:
            assert (
                eh.handle_event(msg, chroma, row_buffer=rows, pending_effects=effects)
                is True
            )
            assert len(rows) == 1
            assert len(effects) == 1
            chroma.add_event.assert_not_called()
            counter.assert_not_called()

            # Simulate the consumer replaying effects after flush_ok.
            effects[0]()

            chroma.add_event.assert_called_once()
            assert chroma.add_event.call_args.kwargs["message_id"] == "m-defer-1"
            assert chroma.add_event.call_args.kwargs["atm_id"] == "ATM-GB-0001"
            counter.assert_called_once_with("ATM_APP", "2026-05-12T10")


# ------------------------------------------------------- KAF-27/28/29/34


PROM_LINE = (
    "2026-03-05T09:15:00Z,http_requests_total,counter,{value},auth,pod-1,cid,,prod,desc"
)


class TestPrometheusParserValues:
    def _parse(self, value):
        from backend.src.ingestion.parsers.prometheus import PrometheusParser

        return PrometheusParser(batch_size=10).parse_line(PROM_LINE.format(value=value))

    def test_thousands_separator_is_not_decimal(self):
        # Quoted CSV value "1,234" -> 1234.0 (not 1.234)
        result = self._parse('"1,234"')
        assert result["metric_value"] == 1234.0

    def test_thousands_with_decimal(self):
        result = self._parse('"1,234.56"')
        assert result["metric_value"] == 1234.56

    def test_comma_decimal(self):
        result = self._parse('"1,5"')
        assert result["metric_value"] == 1.5

    def test_plain_and_exponent(self):
        assert self._parse("890")["metric_value"] == 890.0
        assert self._parse("1.5e3")["metric_value"] == 1500.0

    @pytest.mark.parametrize("bad", ["NaN", "nan", "inf", "-inf", "Infinity"])
    def test_non_finite_rejected(self, bad):
        with pytest.raises(ValueError):
            self._parse(bad)

    def test_unquoted_comma_extra_field_rejected(self):
        # metric_value=1,5 unquoted shifts columns: extra non-empty field.
        with pytest.raises(ValueError):
            self._parse("1,5")

    def test_letter_garbage_rejected(self):
        with pytest.raises(ValueError):
            self._parse("890iembre")

    def test_sample_shape_fields_mapped(self):
        result = self._parse("320240054")
        assert result["metric_name"] == "http_requests_total"
        assert result["entity_id"] == "pod-1"
        assert result["source"] == "PROMETHEUS"
        assert result["timestamp"].endswith("+00:00")


class TestGcpWindowsFinite:
    def test_gcp_nan_rejected(self):
        from backend.src.ingestion.parsers.gcp_cloud_metrics import (
            GcpCloudMetricsParser,
        )

        line = "2026-03-05T09:15:00Z,proj,gke_container,res-1,europe-west2-b,cpu,NaN,s{CPU}"
        with pytest.raises(ValueError):
            GcpCloudMetricsParser(batch_size=10).parse_line(line)

    def test_gcp_inf_rejected(self):
        from backend.src.ingestion.parsers.gcp_cloud_metrics import (
            GcpCloudMetricsParser,
        )

        line = "2026-03-05T09:15:00Z,proj,gke_container,res-1,europe-west2-b,cpu,inf,s{CPU}"
        with pytest.raises(ValueError):
            GcpCloudMetricsParser(batch_size=10).parse_line(line)

    def test_gcp_extra_field_rejected(self):
        from backend.src.ingestion.parsers.gcp_cloud_metrics import (
            GcpCloudMetricsParser,
        )

        line = (
            "2026-03-05T09:15:00Z,proj,gke_container,res-1,europe-west2-b,cpu,1.5,s{CPU},"
            + ",".join(["x"] * 9)
            + ",extra_nonempty"
        )
        with pytest.raises(ValueError):
            GcpCloudMetricsParser(batch_size=10).parse_line(line)

    def test_windows_inf_cpu_rejected(self):
        from backend.src.ingestion.parsers.windows_os import WindowsOSParser

        fields = ["2026-03-05T09:15:00Z", "ATM-GB-0001", "host", "Win10", "inf"] + [
            "1"
        ] * 12
        with pytest.raises(ValueError):
            WindowsOSParser(batch_size=10).parse_line(",".join(fields))

    def test_windows_valid_row(self):
        from backend.src.ingestion.parsers.windows_os import WindowsOSParser

        fields = ["2026-03-05T09:15:00Z", "ATM-GB-0001", "host", "Win10", "12.5"] + [
            "1"
        ] * 12
        result = WindowsOSParser(batch_size=10).parse_line(",".join(fields))
        assert result["metric_value"] == 12.5
        assert result["entity_id"] == "ATM-GB-0001"


class TestStrictTimestamps:
    @pytest.mark.parametrize(
        "bad",
        ["2026", "09:15", "03/05/2026", "05/03/2026", "March 5 2026", "not-a-date"],
    )
    def test_ambiguous_rejected(self, bad):
        from backend.src.ingestion.utils import parse_to_utc_iso

        assert parse_to_utc_iso(bad) is None

    @pytest.mark.parametrize(
        "good,expected_fragment",
        [
            ("2026-03-05T09:15:00Z", "2026-03-05T09:15:00+00:00"),
            ("2026-03-05T09:15:00.123Z", "2026-03-05T09:15:00.123000+00:00"),
            ("2026-03-05T09:15:00+05:00", "2026-03-05T04:15:00+00:00"),
            ("2026-03-05T09:15:00+0000", "2026-03-05T09:15:00+00:00"),
            ("2026-03-05T09:15:00", "2026-03-05T09:15:00+00:00"),
            ("2026-03-05 09:15:00", "2026-03-05T09:15:00+00:00"),
            ("2026-03-05", "2026-03-05T00:00:00+00:00"),
        ],
    )
    def test_producer_formats_accepted(self, good, expected_fragment):
        from backend.src.ingestion.utils import parse_to_utc_iso

        assert parse_to_utc_iso(good) == expected_fragment


# ---------------------------------------------------------------- KAF-31/36


class TestChromaTruncationAndSeverity:
    def _buffer(self):
        from backend.kafka.chroma_buffer import ChromaBuffer

        buf = ChromaBuffer.__new__(ChromaBuffer)
        buf._buffers = defaultdict(list)
        buf._ready = True
        buf._retry_at = {}
        return buf

    def test_format_event_text_caps_payload_values_and_total(self):
        from backend.kafka.chroma_buffer import (
            MAX_EVENT_TEXT_CHARS,
            MAX_PAYLOAD_VALUE_CHARS,
            format_event_text,
        )

        msg = {
            "timestamp": "t",
            "source": "ATM_APP",
            "event_type": "E",
            "message": "x" * 5000,
            "payload": {"big": "y" * 5000, "n": 1},
        }
        text = format_event_text(msg)
        assert len(text) <= MAX_EVENT_TEXT_CHARS
        assert "y" * (MAX_PAYLOAD_VALUE_CHARS + 1) not in text
        assert f"big={'y' * MAX_PAYLOAD_VALUE_CHARS}" in text

    def test_add_event_truncates_text(self):
        from backend.kafka.chroma_buffer import MAX_EVENT_TEXT_CHARS

        buf = self._buffer()
        buf.add_event("ATM-1", "z" * 5000, "ts", flush=False)
        assert len(buf._buffers["ATM-1"][0]["text"]) == MAX_EVENT_TEXT_CHARS

    def test_non_string_severity_coerced_not_dropped(self):
        buf = self._buffer()
        buf.add_event("ATM-1", "hello", "ts", severity=3, flush=False)
        buf.add_event("ATM-1", "hello2", "ts", severity={"bad": 1}, flush=False)
        severities = [e["severity"] for e in buf._buffers["ATM-1"]]
        assert severities == ["3", None]
        # Dominant severity over the mixed window must not raise.
        assert buf._get_dominant_severity(severities) is None
        assert buf._get_dominant_severity([3, {"x": 1}, "CRITICAL", None]) == "CRITICAL"

    def test_add_event_dedups_by_message_id(self):
        """H1: re-adding a still-buffered message_id is a no-op."""
        buf = self._buffer()
        buf.add_event("ATM-1", "hello", "ts", flush=False, message_id="m1")
        buf.add_event("ATM-1", "hello again", "ts", flush=False, message_id="m1")
        buf.add_event("ATM-1", "other", "ts", flush=False, message_id="m2")
        buf.add_event("ATM-1", "no id", "ts", flush=False)
        buf.add_event("ATM-1", "no id again", "ts", flush=False)
        texts = [e["text"] for e in buf._buffers["ATM-1"]]
        assert texts == ["hello", "other", "no id", "no id again"]


# ---------------------------------------------------------------- KAF-32


class TestSyncerPipelines:
    def _syncer(self):
        with patch("backend.kafka.anomaly_syncer.ChromaBuffer"):
            from backend.kafka.anomaly_syncer import AnomalySyncer

            return AnomalySyncer()

    def test_mark_synced_uses_one_pipeline_execute(self):
        syncer = self._syncer()
        pipe = MagicMock()
        client = MagicMock()
        client.pipeline.return_value = pipe
        with patch(
            "backend.kafka.anomaly_syncer.get_redis_client", return_value=client
        ):
            syncer._mark_synced([1, 2, 3])

        client.pipeline.assert_called_once()
        assert pipe.set.call_count == 3
        pipe.execute.assert_called_once()
        assert syncer._synced_ids == {1, 2, 3}

    def test_already_synced_uses_mget(self):
        syncer = self._syncer()
        client = MagicMock()
        client.mget.return_value = [1, None, 1]
        with patch(
            "backend.kafka.anomaly_syncer.get_redis_client", return_value=client
        ):
            result = syncer._already_synced([10, 11, 12])

        assert result == {10, 12}
        client.mget.assert_called_once()
        client.exists.assert_not_called()

    def test_synced_ids_bounded(self):
        import backend.kafka.anomaly_syncer as sync_mod

        syncer = self._syncer()
        with patch.object(sync_mod, "get_redis_client", return_value=None):
            syncer._mark_synced(list(range(sync_mod.SYNC_MEMORY_STATE_MAX + 50)))

        assert len(syncer._synced_ids) == sync_mod.SYNC_MEMORY_STATE_MAX
        assert len(syncer._synced_order) == sync_mod.SYNC_MEMORY_STATE_MAX


# ---------------------------------------------------------------- KAF-33


@pytest.fixture
def health_state():
    from backend.kafka import consumer

    saved = dict(consumer._consumer_health)
    consumer._consumer_health.update(
        {
            "last_poll_at": time.monotonic(),
            "last_flush_ok": True,
            "redis_available": True,
            "dedup": None,
        }
    )
    yield consumer
    consumer._consumer_health.update(saved)


class TestConsumerHealth:
    def test_healthy_payload(self, health_state):
        code, payload = health_state._health_payload()
        assert code == 200
        assert payload["status"] == "ok"
        assert payload["last_flush_ok"] is True
        assert payload["redis_available"] is True

    def test_failed_flush_is_degraded(self, health_state):
        health_state._consumer_health["last_flush_ok"] = False
        code, payload = health_state._health_payload()
        assert code == 503
        assert payload["status"] == "degraded"

    def test_stale_poll_is_degraded(self, health_state):
        health_state._consumer_health["last_poll_at"] = time.monotonic() - (
            health_state.HEALTH_POLL_STALE_S + 1
        )
        code, payload = health_state._health_payload()
        assert code == 503
        assert payload["poll_age_s"] > health_state.HEALTH_POLL_STALE_S


# ---------------------------------------------------------------- KAF-38


class TestBaseParserRetention:
    def test_get_conn_failure_retains_buffer(self):
        from backend.src.ingestion.parsers.base_parser import MetricDataParser

        class _P(MetricDataParser):
            def parse_line(self, line):
                return {"timestamp": "t", "source": "METRIC"}

        p = _P(batch_size=10)
        p._buffer = [{"timestamp": "t", "source": "METRIC"}]
        with (
            patch(
                "backend.src.database.connection.get_conn",
                side_effect=RuntimeError("down"),
            ),
            patch.object(p, "insert_ingestion_error"),
        ):
            p.flush()
        assert p._buffer == [{"timestamp": "t", "source": "METRIC"}]

    def test_partial_row_failure_retains_only_failed_row(self):
        from backend.src.ingestion.parsers.base_parser import MetricDataParser

        class _P(MetricDataParser):
            def parse_line(self, line):
                return {}

        p = _P(batch_size=10)
        good = {"timestamp": "t", "source": "METRIC", "metric_value": 1.0}
        bad = {"timestamp": "t", "source": "METRIC", "metric_value": "bad"}
        p._buffer = [good, bad]
        conn = MagicMock()

        def flaky_write_batch(c, sql, rows, **kw):
            if len(rows) > 1 or rows[0][4] == "bad":
                raise RuntimeError("batch/row failed")

        with (
            patch("backend.src.database.connection.get_conn", return_value=conn),
            patch("backend.src.database.connection.release_conn"),
            patch(
                "backend.src.ingestion.write_helper.write_batch",
                side_effect=flaky_write_batch,
            ),
            patch.object(p, "insert_ingestion_error") as mock_err,
            patch.object(p, "_flush_ref_buffer"),
        ):
            p.flush()

        assert p._buffer == [bad]
        mock_err.assert_called_once()


# ---------------------------------------------------------------- KAF-39


class _CodedError(psycopg2.OperationalError):
    _code = None

    @property
    def pgcode(self):
        return self._code


def _coded(code, msg="boom"):
    err = _CodedError(msg)
    err._code = code
    return err


class TestWriteHelperPgcode:
    def _conn(self, side_effects):
        conn = MagicMock(spec=psycopg2.extensions.connection)
        cursor = MagicMock()
        cursor.executemany.side_effect = side_effects
        conn.cursor.return_value.__enter__.return_value = cursor
        return conn, cursor

    def test_deadlock_pgcode_retries(self):
        from backend.src.ingestion.write_helper import write_batch

        conn, cursor = self._conn([_coded("40P01", "deadlock detected"), None])
        with patch("backend.src.ingestion.write_helper.time.sleep", lambda s: None):
            write_batch(conn, "UPDATE t SET a=%s", [(1,)], backoff_base=0.01)
        assert cursor.executemany.call_count == 2
        assert conn.commit.called

    def test_deadlock_message_without_pgcode_does_not_retry(self):
        from backend.src.ingestion.write_helper import write_batch

        conn, cursor = self._conn([psycopg2.OperationalError("deadlock detected")])
        with pytest.raises(psycopg2.OperationalError):
            write_batch(conn, "UPDATE t SET a=%s", [(1,)], backoff_base=0.01)
        assert cursor.executemany.call_count == 1

    def test_serialization_and_lock_codes_retry_but_permanent_do_not(self):
        from backend.src.ingestion.write_helper import _is_transient

        assert _is_transient(_coded("40001"))
        assert _is_transient(_coded("55P03"))
        assert _is_transient(_coded("57014"))
        assert _is_transient(_coded("08006"))
        assert not _is_transient(_coded("23505"))  # unique violation
        assert not _is_transient(_coded(None, "could not serialize"))
