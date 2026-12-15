"""Training pipeline for the ML anomaly detector.

Steps:
    1. Query v_unified_analysis from PostgreSQL, cut into ML_WINDOW_SECONDS
       windows at an ML_STEP_SECONDS step (default 600s/300s, 50% overlap; the temporal train/holdout
       boundary is de-conflicted so no row appears in both splits)
    2. Extract features and labels per window
    3. Train XGBoost on all labelled windows (normal + anomaly types) with class balancing
    4. Select top-K features from XGBoost feature importance for Isolation Forest
    5. Grid-search IF hyperparameters on held-out validation split
    6. Train Isolation Forest on normal windows only (selected features)
    7. Calibrate UNKNOWN anomaly threshold via F1 score maximization
    8. Log parameters, metrics, and model artifacts to MLflow
    9. Save models to ml/artifacts/

Usage:
    python -m backend.src.anomaly_detection.ml.train
"""

from __future__ import annotations

import fcntl
import json
import os
import logging
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import xgboost as xgb
import mlflow
import mlflow.sklearn
import mlflow.xgboost
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.model_selection import cross_val_score
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from collections import Counter

from backend.src.database.connection import get_cursor
from backend.src.anomaly_detection.ml.feature_engineering import (
    extract_features,
    extract_label,
    FEATURE_NAMES,
    FEATURE_COUNT,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

ARTIFACT_DIR = Path(
    os.getenv("MODEL_ARTIFACT_DIR") or Path(__file__).parent / "artifacts"
)
TRAINING_DATA = Path(os.getenv("TRAINING_DATA_PATH", "/app/data/training_data.json"))
# Window/step come from the same config inference uses (window_config.py).
from backend.src.anomaly_detection.ml.window_config import (  # noqa: E402
    METADATA_FILENAME,
    STEP_SECONDS,
    WINDOW_SECONDS,
)

XGB_N_ESTIMATORS = 100
# Fallback XGB confidence threshold when no honest temporal holdout exists
# to calibrate one (ML-20); inference uses this default for old artifacts.
DEFAULT_CONFIDENCE_THRESHOLD = 0.70
MLFLOW_EXPERIMENT = "atm-anomaly-detection"
USE_OFFLINE_DATA = os.getenv("USE_OFFLINE_DATA", "false").lower() == "true"
XGB_MODEL_NAME = "atm-xgb-classifier"
IF_MODEL_NAME = "atm-isolation-forest"
MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
IF_FEATURE_SELECTION_K = 20


def load_offline_dataset(path: Path | None = None) -> list[dict]:
    """Load a pre-generated training dataset from disk."""
    data_path = path or TRAINING_DATA
    if not data_path.exists():
        log.warning("Offline training dataset not found at %s — skipping", data_path)
        return []
    with open(data_path) as f:
        rows = [
            {
                "timestamp": datetime.fromisoformat(
                    r["timestamp"].replace("Z", "+00:00")
                ),
                **{k: v for k, v in r.items() if k != "timestamp"},
            }
            for r in json.load(f)
        ]
    log.info("Loaded %d offline training rows from %s", len(rows), data_path)
    return rows


def _grid_search_if(
    X_normal_tr: np.ndarray,
    X_normal_val: np.ndarray,
    X_anomaly_val: np.ndarray,
) -> dict:
    """Sequential 1D grid search for Isolation Forest hyperparameters.

    Evaluates by AUC-ROC of score_samples() on a combined validation set
    (normal + anomalous windows). Contamination is not swept because it does
    not affect score_samples(); the inference gate uses the calibrated
    score_samples() threshold instead of IsolationForest.predict().

    Args:
        X_normal_tr: Scaled normal windows for training.
        X_normal_val: Scaled normal windows for validation.
        X_anomaly_val: Scaled anomalous windows for validation (can be empty).

    Returns:
        Dict of best hyperparameters.
    """
    y_val = np.array([0] * len(X_normal_val) + [1] * len(X_anomaly_val))
    X_val = (
        np.vstack([X_normal_val, X_anomaly_val])
        if len(X_anomaly_val) > 0
        else X_normal_val
    )
    if len(y_val) == 0:
        log.warning("No validation data for grid search — using default params")
        return {}
    if len(np.unique(y_val)) < 2:
        log.warning(
            "Only one class in validation data (need both normal + anomaly) — using default params"
        )
        return {}

    best_params: dict = {}
    best_auc = -1.0
    param_sweeps = [
        ("max_features", [0.1, 0.3, 0.5, 0.7, 1.0]),
        ("max_samples", ["auto", 0.3, 0.5, 0.7]),
    ]

    fixed = {"n_estimators": 200, "random_state": 42, "n_jobs": -1, "bootstrap": True}

    for param_name, values in param_sweeps:
        best_param_val = None
        best_param_auc = -1.0
        for val in values:
            params = {**fixed, **best_params, param_name: val}
            try:
                iso = IsolationForest(**params)
                iso.fit(X_normal_tr)
                scores = iso.score_samples(X_val)
                auc = roc_auc_score(y_val, -scores)
            except Exception:
                continue
            log.info("  IF grid %s=%s → AUC-ROC=%.4f", param_name, val, auc)
            mlflow.log_metric(f"if_grid_{param_name}_{val}", auc, step=1)
            if auc > best_param_auc:
                best_param_auc = auc
                best_param_val = val
        if best_param_val is not None:
            best_params[param_name] = best_param_val
            if best_param_auc > best_auc:
                best_auc = best_param_auc
            log.info(
                "  Best %s=%s (AUC=%.4f)", param_name, best_param_val, best_param_auc
            )

    log.info("Grid search complete: best params=%s (AUC=%.4f)", best_params, best_auc)
    mlflow.log_metric("if_grid_best_auc", best_auc)
    for k, v in best_params.items():
        mlflow.log_param(f"if_best_{k}", v)
    return best_params


def _calibrate_unknown_threshold(
    scores: np.ndarray,
    y_true: np.ndarray,
) -> float:
    """Find IF score threshold maximising F1 for anomaly detection.

    Sweeps 200 thresholds across the score range, computes precision/recall/
    F1 at each point, and returns the threshold with the highest F1.
    Anomalous windows have y_true=1 and produce more negative IF scores.
    """
    thresholds = np.linspace(scores.min(), scores.max(), 200)
    best_f1 = -1.0
    best_threshold = -0.75

    for thresh in thresholds:
        y_pred = (scores < thresh).astype(int)
        tp = int(np.sum((y_pred == 1) & (y_true == 1)))
        fp = int(np.sum((y_pred == 1) & (y_true == 0)))
        fn = int(np.sum((y_pred == 0) & (y_true == 1)))
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall) > 0
            else 0.0
        )
        if f1 > best_f1:
            best_f1 = f1
            best_threshold = float(thresh)

    log.info(
        "Threshold calibration: best_threshold=%.4f (F1=%.4f)", best_threshold, best_f1
    )
    mlflow.log_metric("if_best_f1", best_f1)
    mlflow.log_metric("if_unknown_threshold", best_threshold)
    return best_threshold


