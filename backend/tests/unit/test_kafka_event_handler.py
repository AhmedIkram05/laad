"""Unit tests for event handler."""

from __future__ import annotations
from unittest.mock import MagicMock, patch

from backend.kafka.handlers.event_handler import handle_event

import pytest

pytestmark = pytest.mark.kafka


class MockChromaBuffer:
    def __init__(self):
        self.events_added = []

    def add_event(
        self, atm_id, text, timestamp, severity=None, anomaly_tag=None, message_id=None
    ):
        self.events_added.append(
            {
                "atm_id": atm_id,
                "text": text,
                "timestamp": timestamp,
                "severity": severity,
                "anomaly_tag": anomaly_tag,
                "message_id": message_id,
            }
        )


class TestHandleEvent:
    def test_valid_minimal_event_writes_to_db(self):
        msg = {
            "message_id": "msg-123",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "severity": "INFO",
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True
            mock_cur.execute.assert_called_once()
            call_args = mock_cur.execute.call_args[0][1]
            assert call_args[1] == "ATM_APP"

    def test_message_id_stored_as_last_column_and_batch_sql_dedupes(self):
        """KAF-17: redelivered events carry message_id so ON CONFLICT can dedupe."""
        from backend.kafka.handlers.event_handler import EVENT_BATCH_INSERT_SQL

        msg = {
            "message_id": "msg-dup-1",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "severity": "INFO",
        }

        assert "message_id" in EVENT_BATCH_INSERT_SQL
        assert "ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING" in (
            EVENT_BATCH_INSERT_SQL
        )

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True
            sql = mock_cur.execute.call_args[0][0]
            call_args = mock_cur.execute.call_args[0][1]
            assert (
                "ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING"
                in sql
            )
            assert len(call_args) == 10
            assert call_args[-1] == "msg-dup-1"

    def test_valid_event_with_all_fields_writes_complete_record(self):
        msg = {
            "message_id": "msg-456",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "atm_id": "ATM-GB-0001",
            "correlation_id": "corr-abc",
            "transaction_id": "txn-def",
            "event_type": "TRANSACTION_END",
            "severity": "INFO",
            "message": "Transaction completed",
            "payload": {"response_time_ms": 250},
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True
            call_args = mock_cur.execute.call_args[0][1]
            assert call_args[2] == "ATM-GB-0001"
            assert call_args[4] == "txn-def"
            assert call_args[5] == "TRANSACTION_END"
            assert buffer.events_added[0]["atm_id"] == "ATM-GB-0001"

    def test_missing_required_field_routes_to_ingestion_errors(self):
        msg = {
            "message_id": "msg-789",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is False
            assert mock_cur.execute.call_count == 1
            sql = mock_cur.execute.call_args[0][0]
            assert "ingestion_errors" in sql

    def test_raw_input_truncated_in_ingestion_errors(self):
        """KAF-30: oversized malformed payloads are capped before storage."""
        from backend.kafka.handlers.event_handler import (
            MAX_RAW_INPUT_CHARS,
            _route_to_ingestion_errors,
        )

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            _route_to_ingestion_errors("ATM_APP", "detail", "x" * 10000)

            stored = mock_cur.execute.call_args[0][1][2]
            assert len(stored) == MAX_RAW_INPUT_CHARS

    def test_invalid_timestamp_routes_to_ingestion_errors(self):
        msg = {
            "message_id": "msg-bad-ts",
            "timestamp": "not-a-valid-timestamp",
            "source": "ATM_APP",
            "severity": "INFO",
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is False
            assert mock_cur.execute.call_count == 1
            sql = mock_cur.execute.call_args[0][0]
            assert "ingestion_errors" in sql

    def test_db_error_returns_false(self):
        msg = {
            "message_id": "msg-dberr",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "severity": "INFO",
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_cur.execute.side_effect = Exception("DB error")
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(side_effect=Exception("DB error"))

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is False

    def test_no_atm_id_does_not_add_to_chroma(self):
        msg = {
            "message_id": "msg-no-atm",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "severity": "INFO",
            "payload": {},
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True
            assert len(buffer.events_added) == 0

    def test_null_payload_treated_as_empty_dict(self):
        msg = {
            "message_id": "msg-null-payload",
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "severity": "INFO",
            "atm_id": "ATM-GB-0001",
            "payload": None,
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True

    def test_timestamp_without_tz_gets_utc_assigned(self):
        msg = {
            "message_id": "msg-naive-ts",
            "timestamp": "2026-05-12T10:00:00",
            "source": "ATM_APP",
            "severity": "INFO",
        }

        with patch("backend.kafka.handlers.event_handler.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_gc.return_value.__enter__ = MagicMock(return_value=mock_cur)
            mock_gc.return_value.__exit__ = MagicMock(return_value=False)

            buffer = MockChromaBuffer()
            result = handle_event(msg, buffer)

            assert result is True
            call_args = mock_cur.execute.call_args[0][1]
            assert call_args[0].tzinfo is not None

    def test_offset_timestamp_buckets_by_utc_hour(self):
        msg = {
            "message_id": "msg-offset-ts",
            "timestamp": "2026-05-12T23:30:00+05:00",  # == 18:30 UTC
            "source": "ATM_APP",
            "severity": "INFO",
        }

        with patch(
            "backend.kafka.handlers.event_handler.increment_event_counter"
        ) as mock_counter:
            buffer = MockChromaBuffer()
            rows: list[tuple] = []
            result = handle_event(msg, buffer, row_buffer=rows)

        assert result is True
        assert len(rows) == 1
        # DB row keeps the source instant as given.
        assert rows[0][0].utcoffset().total_seconds() == 5 * 3600
        # Analytics bucket is the UTC hour, not the +05:00 local hour.
        mock_counter.assert_called_once_with("ATM_APP", "2026-05-12T18")
