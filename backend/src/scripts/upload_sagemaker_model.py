"""
SageMaker Model Upload Script

Resolves the champion XGBoost model from the MLflow model registry
(alias ``champion`` by default), verifies its manifest (feature count,
label classes), converts it to SageMaker-compatible format
(model.tar.gz with an ``xgboost-model`` file), and uploads it to S3
without silently overwriting an existing artefact.

Usage (run inside the backend container):

    python -m backend.src.scripts.upload_sagemaker_model

Options:

    --force            Overwrite an existing destination object.
    --model-name       MLflow registered model name
                       (default: MLFLOW_MODEL_NAME env or atm-xgb-classifier)
    --model-alias      MLflow alias used to resolve the champion
                       (default: MLFLOW_MODEL_ALIAS env or champion)
    --run-id           Resolve artefacts from this MLflow run instead of the alias
    --model-version    Destination version segment
                       (default: SAGEMAKER_MODEL_VERSION env or 1)

Environment:
    MLFLOW_TRACKING_URI   MLflow tracking server (default http://mlflow:5000)
    AWS_DEFAULT_REGION    AWS region (default eu-west-2)
    BUCKET                S3 bucket (default laad-mlflow-artifacts)
    SAGEMAKER_MODEL_VERSION version segment in the destination key (default 1)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path

import boto3
import joblib
import xgboost as xgb
from botocore.exceptions import ClientError

from backend.src.anomaly_detection.ml.feature_engineering import FEATURE_COUNT

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

# --- Configuration ---
BUCKET = os.environ.get("BUCKET", "laad-mlflow-artifacts")
SAGEMAKER_MODELS_PREFIX = "sagemaker-models"
MLFLOW_TRACKING_URI = os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000")
MLFLOW_MODEL_NAME = os.environ.get("MLFLOW_MODEL_NAME", "atm-xgb-classifier")
MLFLOW_MODEL_ALIAS = os.environ.get("MLFLOW_MODEL_ALIAS", "champion")
SOURCE_XGB_ARTIFACT = "xgb_classifier.joblib"
SOURCE_LABELS_ARTIFACT = "label_encoder.joblib"
SOURCE_METADATA_ARTIFACT = "training_metadata.json"
MODEL_VERSION = os.environ.get("SAGEMAKER_MODEL_VERSION", "1")
AWS_REGION = os.environ.get("AWS_DEFAULT_REGION", "eu-west-2")

# Contract the champion model must satisfy. Label classes must match
# backend/src/anomaly_detection/ml/ml_detector.py TITLE_MAP (known classes,
# i.e. all trained classes except UNKNOWN, which the IF/Z-score layers produce).
EXPECTED_LABEL_CLASSES = {
    "A1",
    "A2",
    "A3",
    "A4",
    "A5",
    "A6",
    "A7",
    "NORMAL",
}

REQUIRED_ARTIFACTS = (
    SOURCE_XGB_ARTIFACT,
    SOURCE_LABELS_ARTIFACT,
    SOURCE_METADATA_ARTIFACT,
)


class UploadError(Exception):
    """Fatal upload error; the script exits non-zero without touching S3."""


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Upload the champion MLflow XGBoost model to SageMaker on S3"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing destination object",
    )
    parser.add_argument(
        "--model-name",
        default=MLFLOW_MODEL_NAME,
        help="MLflow registered model name",
    )
    parser.add_argument(
        "--model-alias",
        default=MLFLOW_MODEL_ALIAS,
        help="MLflow alias resolving the champion version",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="MLflow run id to resolve artefacts from (overrides the alias)",
    )
    parser.add_argument(
        "--model-version",
        default=MODEL_VERSION,
        help="version segment in the destination key",
    )
    return parser.parse_args(argv)


def current_git_sha() -> str | None:
    """Best-effort local git SHA for manifest comparison."""
    try:
        repo_root = Path(__file__).resolve().parents[3]
        return (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                stderr=subprocess.DEVNULL,
                cwd=repo_root,
                timeout=10,
            )
            .decode()
            .strip()
        )
    except Exception:
        return None


def parse_git_sha_from_description(description: str | None) -> str | None:
    if not description:
        return None
    for token in description.split():
        if token.startswith("git_sha="):
            return token.split("=", 1)[1]
    return None


def resolve_run_id(
    client, model_name: str, alias: str, run_id: str | None
) -> tuple[str, str | None]:
    if run_id:
        return run_id, None
    model_version = client.get_model_version_by_alias(model_name, alias)
    return str(model_version.run_id), getattr(model_version, "description", None)


def download_run_artifacts(client, run_id: str, dest_dir: Path) -> dict[str, Path]:
    """Download the model run artefacts the script needs."""
    paths: dict[str, Path] = {}
    for name in REQUIRED_ARTIFACTS:
        local = client.download_artifacts(run_id, name, str(dest_dir))
        paths[name] = Path(local)
    missing = [name for name in REQUIRED_ARTIFACTS if not paths[name].exists()]
    if missing:
        raise UploadError(f"run {run_id} is missing artefacts: {', '.join(missing)}")
    return paths


def verify_manifest(
    model: xgb.XGBClassifier,
    labels,
    metadata: dict,
    model_git_sha: str | None,
    local_git_sha: str | None,
) -> list[str]:
    """Return a list of human-readable manifest problems (empty = OK)."""
    problems: list[str] = []

    booster = model.get_booster()
    if booster.num_features() != FEATURE_COUNT:
        problems.append(
            f"model feature count {booster.num_features()} != expected {FEATURE_COUNT}"
        )

    label_set = set(labels)
    if label_set != EXPECTED_LABEL_CLASSES:
        problems.append(
            f"label classes {sorted(label_set)} != expected {sorted(EXPECTED_LABEL_CLASSES)}"
        )

    if metadata.get("feature_count") not in (None, FEATURE_COUNT):
        problems.append(
            f"training metadata feature_count {metadata.get('feature_count')} != {FEATURE_COUNT}"
        )
    if metadata.get("window_seconds") is not None:
        from backend.src.anomaly_detection.ml.window_config import WINDOW_SECONDS

        if int(metadata["window_seconds"]) != WINDOW_SECONDS:
            problems.append(
                f"training window {metadata['window_seconds']} != inference {WINDOW_SECONDS}"
            )

    if model_git_sha and local_git_sha and model_git_sha != local_git_sha:
        problems.append(f"model git_sha {model_git_sha} != local {local_git_sha}")

    return problems


def s3_object_exists(s3_client, bucket: str, key: str) -> bool:
    try:
        s3_client.head_object(Bucket=bucket, Key=key)
    except Exception as exc:  # botocore ClientError or equivalent
        response = getattr(exc, "response", {}) or {}
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == 404:
            return False
        raise
    return True


def convert_to_sagemaker_tarball(model: xgb.XGBClassifier, output_dir: Path) -> Path:
    """Convert a joblib-pickled sklearn XGBoost model to model.tar.gz."""
    booster = model.get_booster()
    json_path = output_dir / "xgboost-model.json"
    booster.save_model(str(json_path))
    model_path = output_dir / "xgboost-model"
    os.rename(json_path, model_path)
    tar_path = output_dir / "model.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(model_path, arcname="xgboost-model")
    return tar_path


def publish_to_s3(
    s3_client, bucket: str, tar_path: Path, version: str, force: bool
) -> str:
    """Publish the tarball atomically and return its S3 URL."""
    dest_key = f"{SAGEMAKER_MODELS_PREFIX}/{version}/model.tar.gz"
    if s3_object_exists(s3_client, bucket, dest_key) and not force:
        raise UploadError(
            f"s3://{bucket}/{dest_key} already exists; re-run with --force to overwrite"
        )
    tmp_key = f"{SAGEMAKER_MODELS_PREFIX}/{version}/model.tar.gz.tmp-{uuid.uuid4()}"
    try:
        s3_client.upload_file(str(tar_path), bucket, tmp_key)
        log.info("Uploaded staging object s3://%s/%s", bucket, tmp_key)
        s3_client.copy_object(
            Bucket=bucket,
            Key=dest_key,
            CopySource={"Bucket": bucket, "Key": tmp_key},
        )
        log.info("Published s3://%s/%s", bucket, dest_key)
    finally:
        try:
            s3_client.delete_object(Bucket=bucket, Key=tmp_key)
        except ClientError:
            pass
    return f"s3://{bucket}/{dest_key}"


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.getLogger().setLevel(logging.INFO)

    local_git_sha = current_git_sha()

    try:
        import mlflow
        from mlflow.tracking import MlflowClient

        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        client = MlflowClient()

        run_id, model_description = resolve_run_id(
            client, args.model_name, args.model_alias, args.run_id
        )
        log.info("Resolved champion model run: %s", run_id)

        model_git_sha = parse_git_sha_from_description(model_description)
        if model_git_sha:
            log.info("Model version git_sha: %s", model_git_sha)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir_path = Path(tmpdir)
            artefacts = download_run_artifacts(client, run_id, tmpdir_path)

            model: xgb.XGBClassifier = joblib.load(artefacts[SOURCE_XGB_ARTIFACT])
            labels = joblib.load(artefacts[SOURCE_LABELS_ARTIFACT]).classes_
            metadata: dict = {}
            metadata_path = artefacts[SOURCE_METADATA_ARTIFACT]
            if metadata_path.exists():
                metadata = json.loads(metadata_path.read_text())

            problems = verify_manifest(
                model, labels, metadata, model_git_sha, local_git_sha
            )
            if problems:
                for problem in problems:
                    log.error("Manifest verification failed: %s", problem)
                raise UploadError("champion model manifest verification failed")
            log.info("Champion model manifest verified OK")

            from botocore.config import Config

            s3 = boto3.client(
                "s3",
                region_name=AWS_REGION,
                config=Config(connect_timeout=10, read_timeout=120),
            )
            with tempfile.TemporaryDirectory() as convert_dir:
                tar_path = convert_to_sagemaker_tarball(model, Path(convert_dir))
                model_data_url = publish_to_s3(
                    s3, BUCKET, tar_path, args.model_version, args.force
                )

    except UploadError as exc:
        log.error("%s", exc)
        return 1

    log.info("=" * 60)
    log.info("Model uploaded to: %s", model_data_url)
    log.info(
        "Use this terraform command:",
    )
    log.info(
        "  terraform apply -var='sagemaker_enabled=true' -var='sagemaker_model_data_url=%s'",
        model_data_url,
    )
    log.info("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
