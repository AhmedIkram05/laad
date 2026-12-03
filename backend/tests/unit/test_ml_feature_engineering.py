"""Unit tests for feature engineering — pure functions, no DB needed."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.src.anomaly_detection.ml.feature_engineering import (
    extract_features,
    extract_label,
    _linear_slope,
    _percentile,
    FEATURE_NAMES,
    FEATURE_COUNT,
)


class TestExtractFeatures:
    def test_returns_correct_shape(self):
        rows = [
            {
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": None,
                "severity": "INFO",
                "raw_payload": {},
            }
        ]
        feat = extract_features(rows)
        assert feat.shape == (len(FEATURE_NAMES),), (
            f"Expected {len(FEATURE_NAMES)} features, got {feat.shape}"
        )

    def test_empty_rows_returns_zeros(self):
        feat = extract_features([])
        assert feat.shape == (len(FEATURE_NAMES),)
        assert np.allclose(feat, 0.0)

    def test_dirty_cpu_metric_does_not_nan_the_feature_vector(self):
        # A non-numeric metric_value coerces to NaN; when that metric has only
        # bad rows the whole feature used to go NaN and kill per-entity detection.
        rows = [
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "process_cpu_usage",
                "metric_value": "N/A",
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
            }
            for _ in range(3)
        ]
        feat = extract_features(rows)
        assert not np.isnan(feat).any(), "dirty metric must not poison the vector"
        assert feat[FEATURE_NAMES.index("cpu_usage_max")] == 0.0

    def test_dirty_restart_metric_does_not_nan_the_feature_vector(self):
        rows = [
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "container/restart_count",
                "metric_value": "corrupt",
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
            }
            for _ in range(3)
        ]
        feat = extract_features(rows)
        assert not np.isnan(feat).any(), "dirty metric must not poison the vector"
        assert feat[FEATURE_NAMES.index("container_restart_max")] == 0.0

    @pytest.mark.parametrize("bad_value", [None, "abc", float("nan"), float("inf")])
    def test_bad_kafka_success_rate_does_not_break_vector(self, bad_value):
        rows = [
            {
                "source": "KAFKA",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {"transaction_success_rate": bad_value},
            }
        ]
        feat = extract_features(rows)

        assert np.all(np.isfinite(feat))
        assert feat[FEATURE_NAMES.index("kafka_sr_min")] == 100.0

    def test_string_payload_parsed_transparently(self):
        rows = [
            {
                "source": "KAFKA",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": '{"response_time_ms": 1500.0}',
            }
        ]
        feat = extract_features(rows)
        assert feat.shape == (len(FEATURE_NAMES),)

    def test_dict_payload_handled(self):
        rows = [
            {
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "NETWORK_DISCONNECT",
                "severity": "ERROR",
                "raw_payload": {"_anomaly_tag": "A1", "atm_status": "Offline"},
            }
        ]
        feat = extract_features(rows)
        assert feat.shape == (len(FEATURE_NAMES),)
        idx_ndc = FEATURE_NAMES.index("network_disconnect_count")
        idx_has_nd = FEATURE_NAMES.index("has_network_disconnect")
        assert feat[idx_ndc] == 1.0, (
            f"network_disconnect_count should be 1, got {feat[idx_ndc]}"
        )
        assert feat[idx_has_nd] == 1.0, (
            f"has_network_disconnect should be 1, got {feat[idx_has_nd]}"
        )

    def test_jvm_memory_metric_increases_rate(self):
        now = 1700000000.0
        rows = [
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "jvm_memory_used_bytes",
                "metric_value": 1e8,
                "event_type": None,
                "severity": None,
                "raw_payload": {},
                "timestamp": now - 120,
            },
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "jvm_memory_used_bytes",
                "metric_value": 2e8,
                "event_type": None,
                "severity": None,
                "raw_payload": {},
                "timestamp": now - 60,
            },
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "jvm_memory_used_bytes",
                "metric_value": 3e8,
                "event_type": None,
                "severity": None,
                "raw_payload": {},
                "timestamp": now,
            },
        ]
        feat = extract_features(rows)
        assert feat[0] > 0, "jvm_mem_mean should be > 0"
        assert feat[2] > 0, "jvm_mem_rate should be > 0"

    def test_os_memory_metric_extracted(self):
        rows = [
            {
                "source": "OS",
                "atm_id": "ATM-GB-0002",
                "metric_name": "windows_os_snapshot",
                "metric_value": 75.5,
                "event_type": None,
                "severity": None,
                "raw_payload": {},
            }
        ]
        feat = extract_features(rows)
        assert feat[8] == 75.5, f"os_mem_mean should be 75.5, got {feat[8]}"

    def test_error_counts_per_source(self):
        rows = [
            {
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "NETWORK_DISCONNECT",
                "severity": "ERROR",
                "raw_payload": {},
            },
            {
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "TIMEOUT",
                "severity": "CRITICAL",
                "raw_payload": {},
            },
            {
                "source": "TERMINAL_HANDLER",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "OOM_ERROR",
                "severity": "FATAL",
                "raw_payload": {},
            },
        ]
        feat = extract_features(rows)
        idx_err = FEATURE_NAMES.index("atm_app_error_count")
        idx_fatal = FEATURE_NAMES.index("terminal_handler_fatal_count")
        idx_oom = FEATURE_NAMES.index("terminal_handler_oom_count")
        idx_has_oom = FEATURE_NAMES.index("has_oom_event")
        assert feat[idx_err] == 2.0, (
            f"atm_app_error_count should be 2, got {feat[idx_err]}"
        )
        assert feat[idx_fatal] == 1.0, (
            f"terminal_handler_fatal_count should be 1, got {feat[idx_fatal]}"
        )
        assert feat[idx_oom] == 1.0, (
            f"terminal_handler_oom_count should be 1, got {feat[idx_oom]}"
        )
        assert feat[idx_has_oom] == 1.0, (
            f"has_oom_event should be 1, got {feat[idx_has_oom]}"
        )

    def test_cassette_empty_count(self):
        rows = [
            {
                "source": "HARDWARE",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "CASSETTE_EMPTY",
                "severity": "CRITICAL",
                "raw_payload": {},
            }
        ]
        feat = extract_features(rows)
        idx = FEATURE_NAMES.index("hardware_cassette_empty_count")
        assert feat[idx] == 1.0, (
            f"hardware_cassette_empty_count should be 1, got {feat[idx]}"
        )

    def test_kafka_offline_detected_from_payload(self):
        rows = [
            {
                "source": "KAFKA",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "STATUS",
                "severity": "INFO",
                "raw_payload": {"atm_status": "Offline"},
            }
        ]
        feat = extract_features(rows)
        idx = FEATURE_NAMES.index("kafka_offline_count")
        assert feat[idx] == 1.0, f"kafka_offline_count should be 1, got {feat[idx]}"

    def test_out_of_order_a7_detected(self):
        # Mirrors the real generator signature: a backdated event (higher
        # offset, timestamp 5 min in the past) inside an in-order stream.
        # No _anomaly_tag — detection must be structural, not label-derived.
        rows = [
            {
                "source": "KAFKA",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {"offset": 4051},
                "timestamp": "2026-01-01T10:05:00+00:00",
            },
            {
                "source": "KAFKA",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {"offset": 4052},
                "timestamp": "2026-01-01T10:00:00+00:00",
            },
        ]
        feat = extract_features(rows)
        idx = FEATURE_NAMES.index("kafka_out_of_order")
        assert feat[idx] == 1.0, f"kafka_out_of_order should be 1, got {feat[idx]}"

    def test_has_oom_event(self):
        rows = [
            {
                "source": "TERMINAL_HANDLER",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "OOM_ERROR",
                "severity": "FATAL",
                "raw_payload": {},
            }
        ]
        feat = extract_features(rows)
        idx = FEATURE_NAMES.index("has_oom_event")
        assert feat[idx] == 1.0, f"has_oom_event should be 1, got {feat[idx]}"

    def test_unknown_payload_ignored_gracefully(self):
        rows = [
            {
                "source": "UNKNOWN",
                "atm_id": None,
                "metric_name": None,
                "metric_value": "not_a_number",
                "event_type": None,
                "severity": None,
                "raw_payload": None,
            }
        ]
        feat = extract_features(rows)
        assert feat.shape == (len(FEATURE_NAMES),)
        assert not np.any(np.isnan(feat)), "No NaN values from unknown/malformed data"


class TestLinearSlope:
    """Direct tests for the regression slope used by the temporal features."""

    def test_flat_series_has_zero_slope(self):
        # Zero variance must yield slope 0, not a divide-by-zero.
        assert _linear_slope(pd.Series([5.0, 5.0, 5.0])) == 0.0

    def test_monotonically_increasing_series(self):
        assert _linear_slope(pd.Series([1.0, 2.0, 3.0, 4.0])) == pytest.approx(1.0)

    def test_monotonically_decreasing_series(self):
        assert _linear_slope(pd.Series([4.0, 3.0, 2.0, 1.0])) == pytest.approx(-1.0)

    def test_single_point_series_returns_zero(self):
        assert _linear_slope(pd.Series([7.0])) == 0.0

    def test_empty_series_returns_zero(self):
        assert _linear_slope(pd.Series([], dtype=float)) == 0.0

    def test_nan_values_are_dropped_before_regression(self):
        # [1, NaN, 3] collapsing to [1, 3] gives a slope of 2.0 over two
        # equally spaced samples; the NaN must not poison the result.
        assert _linear_slope(pd.Series([1.0, None, 3.0])) == pytest.approx(2.0)


class TestPercentile:
    """Direct tests for _percentile, pinning the interpolation method in use.

    The implementation calls np.percentile(vals, q) with no method argument,
    which is numpy's default *linear* interpolation. A method that isn't
    linear (lower/higher/midpoint/nearest) returns a different value for the
    same inputs, so the exact assertions below pin linear.
    """

    def test_linear_interpolation_is_used(self):
        # [1,2,3,4] p25: linear=1.75, lower=1, higher=2, midpoint=1.5, nearest=2
        assert _percentile(pd.Series([1.0, 2.0, 3.0, 4.0]), 25) == pytest.approx(1.75)

    def test_p75_and_p95_linear(self):
        series = pd.Series([10.0, 20.0, 30.0, 40.0])
        assert _percentile(series, 75) == pytest.approx(32.5)
        assert _percentile(series, 95) == pytest.approx(38.5)

    def test_empty_series_returns_zero(self):
        assert _percentile(pd.Series([], dtype=float), 75) == 0.0

    def test_all_nan_series_returns_zero(self):
        assert _percentile(pd.Series([None, None], dtype="float64"), 50) == 0.0

    def test_nan_values_are_dropped(self):
        # dropna leaves [1, 3]; p50 with linear interpolation is 2.0.
        assert _percentile(pd.Series([1.0, None, 3.0]), 50) == pytest.approx(2.0)


class TestMetricStatsFoundations:
    """Edge cases for the per-metric stats (mean/max/rate/p75/p95/slope).

    metric_stats is a closure inside extract_features, so it is exercised
    through that public boundary: a single named metric isolates its outputs.
    """

    @staticmethod
    def _rows(values):
        return [
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "jvm_memory_used_bytes",
                "metric_value": v,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
            }
            for v in values
        ]

    def _stats(self, values):
        feat = extract_features(self._rows(values))
        return {
            name: float(feat[FEATURE_NAMES.index(name)])
            for name in (
                "jvm_mem_mean",
                "jvm_mem_max",
                "jvm_mem_rate",
                "jvm_mem_p75",
                "jvm_mem_p95",
                "jvm_mem_slope",
            )
        }

    def test_flat_metric_has_zero_slope_and_rate(self):
        stats = self._stats([5.0, 5.0, 5.0])
        assert stats["jvm_mem_mean"] == pytest.approx(5.0)
        assert stats["jvm_mem_max"] == pytest.approx(5.0)
        assert stats["jvm_mem_rate"] == 0.0
        assert stats["jvm_mem_slope"] == 0.0

    def test_increasing_metric_stats(self):
        stats = self._stats([10.0, 20.0, 30.0, 40.0])
        assert stats["jvm_mem_mean"] == pytest.approx(25.0)
        assert stats["jvm_mem_max"] == pytest.approx(40.0)
        assert stats["jvm_mem_rate"] == pytest.approx(30.0)
        assert stats["jvm_mem_p75"] == pytest.approx(32.5)
        assert stats["jvm_mem_p95"] == pytest.approx(38.5)
        assert stats["jvm_mem_slope"] == pytest.approx(10.0)

    def test_single_point_metric_has_zero_slope_and_rate(self):
        stats = self._stats([42.0])
        assert stats["jvm_mem_mean"] == pytest.approx(42.0)
        assert stats["jvm_mem_rate"] == 0.0
        assert stats["jvm_mem_slope"] == 0.0

    def test_nan_values_do_not_poison_stats(self):
        stats = self._stats([1.0, None, 3.0])
        assert stats["jvm_mem_mean"] == pytest.approx(2.0)
        assert stats["jvm_mem_max"] == pytest.approx(3.0)
        assert stats["jvm_mem_rate"] == pytest.approx(2.0)
        assert stats["jvm_mem_p75"] == pytest.approx(2.5)
        assert stats["jvm_mem_slope"] == pytest.approx(2.0)

    def test_metric_absent_from_window_returns_zeros(self):
        feat = extract_features(self._rows([]))
        assert feat[FEATURE_NAMES.index("jvm_mem_mean")] == 0.0
        assert feat[FEATURE_NAMES.index("jvm_mem_slope")] == 0.0


class TestExtractLabel:
    def test_no_tags_returns_none(self):
        rows = [{"raw_payload": {}}, {"raw_payload": {"foo": "bar"}}]
        assert extract_label(rows) is None

    def test_a1_tag_extracted(self):
        rows = [{"raw_payload": {"_anomaly_tag": "A1", "extra": "data"}}]
        assert extract_label(rows) == "A1"

    def test_a7_out_of_order_tag(self):
        rows = [{"raw_payload": {"_anomaly_tag": "A7_OUT_OF_ORDER"}}]
        assert extract_label(rows) == "A7"

    def test_string_payload_parsed(self):
        rows = [
            {"raw_payload": {"_anomaly_tag": "A3"}},
            {"raw_payload": {"_anomaly_tag": "A3"}},
            {"raw_payload": {"_anomaly_tag": "A3"}},
        ]
        assert extract_label(rows) == "A3"

    def test_legacy_anomaly_tag(self):
        rows = [{"raw_payload": {"_anomaly": "A5"}}]
        assert extract_label(rows) == "A5"

    def test_dominant_tag_returned(self):
        rows = [
            {"raw_payload": {"_anomaly_tag": "A1"}},
            {"raw_payload": {"_anomaly_tag": "A1"}},
            {"raw_payload": {"_anomaly_tag": "A1"}},
            {"raw_payload": {"_anomaly_tag": "A2"}},
            {"raw_payload": {"_anomaly_tag": "A2"}},
        ]
        assert extract_label(rows) == "A1"

    def test_mixed_tags_returns_none(self):
        rows = [{"raw_payload": {"foo": "A1"}}, {"raw_payload": {"bar": "A2"}}]
        assert extract_label(rows) is None

    def test_invalid_tag_format_ignored(self):
        rows = [
            {"raw_payload": {"_anomaly_tag": "B1"}},
            {"raw_payload": {"_anomaly_tag": "A9"}},
        ]
        assert extract_label(rows) is None

    def test_none_raw_payload_skipped(self):
        rows = [{"raw_payload": None}, {"raw_payload": {"_anomaly_tag": "A4"}}]
        assert extract_label(rows) == "A4"


class TestFeatureNames:
    def test_feature_count_matches_extract_output(self):
        rows = [
            {
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": None,
                "severity": None,
                "raw_payload": {},
            }
        ]
        feat = extract_features(rows)
        assert len(FEATURE_NAMES) == len(feat), (
            f"FEATURE_NAMES has {len(FEATURE_NAMES)} entries but extract_features returned {len(feat)} values"
        )

    def test_all_features_named(self):
        assert len(FEATURE_NAMES) == FEATURE_COUNT, (
            f"Expected {FEATURE_COUNT} features, got {len(FEATURE_NAMES)}"
        )
        assert all(isinstance(f, str) for f in FEATURE_NAMES), (
            "All FEATURE_NAMES must be strings"
        )
