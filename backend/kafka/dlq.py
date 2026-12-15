"""Dead Letter Queue (DLQ) for failed ingestion messages via Redis Streams.

Stores failed messages in a Redis Stream so they can be inspected and
replayed later. The consumer pushes failures here *before* committing
offsets (audit KAF-12), so a failed message is durable in the stream
instead of being silently dropped after a commit.

Replay is library-level only: `replay_dlq` re-injects a bounded batch of
entries back onto their original topic and removes an entry from the
stream only after the produce future resolves successfully. It is NOT
run automatically by the consumer loop; an operator runs it explicitly
(`python -m backend.kafka.dlq`) after fixing whatever caused the
failures, e.g.::

    python -m backend.kafka.dlq --batch-size 100

Entries whose raw payload is not a replayable JSON object (e.g. legacy
truncated reprs stored for undecodable bytes) are counted as skipped
and left in the stream for manual inspection. Bytes entries written by
the current consumer are base64 (see ``push_to_dlq``) and decode back
to their original JSON text on replay.

Usage:
    from backend.kafka.dlq import push_to_dlq

    push_to_dlq(msg, "Failed to parse", "atm-events", topic="atm-events")
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import logging
import time
from typing import Any

from backend.src.cache import get_redis_client

logger = logging.getLogger(__name__)

DLQ_STREAM = "ingestion:dlq"

TOPIC_EVENTS = "atm-events"
TOPIC_METRICS = "atm-metrics"
_KNOWN_TOPICS = (TOPIC_EVENTS, TOPIC_METRICS)


def push_to_dlq(
    raw_message: Any, error: str, source: str = "UNKNOWN", topic: str | None = None
) -> bool:
    """Push a failed message to the Redis Stream DLQ.

    Stored payload encodings: dicts/strs as before; raw ``bytes`` (the
    deserialisation-failure path) are base64-encoded losslessly with
    ``raw_message_encoding="base64"`` so replay can decode and re-inject
    them instead of storing an unreplayable ``repr``. Older entries have
    no encoding field and are replayed as plain JSON text, as before.
    """
    client = get_redis_client()
    if client is None:
        return False

    try:
        if isinstance(raw_message, (bytes, bytearray)):
            raw_value = base64.b64encode(bytes(raw_message)).decode("ascii")
            encoding = "base64"
        elif not isinstance(raw_message, str):
            raw_value = json.dumps(raw_message)
            encoding = "json"
        else:
            raw_value = raw_message
            encoding = "json"
        entry = {
            "raw_message": raw_value,
            "raw_message_encoding": encoding,
            "error": error,
            "source": source,
            "topic": topic or (source if source in _KNOWN_TOPICS else ""),
            "retry_count": "0",
            "status": "pending",
            "created_at": str(time.time()),
        }
        client.xadd(DLQ_STREAM, entry, maxlen=10000)
        logger.debug(f"Pushed message to DLQ: source={source}, error={error}")
        return True

    except Exception as e:
        logger.warning(f"Failed to push to DLQ: {e}")
        return False


def get_dlq_length() -> int:
    """Get the number of pending messages in the DLQ."""
    client = get_redis_client()
    if client is None:
        return 0

    try:
        return client.xlen(DLQ_STREAM)
    except Exception as e:
        logger.warning(f"Failed to get DLQ length: {e}")
        return 0


def _entry_topic(entry: dict, payload: dict) -> str:
    topic = entry.get("topic") or ""
    if isinstance(topic, bytes):
        topic = topic.decode("utf-8", "replace")
    if topic in _KNOWN_TOPICS:
        return topic
    source = entry.get("source") or ""
    if source in _KNOWN_TOPICS:
        return source
    # Older entries stored only the source; infer from the payload shape
    # (metric records carry metric_name/metric_value, event records do not).
    if "metric_name" in payload or "metric_value" in payload:
        return TOPIC_METRICS
    return TOPIC_EVENTS


def _send_and_wait(producer: Any, topic: str, payload: dict, timeout: float) -> None:
    """Produce one replayed message and wait for broker acknowledgement.

    Supports ATMProducer (send_event/send_metric returning a future) and
    a raw kafka-python producer (send(topic, value=...) returning a
    future). Raises on any delivery failure so the caller keeps the DLQ
    entry.
    """
    if topic == TOPIC_METRICS and hasattr(producer, "send_metric"):
        future = producer.send_metric(payload)
    elif topic == TOPIC_EVENTS and hasattr(producer, "send_event"):
        future = producer.send_event(payload)
    elif hasattr(producer, "send"):
        future = producer.send(topic, value=payload)
    else:  # pragma: no cover - defensive
        raise TypeError("producer has no send_event/send_metric/send method")
    if future is None:
        # ATMProducer._send returns None on a synchronous KafkaError. That
        # is a delivery failure, not an ack: raise so the caller keeps the
        # DLQ entry instead of deleting it unsent.
        raise RuntimeError(f"producer returned no future for topic={topic}")
    if hasattr(future, "get"):
        future.get(timeout=timeout)


def replay_dlq(
    producer: Any,
    batch_size: int = 100,
    timeout_s: float = 10.0,
    client: Any = None,
) -> dict:
    """Replay a bounded batch of DLQ entries back onto their topics.

    Reads the oldest ``batch_size`` entries, re-injects each replayable
    JSON-object payload via ``producer`` waiting for the ack, and removes
    the entry from the stream (XDEL) only on success. Failed sends and
    non-replayable entries are left in the stream.

    Returns {"replayed": int, "failed": int, "skipped": int}.
    """
    summary = {"replayed": 0, "failed": 0, "skipped": 0}
    if client is None:
        client = get_redis_client()
    if client is None:
        logger.warning("DLQ replay skipped: Redis unavailable")
        return summary
    if batch_size < 1:
        return summary

    try:
        entries = client.xrange(DLQ_STREAM, min="-", max="+", count=batch_size)
    except Exception as exc:
        logger.warning("DLQ replay read failed: %s", exc)
        return summary

    for entry_id, fields in entries or []:
        entry = {
            (k.decode("utf-8", "replace") if isinstance(k, bytes) else k): (
                v.decode("utf-8", "replace") if isinstance(v, bytes) else v
            )
            for k, v in dict(fields).items()
        }
        raw = entry.get("raw_message", "")
        if entry.get("raw_message_encoding") == "base64":
            # Deserialisation-failure entries: decode the stored bytes
            # back to the JSON text that could not be parsed at ingest.
            try:
                raw = base64.b64decode(raw, validate=True).decode("utf-8")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                summary["skipped"] += 1
                continue
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            summary["skipped"] += 1
            continue
        if not isinstance(payload, dict):
            summary["skipped"] += 1
            continue
        topic = _entry_topic(entry, payload)
        try:
            _send_and_wait(producer, topic, payload, timeout_s)
        except Exception as exc:
            logger.warning(
                "DLQ replay send failed (entry=%s, topic=%s): %s",
                entry_id,
                topic,
                exc,
            )
            summary["failed"] += 1
            continue
        try:
            client.xdel(DLQ_STREAM, entry_id)
        except Exception as exc:  # entry stays; a later replay is idempotent via message_id dedup/ON CONFLICT
            logger.warning("DLQ replay XDEL failed (entry=%s): %s", entry_id, exc)
            summary["failed"] += 1
            continue
        summary["replayed"] += 1
    return summary


def main(argv: list[str] | None = None) -> dict:
    """Operator entrypoint: replay one bounded DLQ batch and report counts."""
    parser = argparse.ArgumentParser(description="Replay DLQ entries onto Kafka topics")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--timeout-s", type=float, default=10.0)
    args = parser.parse_args(argv)

    from backend.kafka.producer import get_producer

    producer = get_producer()
    try:
        summary = replay_dlq(
            producer, batch_size=args.batch_size, timeout_s=args.timeout_s
        )
    finally:
        producer.close()
    print(json.dumps(summary))
    return summary


if __name__ == "__main__":
    main()
