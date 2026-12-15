"""Unit tests for ML anomaly detector — mocks DB and model files."""

from __future__ import annotations

import logging

import numpy as np
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta, timezone

import pytest

from backend.src.anomaly_detection.ml.ml_detector import (
    MLAnomalyDetector,
    ARTIFACT_DIR,
    WINDOW_SECONDS,
    CONFIDENCE_THRESHOLD,
    TITLE_MAP,
    SOURCES_MAP,
    RECOMMENDED_ACTIONS_MAP,
    WARMUP_SKIP_CYCLES,
    ZSCORE_THRESHOLD,
)
from backend.src.anomaly_detection.ml.feature_engineering import FEATURE_COUNT


@pytest.fixture(autouse=True)
def _patch_mlflow():
    with patch("backend.src.anomaly_detection.ml.ml_detector.mlflow"):
        yield


class TestLoadModels:
    def test_loads_successfully_when_artifacts_exist(self, tmp_path):
        import json

        mock_iso = MagicMock()
        mock_clf = MagicMock()
        mock_le = MagicMock()
        mock_scaler = MagicMock()
        # Must satisfy the stale-artifact feature-count guard in _load_models.
        mock_scaler.n_features_in_ = FEATURE_COUNT
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([0, 1, 2]))

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load"
            ) as jl:
                jl.side_effect = [mock_iso, mock_clf, mock_le, mock_scaler]
                mock_le.classes_ = np.array(
                    ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
                )
                detector = MLAnomalyDetector()

        assert detector._loaded is True
        assert detector._iso is mock_iso
        assert detector._clf is mock_clf
        assert detector._le is mock_le
        assert detector._scaler is mock_scaler
        # ML-20: metadata without confidence_threshold -> 0.70 fallback
        assert detector._confidence_threshold == CONFIDENCE_THRESHOLD == 0.70

    def test_loads_calibrated_confidence_threshold_from_metadata(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(
            ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
        )
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                    "confidence_threshold": 0.42,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([0, 1, 2]))

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is True
        assert detector._confidence_threshold == 0.42

    def test_label_encoder_wrong_classes_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(["NORMAL", "A1", "A2"])
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([0, 1, 2]))
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_missing_if_feature_indices_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(
            ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
        )
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_if_feature_indices_out_of_range_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(
            ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
        )
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([999]))
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_non_finite_threshold_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(
            ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
        )
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([0, 1, 2]))
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": float("nan")})
        )
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_window_mismatch_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS + 1,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), MagicMock(), mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_missing_metadata_returns_false(self, tmp_path):
        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), MagicMock(), mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_missing_threshold_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                }
            )
        )
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), MagicMock(), mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_s3_download_includes_training_metadata(self, tmp_path, monkeypatch):
        import sys
        import types
        from pathlib import Path

        from backend.src.anomaly_detection.ml.window_config import METADATA_FILENAME

        downloaded: list[str] = []

        class _FakeS3:
            def download_file(self, _bucket, _key, local_path):
                downloaded.append(Path(local_path).name)
                Path(local_path).write_text("{}")

        monkeypatch.setenv("S3_MODEL_ARTIFACTS_PATH", "s3://bucket/models/")
        monkeypatch.setitem(
            sys.modules,
            "boto3",
            types.SimpleNamespace(client=lambda *a, **k: _FakeS3()),
        )
        with (
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
            ),
            patch.object(MLAnomalyDetector, "_load_models", return_value=False),
        ):
            MLAnomalyDetector()

        # ML-18: downloads land in .tmp siblings, then replace finals.
        assert METADATA_FILENAME + ".tmp" in downloaded
        assert (tmp_path / METADATA_FILENAME).exists()
        assert not (tmp_path / (METADATA_FILENAME + ".tmp")).exists()

    def test_s3_download_refreshes_existing_files(self, tmp_path, monkeypatch):
        import sys
        import types
        from pathlib import Path

        from backend.src.anomaly_detection.ml.window_config import METADATA_FILENAME

        downloaded: list[str] = []

        class _FakeS3:
            def download_file(self, _bucket, _key, local_path):
                downloaded.append(Path(local_path).name)
                Path(local_path).write_text("{}")

        monkeypatch.setenv("S3_MODEL_ARTIFACTS_PATH", "s3://bucket/models/")
        monkeypatch.setitem(
            sys.modules,
            "boto3",
            types.SimpleNamespace(client=lambda *a, **k: _FakeS3()),
        )
        required = [
            "xgb_classifier.joblib",
            "isolation_forest.joblib",
            "label_encoder.joblib",
            "scaler.joblib",
            "if_feature_indices.json",
            "if_unknown_threshold.json",
            METADATA_FILENAME,
        ]
        for name in required:
            (tmp_path / name).write_text("{}")
        with (
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
            ),
            patch.object(MLAnomalyDetector, "_load_models", return_value=False),
        ):
            MLAnomalyDetector()

        # ML-18: every required file downloads to <name>.tmp and is then
        # atomically replaced over the live artifact.
        assert sorted(downloaded) == sorted(name + ".tmp" for name in required)
        for name in required:
            assert (tmp_path / name).exists()
            assert not (tmp_path / (name + ".tmp")).exists()

    def test_missing_feature_count_returns_false(self, tmp_path):
        import json

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                }
            )
        )
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), MagicMock(), mock_scaler],
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_returns_false_when_artifact_missing(self, tmp_path):
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=FileNotFoundError("artifacts not found"),
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False

    def test_corrupt_artifact_does_not_raise_from_constructor(self, tmp_path):
        """A bad pickle disables the ML layer, not the whole detector."""
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR", tmp_path
        ):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=ValueError("corrupt artifact"),
            ):
                detector = MLAnomalyDetector()

        assert detector._loaded is False


