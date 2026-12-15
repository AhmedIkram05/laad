"""Unit tests for ML training pipeline — mocks DB."""

from __future__ import annotations

import json
import numpy as np
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch


from backend.src.anomaly_detection.ml.train import (
    train,
    WINDOW_SECONDS,
    STEP_SECONDS,
    XGB_N_ESTIMATORS,
    MLFLOW_EXPERIMENT,
    ARTIFACT_DIR,
    USE_OFFLINE_DATA,
    TRAINING_DATA,
    _grid_search_if,
)
from sklearn.ensemble import IsolationForest


class _SpyIsolationForest(IsolationForest):
    """Records fit-set sizes; module-level so joblib.dump can pickle instances."""

    fit_sizes: list[int] = []

    def fit(self, X, y=None):
        type(self).fit_sizes.append(len(X))
        return super().fit(X, y)


class TestLoadOfflineDataset:
    def test_training_data_path_is_app_data(self):
        assert "training_data.json" in str(TRAINING_DATA)

    def test_offline_flag_is_false_by_default(self):
        assert USE_OFFLINE_DATA is False


class TestTrainingEvaluationIntegrity:
    def test_time_ordered_train_data_sorts_by_wall_clock(self):
        from backend.src.anomaly_detection.ml.train import _time_ordered_train_data

        times = [
            datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc),
            datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc),
            datetime(2025, 1, 1, 11, 0, tzinfo=timezone.utc),
        ]
        X = np.array([[12], [10], [11]])
        y = np.array([2, 0, 1])
        X_ordered, y_ordered, ordered_times = _time_ordered_train_data(
            X, y, [times[0], times[1], times[2]]
        )
        assert X_ordered[:, 0].tolist() == [10, 11, 12]
        assert y_ordered.tolist() == [0, 1, 2]
        assert ordered_times == [times[1], times[2], times[0]]

    def test_time_series_folds_purge_overlapping_windows(self):
        from backend.src.anomaly_detection.ml.train import _time_series_folds

        start = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)
        times = [start + timedelta(seconds=30 * i) for i in range(40)]
        folds = _time_series_folds(times, 4, window_seconds=60)
        assert len(folds) == 4
        for train_idx, test_idx in folds:
            assert len(train_idx) and len(test_idx)
            assert set(train_idx).isdisjoint(set(test_idx))
            first_test = times[test_idx[0]].timestamp()
            for i in train_idx:
                assert times[i].timestamp() + 60 <= first_test

    def test_temporal_holdout_missing_a_class_does_not_crash(
        self, tmp_path, monkeypatch
    ):
        import backend.src.anomaly_detection.ml.train as tr
        from sklearn.preprocessing import LabelEncoder

        rng = np.random.default_rng(7)
        n = 120
        X = rng.normal(size=(n, 48)).astype(np.float32)
        label_strings = ["A2"] * 20 + ["NORMAL", "A1"] * 50
        le = LabelEncoder().fit(label_strings)
        y = le.transform(label_strings)
        times = [
            datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=10 * i)
            for i in range(n)
        ]
        weights = np.ones(n)
        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        with patch("backend.src.anomaly_detection.ml.train.mlflow"):
            (
                clf,
                _cv_mean,
                _cv_std,
                _macro,
                temporal_f1,
                confidence_threshold,
                train_importances,
            ) = tr._train_and_evaluate_xgb(X, y, weights, times, label_strings, le)
        assert clf is not None
        assert temporal_f1 is not None
        # ML-20/22: calibrated threshold + train-only importances returned
        assert 0.0 < confidence_threshold <= 1.0
        assert len(train_importances) == 48

    def test_class_only_in_holdout_falls_back_to_all_windows(
        self, tmp_path, monkeypatch
    ):
        import backend.src.anomaly_detection.ml.train as tr
        from sklearn.preprocessing import LabelEncoder

        rng = np.random.default_rng(8)
        n = 120
        X = rng.normal(size=(n, 48)).astype(np.float32)
        # A2 exists only in the final 20% (temporal holdout).
        label_strings = ["NORMAL", "A1"] * 50 + ["A2"] * 20
        le = LabelEncoder().fit(label_strings)
        y = le.transform(label_strings)
        times = [
            datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=10 * i)
            for i in range(n)
        ]
        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        with patch("backend.src.anomaly_detection.ml.train.mlflow"):
            (
                clf,
                _cv_mean,
                _cv_std,
                _macro,
                temporal_f1,
                confidence_threshold,
                _train_importances,
            ) = tr._train_and_evaluate_xgb(X, y, np.ones(n), times, label_strings, le)
        assert clf is not None
        assert temporal_f1 is None
        # No honest holdout (A2 only there) -> default threshold, not fitted
        assert confidence_threshold == tr.DEFAULT_CONFIDENCE_THRESHOLD == 0.70

    def test_folds_align_after_sorting_multi_atm_windows(self):
        from backend.src.anomaly_detection.ml.train import (
            _time_ordered_train_data,
            _time_series_folds,
        )

        start = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)
        times = [
            start + timedelta(seconds=30 * i) for i in range(20)
        ] * 2  # _build_windows emits one ATM group after another
        X = np.arange(len(times))[:, None]
        y = np.zeros(len(times), dtype=int)
        _, _, ordered_times = _time_ordered_train_data(X, y, times)
        folds = _time_series_folds(ordered_times, 4, window_seconds=60)
        assert folds
        for train_idx, test_idx in folds:
            first_test = ordered_times[test_idx[0]].timestamp()
            for i in train_idx:
                assert ordered_times[i].timestamp() + 60 <= first_test

    def test_binary_detection_metrics_is_precision_not_accuracy(self):
        from backend.src.anomaly_detection.ml.train import _binary_detection_metrics

        # 98 true negatives dominate accuracy, but only 1 of 2 predicted
        # anomalies is real: precision 1/2, recall 1/2.
        y_true = np.array([0] * 98 + [1, 1])
        y_pred = np.array([0] * 97 + [1, 1, 0])
        precision, recall, f1 = _binary_detection_metrics(y_true, y_pred)
        assert precision == pytest.approx(1 / 2)
        assert recall == pytest.approx(1 / 2)
        assert f1 == pytest.approx(1 / 2)


