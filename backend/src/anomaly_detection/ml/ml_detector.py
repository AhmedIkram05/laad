"""ML-based anomaly detector — inference + hybrid detection.

Loads trained Isolation Forest and XGBoost models from ml/artifacts/.
Queries recent time windows from PostgreSQL, extracts features, and
produces anomaly records for insertion into the anomalies table.

Detection layers (in priority order):
  1. ML_ENSEMBLE: XGBoost + Isolation Forest ensemble (primary). Only active
     when model artifacts exist. Detects known A1–A7 patterns and UNKNOWN
     anomalies via Isolation Forest anomaly score threshold. This is the
     PRIMARY detector — runs first and catches most anomalies.
  2. ZSCORE: Rolling Z-score statistical deviation. Detects novel patterns
     by flagging when current window deviates >3σ from the rolling median.
     INDEPENDENT layer — runs even when ML_ENSEMBLE models fail to load.
  3. HEURISTIC: Multi-source signal correlation via detect_anomalies_from_window().
     Final fallback layer — deterministic detection of A1–A7 patterns.
     Always runs as safety net.

ML_ENSEMBLE requires loaded models. ZSCORE and HEURISTIC always run.
All inference cycles are logged to MLflow for observability.

Configuration (env vars):
    MLFLOW_TRACKING_URI      : MLflow server URI (default: http://mlflow:5000)

Usage:
    python -m backend.src.anomaly_detection.ml.ml_detector
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import mlflow
import numpy as np

from backend.src.database.connection import get_cursor
from backend.src.anomaly_detection.ml.feature_engineering import (
    FEATURE_COUNT,
    extract_features,
)
from backend.src.anomaly_detection.ml.window_config import (
    FALLBACK_WINDOW_SECONDS,
    METADATA_FILENAME,
    WINDOW_SECONDS,
    load_training_metadata,
)
from backend.src.anomaly_detection.anomaly_detector import detect_anomalies_from_window
from backend.src.analytics.analytics_router import increment_anomaly_counter

log = logging.getLogger(__name__)

ARTIFACT_DIR = Path(
    os.getenv("MODEL_ARTIFACT_DIR") or Path(__file__).parent / "artifacts"
)
CONFIDENCE_THRESHOLD = 0.70
UNKNOWN_ANOMALY_THRESHOLD = float(os.getenv("ML_UNKNOWN_THRESHOLD", "-0.75"))
WARMUP_SKIP_CYCLES = int(os.getenv("ML_WARMUP_CYCLES", "20"))
MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://mlflow:5000")
# Explicit SageMaker client timeouts — without them boto3's read timeout
# defaults apply inconsistently and a hung endpoint stalls the sweep.
# The cross-check runs synchronously inside the detection sweep, which
# holds a distributed lock with a TTL equal to the anomaly interval
# (30s by default, backend/kafka/consumer.py LOCK_TIMEOUT_S). Connect +
# read must therefore stay well under that TTL, and boto3 retries are
# disabled (max_attempts=1) so worst case is a single attempt:
# 5s connect + 10s read. If ANOMALY_TRIGGER_INTERVAL_S is lowered below
# ~20s, lower these env overrides to match.
SAGEMAKER_CONNECT_TIMEOUT_S = float(os.getenv("SAGEMAKER_CONNECT_TIMEOUT_S", "5"))
SAGEMAKER_READ_TIMEOUT_S = float(os.getenv("SAGEMAKER_READ_TIMEOUT_S", "10"))
MLFLOW_EXPERIMENT = "atm-anomaly-detection"
ZSCORE_WINDOW_SIZE = 20
ZSCORE_THRESHOLD = 3.0
# How often a detector that failed to load artifacts retries, so a completed
# retrain is picked up without restarting the consumer.
MODEL_RELOAD_INTERVAL_S = float(os.getenv("ML_MODEL_RELOAD_INTERVAL_SECONDS", "300"))

SEVERITY_MAP = {
    "A1": "CRITICAL",
    "A2": "CRITICAL",
    "A3": "MAJOR",
    "A4": "MAJOR",
    "A5": "MAJOR",
    "A6": "MAJOR",
    "A7": "HIGH",
    "UNKNOWN": "HIGH",
}
TITLE_MAP = {
    "A1": "ATM offline due to network failure.",
    "A2": "ATM out of service — cash cassettes exhausted.",
    "A3": "JVM memory leak suspected — heap usage increasing.",
    "A4": "Container restart loop causing instability.",
    "A5": "High response time spike and success rate drop.",
    "A6": "OS memory pressure causing application timeouts.",
    "A7": "Malformed or out-of-order Kafka events detected.",
    "UNKNOWN": "Unusual system behaviour detected — novel anomaly pattern.",
}
SOURCES_MAP = {
    "A1": ["ATM_APP", "KAFKA", "TERMINAL_HANDLER"],
    "A2": ["HARDWARE", "KAFKA"],
    "A3": ["PROMETHEUS", "TERMINAL_HANDLER"],
    "A4": ["GCP", "TERMINAL_HANDLER"],
    "A5": ["KAFKA", "ATM_APP"],
    "A6": ["OS", "ATM_APP"],
    "A7": ["KAFKA", "PROMETHEUS"],
    "UNKNOWN": [],
}
RECOMMENDED_ACTIONS_MAP = {
    "UNKNOWN": (
        "1. Investigate the unusual signal pattern in system telemetry. "
        "2. Cross-reference with recent deployments, config changes, or traffic spikes. "
        "3. Check all data sources (logs, metrics, Kafka) for anomalies. "
        "4. Escalate to senior SRE if pattern persists. "
        "5. Consider adding this pattern to the heuristic or ML model."
    ),
    "A1": (
        "1. Check network connectivity to ATM. "
        "2. Verify router/switch status. "
        "3. Confirm host availability. "
        "4. Once restored, verify ATM status in Kafka dashboard."
    ),
    "A2": (
        "1. Dispatch cash replenishment crew to ATM. "
        "2. Verify cassette fill levels on site. "
        "3. Mark ATM as back in service after replenishment. "
        "4. Review cash usage patterns to optimise refill schedule."
    ),
    "A3": (
        "1. Capture JVM heap dump before restart. "
        "2. Analyse heap dump for memory leaks. "
        "3. Review recent code changes for memory-holding patterns. "
        "4. Consider increasing max heap or scaling the service. "
        "5. Schedule a controlled restart during low-traffic window."
    ),
    "A4": (
        "1. Identify the root cause from container logs before restart. "
        "2. Check resource limits (CPU/memory) in Kubernetes. "
        "3. Review application startup sequence for failure points. "
        "4. If OOM suspected, increase memory limit. "
        "5. Block further restarts with a pre-stop hook if crash loop is harmful."
    ),
    "A5": (
        "1. Identify slow database queries or external service timeouts. "
        "2. Check ATM backend service health and latency. "
        "3. Verify network path between ATM and host systems. "
        "4. Review recent deployments for performance regressions. "
        "5. Scale horizontally if load-related."
    ),
    "A6": (
        "1. Check for memory leaks on the host OS. "
        "2. Review running processes consuming excessive RAM. "
        "3. Investigate application thread pool exhaustion. "
        "4. Consider adding RAM or moving ATM to a higher-capacity host. "
        "5. Schedule maintenance window for OS-level remediation."
    ),
    "A7": (
        "1. Inspect Kafka producer for timestamp misconfiguration. "
        "2. Verify message ordering in Kafka partition. "
        "3. Check Prometheus scraper for parse errors. "
        "4. Validate CSV/JSON schema at ingestion layer. "
        "5. Repair or discard corrupted historical records."
    ),
}


class RollingBaseline:
    """Rolling baseline for Z-score novelty detection.

    Maintains a deque of the last N feature vectors and computes per-feature
    rolling median (μ) and standard deviation (σ). When a new window arrives,
    computes Z-scores: z_i = (x_i - μ_i) / σ_i.

    Features with |z| > ZSCORE_THRESHOLD are flagged as novel deviations.
    """

    def __init__(self, window_size: int = ZSCORE_WINDOW_SIZE):
        self._history: deque[np.ndarray] = deque(maxlen=window_size)

    def update(self, features: np.ndarray) -> None:
        self._history.append(features)

    @property
    def ready(self) -> bool:
        return len(self._history) >= 5

    def compute_z_scores(
        self, features: np.ndarray, scaler: object | None = None
    ) -> np.ndarray:
        """Robust per-feature z-scores against the rolling baseline.

        If ``scaler`` (the persisted training StandardScaler) is supplied, both
        baseline history and the query vector are standardized first, so a
        10% move in a large-magnitude metric (e.g. JVM heap ~1e8) is weighed
        against its training variance instead of dominating via raw units.
        Without a scaler, a MAD-based robust scale is used. Features constant
        across the baseline cannot score (their scale is zero), so they never
        drive false UNKNOWN alerts.
        """
        if not self.ready:
            return np.zeros(len(features), dtype=np.float32)
        hist = np.stack(list(self._history)).astype(np.float64)
        query = np.asarray(features, dtype=np.float64).reshape(-1)
        if scaler is not None:
            hist = scaler.transform(hist)
            query = scaler.transform(query.reshape(1, -1)).flatten()
        median = np.median(hist, axis=0)
        mad = np.median(np.abs(hist - median), axis=0)
        # Robust scale: 1.4826 * MAD approximates Gaussian std, floored only to
        # avoid division-by-zero noise. Constant-in-baseline features (mad == 0)
        # are excluded afterwards so they can never trigger.
        scale = 1.4826 * mad
        floor = np.maximum(1e-9, 1e-3 * np.abs(median))
        scale = np.where(scale < floor, floor, scale)
        z_scores = (query - median) / scale
        z_scores[mad == 0] = 0.0
        return z_scores.astype(np.float32)

    def compute_baseline_features(
        self, features: np.ndarray, scaler: object | None = None
    ) -> np.ndarray:
        z_scores = self.compute_z_scores(features, scaler=scaler)
        return np.array(
            [
                float(np.max(np.abs(z_scores))),
                float(np.mean(np.abs(z_scores))),
                float(np.sum(np.abs(z_scores) > ZSCORE_THRESHOLD)),
                float(np.max(z_scores)),
                float(np.min(z_scores)),
                float(np.mean(z_scores[z_scores > 0])) if np.any(z_scores > 0) else 0.0,
                float(np.mean(z_scores[z_scores < 0])) if np.any(z_scores < 0) else 0.0,
                int(np.any(np.abs(z_scores) > 5.0)),
                int(np.any(np.abs(z_scores) > 4.0)),
                int(np.any(np.abs(z_scores) > 3.0)),
                float(np.std(z_scores)),
                int(np.sum(np.abs(z_scores) > 2.0)),
                int(np.any(np.abs(z_scores) > 3.0)),
            ],
            dtype=np.float32,
        )


class MLAnomalyDetector:
    def __init__(self):
        self._iso: object | None = None
        self._clf: object | None = None
        self._le: object | None = None
        self._scaler: object | None = None
        self._if_feature_indices: list[int] | None = None
        self._if_unknown_threshold: float = UNKNOWN_ANOMALY_THRESHOLD
        self._sm_runtime = None
        self._last_window_used_fallback = False
        self._last_reload_attempt = 0.0
        self._loaded = self._load_models()
        if not self._loaded:
            self._download_models_from_s3()
            self._loaded = self._load_models()  # Retry after S3 download

        # Production guard: skip local training fallback if models still absent
        if not self._loaded and os.getenv("LAAD_ENV") == "production":
            log.warning(
                "LAAD_ENV=production: No model artifacts found locally or in S3. "
                "ML_ENSEMBLE layer disabled. ZSCORE and HEURISTIC layers still operate."
            )

        self._mlflow_available = False
        self._baseline = RollingBaseline()
        self._last_saved_anomalies: list[dict] = []
        self._warmup_cycles = 0
        # Last per-entity scaled features + local label, retained so the
        # SageMaker cross-check validates the same vector the local model
        # scored (ML-16). Reset each cycle in _run_ml_ensemble.
        self._sm_last_features: np.ndarray | None = None
        self._sm_last_label: str | None = None

        import subprocess

        git_sha = os.getenv("GIT_COMMIT_SHA", "").strip()[:8]
        if not git_sha:
            try:
                git_sha = (
                    subprocess.check_output(
                        ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
                    )
                    .decode()
                    .strip()[:8]
                )
            except Exception:
                git_sha = "unknown"

        try:
            mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
            mlflow.set_experiment(MLFLOW_EXPERIMENT)
            mlflow.set_tag("service", "ml_detector")
            mlflow.set_tag("git_sha", git_sha)
            self._mlflow_available = True
            log.info(
                "MLAnomalyDetector initialized: models_loaded=%s, git_sha=%s, mlflow_uri=%s",
                self._loaded,
                git_sha,
                MLFLOW_TRACKING_URI,
            )
        except Exception as e:
            log.warning(
                "MLflow unavailable (detection layers will still run): %s. "
                "MLflow URI=%s",
                e,
                MLFLOW_TRACKING_URI,
            )

    def _load_models(self) -> bool:
        """Attempt to load model artifacts. Returns True on success."""
        try:
            self._iso = joblib.load(ARTIFACT_DIR / "isolation_forest.joblib")
            self._clf = joblib.load(ARTIFACT_DIR / "xgb_classifier.joblib")
            self._le = joblib.load(ARTIFACT_DIR / "label_encoder.joblib")
            self._scaler = joblib.load(ARTIFACT_DIR / "scaler.joblib")

            # Stale-artifact guard: artifacts trained with a different feature
            # count fail confusingly at inference — reject them here instead.
            n_expected = FEATURE_COUNT
            if not hasattr(self._scaler, "n_features_in_"):
                log.error(
                    "Scaler artifact has no n_features_in_; treating artifacts as missing (retrain required)"
                )
                return False
            n_actual = self._scaler.n_features_in_
            if n_actual != n_expected:
                log.error(
                    "Stale model artifacts: scaler expects %d features, code has %d — "
                    "treating artifacts as missing (retrain required)",
                    n_actual,
                    n_expected,
                )
                return False

            metadata = load_training_metadata(ARTIFACT_DIR)
            trained_window = metadata.get("window_seconds")
            if trained_window != WINDOW_SECONDS:
                log.error(
                    "Stale model artifacts: trained window=%s, inference window=%s — "
                    "treating artifacts as missing (retrain required)",
                    trained_window,
                    WINDOW_SECONDS,
                )
                return False
            if metadata.get("feature_count") != n_expected:
                log.error(
                    "Stale model artifacts: metadata feature_count=%s, code has %s",
                    metadata.get("feature_count"),
                    n_expected,
                )
                return False

            # Stale-artifact guard: the label encoder must match the platform's
            # trained anomaly taxonomy (known classes only; UNKNOWN is produced
            # by the IF/Z-score path, not by XGBoost), otherwise inference labels
            # windows with classes the shipped XGBoost model was never trained on.
            expected_classes = {"NORMAL"} | {k for k in TITLE_MAP if k != "UNKNOWN"}
            if set(self._le.classes_) != expected_classes:
                log.error(
                    "Stale model artifacts: label encoder classes=%s, expected %s — "
                    "treating artifacts as missing (retrain required)",
                    sorted(self._le.classes_),
                    sorted(expected_classes),
                )
                return False

            # IF feature indices must exist and reference valid feature columns;
            # a stale index set silently changes the unsupervised path.
            indices_path = ARTIFACT_DIR / "if_feature_indices.json"
            if not indices_path.exists():
                log.error(
                    "Stale model artifacts: missing IF feature indices at %s — "
                    "treating artifacts as missing (retrain required)",
                    indices_path,
                )
                return False
            with open(indices_path) as f:
                self._if_feature_indices = json.load(f)
            if (
                not isinstance(self._if_feature_indices, list)
                or not self._if_feature_indices
            ):
                log.error(
                    "Stale model artifacts: IF feature indices must be a non-empty list"
                )
                return False
            if any(
                isinstance(idx, bool)
                or not isinstance(idx, int)
                or idx < 0
                or idx >= n_expected
                for idx in self._if_feature_indices
            ):
                log.error(
                    "Stale model artifacts: IF feature indices out of range "
                    "(0 <= idx < %d)",
                    n_expected,
                )
                return False

            threshold_path = ARTIFACT_DIR / "if_unknown_threshold.json"
            if not threshold_path.exists():
                log.error(
                    "Stale model artifacts: missing calibrated IF threshold at %s — "
                    "treating artifacts as missing (retrain required)",
                    threshold_path,
                )
                return False
            with open(threshold_path) as f:
                data = json.load(f)
                threshold = float(data.get("threshold", UNKNOWN_ANOMALY_THRESHOLD))
            if not math.isfinite(threshold):
                log.error("Stale model artifacts: non-finite IF threshold")
                return False
            self._if_unknown_threshold = threshold

            self._loaded = True
            log.info(
                "ML models loaded from %s (indices=%s, threshold=%.4f)",
                ARTIFACT_DIR,
                "yes" if self._if_feature_indices else "no",
                self._if_unknown_threshold,
            )
            return True
        except FileNotFoundError:
            log.warning("Model artifacts not found at %s", ARTIFACT_DIR)
            return False
        except Exception as exc:
            # A corrupt/incompatible pickled artifact (EOFError, UnpicklingError,
            # ValueError, ...) must not escape the constructor: doing so also
            # disabled the heuristic and z-score layers.
            log.error(
                "Model artifacts at %s could not be loaded (%s): %s — "
                "continuing without the ML ensemble",
                ARTIFACT_DIR,
                type(exc).__name__,
                exc,
            )
            return False

    def _maybe_reload_models(self) -> None:
        """Retry loading artifacts when the ML ensemble is disabled.

        A retrain (manual or startup) writes the metadata file after the model
        files; throttling the retry keeps a broken/missing artifact set from
        reloading on every detection cycle.
        """
        if self._loaded:
            return
        now = time.monotonic()
        if now - self._last_reload_attempt < MODEL_RELOAD_INTERVAL_S:
            return
        self._last_reload_attempt = now
        self._loaded = self._load_models()
        if self._loaded:
            log.info("ML model artifacts reloaded after retrain")

    def _download_models_from_s3(self) -> None:
        """Download model artifacts from S3 to local ARTIFACT_DIR.

        Reads S3_MODEL_ARTIFACTS_PATH env var (format: s3://bucket/prefix/).
        Falls back gracefully to local artifacts if env var not set or download fails.
        Skips download if all required model files already exist locally.
        """
        s3_path = os.getenv("S3_MODEL_ARTIFACTS_PATH", "").strip()
        if not s3_path:
            log.info("S3_MODEL_ARTIFACTS_PATH not set — skipping S3 model download")
            return

        required_files = [
            "xgb_classifier.joblib",
            "isolation_forest.joblib",
            "label_encoder.joblib",
            "scaler.joblib",
            "if_feature_indices.json",
            "if_unknown_threshold.json",
            METADATA_FILENAME,
        ]

        # Always refresh from S3 when an artifact path is configured: local
        # files may exist but be stale (wrong window/feature set/threshold),
        # and merely checking existence would silently keep them.
        try:
            import boto3
            from urllib.parse import urlparse

            parsed = urlparse(s3_path)
            bucket = parsed.netloc
            prefix = parsed.path.lstrip("/")
            if prefix and not prefix.endswith("/"):
                prefix += "/"

            log.info("Refreshing model artifacts from s3://%s/%s", bucket, prefix)
            s3 = boto3.client("s3")
            tmp_paths: list[Path] = []
            try:
                for filename in required_files:
                    key = f"{prefix}{filename}"
                    tmp_path = ARTIFACT_DIR / (filename + ".tmp")
                    tmp_paths.append(tmp_path)
                    s3.download_file(bucket, key, str(tmp_path))
                    log.info("Downloaded %s from s3://%s/%s", filename, bucket, key)
                # Atomic set swap: only replace live artifacts once every
                # download succeeded, so a partial refresh cannot leave a
                # torn mix of old/new files (ML-18).
                for filename, tmp_path in zip(required_files, tmp_paths, strict=True):
                    os.replace(tmp_path, ARTIFACT_DIR / filename)
            except Exception:
                for tmp_path in tmp_paths:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise

            log.info(
                "S3 model download complete — all %d files downloaded",
                len(required_files),
            )
        except Exception as e:
            log.warning(
                "Failed to download models from S3 (%s): %s — using local artifacts",
                s3_path,
                e,
            )

    def _sagemaker_predict(self, features: np.ndarray) -> dict | None:
        """Invoke a SageMaker endpoint for inference.

        Reads SAGEMAKER_ENDPOINT_NAME env var (optional).
        Returns parsed response dict or None if endpoint not configured or call fails.
        Features are sent as CSV via boto3 runtime.sagemaker client.

        The outcome of the latest cross-check invocation (ok / endpoint /
        latency_ms) is exposed on ``self.sm_crosscheck`` so the consumer's
        detect-stage span can carry it as ``laad.sm_crosscheck`` attributes;
        it is reset to None whenever no call is attempted.
        """
        self.sm_crosscheck = None
        endpoint = os.getenv("SAGEMAKER_ENDPOINT_NAME", "").strip()
        if not endpoint:
            return None

        log.debug("SageMaker endpoint configured: %s", endpoint)
        started = time.monotonic()
        try:
            import boto3
            from botocore.config import Config

            # Build the runtime client once per detector instead of per cycle;
            # getattr default keeps unbound stub-instance callers working.
            runtime = getattr(self, "_sm_runtime", None)
            if runtime is None:
                runtime = boto3.client(
                    "runtime.sagemaker",
                    config=Config(
                        connect_timeout=SAGEMAKER_CONNECT_TIMEOUT_S,
                        read_timeout=SAGEMAKER_READ_TIMEOUT_S,
                        retries={"max_attempts": 1, "mode": "standard"},
                    ),
                )
                self._sm_runtime = runtime
            if features.ndim == 1:
                features = features.reshape(1, -1)

            csv_payload = "\n".join([",".join(str(v) for v in row) for row in features])

            response = runtime.invoke_endpoint(
                EndpointName=endpoint,
                ContentType="text/csv",
                Body=csv_payload,
            )
            result = response["Body"].read().decode("utf-8")
            log.debug("SageMaker inference complete for endpoint %s", endpoint)
            self.sm_crosscheck = {
                "ok": True,
                "endpoint": endpoint,
                "latency_ms": round((time.monotonic() - started) * 1000),
            }
            return {"raw_prediction": result}
        except Exception as e:
            self.sm_crosscheck = {
                "ok": False,
                "endpoint": endpoint,
                "latency_ms": round((time.monotonic() - started) * 1000),
            }
            log.warning("SageMaker inference failed for endpoint %s: %s", endpoint, e)
            return None

    def _attribution_for(self, anomaly_type: str, rows: list[dict]) -> str | None:
        """Entity-aware ATM/service attribution per anomaly type.

        All anomaly types must attribute to a valid ATM ID (FK constraint).
        For pod-level anomalies (A3, A4), we extract the ATM from the pod_name
        or fall back to the mode of ATMs in the window.
        """
        atm_ids = [r.get("atm_id") for r in rows if r.get("atm_id")]
        if not atm_ids:
            return None

        if anomaly_type in {"A3", "A4"}:
            # Try to extract ATM from pod_name (e.g., "terminal-handler-atm-gb-0001" -> "ATM-GB-0001")
            for r in rows:
                p = r.get("raw_payload") or {}
                if isinstance(p, str):
                    try:
                        p = json.loads(p)
                    except Exception:
                        p = {}
                pod = p.get("pod_name") or p.get("entity_id")
                if pod and "atm" in str(pod).lower():
                    match = re.search(r"(ATM-[A-Z]{2}-\d{4})", str(pod), re.IGNORECASE)
                    if match:
                        return match.group(1).upper()

        # Fallback: use the mode of ATMs in the window
        return max(set(atm_ids), key=atm_ids.count)

    def _query_window(
        self, window_seconds: int = WINDOW_SECONDS
    ) -> tuple[list[dict], datetime | None, datetime | None]:
        """Query data from v_unified_analysis.

        Attempts the requested window_seconds first. If fewer than 5 rows
        are returned, falls back to a wider 3600-second window to avoid
        skipping detection on low-traffic windows.

        Returns:
            Tuple of (rows, window_start, window_end) where start/end are UTC datetimes.
        """
        now = datetime.now(timezone.utc)
        window_end = now
        window_start = now - timedelta(seconds=window_seconds)
        self._last_window_used_fallback = False
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT timestamp, source, atm_id, metric_name, metric_value,
                       event_type, severity, raw_payload, correlation_id,
                       transaction_id, atm_status, component
                FROM v_unified_analysis
                WHERE timestamp >= %s AND timestamp <= %s
                ORDER BY timestamp ASC
                LIMIT 10000
                """,
                (window_start, window_end),
            )
            rows = [dict(r) for r in cur.fetchall()]

        if len(rows) < 5:
            fallback_end = now
            fallback_start = now - timedelta(seconds=FALLBACK_WINDOW_SECONDS)
            with get_cursor() as cur:
                cur.execute(
                    """
                    SELECT timestamp, source, atm_id, metric_name, metric_value,
                           event_type, severity, raw_payload, correlation_id,
                           transaction_id, atm_status, component
                    FROM v_unified_analysis
                    WHERE timestamp >= %s AND timestamp <= %s
                    ORDER BY timestamp ASC
                    LIMIT 10000
                    """,
                    (fallback_start, fallback_end),
                )
                rows = [dict(r) for r in cur.fetchall()]
                window_start = fallback_start
                window_end = fallback_end
                self._last_window_used_fallback = True

        return rows, window_start, window_end

    def _is_active(self, anomaly_type: str, atm_id: str | None) -> bool:
        """Check if an active anomaly of this (type, atm_id) was saved in the last 10 minutes.

        Debounces repeated saves across consecutive 30-second detection cycles.
        Prevents the same anomaly from being written multiple times while it's
        still actively being detected. 10 minutes covers the full lifecycle of
        a single anomaly incident without accumulating stale entries.
        """
        from datetime import timedelta

        window_start = datetime.now(timezone.utc) - timedelta(minutes=10)
        with get_cursor() as cur:
            if atm_id is None:
                cur.execute(
                    "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id IS NULL AND is_active = 1 AND detected_at >= %s",
                    (anomaly_type, window_start),
                )
            else:
                cur.execute(
                    "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id = %s AND is_active = 1 AND detected_at >= %s",
                    (anomaly_type, atm_id, window_start),
                )
            return cur.fetchone() is not None

    def _save_anomaly(
        self,
        anomaly_type: str,
        atm_id: str | None,
        confidence: float,
        source: str = "HEURISTIC",
        explanation: dict | None = None,
        sources_involved: list | None = None,
        recommended_action: str | None = None,
        correlation_id: str | None = None,
        window_start: datetime | None = None,
    ) -> None:
        """Insert a detected anomaly into the anomalies table.

        Args:
            anomaly_type: A1–A7
            atm_id: ATM identifier (may be None for pod-level/service-level anomalies)
            confidence: Detection confidence score (0.0–1.0)
            source: Detection source — ML_ENSEMBLE | ZSCORE | HEURISTIC
            explanation: Additional context dict stored as JSONB
            sources_involved: List of source names contributing to detection
            recommended_action: Human-readable remediation steps
            correlation_id: Cross-source correlation identifier
            window_start: The window start time this anomaly was detected in,
                used as detected_at so the ON CONFLICT dedupe constraint fires
                for same-window duplicates instead of always using now().
        """
        if self._is_active(anomaly_type, atm_id):
            return

        title = TITLE_MAP.get(anomaly_type, f"Anomaly {anomaly_type} detected.")
        severity = SEVERITY_MAP.get(anomaly_type, "HIGH")
        sources = sources_involved or SOURCES_MAP.get(anomaly_type, [])
        action = recommended_action or RECOMMENDED_ACTIONS_MAP.get(anomaly_type)
        exp_json = json.dumps(
            {
                "confidence": confidence,
                "source": source,
                "window_seconds": WINDOW_SECONDS,
                **(explanation or {}),
            }
        )

        # Store the window/event time (not persistence time) as detected_at,
        # bucketed to the minute so the uq_anomalies_type_atm_detected ON
        # CONFLICT constraint fires for concurrent same-minute duplicates
        # instead of being unique-by-construction.
        base = window_start or datetime.now(timezone.utc)
        detected_at = base.replace(second=0, microsecond=0)

        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO anomalies
                    (detected_at, anomaly_type, atm_id, model_confidence_score,
                     severity, title, explanation, recommended_action, sources_involved,
                     correlation_id, is_active, is_starred)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, 0)
                -- uq_anomalies_type_atm_detected (migration 002) backs the _is_active
                -- check above; ignore the race loser instead of failing the batch
                ON CONFLICT (anomaly_type, atm_id, detected_at) DO NOTHING
                """,
                (
                    detected_at,
                    anomaly_type,
                    atm_id,
                    confidence,
                    severity,
                    title,
                    exp_json,
                    action,
                    json.dumps(sources),
                    correlation_id,
                ),
            )
        log.info(
            "Saved anomaly %s (atm=%s, confidence=%.2f, source=%s)",
            anomaly_type,
            atm_id,
            confidence,
            source,
        )

        self._last_saved_anomalies.append(
            {
                "anomaly_type": anomaly_type,
                "atm_id": atm_id,
                "model_confidence_score": confidence,
                "severity": severity,
                "title": title,
                "explanation": json.loads(exp_json)
                if isinstance(exp_json, str)
                else exp_json,
                "recommended_action": action,
                "sources_involved": sources,
                "correlation_id": correlation_id,
                "source": source,
                "detected_at": window_start.isoformat()
                if window_start
                else datetime.now(timezone.utc).isoformat(),
            }
        )

        hour_bucket = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        increment_anomaly_counter(anomaly_type, hour_bucket)

    def _detect_heuristic(
        self,
        rows: list[dict],
        window_start: datetime | None,
        window_end: datetime | None,
    ) -> list[dict]:
        """Multi-signal correlation heuristic detection (A1–A7).

        This is the PRIMARY detection layer. It detects real signal patterns
        WITHOUT relying on _anomaly_tag from the generator.

        Returns:
            List of anomaly dicts from detect_anomalies_from_window().
        """
        if not rows:
            return []

        try:
            return detect_anomalies_from_window(rows, window_start, window_end)
        except Exception as e:
            log.error("Heuristic detection failed: %s", e)
            return []

    def _run_ml_ensemble(
        self,
        atm_groups: dict[str | None, list[dict]],
        in_warmup: bool,
        window_start: datetime | None = None,
    ) -> tuple[int, set[tuple[str, str | None]]]:
        """Layer 1 inference: per-entity XGBoost + Isolation Forest ensemble.

        Runs per-ATM/pod so multiple anomalies can be detected in one cycle.
        Windows at or below the calibrated IF score threshold are classified by
        XGBoost; a NORMAL prediction below that threshold becomes UNKNOWN.

        Returns (saved_count, {(anomaly_type, entity_id)}).
        """
        # Reset per-cycle so stale features/labels from a previous cycle are
        # never validated by the SageMaker cross-check (ML-16). Always set
        # before any early return so the attribute exists for the cross-check.
        self._sm_last_features = None
        self._sm_last_label = None
        ml_ensemble_detections: set[tuple[str, str | None]] = set()
        if not self._loaded:
            return 0, ml_ensemble_detections

        saved = 0
        for entity_id, entity_rows in atm_groups.items():
            if len(entity_rows) < 3:
                continue

            try:
                features = extract_features(entity_rows).reshape(1, -1)
                if not np.all(np.isfinite(features)):
                    raise ValueError("non-finite features")
                if self._scaler is not None:
                    features_scaled = self._scaler.transform(features)
                else:
                    features_scaled = features
                if not np.all(np.isfinite(features_scaled)):
                    raise ValueError("non-finite scaled features")
                if self._if_feature_indices is not None:
                    features_if = features_scaled[:, self._if_feature_indices]
                else:
                    features_if = features_scaled

                if_score = float(self._iso.score_samples(features_if)[0])
                if if_score > self._if_unknown_threshold:
                    continue

                proba = self._clf.predict_proba(features)[0]
                pred_idx = int(np.argmax(proba))
                confidence = float(proba[pred_idx])
                label = self._le.inverse_transform([pred_idx])[0]
                # Retain the last entity's scaled features + local label so the
                # SageMaker cross-check validates the same per-entity scaled
                # vector the local model scores (ML-16), not global_features.
                self._sm_last_features = features_scaled
                self._sm_last_label = label
            except Exception as e:
                # One entity's inference failure (corrupt row, model error)
                # must not abort the whole detection cycle.
                log.warning(
                    "ML[%s]: inference failed, entity skipped: %s", entity_id, e
                )
                continue
            log.info(
                "ML[%s]: IF score=%.3f, XGB=%s (conf=%.2f)",
                entity_id,
                if_score,
                label,
                confidence,
            )

            if label != "NORMAL" and confidence >= CONFIDENCE_THRESHOLD:
                if not self._is_active(label, entity_id):
                    self._save_anomaly(
                        anomaly_type=label,
                        atm_id=entity_id,
                        confidence=confidence,
                        source="ML_ENSEMBLE",
                        explanation={"if_score": if_score},
                        window_start=window_start,
                    )
                    saved += 1
                    ml_ensemble_detections.add((label, entity_id))
                    log.info(
                        "ML Ensemble detected: %s (atm=%s, conf=%.2f)",
                        label,
                        entity_id,
                        confidence,
                    )

            elif not in_warmup and label == "NORMAL":
                unknown_confidence = (
                    min(abs(if_score) / abs(self._if_unknown_threshold), 1.0)
                    if self._if_unknown_threshold != 0
                    else 0.5
                )
                if not self._is_active("UNKNOWN", entity_id):
                    self._save_anomaly(
                        anomaly_type="UNKNOWN",
                        atm_id=entity_id,
                        confidence=round(unknown_confidence, 3),
                        source="ML_ENSEMBLE",
                        explanation={
                            "if_score": if_score,
                            "xgb_predicted": "NORMAL",
                            "xgb_confidence": confidence,
                        },
                        window_start=window_start,
                    )
                    saved += 1
                    ml_ensemble_detections.add(("UNKNOWN", entity_id))
                    log.warning(
                        "ML Ensemble detected: UNKNOWN (atm=%s, if_score=%.3f)",
                        entity_id,
                        if_score,
                    )

        log.info(
            "ML: %d entity groups classified, %d anomalies saved",
            len(atm_groups),
            saved,
        )
        return saved, ml_ensemble_detections

    def _run_zscore_layer(
        self,
        global_features: np.ndarray,
        in_warmup: bool,
        window_start: datetime | None = None,
    ) -> int:
        """Layer 2 inference: rolling Z-score novelty detection (always runs).

        Detects UNKNOWN via >3σ deviation from the rolling median. The Z-score
        is a global detector, so it cannot identify the culprit entity and
        attributes to None. Returns the number of anomalies saved.
        """
        # NOTE: Z-score is a global detector — it can't identify the culprit entity.
        # Using the most frequent ATM is misleading, so we attribute to None.
        # The ML ensemble (per-entity) is responsible for correct attribution.
        if not self._baseline.ready:
            return 0

        z_scores = self._baseline.compute_z_scores(
            global_features.flatten(), scaler=self._scaler
        )
        max_z = float(np.max(np.abs(z_scores)))
        n_deviating = int(np.sum(np.abs(z_scores) > ZSCORE_THRESHOLD))
        if in_warmup or max_z <= ZSCORE_THRESHOLD:
            return 0

        base_confidence = min(max_z / 5.0, 1.0)
        attributed_atm = None  # Z-score is global — can't identify the culprit entity
        if self._is_active("UNKNOWN", attributed_atm):
            return 0

        self._save_anomaly(
            anomaly_type="UNKNOWN",
            atm_id=attributed_atm,
            confidence=round(base_confidence, 3),
            source="ZSCORE",
            explanation={
                "max_z_score": round(max_z, 3),
                "n_features_deviating": n_deviating,
                "z_threshold": ZSCORE_THRESHOLD,
                "zscore_window": len(self._baseline._history),
            },
            window_start=window_start,
        )
        log.warning(
            "Z-score detected: UNKNOWN (max_z=%.2f, n_deviating=%d, atm=%s)",
            max_z,
            n_deviating,
            attributed_atm,
        )
        return 1

    def _save_heuristic_anomalies(
        self,
        heur_anomalies: list[dict],
        ml_ensemble_detections: set[tuple[str, str | None]],
        window_start: datetime | None = None,
    ) -> int:
        """Layer 3 persistence: save heuristic detections not already caught.

        Skips any (anomaly_type, atm_id) the ML ensemble already caught this
        cycle, and any already-active incident. Returns anomalies saved.
        """
        saved = 0
        for a in heur_anomalies:
            atype = a.get("anomaly_type")
            a_atm = a.get("atm_id")
            if not atype:
                continue
            if (atype, a_atm) in ml_ensemble_detections:
                continue
            if self._is_active(atype, a_atm):
                continue
            self._save_anomaly(
                anomaly_type=atype,
                atm_id=a_atm,
                confidence=0.95 if atype in {"A1", "A2"} else 0.85,
                source="HEURISTIC",
                explanation=json.loads(a.get("explanation", "{}"))
                if isinstance(a.get("explanation"), str)
                else (a.get("explanation") or {}),
                sources_involved=a.get("sources_involved"),
                recommended_action=a.get("recommended_action"),
                correlation_id=a.get("correlation_id"),
                window_start=window_start,
            )
            saved += 1
            log.info("Heuristic detected: %s (atm=%s)", atype, a_atm)
        return saved

    def _log_inference_cycle(
        self,
        rows: list[dict],
        ml_ensemble_detections: set[tuple[str, str | None]],
        heur_anomalies: list[dict],
        saved: int,
    ) -> None:
        """Log the inference cycle to MLflow. Never blocks detection."""
        try:
            if not self._mlflow_available:
                return
            with mlflow.start_run(
                run_name=f"inference_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}",
                nested=True,
            ):
                mlflow.log_metric("rows_processed", len(rows))
                mlflow.log_param("window_seconds", WINDOW_SECONDS)
                mlflow.log_param("models_loaded", self._loaded)
                mlflow.log_metric("ml_ensemble_anomalies", len(ml_ensemble_detections))
                mlflow.log_metric("heuristic_anomalies", len(heur_anomalies))
                mlflow.log_metric("anomalies_saved", saved)
                crosscheck = getattr(self, "sm_crosscheck", None)
                if crosscheck and crosscheck.get("latency_ms") is not None:
                    mlflow.log_metric(
                        "sm_crosscheck_latency_ms", crosscheck["latency_ms"]
                    )
        except Exception as e:
            log.debug("MLflow logging skipped (not critical): %s", e)

    def detect_and_save(self) -> int:
        """Run full detection cycle across all layers.

        Detection order (priority):
          1. ML_ENSEMBLE: XGBoost + Isolation Forest — primary detector, only if models loaded
             - Runs per-ATM/pod so it can detect multiple anomalies in one cycle
             - Detects: A1–7 (trained) + UNKNOWN (via IF anomaly score threshold)
          2. ZSCORE: Rolling Z-score — always runs (independent of models)
             - Detects: UNKNOWN via >3σ deviation from rolling median
          3. HEURISTIC: Multi-signal correlation (A1–A7) — final fallback, always runs
             - Detects: A1–7 via deterministic signal patterns

        Returns:
            Total number of anomalies saved this cycle.
        """
        self._last_saved_anomalies = []
        self.sm_crosscheck = None
        self._warmup_cycles += 1
        self._maybe_reload_models()
        rows, window_start, window_end = self._query_window()
        if len(rows) < 5:
            log.debug("Not enough data in window (%d rows) — skipping.", len(rows))
            return 0
        used_fallback = self._last_window_used_fallback

        in_warmup = self._warmup_cycles <= WARMUP_SKIP_CYCLES
        if in_warmup:
            log.info(
                "Warmup cycle %d/%d — skipping UNKNOWN savings (typed anomalies still active).",
                self._warmup_cycles,
                WARMUP_SKIP_CYCLES,
            )

        # Group rows by atm_id for per-ATM classification and ZSCORE attribution
        atm_groups: dict[str | None, list[dict]] = {}
        for r in rows:
            key = r.get("atm_id")
            atm_groups.setdefault(key, []).append(r)

        # A fallback window is much wider than the window the models were
        # trained on. Running the 600s model (or its z-score baseline) on 3600s
        # aggregates reintroduces the train/serve skew, so only the heuristic
        # layer runs when the fallback fires.
        saved = 0
        ml_ensemble_detections: set[tuple[str, str | None]] = set()
        if used_fallback:
            log.warning(
                "Only %d rows in %ds window — using %ds fallback; skipping ML "
                "ensemble and z-score layers for this cycle",
                len(rows),
                WINDOW_SECONDS,
                FALLBACK_WINDOW_SECONDS,
            )
        else:
            # Also extract global features for Z-score baseline (all data combined)
            global_features = extract_features(rows).reshape(1, -1)
            global_features_finite = bool(np.all(np.isfinite(global_features)))
            if not global_features_finite:
                log.error(
                    "Non-finite global feature vector — skipping SageMaker, z-score "
                    "and baseline update for this cycle"
                )

            # Layer 1: ML_ENSEMBLE DETECTION (Primary — XGBoost + IF ensemble)
            # Runs regardless: each entity is validated independently.
            saved, ml_ensemble_detections = self._run_ml_ensemble(
                atm_groups, in_warmup, window_start
            )

        if not used_fallback and global_features_finite:
            # SageMaker cross-check: invoke the SageMaker endpoint for
            # verification alongside local inference. Runs if
            # SAGEMAKER_ENDPOINT_NAME is configured. Sends the same per-entity
            # scaled vector the local model scores (ML-16) instead of the
            # aggregated, unscaled global_features, parses the response and
            # compares it to the local label rather than discarding it.
            sm_features = self._sm_last_features
            sm_result = (
                self._sagemaker_predict(sm_features)
                if sm_features is not None
                else None
            )
            if sm_result is not None:
                raw = sm_result.get("raw_prediction", "").strip()
                local = getattr(self, "_sm_last_label", None)
                matched = local is not None and raw == str(local)
                log.info(
                    "SageMaker cross-check: %s | local=%s matched=%s | "
                    "rows=%d, local detections=%d",
                    raw,
                    local,
                    matched,
                    len(rows),
                    len(ml_ensemble_detections),
                )
                if not matched:
                    endpoint = (
                        self.sm_crosscheck.get("endpoint")
                        if isinstance(self.sm_crosscheck, dict)
                        else None
                    )
                    log.warning(
                        "SageMaker cross-check mismatch: endpoint=%s raw=%s local=%s",
                        endpoint,
                        raw,
                        local,
                    )

            # Layer 2: ZSCORE DETECTION (Novel patterns — always runs)
            saved += self._run_zscore_layer(global_features, in_warmup, window_start)

            # Update the baseline only after scoring: the current window must
            # not be part of its own reference history, or sustained anomalies
            # normalize.
            self._baseline.update(global_features.flatten())

        # Layer 3: HEURISTIC DETECTION (Final fallback — deterministic)
        heur_anomalies = self._detect_heuristic(rows, window_start, window_end)
        saved += self._save_heuristic_anomalies(
            heur_anomalies, ml_ensemble_detections, window_start
        )

        self._log_inference_cycle(rows, ml_ensemble_detections, heur_anomalies, saved)

        log.info(
            "Inference cycle complete: %d rows, %d anomalies saved", len(rows), saved
        )
        return saved

    def _get_recent_anomalies(self, n: int) -> list[dict]:
        """Return the last N anomalies saved during the most recent detection cycle.

        Used by kafka-consumer to publish newly detected anomalies to Redis Pub/Sub
        for real-time dashboard streaming. The list is cleared at the start of each
        detect_and_save() cycle.

        Args:
            n: Maximum number of anomalies to return.

        Returns:
            List of anomaly dicts containing: anomaly_type, atm_id, severity, title,
            confidence, source, explanation, recommended_action, sources_involved.
        """
        return self._last_saved_anomalies[-n:] if n > 0 else []


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    detector = MLAnomalyDetector()
    n = detector.detect_and_save()
    print(f"Saved {n} anomaly/anomalies.")