class TestMLEnsembleResilience:
    def _detector(self):
        detector = MLAnomalyDetector.__new__(MLAnomalyDetector)
        detector._loaded = True
        detector._scaler = None
        detector._if_feature_indices = None
        detector._if_unknown_threshold = -0.5
        detector._iso = MagicMock()
        detector._clf = MagicMock()
        detector._le = MagicMock()
        detector._is_active = MagicMock(return_value=False)
        detector._save_anomaly = MagicMock()
        return detector

    def test_one_entity_inference_error_does_not_abort_others(self):
        detector = self._detector()
        detector._iso.score_samples.side_effect = [
            RuntimeError("boom"),
            np.array([-0.9]),
        ]
        detector._clf.predict_proba.return_value = np.array([[0.1, 0.9]])
        detector._le.inverse_transform.return_value = np.array(["A1"])

        groups = {"ATM-A": [{}, {}, {}], "ATM-B": [{}, {}, {}]}
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.extract_features",
            return_value=np.ones(FEATURE_COUNT),
        ):
            saved, detections = detector._run_ml_ensemble(groups, in_warmup=False)

        assert saved == 1
        assert detections == {("A1", "ATM-B")}
        detector._save_anomaly.assert_called_once()
        # ML-40: anomaly flag derives from one score_samples call, never predict
        detector._iso.predict.assert_not_called()

    def test_calibrated_confidence_threshold_gates_saving(self):
        # ML-20: a 0.60-confidence A1 is saved only when the calibrated
        # threshold (from metadata) is at/below it.
        detector = self._detector()
        detector._iso.score_samples.return_value = np.array([-0.9])
        detector._clf.predict_proba.return_value = np.array([[0.4, 0.6]])
        detector._le.inverse_transform.return_value = np.array(["A1"])
        groups = {"ATM-A": [{}, {}, {}]}

        detector._confidence_threshold = 0.42
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.extract_features",
            return_value=np.ones(FEATURE_COUNT),
        ):
            saved, detections = detector._run_ml_ensemble(groups, in_warmup=False)
        assert saved == 1
        assert detections == {("A1", "ATM-A")}

        detector._save_anomaly.reset_mock()
        detector._confidence_threshold = 0.90
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.extract_features",
            return_value=np.ones(FEATURE_COUNT),
        ):
            saved, detections = detector._run_ml_ensemble(groups, in_warmup=False)
        assert saved == 0
        assert detections == set()
        detector._save_anomaly.assert_not_called()

    def test_non_finite_features_skip_entity(self):
        detector = self._detector()
        groups = {"ATM-A": [{}, {}, {}]}
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.extract_features",
            return_value=np.full(FEATURE_COUNT, np.inf),
        ):
            saved, detections = detector._run_ml_ensemble(groups, in_warmup=False)

        assert saved == 0
        assert detections == set()
        detector._iso.score_samples.assert_not_called()


