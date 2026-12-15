"""Handles atm-metrics Kafka messages.

Validates the message, writes to the metrics table, and routes
malformed messages to ingestion_errors.

Called by the consumer router for every message on atm-metrics topic.
Metrics are NOT embedded into ChromaDB — only event-type logs are.
"""

from __future__ import annotations

import json
import logging
from datetime import timezone

import psycopg2.extras

from backend.kafka.handlers.validation import (
    InvalidMessage,
    parse_timestamp,
    require_finite_number,
    require_str,
)
from backend.src.ingestion.write_helper import get_cursor
from backend.src.analytics.analytics_router import increment_event_counter

log = logging.getLogger(__name__)

REQUIRED_FIELDS = {
    "message_id",
    "timestamp",
    "source",
    "entity_id",
    "metric_name",
    "metric_value",
}

# Cap stored malformed payloads: consumer accepts up to 10 MB messages, and
# truncating here bounds ingestion_errors growth per bad message.
MAX_RAW_INPUT_CHARS = 2000

# execute_values template (single %s replaced with the value rows) — used by
# the consumer to flush a whole poll batch in one INSERT + COMMIT.
METRIC_BATCH_INSERT_SQL = """
INSERT INTO metrics
    (timestamp, source, entity_id, metric_name, metric_value, payload, message_id)
VALUES %s
ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING
"""


def handle_metric(
    msg: dict,
    row_buffer: "list[tuple] | None" = None,
    pending_effects: "list | None" = None,
) -> bool:
    """Handle one atm-metrics message.

    When row_buffer is provided, the DB row is appended to it instead of being
    inserted immediately — the consumer flushes the whole poll batch in a
    single batched transaction (write_batch/execute_values). When
    pending_effects is also provided, the analytics counter is appended
    there as a callable for the consumer to run only after the flush
    succeeds (KAF-16); otherwise it runs inline, as before.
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
        entity_id = require_str(msg, "entity_id")
        metric_name = require_str(msg, "metric_name")
        message_id = require_str(msg, "message_id")
        metric_value = require_finite_number(msg, "metric_value")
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
        entity_id,
        metric_name,
        metric_value,
        psycopg2.extras.Json(msg.get("payload") or {}),
        message_id,
    )
    if row_buffer is not None:
        row_buffer.append(row)
    else:
        try:
            with get_cursor(commit=True) as cur:
                cur.execute(
                    """
                    INSERT INTO metrics
                        (timestamp, source, entity_id, metric_name, metric_value, payload, message_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING
                    """,
                    row,
                )
        except Exception as exc:
            log.error(
                "DB write failed for metric (name=%s): %s", msg.get("metric_name"), exc
            )
            return False

    # Bucket by UTC hour — an offset-bearing producer timestamp must not
    # skew the analytics bucket toward its local offset.
    hour_bucket = ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
    if row_buffer is not None and pending_effects is not None:
        pending_effects.append(lambda: increment_event_counter(source, hour_bucket))
    else:
        increment_event_counter(source, hour_bucket)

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
        log.warning("Routed malformed metric to ingestion_errors: %s", error_detail)
    except Exception as exc:
        log.error("Failed to write ingestion_error: %s", exc)
