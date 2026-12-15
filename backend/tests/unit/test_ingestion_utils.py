"""Tests for backend.src.ingestion.utils.parse_to_utc_iso."""

from __future__ import annotations

from backend.src.ingestion.utils import parse_to_utc_iso


class TestParseToUtcIso:
    def test_none_or_empty_returns_none(self):
        assert parse_to_utc_iso("") is None

    def test_iso_zulu(self):
        result = parse_to_utc_iso("2026-03-05T09:15:00Z")
        assert result is not None
        assert "+00:00" in result or result.endswith("+00:00")

    def test_iso_with_offset(self):
        result = parse_to_utc_iso("2026-03-05T09:15:00+05:00")
        assert result is not None
        # Should be converted to UTC: 04:15:00
        assert "T04:15:00" in result or "T04:15:00" in result.replace("+00:00", "")

    def test_iso_naive_treated_as_utc(self):
        result = parse_to_utc_iso("2026-03-05T09:15:00")
        assert result is not None
        assert "+00:00" in result or result.endswith("+00:00")

    def test_date_only(self):
        result = parse_to_utc_iso("2026-03-05")
        assert result is not None

    def test_legacy_format_no_tz(self):
        result = parse_to_utc_iso("2026-03-05 09:15:00")
        assert result is not None
        assert "+00:00" in result or result.endswith("+00:00")

    def test_invalid_string_returns_none(self):
        assert parse_to_utc_iso("not-a-date") is None

    def test_milliseconds(self):
        result = parse_to_utc_iso("2026-03-05T09:15:00.123Z")
        assert result is not None
        assert "+00:00" in result or result.endswith("+00:00")

    def test_ambiguous_inputs_rejected_not_guessed(self):
        # Audit KAF-34: dateutil leniency turned these into plausible
        # but wrong instants; strict ISO parsing must reject them.
        assert parse_to_utc_iso("2026") is None
        assert parse_to_utc_iso("09:15") is None
        assert parse_to_utc_iso("03/05/2026") is None
        assert parse_to_utc_iso("05/03/2026") is None

    def test_naive_iso_treated_as_utc(self):
        result = parse_to_utc_iso("2026-03-05T09:15:00")
        assert result == "2026-03-05T09:15:00+00:00"
