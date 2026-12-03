"""Validation tests for untrusted Kafka payloads.

These guard the boundary that keeps one bad row from poisoning a whole
`execute_values` batch (KAF-02..05).
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from backend.kafka.handlers import event_handler, metric_handler
from backend.kafka.handlers.validation import (
    InvalidMessage,
    optional_str,
    parse_timestamp,
    require_finite_number,
    require_str,
)

pytestmark = pytest.mark.kafka


class TestParseTimestamp:
    def test_iso_string_with_offset(self):
        assert (
            parse_timestamp("2026-05-12T10:00:00+02:00").utcoffset().total_seconds()
            == 7200
        )

    def test_naive_string_is_utc(self):
        assert parse_timestamp("2026-05-12T10:00:00").tzinfo == timezone.utc

    def test_datetime_is_returned(self):
        value = datetime(2026, 5, 12, tzinfo=timezone.utc)
        assert parse_timestamp(value) == value

    @pytest.mark.parametrize("value", [42, 1.5, None, ["2026-05-12"], {"ts": 1}])
    def test_non_temporal_types_rejected(self, value):
        with pytest.raises(InvalidMessage, match="timestamp"):
            parse_timestamp(value)

    def test_garbage_string_rejected(self):
        with pytest.raises(InvalidMessage, match="ISO-8601"):
            parse_timestamp("not-a-timestamp")


class TestNumericField:
    @pytest.mark.parametrize(("raw", "expected"), [(1, 1.0), (0.5, 0.5), ("2.5", 2.5)])
    def test_numeric_values_accepted(self, raw, expected):
        assert require_finite_number({"v": raw}, "v") == expected

    @pytest.mark.parametrize("raw", [float("nan"), float("inf"), "-inf", "NaN"])
    def test_non_finite_rejected(self, raw):
        with pytest.raises(InvalidMessage, match="finite"):
            require_finite_number({"v": raw}, "v")

    @pytest.mark.parametrize("raw", [None, True, False, "abc", [], {}])
    def test_non_numeric_rejected(self, raw):
        with pytest.raises(InvalidMessage, match="numeric|number"):
            require_finite_number({"v": raw}, "v")


class TestStringFields:
    def test_required_string(self):
        assert require_str({"s": "x"}, "s") == "x"

    @pytest.mark.parametrize("raw", [None, 1, [], {}])
    def test_wrong_type_rejected(self, raw):
        with pytest.raises(InvalidMessage, match="must be a string"):
            require_str({"s": raw}, "s")

    @pytest.mark.parametrize("raw", ["", "   "])
    def test_blank_rejected_by_default(self, raw):
        with pytest.raises(InvalidMessage, match="must not be empty"):
            require_str({"s": raw}, "s")

    def test_blank_allowed_when_requested(self):
        assert require_str({"s": ""}, "s", allow_empty=True) == ""

    def test_optional_none(self):
        assert optional_str({"s": None}, "s") is None

    def test_optional_wrong_type_rejected(self):
        with pytest.raises(InvalidMessage, match="string or null"):
            optional_str({"s": 5}, "s")


class TestHandlersRejectBadTypes:
    def _metric(self, **overrides):
        msg = {
            "message_id": "m-1",
            "timestamp": "2026-05-12T10:00:00Z",
            "source": "PROMETHEUS",
            "entity_id": "pod-0",
            "metric_name": "cpu",
            "metric_value": 0.5,
        }
        msg.update(overrides)
        return msg

    @pytest.mark.parametrize(
        "fields",
        [
            {"entity_id": None},
            {"entity_id": 123},
            {"metric_name": ["cpu"]},
            {"source": None},
            {"timestamp": 1715500000},
            {"metric_value": "NaN"},
            {"metric_value": float("inf")},
        ],
    )
    def test_metric_rejects_bad_field_types(self, fields):
        with patch.object(metric_handler, "_route_to_ingestion_errors") as route:
            assert metric_handler.handle_metric(self._metric(**fields)) is False
        route.assert_called_once()

    def _event(self, **overrides):
        msg = {
            "message_id": "e-1",
            "timestamp": "2026-05-12T10:00:00Z",
            "source": "ATM_APP",
            "severity": "INFO",
        }
        msg.update(overrides)
        return msg

    @pytest.mark.parametrize(
        "fields",
        [
            {"severity": None},
            {"source": 42},
            {"timestamp": 1715500000},
            {"atm_id": 123},
            {"payload": ["not", "an", "object"]},
        ],
    )
    def test_event_rejects_bad_field_types(self, fields):
        with patch.object(event_handler, "_route_to_ingestion_errors") as route:
            assert (
                event_handler.handle_event(self._event(**fields), MagicMock()) is False
            )
        route.assert_called_once()

    def test_event_accepts_null_payload(self):
        rows: list[tuple] = []
        with patch.object(event_handler, "_route_to_ingestion_errors"):
            assert (
                event_handler.handle_event(
                    self._event(payload=None), MagicMock(), row_buffer=rows
                )
                is True
            )
        assert len(rows) == 1