class TestTemporalSplit:
    def test_monotonic_times_get_80_20_split(self):
        from backend.src.anomaly_detection.ml.train import _temporal_split

        base = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        times = [base + timedelta(minutes=i) for i in range(100)]
        train_mask, test_mask = _temporal_split(times)

        # Roughly 80/20: train = windows ending before the 80th-percentile
        # cutoff; holdout = windows starting at/after it. Windows straddling
        # the cutoff are excluded from BOTH masks (no shared rows), so
        # train + test may be < len(times).
        assert 70 <= train_mask.sum() <= 85
        assert 10 <= test_mask.sum() <= 25
        assert not np.any(train_mask & test_mask)
        # Every train window ends no later than every test window starts —
        # no row can appear in both splits.
        train_ts = [times[i] for i in range(100) if train_mask[i]]
        test_ts = [times[i] for i in range(100) if test_mask[i]]
        assert max(train_ts) + timedelta(seconds=WINDOW_SECONDS) <= min(test_ts)

    def test_straddling_windows_excluded_at_30s_step(self):
        # 30s-step start times as produced by _build_windows: consecutive
        # 60s windows overlap 50%, so windows near the cutoff straddle it.
        from backend.src.anomaly_detection.ml.train import _temporal_split

        base = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        times = [base + timedelta(seconds=30 * i) for i in range(200)]
        train_mask, test_mask = _temporal_split(times)

        assert not np.any(train_mask & test_mask)

        train_start = np.array(
            [times[i].timestamp() for i in range(200) if train_mask[i]]
        )
        test_start = np.array(
            [times[i].timestamp() for i in range(200) if test_mask[i]]
        )
        # No train window [t, t+60) shares rows with any test window.
        assert np.all(train_start[:, None] + WINDOW_SECONDS <= test_start[None, :])

        # Windows excluded from both splits sit strictly between the two
        # sides: they would overlap holdout rows if kept in train, and
        # train rows if kept in holdout.
        straddlers = np.array(
            [
                times[i].timestamp()
                for i in range(200)
                if not (train_mask[i] or test_mask[i])
            ]
        )
        assert len(straddlers) > 0
        assert np.all(straddlers > train_start.max())
        assert np.all(straddlers < test_start.min())
        assert train_mask.sum() + test_mask.sum() + len(straddlers) == len(times)

    def test_tied_timestamps_do_not_crash(self):
        from backend.src.anomaly_detection.ml.train import _temporal_split

        t = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        train_mask, test_mask = _temporal_split([t] * 10)
        assert train_mask.sum() + test_mask.sum() == 10

    def test_empty_times_returns_empty_masks(self):
        from backend.src.anomaly_detection.ml.train import _temporal_split

        train_mask, test_mask = _temporal_split([])
        assert len(train_mask) == 0 and len(test_mask) == 0


