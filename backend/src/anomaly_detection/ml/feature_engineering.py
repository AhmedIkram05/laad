"""Feature engineering for ML anomaly detection.

Takes a time window of rows from v_unified_analysis and produces a flat
feature vector suitable for Isolation Forest and XGBoost.

Feature groups:
    Metric statistics       — mean/std/min/max/rate-of-change for key metrics
    Percentile features    — p75/p95 for JVM, OS memory, Kafka RT
    Temporal features      — linear slope over the window (trend detection)
    Event counts           — counts of ERROR/CRITICAL events per source per window
    Severity-weighted      — count of FATAL/CRITICAL events (not just presence)
    Cross-source           — whether >1 source has simultaneous anomalous signals
    Kafka health           — success rate, RT spike counts, offline flags
    Label                  — (training only) derived from _anomaly_tag field in payload

IMPORTANT: If you add/remove features, update FEATURE_NAMES, the
_EXPECTED_FEATURE_COUNT pin below, and re-run training to regenerate
model artifacts. FEATURE_COUNT stays single-sourced from FEATURE_NAMES.
"""

from __future__ import annotations

import json
import logging
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Any

log = logging.getLogger(__name__)

FEATURE_NAMES = [
    # Metric features (16)
    "jvm_mem_mean",
    "jvm_mem_max",
    "jvm_mem_rate",
    "jvm_gc_mean",
    "jvm_gc_max",
    "jvm_gc_slope",
    "cpu_usage_mean",
    "cpu_usage_max",
    "os_mem_mean",
    "os_mem_max",
    "os_mem_rate",
    "network_errors_max",
    "kafka_rt_mean",
    "kafka_rt_max",
    "kafka_sr_min",
    "container_restart_max",
    # Percentile features (9)
    "jvm_mem_p75",
    "jvm_mem_p95",
    "os_mem_p75",
    "os_mem_p95",
    "kafka_rt_p75",
    "kafka_rt_p90",
    "kafka_rt_p99",
    "cpu_usage_p90",
    "cpu_usage_p99",
    # Temporal/slope features (5)
    "jvm_mem_slope",
    "os_mem_slope",
    "kafka_rt_slope",
    "kafka_sr_slope",
    "cpu_usage_slope",
    # Event count features (10)
    "atm_app_error_count",
    "terminal_handler_fatal_count",
    "terminal_handler_startup_count",
    "terminal_handler_oom_count",
    "hardware_cassette_empty_count",
    "hardware_cassette_low_count",
    "kafka_offline_count",
    "kafka_null_status_count",
    "timeout_count",
    "network_disconnect_count",
    # Severity-weighted features (2)
    "fatal_critical_weighted_sum",
    "error_event_count",
    # Cross-source / anomaly flags (6)
    "sources_with_errors",
    "has_oom_event",
    "has_network_disconnect",
    "has_timeout",
    "kafka_out_of_order",
    "atm_unique_count",
]
FEATURE_COUNT = len(FEATURE_NAMES)
# Independent pin (ML-39): unlike the old tautology against FEATURE_COUNT,
# this literal fails if a name is accidentally added/removed without
# updating consumers and retraining artifacts.
_EXPECTED_FEATURE_COUNT = 48
assert len(FEATURE_NAMES) == _EXPECTED_FEATURE_COUNT, (
    f"Expected {_EXPECTED_FEATURE_COUNT} features, got {len(FEATURE_NAMES)}; "
    "update consumers and retrain artifacts if this change is intentional"
)


def _linear_slope(series: pd.Series) -> float:
    """Compute the linear regression slope over a series.

    Returns 0.0 if fewer than 2 non-NaN values.
    Positive = increasing trend; negative = decreasing.
    """
    vals = series.dropna()
    if len(vals) < 2:
        return 0.0
    n = len(vals)
    x = np.arange(n, dtype=float)
    y = vals.values.astype(float)
    x_mean = x.mean()
    y_mean = y.mean()
    num = float(np.sum((x - x_mean) * (y - y_mean)))
    den = float(np.sum((x - x_mean) ** 2))
    return num / den if den != 0 else 0.0