def _calibrate_confidence_threshold(
    probas: np.ndarray,
    y_true: np.ndarray,
    normal_idx: int,
) -> float:
    """Pick the XGB confidence threshold maximising F1 on a temporal holdout.

    Mirrors the inference rule in ``ml_detector._run_ml_ensemble``: a window
    is predicted anomalous iff its argmax class is not NORMAL and the max
    probability reaches the threshold. Sweeps 0.05..0.95; ties resolve to
    the LOWEST threshold (strict improvement only — the first, least
    extreme threshold wins). Falls back to
    ``DEFAULT_CONFIDENCE_THRESHOLD`` when the holdout has no probas, only
    one of normal/anomaly, or no threshold achieves F1 > 0 (degenerate
    holdout: no threshold is invented from data with no signal).
    Class-balanced sample weights inflate rare-class probabilities, which is
    exactly why a fixed 0.70 is uncalibrated (ML-20).
    """
    probas = np.asarray(probas, dtype=np.float64)
    y_true = np.asarray(y_true)
    if probas.size == 0 or probas.ndim != 2 or len(y_true) != len(probas):
        return DEFAULT_CONFIDENCE_THRESHOLD
    y_anomaly = (y_true != normal_idx).astype(int)
    if len(np.unique(y_anomaly)) < 2:
        return DEFAULT_CONFIDENCE_THRESHOLD
    pred_idx = np.argmax(probas, axis=1)
    confidence = probas[np.arange(len(probas)), pred_idx]
    is_anomaly_pred_class = pred_idx != normal_idx

    best_f1 = -1.0
    best_threshold = DEFAULT_CONFIDENCE_THRESHOLD
    for thresh in np.linspace(0.05, 0.95, 91):
        y_pred = (is_anomaly_pred_class & (confidence >= thresh)).astype(int)
        _precision, _recall, f1 = _binary_detection_metrics(y_anomaly, y_pred)
        if f1 > best_f1:
            best_f1 = f1
            best_threshold = float(thresh)
    if best_f1 == 0.0:
        return DEFAULT_CONFIDENCE_THRESHOLD
    log.info(
        "XGB confidence calibration: best_threshold=%.2f (holdout F1=%.4f)",
        best_threshold,
        best_f1,
    )
    return best_threshold


