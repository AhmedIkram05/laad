"""Prometheus CSV metrics parser.

Parses a single CSV line (matching Assets/Synthetic Data/prometheus_metrics.csv)
and returns a metric mapping for insertion into `metrics` table.
"""

from __future__ import annotations

import csv
import math
from io import StringIO
import re
from typing import Optional, Dict, Any
from .base_parser import MetricDataParser
from backend.src.ingestion.utils import parse_to_utc_iso


PROMETHEUS_HEADERS = [
    "timestamp",
    "metric_name",
    "metric_type",
    "metric_value",
    "service_name",
    "pod_name",
    "container_id",
    "label_area",
    "label_env",
    "help_text",
]

# A lone comma followed by exactly three digits (and no dot) is a thousands
# separator: "1,234" means 1234, not 1.234 (audit KAF-27). A comma in any
# other position is a decimal separator: "1,5" means 1.5.
_THOUSANDS_RE = re.compile(r"^[+-]?\d{1,3}(,\d{3})+$")


def _parse_metric_value(raw: Optional[str]) -> float:
    if raw is None:
        raise ValueError("invalid metric_value")
    s = raw.strip()
    if not s:
        raise ValueError("invalid metric_value")
    # Disallow alphabetic characters other than exponent 'e' or 'E'.
    # This prevents values like '890iembre' being coerced to 890.0, and
    # rejects NaN/Infinity spellings before float() can accept them.
    if re.search(r"(?i)[a-df-z]", s):
        raise ValueError("invalid metric_value_contains_letters")
    cleaned = s.replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        if _THOUSANDS_RE.match(cleaned):
            cleaned = cleaned.replace(",", "")
        elif cleaned.count(",") == 1:
            cleaned = cleaned.replace(",", ".")
        else:
            raise ValueError("invalid metric_value")
    elif "," in cleaned:
        # Both separators present: commas are thousands separators.
        cleaned = cleaned.replace(",", "")
    try:
        value = float(cleaned)
    except ValueError:
        raise ValueError("invalid metric_value") from None
    if not math.isfinite(value):
        raise ValueError("non-finite metric_value")
    return value


class PrometheusParser(MetricDataParser):
    def parse_line(self, line: str) -> Optional[Dict[str, Any]]:
        """Parse one Prometheus text line into a metric dict, or None."""
        if not line:
            raise ValueError("empty line")

        reader = csv.reader(StringIO(line))
        try:
            row = next(reader)
        except Exception:
            raise ValueError("invalid csv")

        # If header line, skip
        if row and row[0] == "timestamp":
            raise ValueError("header")

        if len(row) < len(PROMETHEUS_HEADERS):
            raise ValueError("incomplete row")

        # Reject rows with extra non-empty fields (audit KAF-28): an
        # unquoted comma in a value shifts every later column. The
        # committed samples carry one trailing empty "_anomaly" field,
        # which is tolerated and dropped.
        if len(row) > len(PROMETHEUS_HEADERS):
            if any(field.strip() for field in row[len(PROMETHEUS_HEADERS) :]):
                raise ValueError("too many fields")
            row = row[: len(PROMETHEUS_HEADERS)]

        data = dict(zip(PROMETHEUS_HEADERS, row))

        ts = parse_to_utc_iso(data.get("timestamp"))
        if not ts:
            raise ValueError("invalid timestamp")

        metric_value = _parse_metric_value(data.get("metric_value"))

        entity = (
            data.get("pod_name") or data.get("container_id") or data.get("service_name")
        )

        metric_name = data.get("metric_name")
        if not metric_name:
            raise ValueError("missing metric_name")

        payload = {
            k: v
            for k, v in data.items()
            if k not in ("timestamp", "metric_name", "metric_value")
        }

        return {
            "timestamp": ts,
            "source": "PROMETHEUS",
            "entity_id": entity or "unknown",
            "metric_name": metric_name,
            "metric_value": metric_value,
            "payload": __import__("json").dumps(payload),
        }