def _percentile(series: pd.Series, q: float) -> float:
    """Return the q-th percentile of a series, or 0.0 if empty."""
    vals = series.dropna()
    if vals.empty:
        return 0.0
    return float(np.percentile(vals, q))


def _finite_or(value, default: float) -> float:
    """Coerce one payload value to a finite float, falling back to default.

    Payload fields are untrusted: None, strings and NaN/inf must not abort the
    whole feature vector for the window.
    """
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if np.isfinite(parsed) else default


def extract_features(rows: list[dict[str, Any]]) -> np.ndarray:
    """Extract a feature vector from a list of v_unified_analysis rows.

    Args:
        rows: List of dicts from a time-windowed query of v_unified_analysis.
              Each dict must have at least: source, metric_name, metric_value,
              event_type, severity, raw_payload.

    Returns:
        1D numpy array of shape (FEATURE_COUNT,).
    """
    df = pd.DataFrame(rows)
    if df.empty:
        return np.zeros(FEATURE_COUNT)

    def safe_float(series):
        """Coerce series to numeric, invalid values become NaN."""
        return pd.to_numeric(series, errors="coerce")

    def parse_payload(p):
        """Parse raw payload as dict, JSON string, or empty dict."""
        if isinstance(p, dict):
            return p
        if isinstance(p, str):
            try:
                return json.loads(p)
            except (ValueError, TypeError):
                return {}
        return {}

    def metric_stats(name: str) -> dict[str, float]:
        """Compute mean/max/rate/percentiles/slope for a metric name."""
        vals = safe_float(df.loc[df["metric_name"] == name, "metric_value"])
        if vals.empty or vals.isna().all():
            return {
                "mean": 0.0,
                "max": 0.0,
                "rate": 0.0,
                "p75": 0.0,
                "p95": 0.0,
                "slope": 0.0,
            }
        sorted_vals = vals.sort_index()
        if len(sorted_vals) > 1:
            rate = float(sorted_vals.iloc[-1] - sorted_vals.iloc[0])
        else:
            rate = 0.0
        return {
            "mean": float(vals.mean()),
            "max": float(vals.max()),
            "rate": rate,
            "p75": _percentile(vals, 75),
            "p95": _percentile(vals, 95),
            "slope": _linear_slope(sorted_vals),
        }

    jvm_mem = metric_stats("jvm_memory_used_bytes")
    jvm_gc = metric_stats("jvm_gc_pause_seconds_sum")

    cpu_rows = pd.concat(
        [
            safe_float(df.loc[df["metric_name"] == "process_cpu_usage", "metric_value"])
            * 100,
            safe_float(
                df.loc[df["metric_name"] == "container/cpu/usage_time", "metric_value"]
            ),
        ]
    )
    cpu_valid = not cpu_rows.empty and not cpu_rows.isna().all()
    cpu_mean = float(cpu_rows.mean()) if cpu_valid else 0.0
    cpu_max = float(cpu_rows.max()) if cpu_valid else 0.0
    cpu_p90 = _percentile(cpu_rows, 90)
    cpu_p99 = _percentile(cpu_rows, 99)
    cpu_slope = _linear_slope(cpu_rows.sort_index()) if not cpu_rows.empty else 0.0

    os_mem = metric_stats("memory_usage_percent")
    if os_mem["mean"] == 0:
        os_mem = metric_stats("windows_os_snapshot")

    network_err = metric_stats("network_errors")

    kafka_rt_payload = df.loc[df["source"] == "KAFKA", "raw_payload"].apply(
        lambda p: parse_payload(p).get("response_time_ms", 0)
    )
    kafka_rt_payload = pd.to_numeric(kafka_rt_payload, errors="coerce").dropna()
    kafka_rt_mean = (
        float(kafka_rt_payload.mean()) if not kafka_rt_payload.empty else 0.0
    )
    kafka_rt_max = float(kafka_rt_payload.max()) if not kafka_rt_payload.empty else 0.0
    kafka_rt_p75 = _percentile(kafka_rt_payload, 75)
    kafka_rt_p90 = _percentile(kafka_rt_payload, 90)
    kafka_rt_p99 = _percentile(kafka_rt_payload, 99)
    kafka_rt_slope = (
        _linear_slope(kafka_rt_payload.sort_index())
        if not kafka_rt_payload.empty
        else 0.0
    )

    kafka_sr = df.loc[df["source"] == "KAFKA", "raw_payload"].apply(
        lambda p: _finite_or(parse_payload(p).get("transaction_success_rate"), 100.0)
    )
    kafka_sr = pd.to_numeric(kafka_sr, errors="coerce").dropna()
    kafka_sr_min = float(kafka_sr.min()) if not kafka_sr.empty else 100.0
    kafka_sr_slope = _linear_slope(kafka_sr.sort_index()) if len(kafka_sr) > 1 else 0.0

    restart_vals = safe_float(
        df.loc[df["metric_name"] == "container/restart_count", "metric_value"]
    )
    restart_max = 0.0
    if not restart_vals.empty and not restart_vals.isna().all():
        restart_max = float(restart_vals.max())

    atm_app = df[df["source"] == "ATM_APP"]
    th = df[df["source"] == "TERMINAL_HANDLER"]
    hw = df[df["source"] == "HARDWARE"]
    kafka_df = df[df["source"] == "KAFKA"]

    atm_app_errors = int(
        ((atm_app["severity"] == "ERROR") | (atm_app["severity"] == "CRITICAL")).sum()
    )
    atm_app_errors_all = int(
        (
            (atm_app["severity"] == "ERROR")
            | (atm_app["severity"] == "CRITICAL")
            | (atm_app["severity"] == "WARNING")
        ).sum()
    )
    th_fatals = int((th["severity"] == "FATAL").sum())
    th_startups = int((th["event_type"] == "STARTUP").sum())
    th_oom = int(
        (
            (th["event_type"] == "OOM_ERROR") | (th["event_type"] == "OutOfMemoryError")
        ).sum()
    )
    hw_cassette_empty = int((hw["event_type"] == "CASSETTE_EMPTY").sum())
    hw_cassette_low = int((hw["event_type"] == "CASSETTE_LOW").sum())

    kafka_offline = int(
        kafka_df["raw_payload"]
        .apply(lambda p: parse_payload(p).get("atm_status") == "Offline")
        .sum()
    )
    kafka_null_status = int(
        kafka_df["raw_payload"]
        .apply(lambda p: parse_payload(p).get("atm_status") is None)
        .sum()
    )

    timeout_count = int((df["event_type"] == "TIMEOUT").sum())
    network_disconnect_count = int(
        (atm_app["event_type"] == "NETWORK_DISCONNECT").sum()
    )

    fatal_critical_weighted = th_fatals * 3 + atm_app_errors * 2

    error_sources = set()
    if atm_app_errors > 0:
        error_sources.add("ATM_APP")
    if th_fatals > 0:
        error_sources.add("TERMINAL_HANDLER")
    if hw_cassette_empty > 0:
        error_sources.add("HARDWARE")
    if kafka_offline > 0:
        error_sources.add("KAFKA")

    has_oom = int(
        (
            (th["event_type"] == "OOM_ERROR") | (th["event_type"] == "OutOfMemoryError")
        ).any()
    )
    has_network_disconnect = int((atm_app["event_type"] == "NETWORK_DISCONNECT").any())
    has_timeout = int((df["event_type"] == "TIMEOUT").any())

    # Out-of-order detection mirrors the rule detector (anomaly_detector.py):
    # sort Kafka rows by offset and flag a timestamp regression of >= 60s.
    # Never reads the generator's _anomaly_tag label channel.
    kafka_oo = 0
    if "timestamp" in kafka_df.columns:
        kafka_seq = []
        for payload, ts in zip(kafka_df["raw_payload"], kafka_df["timestamp"]):
            off = parse_payload(payload).get("offset")
            if off is not None and not isinstance(off, str) and off != -1 and ts:
                kafka_seq.append((float(off), str(ts)))
        kafka_seq.sort(key=lambda x: x[0])
        for i in range(1, len(kafka_seq)):
            try:
                prev_dt = datetime.fromisoformat(
                    kafka_seq[i - 1][1].replace("Z", "+00:00")
                )
                cur_dt = datetime.fromisoformat(kafka_seq[i][1].replace("Z", "+00:00"))
            except ValueError:
                continue
            if cur_dt < prev_dt and (prev_dt - cur_dt).total_seconds() >= 60:
                kafka_oo = 1
                break

    atm_unique_count = int(df["atm_id"].dropna().nunique())

    features = np.array(
        [
            # Metric features (16)
            jvm_mem["mean"],
            jvm_mem["max"],
            jvm_mem["rate"],
            jvm_gc["mean"],
            jvm_gc["max"],
            jvm_gc["slope"],
            cpu_mean,
            cpu_max,
            os_mem["mean"],
            os_mem["max"],
            os_mem["rate"],
            network_err["max"],
            kafka_rt_mean,
            kafka_rt_max,
            kafka_sr_min,
            restart_max,
            # Percentile features (9)
            jvm_mem["p75"],
            jvm_mem["p95"],
            os_mem["p75"],
            os_mem["p95"],
            kafka_rt_p75,
            kafka_rt_p90,
            kafka_rt_p99,
            cpu_p90,
            cpu_p99,
            # Temporal/slope features (5)
            jvm_mem["slope"],
            os_mem["slope"],
            kafka_rt_slope,
            kafka_sr_slope,
            cpu_slope,
            # Event count features (10)
            atm_app_errors,
            th_fatals,
            th_startups,
            th_oom,
            hw_cassette_empty,
            hw_cassette_low,
            kafka_offline,
            kafka_null_status,
            timeout_count,
            network_disconnect_count,
            # Severity-weighted features (2)
            fatal_critical_weighted,
            atm_app_errors_all,
            # Cross-source / anomaly flags (6)
            len(error_sources),
            has_oom,
            has_network_disconnect,
            has_timeout,
            kafka_oo,
            atm_unique_count,
        ],
        dtype=np.float32,
    )
    # Guard: never pass NaN/inf into the model — coerce to 0.0 and log so
    # bad payloads can't poison inference (ML-14).
    if not np.isfinite(features).all():
        log.warning("extract_features: non-finite values coerced to 0.0")
        features = np.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
    return features