class TestQueryWindow:
    def test_queries_and_returns_tuple(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        mock_rows = [
            {
                "timestamp": "2025-01-01T12:00:00Z",
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "ACTIVITY",
                "severity": "INFO",
                "raw_payload": {},
                "correlation_id": None,
                "transaction_id": None,
                "atm_status": None,
                "component": None,
            },
        ]

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.get_cursor"
        ) as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_cur.fetchall.side_effect = [
                [dict(r) for r in mock_rows],
                [],
            ]
            mock_gc.return_value = mock_cur

            rows, window_start, window_end = detector._query_window()

        assert len(rows) == 1
        assert rows[0]["source"] == "ATM_APP"
        # ML-23: query is upper-bounded and capped; ML-41: the fallback
        # (primary < 5 rows) fetches only the older disjoint slice and
        # merges, never re-fetching/discarding the primary rows.
        first_sql, first_params = (
            mock_cur.execute.call_args_list[0].args[0],
            mock_cur.execute.call_args_list[0].args[1],
        )
        assert "timestamp <= %s" in first_sql
        assert "LIMIT 10000" in first_sql
        assert first_params[1] == window_end
        assert first_params[0] > window_start
        second_sql, second_params = (
            mock_cur.execute.call_args_list[1].args[0],
            mock_cur.execute.call_args_list[1].args[1],
        )
        assert "timestamp < %s" in second_sql
        assert second_params == (window_start, first_params[0])
        assert isinstance(window_start, datetime)
        assert isinstance(window_end, datetime)


class TestIsActive:
    def test_returns_true_when_active_anomaly_exists(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.get_cursor"
        ) as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_cur.fetchone.return_value = {"?column?": 1}
            mock_gc.return_value = mock_cur

            result = detector._is_active("A1", "ATM-GB-0001")

        assert result is True

    def test_returns_false_when_no_active_anomaly(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.get_cursor"
        ) as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_cur.fetchone.return_value = None
            mock_gc.return_value = mock_cur

            result = detector._is_active("A1", "ATM-GB-0001")

        assert result is False


class TestDetectHeuristic:
    def test_calls_detect_anomalies_from_window(self):
        detector = MLAnomalyDetector()
        rows = [
            {
                "source": "ATM_APP",
                "event_type": "NETWORK_DISCONNECT",
                "error_code": "ERR-0040",
                "atm_id": "ATM-GB-0003",
                "timestamp": "2025-01-01T10:00:00Z",
                "raw_payload": {},
                "metric_name": None,
                "metric_value": None,
                "severity": "ERROR",
            }
        ]
        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.detect_anomalies_from_window"
        ) as mock_detect:
            mock_detect.return_value = [
                {
                    "anomaly_type": "A1",
                    "atm_id": "ATM-GB-0003",
                    "severity": "CRITICAL",
                    "title": "ATM offline due to network failure.",
                    "explanation": {"network_disconnect": True},
                    "sources_involved": ["ATM_APP", "KAFKA", "TERMINAL_HANDLER"],
                    "recommended_action": "Check network.",
                    "correlation_id": None,
                }
            ]
            result = detector._detect_heuristic(
                rows, datetime.now(timezone.utc), datetime.now(timezone.utc)
            )

        assert len(result) == 1
        assert result[0]["anomaly_type"] == "A1"
        mock_detect.assert_called_once()

    def test_returns_empty_on_empty_rows(self):
        detector = MLAnomalyDetector()
        result = detector._detect_heuristic([], None, None)
        assert result == []


