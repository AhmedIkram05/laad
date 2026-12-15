"""Unit tests for Kafka consumer."""

from __future__ import annotations
from unittest.mock import MagicMock, patch
from itertools import cycle

import sys

import pytest

pytestmark = pytest.mark.kafka

_kafka_mock = MagicMock()
sys.modules["kafka"] = _kafka_mock
sys.modules["kafka.errors"] = _kafka_mock.errors

from backend.kafka.consumer import (  # noqa: E402
    _deserialise,
    _trigger_anomaly_detection,
    _handle_sigterm,
    run_consumer,
    TOPIC_EVENTS,
    TOPIC_METRICS,
)
from backend.kafka import consumer as c  # noqa: E402
from backend.kafka.handlers import event_handler, metric_handler  # noqa: E402


class TestDeserialise:
    def test_valid_json(self):
        raw = b'{"message_id": "m1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        result = _deserialise(raw)
        assert result["message_id"] == "m1"
        assert result["source"] == "ATM_APP"

    def test_invalid_json_returns_none(self):
        raw = b"not valid json {"
        result = _deserialise(raw)
        assert result is None

    def test_unicode_decode_error_returns_none(self):
        raw = b"\xff\xfe invalid"
        result = _deserialise(raw)
        assert result is None

    def test_empty_bytes(self):
        raw = b""
        result = _deserialise(raw)
        assert result is None

    @pytest.mark.parametrize("raw", [b"[]", b"42", b'"a string"', b"null"])
    def test_non_object_json_returns_none(self, raw):
        assert _deserialise(raw) is None


class TestTriggerAnomalyDetection:
    @patch("backend.kafka.consumer._cached_detector", None)
    @patch("backend.src.anomaly_detection.ml.ml_detector.MLAnomalyDetector")
    def test_calls_detect_and_save(self, mock_detector_class):
        mock_instance = MagicMock()
        mock_instance.detect_and_save.return_value = 3
        mock_detector_class.return_value = mock_instance

        _trigger_anomaly_detection()

        mock_instance.detect_and_save.assert_called_once()

    @patch("backend.kafka.consumer._cached_detector", None)
    @patch("backend.src.anomaly_detection.ml.ml_detector.MLAnomalyDetector")
    def test_logs_when_anomalies_found(self, mock_detector_class):
        mock_instance = MagicMock()
        mock_instance.detect_and_save.return_value = 5
        mock_detector_class.return_value = mock_instance

        with patch("backend.kafka.consumer.log") as mock_log:
            _trigger_anomaly_detection()
            mock_log.info.assert_called()
            assert any("5" in str(a) for a in mock_log.info.call_args_list)

    @patch("backend.kafka.consumer._cached_detector", None)
    @patch("backend.src.anomaly_detection.ml.ml_detector.MLAnomalyDetector")
    def test_handles_import_error_gracefully(self, mock_detector_class):
        mock_detector_class.side_effect = ImportError("module not found")

        with patch("backend.kafka.consumer.log") as mock_log:
            _trigger_anomaly_detection()
            mock_log.warning.assert_called()

    @patch("backend.kafka.consumer._cached_detector", None)
    @patch("backend.src.anomaly_detection.ml.ml_detector.MLAnomalyDetector")
    def test_handles_runtime_error_gracefully(self, mock_detector_class):
        mock_instance = MagicMock()
        mock_instance.detect_and_save.side_effect = Exception("Detection failed")
        mock_detector_class.return_value = mock_instance

        with patch("backend.kafka.consumer.log") as mock_log:
            _trigger_anomaly_detection()
            mock_log.warning.assert_called()


class TestHandleSigterm:
    def test_sets_running_false(self):
        original = c._running
        c._running = True
        try:
            _handle_sigterm(None, None)
            assert c._running is False
        finally:
            c._running = original


class TestFlushRows:
    @patch("backend.kafka.consumer.release_conn")
    @patch("backend.kafka.consumer.write_batch")
    @patch("backend.kafka.consumer.get_conn")
    def test_success_releases_connection(
        self, mock_get_conn, mock_write_batch, mock_release
    ):
        conn = MagicMock()
        mock_get_conn.return_value = conn

        assert c.flush_rows([("row",)], "INSERT INTO t VALUES %s", TOPIC_EVENTS) is True

        mock_write_batch.assert_called_once_with(
            conn, "INSERT INTO t VALUES %s", [("row",)]
        )
        mock_release.assert_called_once_with(conn)

    @patch("backend.kafka.consumer.release_conn")
    @patch("backend.kafka.consumer.write_batch")
    @patch("backend.kafka.consumer.get_conn")
    def test_write_failure_still_releases_connection(
        self, mock_get_conn, mock_write_batch, mock_release
    ):
        conn = MagicMock()
        mock_get_conn.return_value = conn
        mock_write_batch.side_effect = Exception("db down")

        assert (
            c.flush_rows([("row",)], "INSERT INTO t VALUES %s", TOPIC_METRICS) is False
        )

        mock_release.assert_called_once_with(conn)

    @patch("backend.kafka.consumer.release_conn")
    @patch("backend.kafka.consumer.write_batch")
    @patch("backend.kafka.consumer.get_conn")
    def test_get_conn_failure_releases_nothing(
        self, mock_get_conn, mock_write_batch, mock_release
    ):
        mock_get_conn.side_effect = Exception("pool exhausted")

        assert (
            c.flush_rows([("row",)], "INSERT INTO t VALUES %s", TOPIC_EVENTS) is False
        )

        mock_release.assert_not_called()
        mock_write_batch.assert_not_called()