def extract_label(rows: list[dict[str, Any]]) -> str | None:
    """Extract ground-truth anomaly label from _anomaly_tag in payloads (training only).

    Returns the dominant anomaly type ('A1'–'A7') or None for normal windows.
    Single-row anomalies (A1, A2, A4, A5, A7) are labelled if >=1 row has a tag.
    Multi-row anomalies (A3, A6) need >=3 same-tag rows to pass noise threshold.
    """
    if not rows:
        return None

    labels = []
    for r in rows:
        raw = r.get("raw_payload") or r.get("payload")
        if not raw:
            continue
        try:
            p = json.loads(raw) if isinstance(raw, str) else raw
            tag = p.get("_anomaly_tag") or p.get("_anomaly")
            if (
                tag
                and isinstance(tag, str)
                and len(tag) >= 2
                and tag[0] == "A"
                and tag[1].isdigit()
                and tag[:2] in {"A1", "A2", "A3", "A4", "A5", "A6", "A7"}
            ):
                labels.append(tag[:2])
        except Exception:
            continue

    if not labels:
        return None

    label_counts = {lab: labels.count(lab) for lab in set(labels)}
    dominant = max(label_counts, key=label_counts.get)
    count = label_counts[dominant]

    if count >= 3:
        return dominant
    if count >= 1 and dominant in {"A1", "A2", "A4", "A5", "A7"}:
        return dominant
    return None