class TestReloadModels:
    def test_reloads_once_artifacts_become_valid(self):
        detector = MLAnomalyDetector()
        detector._loaded = False
        detector._last_reload_attempt = 0.0

        with (
            patch.object(detector, "_load_models", return_value=True) as load,
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.time.monotonic",
                return_value=1000.0,
            ),
        ):
            detector._maybe_reload_models()

        load.assert_called_once()
        assert detector._loaded is True

    def test_reload_is_throttled(self):
        detector = MLAnomalyDetector()
        detector._loaded = False
        detector._last_reload_attempt = 999.0

        with (
            patch.object(detector, "_load_models", return_value=True) as load,
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.time.monotonic",
                return_value=1000.0,
            ),
        ):
            detector._maybe_reload_models()

        load.assert_not_called()


class TestDetectAndSave:
    def test_skips_when_fewer_than_5_rows(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with patch.object(
            detector, "_query_window", return_value=([{"x": 1}] * 4, None, None)
        ):
            result = detector.detect_and_save()

        assert result == 0

    def test_heuristic_runs_and_saves_when_enabled(self):
        detector = MLAnomalyDetector()
        detector._loaded = False

        rows = [
            {
                "source": "ATM_APP",
                "event_type": "NETWORK_DISCONNECT",
                "error_code": "ERR-0040",
                "atm_id": "ATM-GB-0003",
                "timestamp": "2025-01-01T10:00:00Z",
                "raw_payload": {},
                "metric_name": None,
                "metric_value": None,
                "severity": "ERROR",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(
                detector,
                "_detect_heuristic",
                return_value=[
                    {
                        "anomaly_type": "A1",
                        "atm_id": "ATM-GB-0003",
                        "severity": "CRITICAL",
                        "title": "ATM offline due to network failure.",
                        "explanation": {"network_disconnect": True},
                        "sources_involved": ["ATM_APP", "KAFKA", "TERMINAL_HANDLER"],
                        "recommended_action": "Check network.",
                        "correlation_id": "corr-001",
                    }
                ],
            ):
                with patch.object(detector, "_is_active", return_value=False):
                    with patch.object(detector, "_save_anomaly") as mock_save:
                        result = detector.detect_and_save()

        assert result == 1
        mock_save.assert_called_once()
        call_kwargs = mock_save.call_args.kwargs
        assert call_kwargs["anomaly_type"] == "A1"
        assert call_kwargs["atm_id"] == "ATM-GB-0003"
        assert call_kwargs["source"] == "HEURISTIC"
        assert call_kwargs["sources_involved"] == [
            "ATM_APP",
            "KAFKA",
            "TERMINAL_HANDLER",
        ]
        assert "recommended_action" in call_kwargs

    def test_ml_runs_when_models_loaded_and_iso_flags_anomaly(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.9])

        mock_clf = MagicMock()
        mock_clf.predict_proba.return_value = np.array([[0.05] * 8 + [0.8]])

        mock_le = MagicMock()
        mock_le.inverse_transform.return_value = ["A7"]

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "KAFKA",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_clf", mock_clf):
                            with patch.object(detector, "_le", mock_le):
                                with patch.object(
                                    detector, "_is_active", return_value=False
                                ):
                                    with patch.object(
                                        detector, "_save_anomaly"
                                    ) as mock_save:
                                        result = detector.detect_and_save()

        assert result == 1
        call_kwargs = mock_save.call_args.kwargs
        assert call_kwargs["anomaly_type"] == "A7"
        assert call_kwargs["source"] == "ML_ENSEMBLE"
        assert call_kwargs["confidence"] == 0.8

    def test_ml_skips_when_confidence_below_threshold(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.9])

        mock_clf = MagicMock()
        mock_clf.predict_proba.return_value = np.array([[0.05] * 8 + [0.3]])

        mock_le = MagicMock()
        mock_le.inverse_transform.return_value = ["A7"]

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "KAFKA",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_clf", mock_clf):
                            with patch.object(detector, "_le", mock_le):
                                with patch.object(
                                    detector, "_is_active", return_value=False
                                ):
                                    with patch.object(
                                        detector, "_save_anomaly"
                                    ) as mock_save:
                                        result = detector.detect_and_save()

        assert result == 0
        mock_save.assert_not_called()

    def test_ml_skips_when_iso_says_normal(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.1])

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "KAFKA",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_is_active", return_value=False):
                            with patch.object(detector, "_save_anomaly") as mock_save:
                                result = detector.detect_and_save()

        assert result == 0
        mock_save.assert_not_called()
        mock_iso.predict.assert_not_called()

    def test_ml_detects_unknown_when_iso_score_extreme(self):
        detector = MLAnomalyDetector()
        detector._loaded = True
        detector._warmup_cycles = 21

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.80])

        mock_clf = MagicMock()
        mock_clf.predict_proba.return_value = np.array([[0.9]])
        mock_clf.predict.return_value = np.array([0])

        mock_le = MagicMock()
        mock_le.inverse_transform.return_value = ["NORMAL"]

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "ATM_APP",
                "metric_name": None,
                "metric_value": None,
                "event_type": "ACTIVITY",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_clf", mock_clf):
                            with patch.object(detector, "_le", mock_le):
                                with patch.object(
                                    detector, "_is_active", return_value=False
                                ):
                                    with patch.object(
                                        detector, "_save_anomaly"
                                    ) as mock_save:
                                        result = detector.detect_and_save()

        assert result == 1
        call_kwargs = mock_save.call_args.kwargs
        assert call_kwargs["anomaly_type"] == "UNKNOWN"
        assert call_kwargs["source"] == "ML_ENSEMBLE"

    def test_ml_skips_unknown_when_iso_score_mild(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.05])

        mock_clf = MagicMock()
        mock_clf.predict_proba.return_value = np.array([[0.9]])
        mock_clf.predict.return_value = np.array([0])

        mock_le = MagicMock()
        mock_le.inverse_transform.return_value = ["NORMAL"]

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "ATM_APP",
                "metric_name": None,
                "metric_value": None,
                "event_type": "ACTIVITY",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_clf", mock_clf):
                            with patch.object(detector, "_le", mock_le):
                                with patch.object(
                                    detector, "_is_active", return_value=False
                                ):
                                    with patch.object(
                                        detector, "_save_anomaly"
                                    ) as mock_save:
                                        result = detector.detect_and_save()

        assert result == 0
        mock_save.assert_not_called()

    def test_ml_skips_when_xgb_classifies_normal(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        fake_features = np.zeros(FEATURE_COUNT, dtype=np.float32)

        mock_iso = MagicMock()
        mock_iso.score_samples.return_value = np.array([-0.9])

        mock_clf = MagicMock()
        mock_clf.predict_proba.return_value = np.array([[0.9]])
        mock_clf.predict.return_value = np.array([0])

        mock_le = MagicMock()
        mock_le.inverse_transform.return_value = ["NORMAL"]

        rows = [
            {
                "atm_id": "ATM-GB-0001",
                "source": "KAFKA",
                "metric_name": None,
                "metric_value": None,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
                "timestamp": "2025-01-01T10:00:00Z",
            }
            for _ in range(10)
        ]

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_detect_heuristic", return_value=[]):
                with patch(
                    "backend.src.anomaly_detection.ml.ml_detector.extract_features",
                    return_value=fake_features,
                ):
                    with patch.object(detector, "_iso", mock_iso):
                        with patch.object(detector, "_clf", mock_clf):
                            with patch.object(detector, "_le", mock_le):
                                with patch.object(
                                    detector, "_is_active", return_value=False
                                ):
                                    with patch.object(
                                        detector, "_save_anomaly"
                                    ) as mock_save:
                                        result = detector.detect_and_save()

        assert result == 0
        mock_save.assert_not_called()


class TestSaveAnomaly:
    def test_save_anomaly_populates_sources_and_recommended_action(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.get_cursor"
        ) as mock_gc:
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_gc.return_value = mock_cur

            with patch.object(detector, "_is_active", return_value=False):
                detector._save_anomaly(
                    anomaly_type="A1",
                    atm_id="ATM-GB-0003",
                    confidence=0.95,
                    source="HEURISTIC",
                    explanation={"network_disconnect": True},
                    sources_involved=["ATM_APP", "KAFKA", "TERMINAL_HANDLER"],
                    recommended_action="Check network.",
                    correlation_id="corr-001",
                )

            mock_cur.execute.assert_called_once()
            call_args = mock_cur.execute.call_args[0]
            insert_sql = call_args[0]
            params = call_args[1]
            assert "sources_involved" in insert_sql
            assert "recommended_action" in insert_sql
            assert "correlation_id" in insert_sql
            assert params[7] == "Check network."
            assert params[8] == '["ATM_APP", "KAFKA", "TERMINAL_HANDLER"]'
            assert params[9] == "corr-001"

    def test_save_anomaly_skips_when_already_active(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with patch.object(detector, "_is_active", return_value=True):
            with patch(
                "backend.src.anomaly_detection.ml.ml_detector.get_cursor"
            ) as mock_gc:
                mock_cur = MagicMock()
                mock_gc.return_value = mock_cur
                detector._save_anomaly("A1", "ATM-GB-0001", 0.95)
                mock_cur.execute.assert_not_called()

    def test_save_anomaly_uses_window_start_as_detected_at(self):
        detector = MLAnomalyDetector()
        detector._loaded = True
        window_start = datetime(2026, 1, 1, 10, 0, 37, 123456, tzinfo=timezone.utc)

        with (
            patch.object(detector, "_is_active", return_value=False),
            patch("backend.src.anomaly_detection.ml.ml_detector.get_cursor") as mock_gc,
        ):
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_gc.return_value = mock_cur
            detector._save_anomaly("A1", "ATM-GB-0001", 0.95, window_start=window_start)

        mock_cur.execute.assert_called_once()
        params = mock_cur.execute.call_args[0][1]
        assert params[0] == window_start.replace(second=0, microsecond=0)

    def test_save_anomaly_buckets_detected_at_to_minute(self):
        detector = MLAnomalyDetector()
        detector._loaded = True

        with (
            patch.object(detector, "_is_active", return_value=False),
            patch("backend.src.anomaly_detection.ml.ml_detector.get_cursor") as mock_gc,
        ):
            mock_cur = MagicMock()
            mock_cur.__enter__ = MagicMock(return_value=mock_cur)
            mock_cur.__exit__ = MagicMock(return_value=None)
            mock_gc.return_value = mock_cur
            detector._save_anomaly("A1", "ATM-GB-0001", 0.95)

        mock_cur.execute.assert_called_once()
        params = mock_cur.execute.call_args[0][1]
        assert params[0].second == 0
        assert params[0].microsecond == 0


class TestConstants:
    def test_confidence_threshold_is_070(self):
        assert CONFIDENCE_THRESHOLD == 0.70

    def test_window_seconds_is_600(self):
        assert WINDOW_SECONDS == 600

    def test_artifact_dir_points_to_backend_ml(self):
        assert "backend" in str(ARTIFACT_DIR) and "ml" in str(ARTIFACT_DIR)

    def test_all_a_types_have_title(self):
        for atype in ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]:
            assert atype in TITLE_MAP
            assert TITLE_MAP[atype]

    def test_all_a_types_have_sources(self):
        for atype in ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]:
            assert atype in SOURCES_MAP
            assert len(SOURCES_MAP[atype]) > 0

    def test_all_a_types_have_recommended_action(self):
        for atype in ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]:
            assert atype in RECOMMENDED_ACTIONS_MAP
            assert len(RECOMMENDED_ACTIONS_MAP[atype]) > 10


