"""Single source of truth for the anomaly-detection time window.

Training and inference must cut the same window or the model sees a different
feature distribution than it learned. Both sides import these constants, and
training stamps them into the artifact metadata so a stale artifact cannot be
loaded silently.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer (got {raw!r})") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be positive (got {value})")
    return value


# Default 600s matches the historical inference window (the training side was
# 60s, which produced a silent train/serve skew).
WINDOW_SECONDS = _positive_int("ML_WINDOW_SECONDS", 600)
STEP_SECONDS = _positive_int("ML_STEP_SECONDS", max(1, WINDOW_SECONDS // 2))
FALLBACK_WINDOW_SECONDS = _positive_int(
    "ML_FALLBACK_WINDOW_SECONDS", max(WINDOW_SECONDS, WINDOW_SECONDS * 6)
)

METADATA_FILENAME = "training_metadata.json"


def load_training_metadata(artifact_dir: Path) -> dict:
    """Read and return the training metadata, or raise if it is missing."""
    path = Path(artifact_dir) / METADATA_FILENAME
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("training_metadata.json must contain an object")
    return data
