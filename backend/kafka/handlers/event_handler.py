"""Handles atm-events Kafka messages.

Validates the message, writes to the events table, adds to the
ChromaDB buffer, and routes malformed messages to ingestion_errors.

Called by the consumer router for every message on atm-events topic.
"""

from __future__ import annotations

import json
import logging
from datetime import timezone

import psycopg2.extras

from backend.kafka.chroma_buffer import ChromaBuffer, format_event_text
from backend.kafka.handlers.validation import (
    InvalidMessage,
    optional_str,
    parse_timestamp,
    require_str,
)
from backend.src.ingestion.write_helper import get_cursor
from backend.src.analytics.analytics_router import increment_event_counter

log = logging.getLogger(__name__)

REQUIRED_FIELDS = {"message_id", "timestamp", "source", "severity"}

# Cap stored malformed payloads: consumer accepts up to 10 MB messages, and
# truncating here bounds ingestion_errors growth per bad message.
MAX_RAW_INPUT_CHARS = 2000

# execute_values template (single %s replaced with the value rows) — used by
# the consumer to flush a whole poll batch in one INSERT + COMMIT.
EVENT_BATCH_INSERT_SQL = """
INSERT INTO events
    (timestamp, source, atm_id, correlation_id, transaction_id,
     event_type, severity, message, payload, message_id)
VALUES %s
ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING
"""


def _apply_post_insert_effects(
    chroma_buffer: ChromaBuffer,
    *,
    atm_id: str | None,
    text: str,
    ts_str: str,
    severity: str,
    anomaly_tag,
    message_id: str,
    source: str,
    hour_bucket: str,
) -> None:
    """Run the side effects that follow a durable events row (KAF-16).

    Called immediately in the non-buffered path, and by the consumer
    only after the poll batch's DB flush succeeds in the buffered path —
    so a failed flush (redelivery) cannot duplicate them.
    """
    if atm_id:
        chroma_buffer.add_event(
            atm_id=atm_id,
            text=text,
            timestamp=ts_str,
            severity=severity,
            anomaly_tag=anomaly_tag,
            message_id=message_id,
        )
    increment_event_counter(source, hour_bucket)


def handle_event(
    msg: dict,
    chroma_buffer: ChromaBuffer,
    row_buffer: "list[tuple] | None" = None,
    pending_effects: "list | None" = None,
) -> bool:
    """Handle one atm-events message.

    When row_buffer is provided, the DB row is appended to it instead of being
    inserted immediately — the consumer flushes the whole poll batch in a
    single batched transaction (write_batch/execute_values). When
    pending_effects is also provided (the consumer's buffered path), the
    post-insert side effects (Chroma buffer, analytics counters) are
    appended there as callables instead of running now; the consumer runs
    them only after the batch flush succeeds (KAF-16). Without
    pending_effects they run inline, as before.
    """
    missing = REQUIRED_FIELDS - set(msg.keys())
    if missing:
        _route_to_ingestion_errors(
            source=msg.get("source", "UNKNOWN"),
            error_detail=f"Missing required fields: {missing}",
            raw_input=json.dumps(msg),
        )
        return False

    try:
        source = require_str(msg, "source")
        severity = require_str(msg, "severity")
        message_id = require_str(msg, "message_id")
        atm_id = optional_str(msg, "atm_id")
        correlation_id = optional_str(msg, "correlation_id")
        transaction_id = optional_str(msg, "transaction_id")
        event_type = optional_str(msg, "event_type")
        message = optional_str(msg, "message", allow_empty=True)
        payload = msg.get("payload") or {}
        ts = parse_timestamp(msg["timestamp"])
    except InvalidMessage as exc:
        _route_to_ingestion_errors(
            source=str(msg.get("source") or "UNKNOWN"),
            error_detail=str(exc),
            raw_input=json.dumps(msg, default=str),
        )
        return False

    row = (
        ts,
        source,
        atm_id,
        correlation_id,
        transaction_id,
        event_type,
        severity,
        message,
        psycopg2.extras.Json(payload),
        message_id,
    )
    if row_buffer is not None:
        row_buffer.append(row)
    else:
        try:
            with get_cursor(commit=True) as cur:
                cur.execute(
                    """
                    INSERT INTO events
                        (timestamp, source, atm_id, correlation_id, transaction_id,
                         event_type, severity, message, payload, message_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING
                    """,
                    row,
                )
        except Exception as exc:
            log.error(
                "DB write failed for event (source=%s): %s", msg.get("source"), exc
            )
            return False

    text = format_event_text(msg) if atm_id else ""
    ts_str = msg["timestamp"] if isinstance(msg["timestamp"], str) else ts.isoformat()
    anomaly_tag = payload.get("_anomaly_tag") if isinstance(payload, dict) else None
    # Bucket by UTC hour — an offset-bearing producer timestamp must not
    # skew the analytics bucket toward its local offset.
    hour_bucket = ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
    if row_buffer is not None and pending_effects is not None:
        pending_effects.append(
            lambda: _apply_post_insert_effects(
                chroma_buffer,
                atm_id=atm_id,
                text=text,
                ts_str=ts_str,
                severity=severity,
                anomaly_tag=anomaly_tag,
                message_id=message_id,
                source=source,
                hour_bucket=hour_bucket,
            )
        )
    else:
        _apply_post_insert_effects(
            chroma_buffer,
            atm_id=atm_id,
            text=text,
            ts_str=ts_str,
            severity=severity,
            anomaly_tag=anomaly_tag,
            message_id=message_id,
            source=source,
            hour_bucket=hour_bucket,
        )

    return True


def _route_to_ingestion_errors(source: str, error_detail: str, raw_input: str) -> None:
    raw_input = raw_input[:MAX_RAW_INPUT_CHARS]
    try:
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO ingestion_errors (timestamp, source, error_detail, raw_input)
                VALUES (NOW(), %s, %s, %s)
                """,
                (source, error_detail, raw_input),
            )
        log.warning("Routed malformed event to ingestion_errors: %s", error_detail)
    except Exception as exc:
        log.error("Failed to write ingestion_error: %s", exc)