class TestQueryWindowFallback:
    def test_min_rows_threshold(self):
        detector = MLAnomalyDetector()
        detector._loaded = True
        with patch.object(detector, "_query_window") as mock_qw:
            mock_qw.return_value = ([{"x": 1}] * 4, None, None)
            result = detector.detect_and_save()
            assert result == 0

    def test_fallback_skips_ml_and_zscore_layers(self):
        detector = MLAnomalyDetector()
        detector._loaded = True
        detector._last_window_used_fallback = True
        rows = [{"atm_id": "ATM-GB-0001"}] * 6

        with (
            patch.object(detector, "_query_window", return_value=(rows, None, None)),
            patch.object(detector, "_run_ml_ensemble") as mock_ml,
            patch.object(detector, "_run_zscore_layer") as mock_z,
            patch.object(detector, "_detect_heuristic", return_value=[]),
        ):
            result = detector.detect_and_save()

        assert result == 0
        mock_ml.assert_not_called()
        mock_z.assert_not_called()

    def test_fallback_widens_window_when_primary_window_sparse(self):
        detector = MLAnomalyDetector()
        detector._loaded = True
        now = datetime.now(timezone.utc)

        def row(offset_s: int) -> dict:
            return {
                "timestamp": now - timedelta(seconds=offset_s),
                "source": "ATM_APP",
                "atm_id": "ATM-GB-0001",
                "metric_name": None,
                "metric_value": None,
                "event_type": "ACTIVITY",
                "severity": "INFO",
                "raw_payload": {},
                "correlation_id": None,
                "transaction_id": None,
                "atm_status": None,
                "component": None,
            }

        recent = [row(60 * i) for i in range(1, 4)]  # inside the 600s window
        older = [row(700 + 60 * i) for i in range(3)]  # only visible to 3600s
        all_rows = recent + older

        class _RangeCursor:
            """Serves rows filtered by the [start, end) range passed to execute()."""

            def __init__(self):
                self._start = None
                self._end = None

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

            def execute(self, _sql, params):
                self._start, self._end = params

            def fetchall(self):
                # Exclusive end matches both queries for these fixtures:
                # the primary end is `now` (all rows predate it) and the
                # older-slice end is the primary start.
                return [
                    r for r in all_rows if self._start <= r["timestamp"] < self._end
                ]

        with patch(
            "backend.src.anomaly_detection.ml.ml_detector.get_cursor",
            return_value=_RangeCursor(),
        ):
            rows, window_start, _window_end = detector._query_window()

        assert len(rows) == 6, "fallback must recover rows beyond the primary window"
        assert detector._last_window_used_fallback is True
        assert window_start <= now - timedelta(seconds=WINDOW_SECONDS), (
            "fallback window must be wider than the primary 600s window"
        )