class _PollOnceThenStop(Exception):
    pass


class TestRunConsumerRouting:
    def _make_poll(self, mock_tp, mock_record, times=1):
        """Returns a poll function that yields {mock_tp: [mock_record]} for `times` calls then raises."""
        call_idx = [0]

        def poll(*args, **kwargs):
            if call_idx[0] < times:
                call_idx[0] += 1
                return {mock_tp: [mock_record]}
            raise _PollOnceThenStop()

        return poll

    def test_events_routed_to_event_handler(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "m1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch(
                "backend.kafka.handlers.event_handler.handle_event",
                side_effect=handle_event,
            ),
            patch(
                "backend.kafka.handlers.metric_handler.handle_metric",
                side_effect=handle_metric,
            ),
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        handle_event.assert_called_once()
        handle_metric.assert_not_called()

    def test_metrics_routed_to_metric_handler(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "m2", "timestamp": "2026-05-12T10:00:00Z", "source": "PROMETHEUS", "entity_id": "pod-0", "metric_name": "cpu", "metric_value": 0.5}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_METRICS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch(
                "backend.kafka.handlers.event_handler.handle_event",
                side_effect=handle_event,
            ),
            patch(
                "backend.kafka.handlers.metric_handler.handle_metric",
                side_effect=handle_metric,
            ),
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        handle_metric.assert_called_once()
        handle_event.assert_not_called()

    def test_duplicate_message_skipped(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "dup-1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = True
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        handle_event.assert_not_called()
        mock_dedup.is_duplicate.assert_called_once_with("dup-1", TOPIC_EVENTS)
        mock_dedup.mark_batch.assert_not_called()

    def test_manual_commit_after_batch(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "c1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        mock_consumer.commit.assert_called()

    def test_rate_limiting_of_anomaly_trigger(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "r1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record, times=2)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False
        mock_trigger = MagicMock()
        mock_chroma = MagicMock()

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=mock_chroma),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer._trigger_anomaly_detection",
                side_effect=mock_trigger,
            ),
            patch(
                "backend.kafka.consumer._acquire_detection_lock",
                return_value=(True, "token"),
            ),
            patch("backend.kafka.consumer._release_detection_lock"),
            patch(
                "backend.kafka.consumer.time.monotonic",
                side_effect=cycle([0.0, 35.0]),
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        assert mock_trigger.call_count == 1
        assert mock_chroma.flush_if_due.call_count == 2
        mock_chroma.flush_all.assert_called_once_with(force=True)

    def test_stats_logged_at_500(self):
        mock_records = []
        for idx in range(500):
            mock_record = MagicMock()
            mock_record.value = (
                f'{{"message_id": "s{idx}", "timestamp": "2026-05-12T10:00:00Z", '
                f'"source": "ATM_APP", "severity": "INFO"}}'
            ).encode("utf-8")
            mock_records.append(mock_record)
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        call_count = [0]

        def poll(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                return {mock_tp: mock_records}
            raise _PollOnceThenStop()

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = poll
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False
        mock_log = MagicMock()

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch("backend.kafka.consumer.log", new=mock_log),
            patch("backend.kafka.consumer.time.monotonic", return_value=0.0),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        info_calls = [
            call for call in mock_log.info.call_args_list if "messages" in str(call)
        ]
        assert len(info_calls) >= 1

    def test_unknown_topic_writes_false(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "u1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = "unknown-topic"

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False
        mock_log = MagicMock()

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch("backend.kafka.consumer.log", new=mock_log),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        handle_event.assert_not_called()
        handle_metric.assert_not_called()
        mock_log.warning.assert_called()

    def test_tombstone_message_skipped(self):
        mock_record = MagicMock()
        mock_record.value = None  # tombstone: null-valued message
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        handle_event = MagicMock(return_value=True)
        handle_metric = MagicMock(return_value=True)
        route_errors = MagicMock()
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch.object(metric_handler, "handle_metric", side_effect=handle_metric),
            patch("backend.kafka.consumer.route_raw_ingestion_errors", route_errors),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        # Tombstone consumed without crashing the loop; routed as neither a
        # handler message nor a deserialise error.
        handle_event.assert_not_called()
        handle_metric.assert_not_called()
        route_errors.assert_not_called()
        mock_dedup.is_duplicate.assert_not_called()
        mock_dedup.mark_batch.assert_not_called()
        mock_consumer.commit.assert_called()

    def test_failed_flush_does_not_mark_ids(self):
        """A failed flush must leave ids unmarked so Kafka redelivery
        reprocesses them instead of skipping them as duplicates."""
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "f1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS
        applied: list = []

        def handle_event(msg, chroma, row_buffer=None, pending_effects=None):
            if row_buffer is not None:
                row_buffer.append(("row",))
            if pending_effects is not None:
                pending_effects.append(lambda: applied.append(msg["message_id"]))
            return True

        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch("backend.kafka.consumer.flush_rows", return_value=False),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        mock_dedup.mark_batch.assert_not_called()
        mock_consumer.commit.assert_not_called()
        # H1: deferred side effects must not run when the flush failed —
        # redelivery would otherwise duplicate them.
        assert applied == []

    def test_commit_failure_does_not_kill_consumer(self):
        """A rebalance/fenced commit must be logged, not raised."""
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "c2", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS

        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock(side_effect=RuntimeError("rebalance"))
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", return_value=True),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        mock_consumer.commit.assert_called_once()

    def test_successful_flush_marks_ids(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "f1", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS
        applied: list = []

        def handle_event(msg, chroma, row_buffer=None, pending_effects=None):
            if row_buffer is not None:
                row_buffer.append(("row",))
            if pending_effects is not None:
                pending_effects.append(lambda: applied.append(msg["message_id"]))
            return True

        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False
        mock_flush = MagicMock(return_value=True)

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch("backend.kafka.consumer.flush_rows", new=mock_flush),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        mock_flush.assert_called_once()
        mock_dedup.mark_batch.assert_called_once_with(["f1"], TOPIC_EVENTS)

    def test_successful_flush_runs_deferred_effects_once(self):
        mock_record = MagicMock()
        mock_record.value = b'{"message_id": "f9", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}'
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS
        applied: list = []

        def handle_event(msg, chroma, row_buffer=None, pending_effects=None):
            if row_buffer is not None:
                row_buffer.append(("row",))
            if pending_effects is not None:
                pending_effects.append(lambda: applied.append(msg["message_id"]))
            return True

        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", side_effect=handle_event),
            patch("backend.kafka.consumer.flush_rows", return_value=True),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass

        assert applied == ["f9"]

    def _run_one_poll(self, value, handler_return=True, dlq_return=True):
        """Run one poll iteration; return (mock_consumer, mock_push_to_dlq)."""
        mock_record = MagicMock()
        mock_record.value = value
        mock_tp = MagicMock()
        mock_tp.topic = TOPIC_EVENTS
        mock_consumer = MagicMock()
        mock_consumer.poll = self._make_poll(mock_tp, mock_record)
        mock_consumer.commit = MagicMock()
        mock_consumer.close = MagicMock()
        mock_dedup = MagicMock()
        mock_dedup.is_duplicate.return_value = False
        mock_push = MagicMock(return_value=dlq_return)

        with (
            patch("backend.kafka.consumer.KafkaConsumer", return_value=mock_consumer),
            patch("backend.kafka.consumer.Deduplicator", return_value=mock_dedup),
            patch("backend.kafka.consumer.ChromaBuffer", return_value=MagicMock()),
            patch.object(event_handler, "handle_event", return_value=handler_return),
            patch("backend.kafka.consumer.push_to_dlq", mock_push),
            patch("backend.kafka.consumer.route_raw_ingestion_errors"),
            patch(
                "backend.kafka.consumer.time.monotonic", side_effect=cycle([0.0, 1.0])
            ),
        ):
            try:
                run_consumer()
            except _PollOnceThenStop:
                pass
        return mock_consumer, mock_push

    def test_handler_failure_dlq_push_failure_suppresses_commit(self):
        """H2: if push_to_dlq fails for a handled-failure message, the
        offset must not be committed (message would be lost)."""
        mock_consumer, mock_push = self._run_one_poll(
            b'{"message_id": "h2a", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}',
            handler_return=False,
            dlq_return=False,
        )
        mock_push.assert_called_once()
        mock_consumer.commit.assert_not_called()

    def test_handler_failure_dlq_push_success_commits(self):
        mock_consumer, mock_push = self._run_one_poll(
            b'{"message_id": "h2b", "timestamp": "2026-05-12T10:00:00Z", "source": "ATM_APP", "severity": "INFO"}',
            handler_return=False,
            dlq_return=True,
        )
        mock_push.assert_called_once()
        mock_consumer.commit.assert_called_once()

    def test_deserialise_failure_dlq_push_failure_suppresses_commit(self):
        """H2+M1: deserialise failures go to the DLQ as raw bytes; a
        failed push suppresses the commit."""
        mock_consumer, mock_push = self._run_one_poll(b"not json {", dlq_return=False)
        mock_push.assert_called_once()
        assert mock_push.call_args.args[0] == b"not json {"
        mock_consumer.commit.assert_not_called()