class TestTrain:
    def test_exits_early_when_no_data(self, tmp_path):
        with patch("backend.src.anomaly_detection.ml.train.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_cur.fetchall.return_value = []
            mock_gc.return_value = mock_cur
            with patch("backend.src.anomaly_detection.ml.train.ARTIFACT_DIR", tmp_path):
                with patch("backend.src.anomaly_detection.ml.train.mlflow"):
                    train()

        assert not (tmp_path / "isolation_forest.joblib").exists()
        assert not (tmp_path / "xgb_classifier.joblib").exists()

    def test_saves_all_artifacts(self, tmp_path, monkeypatch):
        import backend.src.anomaly_detection.ml.train as tr

        # Exercise the pipeline mechanics on the short fixture; the production
        # default is asserted separately in TestConstants.
        monkeypatch.setattr(tr, "WINDOW_SECONDS", 60)
        monkeypatch.setattr(tr, "STEP_SECONDS", 30)
        now = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

        rows = []
        for i in range(120):
            t = now - timedelta(seconds=(120 - i) * 10)
            rows.extend(
                [
                    dict(
                        timestamp=t,
                        source="PROMETHEUS",
                        atm_id="ATM-GB-0001",
                        metric_name="jvm_memory_used_bytes",
                        metric_value=8e7 + i * 1e6,
                        event_type=None,
                        severity=None,
                        raw_payload={},
                    ),
                    dict(
                        timestamp=t,
                        source="PROMETHEUS",
                        atm_id="ATM-GB-0001",
                        metric_name="jvm_gc_pause_seconds_sum",
                        metric_value=0.1,
                        event_type=None,
                        severity=None,
                        raw_payload={},
                    ),
                    dict(
                        timestamp=t,
                        source="PROMETHEUS",
                        atm_id="ATM-GB-0001",
                        metric_name="process_cpu_usage",
                        metric_value=0.3,
                        event_type=None,
                        severity=None,
                        raw_payload={},
                    ),
                    dict(
                        timestamp=t,
                        source="CLOUD",
                        atm_id="ATM-GB-0001",
                        metric_name="container/cpu/usage_time",
                        metric_value=30.0,
                        event_type=None,
                        severity=None,
                        raw_payload={},
                    ),
                    dict(
                        timestamp=t,
                        source="OS",
                        atm_id="ATM-GB-0001",
                        metric_name="windows_os_snapshot",
                        metric_value=50.0,
                        event_type=None,
                        severity=None,
                        raw_payload={},
                    ),
                    dict(
                        timestamp=t,
                        source="KAFKA",
                        atm_id="ATM-GB-0001",
                        metric_name=None,
                        metric_value=None,
                        event_type="METRIC",
                        severity="INFO",
                        raw_payload=json.dumps(
                            {
                                "response_time_ms": 150.0,
                                "transaction_success_rate": 98.0,
                            }
                        ),
                    ),
                    dict(
                        timestamp=t,
                        source="ATM_APP",
                        atm_id="ATM-GB-0001",
                        metric_name=None,
                        metric_value=None,
                        event_type="HEARTBEAT",
                        severity="INFO",
                        raw_payload={},
                    ),
                ]
            )

        with patch("backend.src.anomaly_detection.ml.train.get_cursor") as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_cur.fetchall.return_value = rows
            mock_gc.return_value = mock_cur
            with patch("backend.src.anomaly_detection.ml.train.ARTIFACT_DIR", tmp_path):
                with patch("backend.src.anomaly_detection.ml.train.mlflow"):

                    def noop_alias(*args, **kwargs):
                        pass

                    mock_client = MagicMock()
                    mock_client.set_registered_model_alias = noop_alias
                    with patch(
                        "mlflow.tracking.MlflowClient", return_value=mock_client
                    ):
                        train()

        assert (tmp_path / "isolation_forest.joblib").exists()
        assert (tmp_path / "xgb_classifier.joblib").exists()
        assert (tmp_path / "label_encoder.joblib").exists()
        assert (tmp_path / "feature_names.json").exists()
        assert (tmp_path / "if_feature_indices.json").exists()
        assert (tmp_path / "if_unknown_threshold.json").exists()
        assert (tmp_path / "scaler.joblib").exists()
        metadata = json.loads((tmp_path / "training_metadata.json").read_text())
        assert metadata["window_seconds"] == 60
        assert metadata["step_seconds"] == 30
        # ML-20: calibrated threshold persisted alongside the artifacts
        assert 0.0 < metadata["confidence_threshold"] <= 1.0


class TestGridSearchIsolationForest:
    def test_contamination_is_not_tuned_and_gate_is_score_based(self):
        with (
            patch("backend.src.anomaly_detection.ml.train.IsolationForest") as mock_if,
            patch("backend.src.anomaly_detection.ml.train.mlflow"),
            patch(
                "backend.src.anomaly_detection.ml.train.roc_auc_score",
                return_value=0.8,
            ),
        ):
            mock_if.return_value.score_samples.return_value = np.array([-0.5, -0.6])
            best = _grid_search_if(np.zeros((4, 2)), np.zeros((2, 2)), np.ones((2, 2)))

        assert set(best) == {"max_features", "max_samples"}
        assert all(
            "contamination" not in call.kwargs for call in mock_if.call_args_list
        )


class TestConstants:
    def test_window_seconds_is_600(self):
        assert WINDOW_SECONDS == 600

    def test_step_seconds_is_300(self):
        assert STEP_SECONDS == 300

    def test_xgb_n_estimators_is_100(self):
        assert XGB_N_ESTIMATORS == 100

    def test_mlflow_experiment_name(self):
        assert MLFLOW_EXPERIMENT == "atm-anomaly-detection"

    def test_artifact_dir_in_backend_ml(self):
        assert "backend" in str(ARTIFACT_DIR) and "ml" in str(ARTIFACT_DIR)
        assert ARTIFACT_DIR.name == "artifacts"


def _training_rows(n_points: int = 80) -> list[dict]:
    """Synthetic normal-only rows for one ATM (same shape as the full-train test)."""
    now = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    rows = []
    for i in range(n_points):
        t = now - timedelta(seconds=(n_points - i) * 10)
        rows.extend(
            [
                dict(
                    timestamp=t,
                    source="PROMETHEUS",
                    atm_id="ATM-GB-0001",
                    metric_name="jvm_memory_used_bytes",
                    metric_value=8e7 + i * 1e6,
                    event_type=None,
                    severity=None,
                    raw_payload={},
                ),
                dict(
                    timestamp=t,
                    source="PROMETHEUS",
                    atm_id="ATM-GB-0001",
                    metric_name="jvm_gc_pause_seconds_sum",
                    metric_value=0.1,
                    event_type=None,
                    severity=None,
                    raw_payload={},
                ),
                dict(
                    timestamp=t,
                    source="PROMETHEUS",
                    atm_id="ATM-GB-0001",
                    metric_name="process_cpu_usage",
                    metric_value=0.3,
                    event_type=None,
                    severity=None,
                    raw_payload={},
                ),
                dict(
                    timestamp=t,
                    source="CLOUD",
                    atm_id="ATM-GB-0001",
                    metric_name="container/cpu/usage_time",
                    metric_value=30.0,
                    event_type=None,
                    severity=None,
                    raw_payload={},
                ),
                dict(
                    timestamp=t,
                    source="OS",
                    atm_id="ATM-GB-0001",
                    metric_name="windows_os_snapshot",
                    metric_value=50.0,
                    event_type=None,
                    severity=None,
                    raw_payload={},
                ),
                dict(
                    timestamp=t,
                    source="KAFKA",
                    atm_id="ATM-GB-0001",
                    metric_name=None,
                    metric_value=None,
                    event_type="METRIC",
                    severity="INFO",
                    raw_payload=json.dumps(
                        {
                            "response_time_ms": 150.0,
                            "transaction_success_rate": 98.0,
                        }
                    ),
                ),
                dict(
                    timestamp=t,
                    source="ATM_APP",
                    atm_id="ATM-GB-0001",
                    metric_name=None,
                    metric_value=None,
                    event_type="HEARTBEAT",
                    severity="INFO",
                    raw_payload={},
                ),
            ]
        )
    return rows


class TestAtomicArtifactWrites:
    def test_atomic_dump_models_roundtrip(self, tmp_path):
        import joblib

        from backend.src.anomaly_detection.ml.train import _atomic_dump_models

        models = [
            ({"model": "xgb"}, tmp_path / "xgb_classifier.joblib"),
            ([1, 2, 3], tmp_path / "scaler.joblib"),
        ]
        _atomic_dump_models(models)

        assert joblib.load(tmp_path / "xgb_classifier.joblib") == {"model": "xgb"}
        assert joblib.load(tmp_path / "scaler.joblib") == [1, 2, 3]
        # No temp files left behind after a successful write.
        assert list(tmp_path.glob("*.tmp")) == []

    def test_atomic_dump_models_failure_is_clean(self, tmp_path):
        import joblib

        from backend.src.anomaly_detection.ml.train import _atomic_dump_models

        final = tmp_path / "scaler.joblib"
        joblib.dump({"previous": "model"}, final)
        before = final.read_bytes()

        with pytest.raises(Exception):
            _atomic_dump_models(
                [
                    ({"new": "model"}, final),  # dumps fine to temp
                    (lambda: None, tmp_path / "bad.joblib"),  # unpicklable → fails
                ]
            )

        # The previous artifact is untouched and no temp files leak.
        assert final.read_bytes() == before
        assert not (tmp_path / "bad.joblib").exists()
        assert list(tmp_path.glob("*.tmp")) == []

    def test_atomic_write_json_roundtrip(self, tmp_path):
        from backend.src.anomaly_detection.ml.train import _atomic_write_json

        _atomic_write_json(tmp_path / "if_unknown_threshold.json", {"threshold": -0.5})

        assert json.loads((tmp_path / "if_unknown_threshold.json").read_text()) == {
            "threshold": -0.5
        }
        assert list(tmp_path.glob("*.tmp")) == []


class TestOutOfSampleThresholdCalibration:
    def test_if_fit_and_calibrated_on_disjoint_subsets(self, tmp_path, monkeypatch):
        import backend.src.anomaly_detection.ml.train as tr

        monkeypatch.setattr(tr, "WINDOW_SECONDS", 60)
        monkeypatch.setattr(tr, "STEP_SECONDS", 30)
        rows = _training_rows()

        calibration_calls: list[tuple[np.ndarray, np.ndarray]] = []
        real_calibrate = tr._calibrate_unknown_threshold

        def spy_calibrate(scores, y_true):
            calibration_calls.append((np.asarray(scores), np.asarray(y_true)))
            return real_calibrate(scores, y_true)

        _SpyIsolationForest.fit_sizes = []

        X_all, labels, _ = tr._build_windows(rows)
        n_windows = len(X_all)
        n_normal = sum(1 for lb in labels if lb is None)
        assert n_windows > 10  # sanity: the fixture must build enough windows

        mock_cur = MagicMock()
        mock_cur.__enter__ = MagicMock(return_value=mock_cur)
        mock_cur.__exit__ = MagicMock(return_value=None)
        mock_cur.fetchall.return_value = rows
        with patch("backend.src.anomaly_detection.ml.train.get_cursor") as mock_gc:
            mock_gc.return_value = mock_cur
            with patch("backend.src.anomaly_detection.ml.train.ARTIFACT_DIR", tmp_path):
                with patch("backend.src.anomaly_detection.ml.train.mlflow"):
                    with patch.object(tr, "IsolationForest", _SpyIsolationForest):
                        with patch.object(
                            tr, "_calibrate_unknown_threshold", spy_calibrate
                        ):

                            def noop_alias(*args, **kwargs):
                                pass

                            mock_client = MagicMock()
                            mock_client.set_registered_model_alias = noop_alias
                            with patch(
                                "mlflow.tracking.MlflowClient",
                                return_value=mock_client,
                            ):
                                tr.train()

        # Threshold is calibrated exactly once, on a held-out subset —
        # strictly fewer windows than the full dataset.
        assert len(calibration_calls) == 1
        calib_scores, calib_y = calibration_calls[0]
        assert 0 < len(calib_scores) < n_windows

        # The final IF fit (last recorded fit) uses fewer than all normal
        # windows — the calibration subset is never fit on.
        assert _SpyIsolationForest.fit_sizes[-1] < n_normal

        # The shipped threshold artifact reflects the calibrated value.
        threshold = json.loads((tmp_path / "if_unknown_threshold.json").read_text())[
            "threshold"
        ]
        assert isinstance(threshold, float)


class TestChampionGate:
    """ML-21: champion alias only moves when the new model beats the
    incumbent on the comparable metric."""

    def _run_register(self, champ_metrics, temporal_f1=0.5, if_precision=0.8):
        from types import SimpleNamespace

        from backend.src.anomaly_detection.ml import train as train_mod

        class FakeClient:
            def __init__(self):
                self.aliases = []

            def get_model_version_by_alias(self, name, alias):
                if champ_metrics is None:
                    raise RuntimeError("no champion alias")
                return SimpleNamespace(run_id=f"run-{name}")

            def get_run(self, run_id):
                name = run_id.removeprefix("run-")
                return SimpleNamespace(
                    data=SimpleNamespace(metrics=champ_metrics.get(name, {}))
                )

            def set_registered_model_alias(self, name, alias, version):
                self.aliases.append((name, version))

            def update_model_version(self, *args, **kwargs):
                pass

        fake = FakeClient()
        regs = {
            train_mod.XGB_MODEL_NAME: SimpleNamespace(version=7),
            train_mod.IF_MODEL_NAME: SimpleNamespace(version=3),
        }
        with (
            patch.object(
                train_mod.mlflow,
                "register_model",
                side_effect=lambda uri, name, **kw: regs[name],
            ),
            patch("mlflow.tracking.MlflowClient", return_value=fake),
        ):
            train_mod._register_champion_models(
                xgb_uri=SimpleNamespace(model_uri="models:/xgb/1"),
                if_uri=SimpleNamespace(model_uri="models:/if/1"),
                n_windows=100,
                n_normal_fit=90,
                if_precision=if_precision,
                git_sha="abc1234",
                cv_mean=0.9,
                cv_std=0.01,
                temporal_f1=temporal_f1,
            )
        return fake.aliases, train_mod

    def test_worse_xgb_keeps_champion_better_if_promotes(self):
        from backend.src.anomaly_detection.ml import train as train_mod

        aliases, _ = self._run_register(
            {
                train_mod.XGB_MODEL_NAME: {"xgb_temporal_macro_f1": 0.9},
                train_mod.IF_MODEL_NAME: {"if_anomaly_precision": 0.1},
            }
        )
        assert (train_mod.XGB_MODEL_NAME, "7") not in aliases
        assert (train_mod.IF_MODEL_NAME, "3") in aliases

    def test_no_incumbent_metric_promotes_both(self):
        from backend.src.anomaly_detection.ml import train as train_mod

        aliases, _ = self._run_register(None)
        assert (train_mod.XGB_MODEL_NAME, "7") in aliases
        assert (train_mod.IF_MODEL_NAME, "3") in aliases


class TestCalibrateConfidenceThreshold:
    """ML-20: threshold chosen from holdout probas, not hard-coded 0.70."""

    def test_perfect_separation_picks_highest_f1_threshold(self):
        from backend.src.anomaly_detection.ml.train import (
            _calibrate_confidence_threshold,
        )

        # NORMAL idx 0; anomalies score 0.80 for A1, normals 0.90 for NORMAL.
        probas = np.array([[0.9, 0.1]] * 4 + [[0.2, 0.8]] * 4)
        y_true = np.array([0] * 4 + [1] * 4)
        threshold = _calibrate_confidence_threshold(probas, y_true, normal_idx=0)
        # Every threshold <=0.80 gives F1=1; tie resolves to the LOWEST
        # threshold (strict improvement only, ML-20 follow-up) = first step.
        assert threshold == pytest.approx(0.05)

    def test_single_class_or_empty_falls_back_to_default(self):
        from backend.src.anomaly_detection.ml.train import (
            DEFAULT_CONFIDENCE_THRESHOLD,
            _calibrate_confidence_threshold,
        )

        only_normal = np.array([[0.9, 0.1]] * 3)
        assert (
            _calibrate_confidence_threshold(only_normal, np.zeros(3, dtype=int), 0)
            == DEFAULT_CONFIDENCE_THRESHOLD
        )
        assert (
            _calibrate_confidence_threshold(np.empty((0, 2)), np.empty(0, dtype=int), 0)
            == DEFAULT_CONFIDENCE_THRESHOLD
        )


class TestSelectIfFeaturesTrainOnly:
    """ML-22: IF selection consumes train-split importances, not the refit."""

    def test_given_importances_drive_selection(self, tmp_path, monkeypatch):
        import backend.src.anomaly_detection.ml.train as tr

        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        importances = np.zeros(48)
        importances[5] = 0.9
        importances[40] = 0.8
        with patch.object(tr, "mlflow"):
            indices, names = tr._select_if_features(importances)
        assert 5 in indices and 40 in indices
        assert names[indices.index(5)] == tr.FEATURE_NAMES[5]
        assert (tmp_path / "if_feature_indices.json").exists()