class TestRollingBaseline:
    def test_not_ready_until_5_windows(self):
        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        feat = np.zeros(FEATURE_COUNT, dtype=np.float32)
        for i in range(4):
            rb.update(feat + i)
            assert rb.ready is False, f"Should not be ready after {i + 1} windows"
        rb.update(feat + 4)
        assert rb.ready is True

    def test_z_scores_zero_when_no_baseline(self):
        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        feat = np.ones(FEATURE_COUNT, dtype=np.float32)
        z = rb.compute_z_scores(feat)
        assert np.allclose(z, 0.0)

    def test_z_scores_normalize_to_baseline(self):
        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        base = np.array([100.0] * FEATURE_COUNT, dtype=np.float32)
        for i in range(5):
            rb.update(base + np.random.randn(FEATURE_COUNT).astype(np.float32) * 0.1)
        feat_outlier = base + 50.0
        z = rb.compute_z_scores(feat_outlier)
        max_z = float(np.max(np.abs(z)))
        assert max_z > 3.0, f"Outlier should have z > 3, got {max_z}"

    def test_z_scores_do_not_let_large_magnitude_feature_dominate(self):
        from sklearn.preprocessing import StandardScaler

        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        # Heap ~1e8 with 1% jitter, cpu ~30 with 1% jitter — same relative
        # variance, very different raw units.
        base = np.array(
            [
                [1e8, 30.0],
                [1.005e8, 30.3],
                [9.95e7, 29.7],
                [1.002e8, 30.1],
                [9.98e7, 29.9],
            ],
            dtype=np.float32,
        )
        for h in base:
            rb.update(h)
        scaler = StandardScaler().fit(base)
        # Same relative move (10%) in both features.
        outlier = np.array([1.1e8, 33.0], dtype=np.float32)
        z = rb.compute_z_scores(outlier, scaler=scaler)
        assert np.all(np.isfinite(z))
        assert z[0] > ZSCORE_THRESHOLD and z[1] > ZSCORE_THRESHOLD
        assert 0.5 < z[0] / z[1] < 2.0, f"relative moves should score alike, got {z}"
        # Raw units must not dominate: pre-fix this was ~1e7 for the heap feature.
        assert abs(z[0]) < 100.0

    def test_z_scores_robust_without_scaler(self):
        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        base = (
            np.tile(np.array([1e8, 30.0], dtype=np.float32), (5, 1))
            + np.array([1e6, 0.3], dtype=np.float32)
            * np.array([1.0, -1.0, 0.5, -0.5, 0.25], dtype=np.float32)[:, None]
        )
        for h in base:
            rb.update(h)
        outlier = np.array([1.1e8, 60.0], dtype=np.float32)
        z = rb.compute_z_scores(outlier)
        assert np.all(np.isfinite(z))
        assert z[0] > ZSCORE_THRESHOLD  # 10% move on 1e8 is anomalous in robust units
        assert abs(z[0]) < 1e6  # no raw-unit explosion

    def test_constant_baseline_feature_scores_zero(self):
        from backend.src.anomaly_detection.ml.ml_detector import RollingBaseline

        rb = RollingBaseline(window_size=5)
        constant = np.array([1e8, 30.0], dtype=np.float32)
        for _ in range(5):
            rb.update(constant)
        # Both features are constant in the baseline, so nothing can deviate.
        z = rb.compute_z_scores(np.array([1.1e8, 60.0], dtype=np.float32))
        assert np.allclose(z, 0.0)
        z = rb.compute_z_scores(constant)
        assert np.allclose(z, 0.0)

    def test_sustained_anomaly_triggers_zscore_across_full_window(self):
        detector = MLAnomalyDetector()
        detector._loaded = False  # isolate the ZSCORE layer

        def row(value: float) -> dict:
            return {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "memory_usage_percent",
                "metric_value": value,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
            }

        normal_values = [48.0, 49.0, 50.0, 51.0, 52.0]
        normal_windows = [([row(v)] * 6, None, None) for v in normal_values * 4][
            :WARMUP_SKIP_CYCLES
        ]
        anomaly_windows = [([row(60.0)] * 6, None, None)] * 3

        with patch.object(
            detector, "_query_window", side_effect=normal_windows + anomaly_windows
        ):
            with patch.object(detector, "_save_anomaly") as mock_save:
                with patch.object(detector, "_detect_heuristic", return_value=[]):
                    with patch.object(detector, "_is_active", return_value=False):
                        for _ in range(WARMUP_SKIP_CYCLES + 3):
                            detector.detect_and_save()

        zscore_saves = [
            c.kwargs["explanation"]
            for c in mock_save.call_args_list
            if c.kwargs.get("source") == "ZSCORE"
        ]
        assert zscore_saves, (
            "ZSCORE layer must fire during a sustained anomaly; "
            "update-before-score lets the anomaly become its own baseline"
        )
        # Baseline now varies (mad > 0), so z-scores are robust: the 60.0
        # outlier scores z ≈ 6.7 against it instead of exploding via a raw-unit
        # std floor, and no constant-magnitude feature can dominate.
        assert zscore_saves[0]["max_z_score"] > ZSCORE_THRESHOLD
        assert zscore_saves[0]["n_features_deviating"] >= 1


class TestPerEntityFailureLogging:
    def test_failed_entity_logs_warning_and_cycle_continues(self, caplog):
        detector = MLAnomalyDetector()
        detector._loaded = True
        rows = [
            {
                "source": "PROMETHEUS",
                "atm_id": "ATM-GB-0001",
                "metric_name": "process_cpu_usage",
                "metric_value": 55.0,
                "event_type": "METRIC",
                "severity": "INFO",
                "raw_payload": {},
            }
        ] * 6

        with patch.object(detector, "_query_window", return_value=(rows, None, None)):
            with patch.object(detector, "_scaler") as mock_scaler:
                mock_scaler.transform.side_effect = ValueError("Input contains NaN")
                with patch.object(detector, "_detect_heuristic", return_value=[]):
                    with patch.object(detector, "_is_active", return_value=True):
                        with caplog.at_level(logging.WARNING):
                            saved = detector.detect_and_save()

        warnings = [r for r in caplog.records if "ATM-GB-0001" in r.getMessage()]
        assert warnings, "per-entity failure must be logged with the entity id"
        assert any("Input contains NaN" in r.getMessage() for r in warnings)
        assert saved == 0
