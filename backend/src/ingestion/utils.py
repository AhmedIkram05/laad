"""Utility helpers for ingestion pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
import logging
import re

logger = logging.getLogger(__name__)

# Kept for backwards compatibility with tests/importers that referenced the
# old dateutil handles. Timestamp parsing no longer uses dateutil: its
# lenient defaults silently turn partial/ambiguous input ("2026", "09:15",
# "03/05/2026") into plausible-but-wrong instants (audit KAF-34).
_dateutil_parser = None
_dateutil_tz = None

# Explicit, unambiguous formats accepted here (the formats the live emitters
# and the committed sample datasets actually produce):
#   - ISO-8601 with 'T': 2026-03-05T09:15:00[.ffffff][Z|±HH:MM|±HHMM|±HH]
#   - space-separated:   2026-03-05 09:15:00[.ffffff][tz]
#   - date only:         2026-03-05
# Anything else (year-only, time-only, DD/MM/YYYY, month names, ...) is
# rejected rather than guessed.
_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}"
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?"
    r"(?:Z|[+-]\d{2}(?::?\d{2})?)?)?$"
)

_STRPTIME_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M%z",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S.%f%z",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
)


def parse_to_utc_iso(timestamp_str: str) -> Optional[str]:
    """Parse an input timestamp string to UTC ISO-8601 format.

    Returns the ISO string (e.g. '2026-03-05T09:15:00+00:00') or None on
    failure. Only the explicit formats in _STRPTIME_FORMATS / _ISO_RE are
    accepted; naive values are treated as UTC. Ambiguous or partial input
    returns None instead of being guessed (audit KAF-34).
    """
    if not timestamp_str or not isinstance(timestamp_str, str):
        return None
    ts = timestamp_str.strip()
    if not _ISO_RE.match(ts):
        return None
    # Fast path: fromisoformat handles 'T'/space separators, fractional
    # seconds and colon offsets after normalising a trailing Z.
    normalized = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        dt = None
        for fmt in _STRPTIME_FORMATS:
            try:
                dt = datetime.strptime(ts, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()
