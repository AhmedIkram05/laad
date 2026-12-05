"""
Unit tests for backend.src.scripts.upload_sagemaker_model.

MLflow and S3 are faked: no network, no AWS credentials, no Docker required.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import joblib
import numpy as np

import backend.src.scripts.upload_sagemaker_model as sm
from backend.src.scripts.upload_sagemaker_model import main

FEATURE_COUNT = sm.FEATURE_COUNT


class FakeBooster:
    def __init__(self, num_features: int = FEATURE_COUNT):
        self._num_features = num_features

    def num_features(self) -> int:
        return self._num_features

    def save_model(self, path: str) -> None:
        Path(path).write_text("fake xgb json model")


class FakeModel:
    """Joblib-picklable stand-in for a trained sklearn XGBClassifier."""

    def __init__(self, num_features: int = FEATURE_COUNT):
        self._booster = FakeBooster(num_features)

    def get_booster(self):
        return self._booster


class FakeMlflowClient:
    def __init__(
        self,
        run_id: str = "run-champion-001",
        description: str | None = None,
    ):
        self.run_id = run_id
        self.description = description
        self.alias_called = False
        self.downloads: list[str] = []

    def get_model_version_by_alias(self, name: str, alias: str):
        self.alias_called = True
        return SimpleNamespace(run_id=self.run_id)

    def get_model_version(self, name: str, version: str):
        return SimpleNamespace(description=self.description)

    def download_artifacts(self, run_id: str, artifact_path: str, dst_path: str):
        self.downloads.append(artifact_path)
        dst = Path(dst_path)
        out = dst / Path(artifact_path).name
        if artifact_path == sm.SOURCE_XGB_ARTIFACT:
            joblib.dump(FakeModel(), out)
        elif artifact_path == sm.SOURCE_LABELS_ARTIFACT:
            joblib.dump(
                SimpleNamespace(
                    classes_=np.array(
                        [
                            "A1",
                            "A2",
                            "A3",
                            "A4",
                            "A5",
                            "A6",
                            "A7",
                            "NORMAL",
                        ]
                    )
                ),
                out,
            )
        elif artifact_path == sm.SOURCE_METADATA_ARTIFACT:
            out.write_text(
                json.dumps(
                    {
                        "window_seconds": 600,
                        "step_seconds": 300,
                        "feature_count": sm.FEATURE_COUNT,
                    }
                )
            )
        return str(out)


class FakeClientError(Exception):
    def __init__(self, status_code: int):
        self.response = {
            "Error": {"Code": str(status_code), "Message": "Not Found"},
            "ResponseMetadata": {"HTTPStatusCode": status_code},
        }


class FakeS3:
    def __init__(self, preexisting_keys=None):
        self.objects: dict[str, bytes] = {
            k: b"fake-object-bytes" for k in (preexisting_keys or [])
        }
        self.uploaded: list[tuple[str, str, str]] = []
        self.copied: list[tuple[str, dict]] = []
        self.deleted: list[str] = []

    def head_object(self, Bucket: str, Key: str):
        if Key in self.objects:
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}
        raise FakeClientError(404)

    def upload_file(self, Filename: str, Bucket: str, Key: str) -> None:
        self.uploaded.append((Filename, Bucket, Key))
        self.objects[Key] = Path(Filename).read_bytes()

    def copy_object(self, Bucket: str, Key: str, CopySource: dict) -> None:
        self.copied.append((Key, CopySource))
        self.objects[Key] = self.objects[CopySource["Key"]]

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.deleted.append(Key)
        self.objects.pop(Key, None)


def install_fakes(monkeypatch, client: FakeMlflowClient, s3: FakeS3):
    """Patch mlflow/boto3 so main() uses the fakes."""
    monkeypatch.setitem(
        sys.modules,
        "mlflow",
        types.SimpleNamespace(set_tracking_uri=lambda *a, **k: None),
    )
    monkeypatch.setitem(
        sys.modules,
        "mlflow.tracking",
        types.SimpleNamespace(MlflowClient=lambda: client),
    )
    monkeypatch.setattr(sm, "boto3", SimpleNamespace(client=lambda *a, **k: s3))


def test_upload_champion_resolved_by_alias(monkeypatch):
    client = FakeMlflowClient()
    s3 = FakeS3()
    install_fakes(monkeypatch, client, s3)

    rc = main(["--model-version", "3"])

    assert rc == 0
    assert client.alias_called
    assert client.downloads == list(sm.REQUIRED_ARTIFACTS)
    assert len(s3.uploaded) == 1
    assert ".tar.gz.tmp-" in s3.uploaded[0][2]
    assert len(s3.copied) == 1
    dest_key, copy_source = s3.copied[0]
    assert dest_key == f"{sm.SAGEMAKER_MODELS_PREFIX}/3/model.tar.gz"
    assert copy_source["Key"] == s3.uploaded[0][2]
    assert s3.deleted == [s3.uploaded[0][2]]
    model_url = f"s3://{sm.BUCKET}/{dest_key}"
    assert model_url == f"s3://{sm.BUCKET}/{sm.SAGEMAKER_MODELS_PREFIX}/3/model.tar.gz"


def test_refuses_overwrite_without_force(monkeypatch):
    client = FakeMlflowClient()
    dest_key = f"{sm.SAGEMAKER_MODELS_PREFIX}/1/model.tar.gz"
    s3 = FakeS3(preexisting_keys=[dest_key])
    install_fakes(monkeypatch, client, s3)

    rc = main([])

    assert rc == 1
    assert s3.uploaded == []
    assert s3.copied == []
    assert s3.deleted == []


def test_force_overwrites_existing(monkeypatch):
    client = FakeMlflowClient()
    dest_key = f"{sm.SAGEMAKER_MODELS_PREFIX}/1/model.tar.gz"
    s3 = FakeS3(preexisting_keys=[dest_key])
    install_fakes(monkeypatch, client, s3)

    rc = main(["--force"])

    assert rc == 0
    assert len(s3.uploaded) == 1
    assert s3.copied[0][0] == dest_key


def test_resolves_from_run_id_when_provided(monkeypatch):
    client = FakeMlflowClient()
    s3 = FakeS3()
    install_fakes(monkeypatch, client, s3)

    rc = main(["--run-id", "run-explicit-999"])

    assert rc == 0
    assert not client.alias_called
    assert s3.uploaded


def test_rejects_wrong_feature_count(monkeypatch):
    client = FakeMlflowClient()
    s3 = FakeS3()
    install_fakes(monkeypatch, client, s3)

    original_download = client.download_artifacts

    def downloading(run_id, artifact_path, dst_path):
        if artifact_path == sm.SOURCE_XGB_ARTIFACT:
            dst = Path(dst_path) / Path(artifact_path).name
            joblib.dump(FakeModel(num_features=999), dst)
            return str(dst)
        return original_download(run_id, artifact_path, dst_path)

    client.download_artifacts = downloading

    rc = main([])

    assert rc == 1
    assert s3.uploaded == []
    assert s3.copied == []


def test_rejects_wrong_label_classes(monkeypatch):
    client = FakeMlflowClient()
    s3 = FakeS3()
    install_fakes(monkeypatch, client, s3)

    original_download = client.download_artifacts

    def downloading(run_id, artifact_path, dst_path):
        if artifact_path == sm.SOURCE_LABELS_ARTIFACT:
            dst = Path(dst_path) / Path(artifact_path).name
            joblib.dump(SimpleNamespace(classes_=np.array(["A1", "NORMAL"])), dst)
            return str(dst)
        return original_download(run_id, artifact_path, dst_path)

    client.download_artifacts = downloading

    rc = main([])

    assert rc == 1
    assert s3.uploaded == []
    assert s3.copied == []


def test_manifest_verification_rejects_bad_feature_count():
    from unittest.mock import MagicMock

    model = MagicMock()
    model.get_booster.return_value.num_features.return_value = 999
    problems = sm.verify_manifest(
        model,
        np.array(["A1", "A2", "A3", "A4", "A5", "A6", "A7", "NORMAL"]),
        {"feature_count": FEATURE_COUNT, "window_seconds": 600},
        None,
        None,
    )
    assert any("feature count" in p for p in problems)


def test_manifest_verification_rejects_bad_label_classes():
    from unittest.mock import MagicMock

    model = MagicMock()
    model.get_booster.return_value.num_features.return_value = FEATURE_COUNT
    problems = sm.verify_manifest(
        model,
        np.array(["A1", "NORMAL"]),
        {"feature_count": FEATURE_COUNT},
        None,
        None,
    )
    assert any("label classes" in p for p in problems)


def test_manifest_verification_accepts_correct_manifest():
    from unittest.mock import MagicMock

    model = MagicMock()
    model.get_booster.return_value.num_features.return_value = FEATURE_COUNT
    assert (
        sm.verify_manifest(
            model,
            np.array(["A1", "A2", "A3", "A4", "A5", "A6", "A7", "NORMAL"]),
            {"feature_count": FEATURE_COUNT, "window_seconds": 600},
            None,
            None,
        )
        == []
    )
