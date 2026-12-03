"""Shared validation for untrusted Kafka payloads.

A malformed field used to reach `execute_values` and fail the whole poll
batch, forcing every good row in it to be redelivered forever. These helpers
reject wrong-shaped values before a row enters the write buffer.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any


class InvalidMessage(ValueError):
    """A field was present but had the wrong type or shape."""


def require_str(msg: dict, field: str, *, allow_empty: bool = False) -> str:
    value = msg.get(field)
    if not isinstance(value, str):
        raise InvalidMessage(f"{field} must be a string (got {type(value).__name__})")
    if not allow_empty and not value.strip():
        raise InvalidMessage(f"{field} must not be empty")
    return value


def optional_str(msg: dict, field: str, *, allow_empty: bool = True) -> str | None:
    value = msg.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidMessage(
            f"{field} must be a string or null (got {type(value).__name__})"
        )
    if not allow_empty and not value.strip():
        raise InvalidMessage(f"{field} must not be empty")
    return value


def parse_timestamp(value: Any) -> datetime:
    """Return a timezone-aware datetime from an ISO string or datetime."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise InvalidMessage(f"timestamp is not ISO-8601: {exc}") from exc
    else:
        raise InvalidMessage(
            f"timestamp must be an ISO string or datetime (got {type(value).__name__})"
        )
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def require_finite_number(msg: dict, field: str) -> float:
    """Coerce numeric strings (legacy payloads) and reject NaN/inf."""
    value = msg.get(field)
    if isinstance(value, bool):
        raise InvalidMessage(f"{field} must be a number (got bool)")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidMessage(f"{field} must be numeric (got {value!r})") from exc
    if not math.isfinite(number):
        raise InvalidMessage(f"{field} must be finite (got {value!r})")
    return number