def _temporal_split(
    times: list[datetime], train_frac: float = 0.8
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean masks for the chronological train/holdout split.

    Windows span WINDOW_SECONDS at a STEP_SECONDS stride, so consecutive
    windows overlap 50%. A train window whose end crosses the cutoff would
    share rows with holdout windows, inflating the temporal metrics — such
    straddling windows are excluded from BOTH masks so no row appears in
    train and holdout.
    """
    if not times:
        return np.zeros(0, dtype=bool), np.zeros(0, dtype=bool)
    epoch = np.array([t.timestamp() for t in times])
    cutoff = np.quantile(epoch, train_frac)
    train_mask = epoch + WINDOW_SECONDS <= cutoff
    test_mask = epoch >= cutoff
    return train_mask, test_mask


def _time_ordered_train_data(
    X: np.ndarray,
    y: np.ndarray,
    train_times: list[datetime],
) -> tuple[np.ndarray, np.ndarray, list[datetime]]:
    """Return train windows in wall-clock order for time-series CV."""
    order = np.argsort([t.timestamp() for t in train_times], kind="stable")
    return X[order], y[order], [train_times[i] for i in order]


def _time_series_folds(
    times: list[datetime],
    n_splits: int,
    window_seconds: int = WINDOW_SECONDS,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window folds that purge every training window overlapping test.

    TimeSeriesSplit's ``gap`` counts samples, but the training data pools
    windows across ATMs. Purge by wall-clock end time instead so no row is
    shared across a fold boundary.
    """
    n = len(times)
    if n_splits < 2 or n < n_splits + 1:
        return []
    test_size = n // (n_splits + 1)
    if test_size < 1:
        return []
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for i in range(n_splits):
        test_start = n - (n_splits - i) * test_size
        test_end = test_start + test_size
        if test_start <= 0:
            continue
        cutoff = times[test_start].timestamp()
        train_idx = np.array(
            [
                j
                for j in range(test_start)
                if times[j].timestamp() + window_seconds <= cutoff
            ],
            dtype=int,
        )
        if len(train_idx) >= 2:
            folds.append((train_idx, np.arange(test_start, test_end, dtype=int)))
    return folds


def _binary_detection_metrics(
    y_true: np.ndarray, y_pred: np.ndarray
) -> tuple[float, float, float]:
    """Precision, recall and F1 for an anomaly/not-anomaly prediction."""
    return (
        float(precision_score(y_true, y_pred, zero_division=0)),
        float(recall_score(y_true, y_pred, zero_division=0)),
        float(f1_score(y_true, y_pred, zero_division=0)),
    )


def _build_windows(
    all_rows: list[dict],
) -> tuple[np.ndarray, list[str | None], list[datetime]]:
    """Group rows by ATM, cut configured windows, extract features/labels."""
    window_delta = timedelta(seconds=WINDOW_SECONDS)
    step_delta = timedelta(seconds=STEP_SECONDS)

    atm_groups: dict[str | None, list[dict]] = {}
    for r in all_rows:
        key = r.get("atm_id")
        atm_groups.setdefault(key, []).append(r)

    X_list: list[np.ndarray] = []
    labels: list[str | None] = []
    times: list[datetime] = []

    for _, entity_rows in atm_groups.items():
        if len(entity_rows) < 5:
            continue
        entity_rows.sort(key=lambda r: r["timestamp"])
        e_start = entity_rows[0]["timestamp"]
        e_end = entity_rows[-1]["timestamp"]
        t = e_start
        while t + window_delta <= e_end + timedelta(seconds=1):
            window_rows = [
                r for r in entity_rows if t <= r["timestamp"] < t + window_delta
            ]
            if len(window_rows) >= 5:
                feats = extract_features(window_rows)
                if len(feats) == FEATURE_COUNT:
                    X_list.append(feats)
                    labels.append(extract_label(window_rows))
                    times.append(t)
            t += step_delta

    if not X_list:
        return np.empty((0, FEATURE_COUNT)), [], []
    return np.stack(X_list), labels, times


def _temp_path(final_path: Path) -> Path:
    """Create a unique sibling temp path so concurrent trainers cannot collide."""
    fd, name = tempfile.mkstemp(
        prefix=final_path.name + ".", suffix=".tmp", dir=final_path.parent
    )
    os.close(fd)
    return Path(name)


def _atomic_dump_models(models: list[tuple[object, Path]]) -> None:
    """Dump models to temp files, then os.replace each into place.

    os.replace is atomic per file; dumping all temps first and replacing them
    back-to-back shrinks the window in which a consumer loading artifacts on
    its own schedule could observe a torn mix of old and new models.
    """
    written: list[tuple[Path, Path]] = []
    try:
        for obj, final_path in models:
            tmp_path = _temp_path(final_path)
            written.append((tmp_path, final_path))
            joblib.dump(obj, tmp_path)
        for tmp_path, final_path in written:
            os.replace(tmp_path, final_path)
    finally:
        for tmp_path, _ in written:
            tmp_path.unlink(missing_ok=True)


def _atomic_write_json(path: Path, data) -> None:
    """Write JSON to a temp file, then os.replace it into place atomically."""
    tmp_path = _temp_path(path)
    try:
        with open(tmp_path, "w") as f:
            json.dump(data, f)
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _resolve_git_sha() -> str:
    """Resolve the commit SHA for MLflow tagging, or 'unknown'."""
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
    return git_sha


def _load_training_rows() -> list[dict]:
    """Load training rows from the offline dataset or the live DB view."""

    def _query_live() -> list[dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=360)
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT timestamp, source, atm_id, metric_name, metric_value,
                       event_type, severity, raw_payload
                FROM v_unified_analysis
                WHERE timestamp >= %s
                ORDER BY timestamp ASC
                """,
                (cutoff,),
            )
            return [dict(r) for r in cur.fetchall()]

    if USE_OFFLINE_DATA:
        all_rows = load_offline_dataset()
        if all_rows:
            log.info("Using %d offline rows for training", len(all_rows))
            return all_rows
        all_rows = _query_live()
        log.info("Fell back to %d live rows from DB", len(all_rows))
        return all_rows

    all_rows = _query_live()
    log.info("Loaded %d live rows from DB", len(all_rows))
    return all_rows


def _log_label_distribution(X_all: np.ndarray, labels: list[str | None]) -> None:
    """Print the window count and per-label distribution."""
    label_counts = {str(lb): labels.count(lb) for lb in set(labels) if lb is not None}
    label_counts["NORMAL"] = labels.count(None)
    print(
        f"Loaded {len(X_all)} windows ({WINDOW_SECONDS}s @ {STEP_SECONDS}s step, 50% overlap). "
        f"Label distribution: {label_counts}"
    )


def _split_normal_anomaly(
    X_all: np.ndarray, labels: list[str | None]
) -> tuple[np.ndarray, np.ndarray]:
    """Split windows into normal (label None) and labelled anomaly subsets."""
    normal_mask = np.array([lb is None for lb in labels])
    return X_all[normal_mask], X_all[~normal_mask]


def _has_enough_normal_windows(n_normal: int) -> bool:
    """Warn on a thin normal-window set; return False when there are none."""
    if n_normal < 10:
        log.warning(
            "Very few normal windows (%d) — training may be unreliable. "
            "Normal windows should accumulate after ~15 min of generator running. "
            "Consider re-running training after more normal data is generated.",
            n_normal,
        )
        if n_normal == 0:
            log.error(
                "No normal windows available. Isolation Forest requires at least some normal samples."
            )
            return False
    return True


def _encode_labels(
    labels: list[str | None],
) -> tuple[LabelEncoder, np.ndarray, np.ndarray, list[str]]:
    """Encode string labels and build class-balanced sample weights."""
    label_strings = [lb if lb is not None else "NORMAL" for lb in labels]
    le = LabelEncoder()
    y = le.fit_transform(label_strings)

    class_counts = Counter(label_strings)
    normal_count = class_counts.get("NORMAL", 1)
    sample_weights = np.array(
        [normal_count / max(class_counts.get(lb, 1), 1) for lb in label_strings]
    )
    return le, y, sample_weights, label_strings


def _train_and_evaluate_xgb(
    X_all: np.ndarray,
    y: np.ndarray,
    sample_weights: np.ndarray,
    times: list[datetime],
    label_strings: list[str],
    le: LabelEncoder,
) -> tuple[
    xgb.XGBClassifier,
    float,
    float,
    float | None,
    float | None,
    float,
    np.ndarray | None,
]:
    """Fit XGBoost on the train split, evaluate, then refit on all windows.

    Returns (clf, cv_mean, cv_std, macro_f1, temporal_f1,
    confidence_threshold, train_feature_importances). The returned clf is
    the champion refit on all windows; the threshold is calibrated on the
    temporal holdout with the train-split model (ML-20), and the importances
    are captured from that same train-split model before the refit so IF
    feature selection never sees holdout labels (ML-22). When a class
    exists only in the holdout the train-split fit is impossible, so the
    importances are None (selection falls back to all features) rather
    than leaking holdout labels through an all-windows fit.
    """
    print(f"Training XGBoost classifier on {len(X_all)} windows (class-balanced)...")
    clf = xgb.XGBClassifier(
        n_estimators=XGB_N_ESTIMATORS,
        max_depth=6,
        learning_rate=0.1,
        subsample=0.8,
        colsample_bytree=0.8,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=-1,
    )
    # Fit on the train portion first so CV and the temporal holdout are
    # both honest; the shipped champion is refit on all data below.
    train_mask, test_mask = _temporal_split(times)
    n_straddling = int(np.sum(~(train_mask | test_mask)))
    if n_straddling:
        log.info(
            "Temporal split: %d windows straddle the train/holdout cutoff "
            "and are excluded from both splits",
            n_straddling,
        )
    X_tr, y_tr = X_all[train_mask], y[train_mask]
    w_tr = sample_weights[train_mask]
    missing_from_train = set(np.unique(y)) - set(np.unique(y_tr))
    importances_untrusted = bool(missing_from_train)
    if missing_from_train:
        log.warning(
            "Classes %s appear only in the temporal holdout; fitting on all "
            "windows and skipping temporal evaluation",
            sorted(int(c) for c in missing_from_train),
        )
        train_mask = np.ones(len(y), dtype=bool)
        test_mask = np.zeros(len(y), dtype=bool)
        X_tr, y_tr = X_all, y
        w_tr = sample_weights
    clf.fit(X_tr, y_tr, sample_weight=w_tr)
    # ML-22: capture train-split-only importances before the all-windows
    # refit below, so IF feature selection cannot leak holdout labels.
    # When the fallback above fit on all windows (a class was holdout-only),
    # those importances ARE holdout-tainted, so report None instead and let
    # selection fall back to all features downstream.
    train_feature_importances = (
        None
        if importances_untrusted
        else np.asarray(clf.feature_importances_, dtype=np.float64).copy()
    )

    macro_f1 = None
    train_class_counts = Counter(
        lb for lb, keep in zip(label_strings, train_mask) if keep
    )
    cv_n_splits = min(5, min(train_class_counts.values()))
    if cv_n_splits < 2:
        log.warning("Not enough samples per class for CV. Skipping cross-validation.")
        cv_scores = np.array([np.nan])
    else:
        # Windows overlap in time; purge every training window that ends
        # inside the test block so no row is shared across the fold boundary.
        ordered_times = [t for t, keep in zip(times, train_mask) if keep]
        X_ordered, y_ordered, ordered_times = _time_ordered_train_data(
            X_tr, y_tr, ordered_times
        )
        folds = _time_series_folds(ordered_times, cv_n_splits)
        if not folds:
            cv_scores = np.array([np.nan])
        else:
            try:
                cv_scores = cross_val_score(
                    clf,
                    X_ordered,
                    y_ordered,
                    cv=folds,
                    scoring="accuracy",
                    n_jobs=1,
                    error_score=np.nan,
                )
            except ValueError as exc:
                log.warning("Time-series CV failed entirely: %s", exc)
                cv_scores = np.array([np.nan])

    valid_cv = cv_scores[~np.isnan(cv_scores)]
    dropped = int(np.isnan(cv_scores).sum())
    if dropped:
        log.warning("Time-series CV: %d fold(s) failed or were degenerate", dropped)
    if not valid_cv.size:
        log.warning("Time-series CV produced no valid folds; reporting 0.0 accuracy")
    cv_mean = float(valid_cv.mean()) if valid_cv.size else 0.0
    cv_std = float(valid_cv.std()) if valid_cv.size else 0.0
    mlflow.log_metric("xgb_cv_accuracy_mean", cv_mean)
    mlflow.log_metric("xgb_cv_accuracy_std", cv_std)
    print(f"XGBoost time-series CV accuracy: {cv_mean:.3f} ± {cv_std:.3f}")

    # Temporal holdout: evaluate on the last 20% of wall-clock windows the
    # model never saw, then refit the champion on all data.
    temporal_f1 = None
    confidence_threshold = DEFAULT_CONFIDENCE_THRESHOLD
    if len(np.unique(y[test_mask])) > 0 and len(test_mask) > 0:
        y_pred_t = clf.predict(X_all[test_mask])
        # ML-20: calibrate the inference threshold on this same holdout,
        # with the train-split model, before the refit overwrites it.
        if "NORMAL" in le.classes_:
            confidence_threshold = _calibrate_confidence_threshold(
                clf.predict_proba(X_all[test_mask]),
                y[test_mask],
                normal_idx=int(np.where(le.classes_ == "NORMAL")[0][0]),
            )
        mlflow.log_metric("xgb_confidence_threshold", float(confidence_threshold))
        temporal_f1 = float(
            f1_score(
                y[test_mask],
                y_pred_t,
                average="macro",
                labels=range(len(le.classes_)),
                zero_division=0,
            )
        )
        temporal_bacc = float(balanced_accuracy_score(y[test_mask], y_pred_t))
        mlflow.log_metric("xgb_temporal_macro_f1", temporal_f1)
        mlflow.log_metric("xgb_temporal_balanced_accuracy", temporal_bacc)
        print(
            f"XGBoost temporal holdout macro-F1: {temporal_f1:.3f} "
            f"· balanced accuracy: {temporal_bacc:.3f}"
        )
        report_t = classification_report(
            y[test_mask],
            y_pred_t,
            labels=range(len(le.classes_)),
            target_names=le.classes_,
            output_dict=True,
            zero_division=0,
        )
        for cls, metrics in report_t.items():
            if isinstance(metrics, dict):
                for metric, val in metrics.items():
                    if not np.isnan(float(val)):
                        mlflow.log_metric(
                            f"xgb_temporal_{cls}_{metric}".replace(" ", "_"),
                            float(val),
                        )
        cm_t = confusion_matrix(
            y[test_mask], y_pred_t, labels=range(len(le.classes_))
        ).tolist()
        with open(ARTIFACT_DIR / "xgb_temporal_confusion_matrix.json", "w") as f:
            json.dump({"classes": le.classes_.tolist(), "matrix": cm_t}, f)
        with open(ARTIFACT_DIR / "xgb_confusion_matrix.json", "w") as f:
            json.dump({"classes": le.classes_.tolist(), "matrix": cm_t}, f)
        mlflow.log_artifact(str(ARTIFACT_DIR / "xgb_temporal_confusion_matrix.json"))
        mlflow.log_artifact(str(ARTIFACT_DIR / "xgb_confusion_matrix.json"))
        macro_f1 = temporal_f1

    # Refit champion on ALL windows — shipped model behavior unchanged.
    clf.fit(X_all, y, sample_weight=sample_weights)
    print("Refit XGBoost on all windows for the shipped champion model.")

    return (
        clf,
        cv_mean,
        cv_std,
        macro_f1,
        temporal_f1,
        float(confidence_threshold),
        train_feature_importances,
    )


def _select_if_features(
    clf_or_importances: xgb.XGBClassifier | np.ndarray | None,
) -> tuple[list[int], list[str]]:
    """Select top-K IF features from XGBoost importance and persist the indices.

    Accepts either a classifier or a raw importance vector; the training
    pipeline passes the train-split-only importances captured before the
    champion refit, so selection never sees holdout labels (ML-22).
    ``None`` (the holdout-only-class fallback, whose importances would be
    holdout-tainted) selects ALL features instead of leaking.

    Returns (if_feature_indices, if_feature_names).
    """
    if clf_or_importances is None:
        if_feature_indices = list(range(FEATURE_COUNT))
        if_feature_names = list(FEATURE_NAMES)
        _atomic_write_json(ARTIFACT_DIR / "if_feature_indices.json", if_feature_indices)
        mlflow.log_artifact(str(ARTIFACT_DIR / "if_feature_indices.json"))
        print(
            f"IF feature selection skipped (untrusted importances); using all {FEATURE_COUNT} features"
        )
        return if_feature_indices, if_feature_names
    importance = np.asarray(
        getattr(clf_or_importances, "feature_importances_", clf_or_importances),
        dtype=np.float64,
    )
    sorted_idx = np.argsort(importance)[::-1]
    nonzero = int(np.sum(importance > 0))
    k = min(max(IF_FEATURE_SELECTION_K, nonzero), FEATURE_COUNT)
    if_feature_indices = sorted(sorted_idx[:k].tolist())
    if_feature_names = [FEATURE_NAMES[i] for i in if_feature_indices]

    _atomic_write_json(ARTIFACT_DIR / "if_feature_indices.json", if_feature_indices)
    mlflow.log_artifact(str(ARTIFACT_DIR / "if_feature_indices.json"))

    print(f"Selected {len(if_feature_indices)} features for IF:")
    for name, idx in zip(if_feature_names, if_feature_indices):
        imp = float(importance[idx])
        print(f"  [{idx}] {name}: {imp:.4f}")
        mlflow.log_metric(f"if_selected_feature_{name}", imp)

    return if_feature_indices, if_feature_names


def _fit_and_calibrate_if(
    X_all: np.ndarray,
    labels: list[str | None],
    times: list[datetime],
    X_normal: np.ndarray,
    X_anomaly: np.ndarray,
    if_feature_indices: list[int],
) -> tuple[StandardScaler, IsolationForest, int, float, float]:
    """Scale features, fit the Isolation Forest, and calibrate the threshold.

    Returns (scaler, iso_forest, n_normal_fit, if_precision, unknown_threshold).
    The IF is fit on the earlier ~80% of normal windows only; the UNKNOWN
    threshold is calibrated on the held-out later ~20% plus all anomaly windows.
    """
    # Chronological fit/calibration split for honest threshold calibration:
    # the scaler and IF are fit on the earlier ~80% of normal windows only;
    # the UNKNOWN threshold and reported IF metrics use the held-out later
    # ~20% plus all anomaly windows.
    normal_times = [t for t, lb in zip(times, labels) if lb is None]
    if_fit_mask, if_calib_mask = _temporal_split(normal_times)
    if not if_fit_mask.any() or not if_calib_mask.any():
        log.warning(
            "Degenerate IF fit/calibration split — fitting and calibrating "
            "on all normal windows instead",
        )
        if_fit_mask = np.ones(len(normal_times), dtype=bool)
        if_calib_mask = if_fit_mask

    scaler = StandardScaler()
    scaler.fit(X_normal[if_fit_mask])
    X_normal_fit_if = scaler.transform(X_normal[if_fit_mask])[:, if_feature_indices]
    X_normal_calib_if = scaler.transform(X_normal[if_calib_mask])[:, if_feature_indices]
    X_anomaly_scaled_if = (
        scaler.transform(X_anomaly)[:, if_feature_indices]
        if len(X_anomaly) > 0
        else np.array([]).reshape(0, len(if_feature_indices))
    )

    # Grid search on a chronological slice of the fit subset, never on the
    # calibration/evaluation normals. Anomalies are likewise restricted to
    # the fit period (ML-22): tuning hyper-parameters against later
    # (calibration-period) anomalies would leak them into model selection.
    fit_times = [t for t, keep in zip(normal_times, if_fit_mask) if keep]
    grid_fit_mask, grid_val_mask = _temporal_split(fit_times, 0.75)
    X_grid_fit = X_normal_fit_if[grid_fit_mask]
    X_grid_val = X_normal_fit_if[grid_val_mask]
    anomaly_times = [t for t, lb in zip(times, labels) if lb is not None]
    if fit_times and len(anomaly_times) == len(X_anomaly_scaled_if):
        fit_cutoff = max(fit_times)
        grid_anomaly_mask = np.array(
            [t <= fit_cutoff for t in anomaly_times], dtype=bool
        )
        X_grid_anomaly = X_anomaly_scaled_if[grid_anomaly_mask]
    else:
        X_grid_anomaly = X_anomaly_scaled_if
    log.info(
        "IF grid search: %d train / %d val normal + %d anomaly windows",
        len(X_grid_fit),
        len(X_grid_val),
        len(X_grid_anomaly),
    )
    best_if_params = _grid_search_if(X_grid_fit, X_grid_val, X_grid_anomaly)

    log.info(
        "IF chronological split: %d fit / %d calibration normal windows",
        len(X_normal_fit_if),
        len(X_normal_calib_if),
    )

    # Train final IF on the fit subset with best params
    final_params = {
        "n_estimators": 200,
        "random_state": 42,
        "n_jobs": -1,
        "bootstrap": True,
        **best_if_params,
    }
    print(
        f"Training final Isolation Forest on {len(X_normal_fit_if)} normal windows..."
    )
    log.info("Final IF params: %s", final_params)
    iso_forest = IsolationForest(**final_params)
    iso_forest.fit(X_normal_fit_if)

    # Calibrate UNKNOWN anomaly threshold via F1 score maximization —
    # scored on held-out normal windows plus all anomaly windows, so
    # the threshold reflects out-of-sample IF scores.
    calib_X = (
        np.vstack([X_normal_calib_if, X_anomaly_scaled_if])
        if len(X_anomaly_scaled_if) > 0
        else X_normal_calib_if
    )
    y_calib = np.array([0] * len(X_normal_calib_if) + [1] * len(X_anomaly_scaled_if))
    calib_scores = iso_forest.score_samples(calib_X)
    unknown_threshold = _calibrate_unknown_threshold(calib_scores, y_calib)
    # Report IF quality at the same calibrated gate used for UNKNOWN, on the
    # held-out calibration normals plus all anomaly windows.
    eval_pred = (calib_scores <= unknown_threshold).astype(int)
    if_precision, if_recall, if_f1 = _binary_detection_metrics(y_calib, eval_pred)
    mlflow.log_metric("if_anomaly_precision", if_precision)
    mlflow.log_metric("if_anomaly_recall", if_recall)
    mlflow.log_metric("if_anomaly_f1", if_f1)
    print(
        f"Isolation Forest held-out precision: {if_precision:.3f} "
        f"· recall: {if_recall:.3f} · F1: {if_f1:.3f}"
    )
    if len(np.unique(y_calib)) > 1:
        pr_auc = float(average_precision_score(y_calib, -calib_scores))
        mlflow.log_metric("if_pr_auc", pr_auc)
        print(f"Isolation Forest PR-AUC: {pr_auc:.4f}")

    _atomic_write_json(
        ARTIFACT_DIR / "if_unknown_threshold.json", {"threshold": unknown_threshold}
    )
    mlflow.log_artifact(str(ARTIFACT_DIR / "if_unknown_threshold.json"))

    return scaler, iso_forest, len(X_normal_fit_if), if_precision, unknown_threshold


def _log_and_persist_models(
    clf: xgb.XGBClassifier,
    iso_forest: IsolationForest,
    le: LabelEncoder,
    scaler: StandardScaler,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> tuple[object, object]:
    """Log models to MLflow and atomically write all artifacts to disk.

    Returns (xgb_uri, if_uri) for model registration.

    log_model runs BEFORE additional metric logging to avoid UNIQUE
    constraint conflicts (MLflow v3.1.1 re-logs existing run metrics
    internally).
    """
    xgb_uri = mlflow.xgboost.log_model(clf, "xgb_classifier")
    if_uri = mlflow.sklearn.log_model(iso_forest, "isolation_forest")

    # Atomic artifact write: dump all four models to temp files first,
    # then replace them back-to-back so a consumer loading artifacts on
    # its own schedule never sees a torn mix of old and new models.
    # os.replace is the cross-process guarantee; the admin training lock
    # only serialises concurrent runs within the API process.
    _atomic_dump_models(
        [
            (clf, ARTIFACT_DIR / "xgb_classifier.joblib"),
            (le, ARTIFACT_DIR / "label_encoder.joblib"),
            (iso_forest, ARTIFACT_DIR / "isolation_forest.joblib"),
            (scaler, ARTIFACT_DIR / "scaler.joblib"),
        ]
    )
    mlflow.log_artifact(str(ARTIFACT_DIR / "xgb_classifier.joblib"))
    mlflow.log_artifact(str(ARTIFACT_DIR / "label_encoder.joblib"))
    mlflow.log_artifact(str(ARTIFACT_DIR / "isolation_forest.joblib"))
    mlflow.log_artifact(str(ARTIFACT_DIR / "scaler.joblib"))

    with open(ARTIFACT_DIR / "feature_names.json", "w") as f:
        json.dump(FEATURE_NAMES, f)
    mlflow.log_artifact(str(ARTIFACT_DIR / "feature_names.json"))

    # Stamp the window contract into the artifacts so a consumer can reject a
    # model trained on a different window instead of serving mismatched data.
    _atomic_write_json(
        ARTIFACT_DIR / METADATA_FILENAME,
        {
            "window_seconds": WINDOW_SECONDS,
            "step_seconds": STEP_SECONDS,
            "feature_count": FEATURE_COUNT,
            # ML-20: ml_detector consumes this instead of a hard-coded 0.70
            "confidence_threshold": float(confidence_threshold),
        },
    )
    mlflow.log_metric("xgb_confidence_threshold", float(confidence_threshold))
    mlflow.log_artifact(str(ARTIFACT_DIR / METADATA_FILENAME))

    feat_imp = pd.Series(clf.feature_importances_, index=FEATURE_NAMES).sort_values(
        ascending=False
    )
    print("Top 10 features by importance:")
    for feat, imp in feat_imp.head(10).items():
        print(f"  {feat}: {imp:.4f}")
        mlflow.log_metric(f"feat_importance_{feat}", float(imp))

    return xgb_uri, if_uri


def _register_champion_models(
    *,
    xgb_uri,
    if_uri,
    n_windows: int,
    n_normal_fit: int,
    if_precision: float,
    git_sha: str,
    cv_mean: float,
    cv_std: float,
    temporal_f1: float | None,
) -> None:
    """Register both models, tag the champion alias, and set descriptions."""
    xgb_reg = mlflow.register_model(
        xgb_uri.model_uri, XGB_MODEL_NAME, await_registration_for=30
    )
    if_reg = mlflow.register_model(
        if_uri.model_uri, IF_MODEL_NAME, await_registration_for=30
    )

    from mlflow.tracking import MlflowClient

    client = MlflowClient()

    def _champion_metric(model_name: str, metric: str) -> float | None:
        """Comparable metric of the current champion alias, or None when
        there is no champion / no recorded metric (ML-21)."""
        try:
            champ = client.get_model_version_by_alias(model_name, "champion")
            run = client.get_run(champ.run_id)
            val = run.data.metrics.get(metric)
            return float(val) if val is not None else None
        except Exception as exc:  # no alias yet, registry unavailable, ...
            log.info("No comparable champion metric for %s (%s)", model_name, exc)
            return None

    def _promote(model_name: str, version, new_val, metric: str) -> None:
        """Move the champion alias only when the new model is at least as
        good as the incumbent on the comparable metric (ML-21). A missing
        incumbent metric (first champion) always promotes."""
        champ_val = _champion_metric(model_name, metric)
        if new_val is not None and champ_val is not None and new_val <= champ_val:
            log.warning(
                "Keeping %s champion: new %s=%s does not beat incumbent %s",
                model_name,
                metric,
                new_val,
                champ_val,
            )
            return
        client.set_registered_model_alias(model_name, "champion", version=str(version))

    _promote(XGB_MODEL_NAME, xgb_reg.version, temporal_f1, "xgb_temporal_macro_f1")
    _promote(IF_MODEL_NAME, if_reg.version, if_precision, "if_anomaly_precision")

    temporal_txt = (
        f", temporal macro-F1={temporal_f1:.3f}" if temporal_f1 is not None else ""
    )
    description = (
        f"XGBoost classifier trained on {n_windows} samples, "
        f"{FEATURE_COUNT} features, "
        f"CV accuracy={cv_mean:.3f} +/- {cv_std:.3f}{temporal_txt}, git_sha={git_sha}"
    )
    client.update_model_version(
        XGB_MODEL_NAME, version=str(xgb_reg.version), description=description
    )

    if_description = (
        f"Isolation Forest trained on {n_normal_fit} normal windows, "
        f"precision={if_precision:.3f}, {FEATURE_COUNT} features, "
        f"gate=calibrated-score-threshold, git_sha={git_sha}"
    )
    client.update_model_version(
        IF_MODEL_NAME, version=str(if_reg.version), description=if_description
    )

    print(f"Registered XGBoost model: {XGB_MODEL_NAME} v{xgb_reg.version} (champion)")
    print(f"Registered Isolation Forest: {IF_MODEL_NAME} v{if_reg.version} (champion)")
    print(f"Training complete. Artifacts saved to {ARTIFACT_DIR}")


def _train_impl() -> None:
    """Run the full training pipeline (caller holds the training lock)."""
    ARTIFACT_DIR.mkdir(exist_ok=True)

    git_sha = _resolve_git_sha()

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment(MLFLOW_EXPERIMENT)
    with mlflow.start_run(run_name="isolation_forest_xgboost"):
        mlflow.set_tag("git_sha", git_sha)
        mlflow.log_params(
            {
                "window_seconds": WINDOW_SECONDS,
                "step_seconds": STEP_SECONDS,
                # 60s windows at a 30s step overlap 50%; only the
                # train/holdout boundary is de-conflicted (no shared rows).
                "overlapping": True,
                "xgb_n_estimators": XGB_N_ESTIMATORS,
                "n_features": FEATURE_COUNT,
                "use_offline_data": USE_OFFLINE_DATA,
                "if_feature_selection_k": IF_FEATURE_SELECTION_K,
                "random_state": 42,
            }
        )

        all_rows = _load_training_rows()
        if not all_rows:
            log.error("No training data found. Ensure the generator has been running.")
            return

        X_all, labels, times = _build_windows(all_rows)
        if X_all.shape[0] == 0:
            log.error(
                "No valid windows (need >=5 rows per window). Check feature engineering."
            )
            return

        _log_label_distribution(X_all, labels)

        X_normal, X_anomaly = _split_normal_anomaly(X_all, labels)
        if not _has_enough_normal_windows(len(X_normal)):
            return

        # XGBoost training and evaluation — runs first so we can use its
        # feature importance for IF feature selection.
        le, y, sample_weights, label_strings = _encode_labels(labels)
        (
            clf,
            cv_mean,
            cv_std,
            macro_f1,
            temporal_f1,
            confidence_threshold,
            train_importances,
        ) = _train_and_evaluate_xgb(X_all, y, sample_weights, times, label_strings, le)

        # ML-22: select IF features from the train-split model only — the
        # returned clf is refit on all windows including the holdout.
        if_feature_indices, _if_feature_names = _select_if_features(train_importances)

        # Isolation Forest training with grid search and threshold calibration.
        (
            scaler,
            iso_forest,
            n_normal_fit,
            if_precision,
            _unknown_threshold,
        ) = _fit_and_calibrate_if(
            X_all, labels, times, X_normal, X_anomaly, if_feature_indices
        )

        xgb_uri, if_uri = _log_and_persist_models(
            clf, iso_forest, le, scaler, confidence_threshold
        )

        _register_champion_models(
            xgb_uri=xgb_uri,
            if_uri=if_uri,
            n_windows=len(X_all),
            n_normal_fit=n_normal_fit,
            if_precision=if_precision,
            git_sha=git_sha,
            cv_mean=cv_mean,
            cv_std=cv_std,
            temporal_f1=temporal_f1,
        )


def train() -> None:
    """Run training under a cross-process lock.

    Multiple API workers share the artifact directory; without the lock a
    restart can start several trainers that overwrite each other's temp files
    and artifacts.
    """
    ARTIFACT_DIR.mkdir(exist_ok=True)
    lock_path = ARTIFACT_DIR / ".training.lock"
    with open(lock_path, "w") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        try:
            _train_impl()
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)


if __name__ == "__main__":
    train()
