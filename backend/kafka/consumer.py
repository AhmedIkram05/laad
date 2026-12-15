"""Kafka consumer service for the ATM platform.

Reads from two topics:
  - atm-events:   routes to event_handler -> PostgreSQL + ChromaDB
  - atm-metrics:  routes to metric_handler -> PostgreSQL

Deduplicates messages by message_id (Redis per-message keys with TTL,
in-memory LRU fallback).
Triggers anomaly detection after each batch (rate-limited to 30 seconds).
Routes malformed messages to ingestion_errors table.

The MLAnomalyDetector is cached at module level and reused across detection
cycles to avoid repeated model loading overhead.

Run as a standalone Docker service:
    python -m backend.kafka.consumer

Environment variables:
    KAFKA_BOOTSTRAP_SERVERS      Default: localhost:9092
    KAFKA_CONSUMER_GROUP         Default: atm-platform-consumer
    KAFKA_AUTO_OFFSET_RESET      Default: earliest
    KAFKA_POLL_TIMEOUT_MS        Default: 1000
    ANOMALY_TRIGGER_INTERVAL_S   Default: 30
    CHROMA_HOST                  Default: localhost
    CHROMA_PORT                  Default: 8000
    OLLAMA_BASE_URL              Default: http://localhost:11434
    CHROMA_WINDOW_SIZE           Default: 10
    CHROMA_FLUSH_INTERVAL_S      Default: 60
    CHROMA_MAX_BUFFERED_EVENTS   Default: 10000
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
import time
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler

from kafka import KafkaConsumer
from backend.kafka.chroma_buffer import ChromaBuffer
from backend.kafka.deduplicator import Deduplicator
from backend.kafka.handlers import event_handler, metric_handler
from backend.kafka.handlers.event_handler import (
    _route_to_ingestion_errors as route_raw_ingestion_errors,
)
from backend.kafka.handlers.event_handler import EVENT_BATCH_INSERT_SQL
from backend.kafka.handlers.metric_handler import METRIC_BATCH_INSERT_SQL
from backend.kafka.dlq import push_to_dlq
from backend.src.anomaly_detection.ml.ml_detector import MLAnomalyDetector
from backend.src.cache import get_redis_client
from backend.src.database.connection import get_conn, release_conn
from backend.src.ingestion.write_helper import write_batch
from backend.src.observability.tracing import setup_tracing
from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

log = logging.getLogger(__name__)


def _kafka_security_kwargs() -> dict:
    """Kafka client security options from env (INF-06); see producer.py."""
    kwargs: dict = {}
    protocol = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT").strip()
    if protocol and protocol != "PLAINTEXT":
        kwargs["security_protocol"] = protocol
        if protocol.startswith("SASL"):
            kwargs["sasl_mechanism"] = os.getenv("KAFKA_SASL_MECHANISM", "PLAIN")
            kwargs["sasl_plain_username"] = os.getenv("KAFKA_SASL_USERNAME", "")
            kwargs["sasl_plain_password"] = os.getenv("KAFKA_SASL_PASSWORD", "")
    cafile = os.getenv("KAFKA_SSL_CAFILE", "").strip()
    if cafile:
        kwargs["ssl_cafile"] = cafile
    return kwargs


logging.basicConfig(level=logging.INFO, format="%(asctime)s [CONSUMER] %(message)s")

setup_tracing("atm-consumer")

_tracer = trace.get_tracer("laad.kafka")
_propagator = TraceContextTextMapPropagator()

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
CONSUMER_GROUP = os.getenv("KAFKA_CONSUMER_GROUP", "atm-platform-consumer")
AUTO_OFFSET_RESET = os.getenv("KAFKA_AUTO_OFFSET_RESET", "earliest")
POLL_TIMEOUT_MS = int(os.getenv("KAFKA_POLL_TIMEOUT_MS", "1000"))
ANOMALY_INTERVAL_S = int(os.getenv("ANOMALY_TRIGGER_INTERVAL_S", "30"))
try:
    CHROMA_FLUSH_INTERVAL_S = max(
        0.1, float(os.getenv("CHROMA_FLUSH_INTERVAL_S", "60"))
    )
except (TypeError, ValueError):
    CHROMA_FLUSH_INTERVAL_S = 60.0

TOPIC_EVENTS = "atm-events"
TOPIC_METRICS = "atm-metrics"

_running = True
_cached_detector: "MLAnomalyDetector | None" = None

# Pipeline health state for /health (audit KAF-33). Updated by the poll
# loop; read by the health-server thread. Defaults are healthy so the
# startup window (before the first poll) still reports ok.
_consumer_health: dict = {
    "last_poll_at": None,
    "last_flush_ok": True,
    "redis_available": None,
    "dedup": None,
}
# A poll loop silent for longer than this is stalled (the detection
# sweep runs inline, so give it generous headroom over the 1s poll).
HEALTH_POLL_STALE_S = float(os.getenv("KAFKA_HEALTH_POLL_STALE_S", "120"))


def _health_payload() -> tuple[int, dict]:
    """Return (http_status, payload) for GET /health from loop state."""
    now = time.monotonic()
    last_poll_at = _consumer_health.get("last_poll_at")
    poll_age_s = None if last_poll_at is None else round(now - last_poll_at, 3)
    redis_available = _consumer_health.get("redis_available")
    dedup = _consumer_health.get("dedup")
    if dedup is not None:
        # Peek at the cached probe result only; never ping from the
        # health thread (that would perturb dedup's probe cadence).
        redis_available = getattr(dedup, "_use_redis", redis_available)
    payload = {
        "status": "ok",
        "last_flush_ok": bool(_consumer_health.get("last_flush_ok", True)),
        "poll_age_s": poll_age_s,
        "redis_available": redis_available,
    }
    stale = poll_age_s is not None and poll_age_s > HEALTH_POLL_STALE_S
    if stale or not payload["last_flush_ok"]:
        payload["status"] = "degraded"
        return 503, payload
    return 200, payload


def _handle_sigterm(signum, frame):
    global _running
    log.info("SIGTERM received — shutting down consumer.")
    _running = False


def _deserialise(raw: bytes) -> dict | None:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        log.warning("Failed to deserialise message: %s", exc)
        return None
    if not isinstance(value, dict):
        # JSON scalars/arrays are not valid telemetry records. Reject them
        # here so downstream code never calls dict methods on a non-dict.
        log.warning("Dropping non-object Kafka payload (type=%s)", type(value).__name__)
        return None
    return value


def _extract_parent(headers) -> Context:
    """Extract W3C context from raw Kafka header tuples for parent linkage.

    Header values arrive as bytes; decode defensively and tolerate either
    byte or str keys. Without a usable traceparent (e.g. messages produced
    before this rollout) the result is an invalid context and the consume
    span simply starts a fresh local trace.
    """
    carrier = {}
    for key, value in headers or []:
        key = key.decode("utf-8", "replace") if isinstance(key, bytes) else key
        value = value.decode("utf-8", "replace") if isinstance(value, bytes) else value
        if key and value is not None:
            carrier[str(key)] = value
    return _propagator.extract(carrier=carrier)


def _trigger_anomaly_detection() -> None:
    """Run the interval-guarded detection sweep inside an atm.detect stage span.

    Detection sweeps the DB window (not the individual message) and is gated
    by ANOMALY_TRIGGER_INTERVAL_S + the Redis lock, so this span is its own
    trace rather than a child of any consume span (plan §4.2). Attributes are
    real summary fields from the detector cycle — IDs and counts only.

    NOTE: the sweep runs INLINE in the poll loop — no messages are polled
    while it runs. The stall is bounded by the detector's DB query cost and
    the SageMaker client's explicit connect/read timeouts (ml_detector), not
    by Kafka settings; if sweeps grow past a few seconds, move this to a side
    thread fenced by the same Redis lock.
    """
    global _cached_detector
    with _tracer.start_as_current_span("atm.detect") as span:
        try:
            from backend.src.anomaly_detection.ml.ml_detector import MLAnomalyDetector
            from backend.src.alerts.pubsub import publish_anomaly

            if _cached_detector is None:
                _cached_detector = MLAnomalyDetector()
            span.set_attribute(
                "laad.detect.models_loaded",
                bool(getattr(_cached_detector, "_loaded", False)),
            )
            n = _cached_detector.detect_and_save()
            span.set_attribute("laad.detect.anomalies_saved", n)
            if n:
                log.info("Anomaly detector: %d anomalies saved.", n)
                anomalies = _cached_detector._get_recent_anomalies(n)
                span.set_attribute(
                    "laad.detect.sources_fired",
                    ",".join(sorted({a.get("source", "?") for a in anomalies})),
                )
                span.set_attribute(
                    "laad.detect.anomaly_types",
                    ",".join(sorted({a.get("anomaly_type", "?") for a in anomalies})),
                )
                for anomaly in anomalies:
                    publish_anomaly(anomaly)
            sm = getattr(_cached_detector, "sm_crosscheck", None)
            if sm:
                span.set_attribute("laad.sm_crosscheck.ok", bool(sm.get("ok")))
                span.set_attribute("laad.sm_crosscheck.endpoint", sm["endpoint"])
                span.set_attribute("laad.sm_crosscheck.latency_ms", sm["latency_ms"])
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            log.warning("Anomaly detection failed: %s", exc)


_cached_syncer = None

LOCK_KEY = "lock:anomaly_detection"
# TTL must never go non-positive (Redis raises on ex<=0) and must not expire
# mid-sweep, which previously let a second consumer start while the first
# still ran. Ownership-checked release (below) makes a longer TTL safe.
LOCK_TIMEOUT_S = max(ANOMALY_INTERVAL_S * 4, 20)

_RELEASE_LOCK_LUA = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


def _acquire_detection_lock() -> tuple[bool, "str | None"]:
    """Attempt to acquire a distributed lock via Redis SET NX EX.

    Returns (should_run, token): token identifies this owner and is required
    to release the lock; should_run is False only when another consumer holds
    the lock. Falls back to (True, None) — proceed without a lock — when
    Redis is unavailable.
    """
    client = get_redis_client()
    if client is None:
        log.debug("Redis unavailable — skipping distributed lock for anomaly detection")
        return True, None

    token = str(uuid.uuid4())
    try:
        acquired = client.set(LOCK_KEY, token, nx=True, ex=LOCK_TIMEOUT_S)
        if acquired:
            log.debug("Acquired anomaly detection lock")
        else:
            log.debug("Anomaly detection lock held by another consumer — skipping")
        return bool(acquired), token if acquired else None
    except Exception as e:
        log.warning(f"Redis lock acquisition failed, proceeding without lock: {e}")
        return True, None


def _release_detection_lock(token: "str | None") -> None:
    """Release the distributed detection lock only if we still own it.

    The compare-and-delete Lua script prevents a consumer whose TTL expired
    from deleting a lock now held by someone else.
    """
    if not token:
        return
    client = get_redis_client()
    if client is None:
        return
    try:
        client.eval(_RELEASE_LOCK_LUA, 1, LOCK_KEY, token)
        log.debug("Released anomaly detection lock")
    except Exception as e:
        log.warning(f"Failed to release detection lock: {e}")


def _trigger_anomaly_sync() -> None:
    """Sync UNKNOWN/NORMAL anomalies from DB to ChromaDB (own stage span)."""
    global _cached_syncer
    with _tracer.start_as_current_span("atm.anomaly.sync") as span:
        try:
            from backend.kafka.anomaly_syncer import AnomalySyncer

            if _cached_syncer is None:
                _cached_syncer = AnomalySyncer()
            result = _cached_syncer.sync_once()
            span.set_attribute("laad.sync.synced", result.get("synced", 0))
            span.set_attribute("laad.sync.status", result.get("status", "unknown"))
            if result.get("synced", 0) > 0:
                log.info(
                    "Anomaly syncer: %d anomalies synced to ChromaDB", result["synced"]
                )
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            log.warning("Anomaly sync failed: %s", exc)


def _start_health_server() -> None:
    """Start a lightweight HTTP health server on port 8081 for ECS target group checks.

    GET /health returns 200 {"status": "ok", ...} while the poll loop is
    advancing and the last batch flush succeeded; otherwise 503 with
    {"status": "degraded", ...} (audit KAF-33). Runs as daemon thread.
    """

    class _HealthHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/health":
                status_code, payload = _health_payload()
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode("utf-8"))
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, fmt, *args) -> None:
            log.debug("Health server: %s", fmt % args)

    try:
        server = HTTPServer(
            ("0.0.0.0", int(os.getenv("KAFKA_HEALTH_PORT", "8081"))), _HealthHandler
        )
        log.info("Health server listening on 0.0.0.0:%d", server.server_port)
        server.serve_forever()
    except OSError as exc:
        log.warning("Health server failed to start: %s", exc)


def flush_rows(rows: list[tuple], sql: str, topic: str) -> bool:
    """Flush one poll-batch of buffered rows in a single batched transaction.

    Uses write_batch (execute_values) so a whole poll batch is one INSERT +
    one COMMIT instead of one per message. Returns False and logs on failure;
    the caller owns error bookkeeping.
    """
    if not rows:
        return True
    conn = None
    try:
        conn = get_conn()
        write_batch(conn, sql, rows)
        return True
    except Exception as exc:
        log.error("Batched %s write failed (%d rows): %s", topic, len(rows), exc)
        return False
    finally:
        if conn is not None:
            release_conn(conn)


def _run_pending_effects(effects: list, topic: str) -> None:
    """Run deferred post-insert side effects after a successful flush (KAF-16).

    A failing effect (e.g. analytics Redis) must not kill the poll loop
    or undo the flush bookkeeping; the row is durable and the failure is
    logged. Effects list is drained by the caller on both paths.
    """
    for effect in effects:
        try:
            effect()
        except Exception as exc:
            log.warning("Deferred %s side effect failed: %s", topic, exc)


def run_consumer() -> None:
    signal.signal(signal.SIGTERM, _handle_sigterm)
    signal.signal(signal.SIGINT, _handle_sigterm)

    # Start ECS health check server on a daemon thread
    health_thread = threading.Thread(target=_start_health_server, daemon=True)
    health_thread.start()
    log.info("Health server thread started")

    dedup = Deduplicator(max_size=10_000)
    _consumer_health["dedup"] = dedup
    chroma = ChromaBuffer()

    # Kafka connection with retry — up to 5 attempts, 10-second delay
    consumer = None
    for attempt in range(1, 6):
        try:
            consumer = KafkaConsumer(
                TOPIC_EVENTS,
                TOPIC_METRICS,
                bootstrap_servers=KAFKA_BOOTSTRAP,
                group_id=CONSUMER_GROUP,
                auto_offset_reset=AUTO_OFFSET_RESET,
                enable_auto_commit=False,
                value_deserializer=lambda raw: raw,
                max_poll_records=500,
                session_timeout_ms=30_000,
                heartbeat_interval_ms=10_000,
                fetch_min_bytes=1,
                max_partition_fetch_bytes=10485760,
                **_kafka_security_kwargs(),
            )
            log.info(
                "Kafka consumer connected (attempt %d/5). Bootstrap: %s",
                attempt,
                KAFKA_BOOTSTRAP,
            )
            break
        except Exception as e:
            log.error("Kafka connection failed (attempt %d/5): %s", attempt, e)
            if attempt < 5:
                time.sleep(10)
            else:
                log.critical("All 5 Kafka connection attempts failed — exiting")
                sys.exit(1)

    log.info(
        "Consumer started. Topics: %s, %s. Group: %s",
        TOPIC_EVENTS,
        TOPIC_METRICS,
        CONSUMER_GROUP,
    )

    last_anomaly_trigger = 0.0
    processed = 0
    errors = 0
    # Per-poll DB row buffers — flushed once per batch (single INSERT+COMMIT)
    # instead of one round-trip per message.
    event_rows: list[tuple] = []
    metric_rows: list[tuple] = []

    try:
        while _running:
            records = consumer.poll(timeout_ms=POLL_TIMEOUT_MS)
            _consumer_health["last_poll_at"] = time.monotonic()

            # Per-poll dedup bookkeeping. Marks are deferred until the flush
            # succeeds (at-least-once: a failed flush leaves the batch
            # uncommitted, so redelivered messages must not look already-seen);
            # batch_ids keeps in-batch duplicate skipping working meanwhile.
            # The check-then-deferred-mark window (audit KAF-16) is safe
            # for DB rows because the sink is idempotent: events/metrics
            # carry a partial UNIQUE index on message_id and both batch
            # inserts use ON CONFLICT (message_id) DO NOTHING, so two
            # consumers racing past is_duplicate still cannot double-insert.
            # Non-DB side effects (Chroma buffer, analytics counters) are
            # likewise deferred: handlers append them to pending_effects
            # and they run only after that topic's flush succeeds, so a
            # failed flush + redelivery cannot duplicate them either.
            # Residual window: a crash after a successful flush but
            # before commit can still redeliver; Redis dedup marks (taken
            # right after the flush) normally suppress reprocessing, and
            # ChromaBuffer dedups by message_id while buffered.
            dlq_ok = True
            batch_ids: set[str] = set()
            event_ids: list[str] = []
            metric_ids: list[str] = []
            event_effects: list = []
            metric_effects: list = []

            for topic_partition, messages in records.items():
                topic = topic_partition.topic

                for raw_msg in messages:
                    if raw_msg.value is None:
                        # Tombstone (null value, e.g. a compaction delete
                        # marker): nothing to deserialise, not an error.
                        log.debug(
                            "Skipping tombstone message (topic=%s, offset=%s).",
                            topic,
                            raw_msg.offset,
                        )
                        continue

                    msg = _deserialise(raw_msg.value)

                    if msg is None:
                        raw_detail = (
                            repr(raw_msg.value[:500])
                            if raw_msg.value is not None
                            else "None"
                        )
                        route_raw_ingestion_errors(
                            source="KAFKA_CONSUMER",
                            error_detail="Failed to deserialise message bytes",
                            raw_input=raw_detail,
                        )
                        # Route the undeliverable raw message to the Redis
                        # Stream DLQ so it can be inspected/replayed (audit KAF-12).
                        # Raw bytes (not the truncated repr above) are stored
                        # base64 by push_to_dlq. If the DLQ push fails, suppress
                        # this poll's offset commit so the message is redelivered
                        # rather than committed away with no durable copy.
                        if not push_to_dlq(
                            raw_msg.value,
                            "Failed to deserialise message bytes",
                            "KAFKA_CONSUMER",
                            topic=topic,
                        ):
                            dlq_ok = False
                        errors += 1
                        continue

                    message_id = msg.get("message_id", "")
                    if message_id:
                        # KAF-18: ids are normalised and topic-namespaced so an
                        # id reused across topics (or as int vs str) cannot
                        # silently skip the second message.
                        message_id = str(message_id)
                        batch_key = f"{topic}:{message_id}"
                    else:
                        batch_key = ""
                    if message_id and (
                        batch_key in batch_ids or dedup.is_duplicate(message_id, topic)
                    ):
                        log.debug("Duplicate message_id=%s — skipping.", message_id)
                        continue
                    if message_id:
                        batch_ids.add(batch_key)
                        if topic == TOPIC_EVENTS:
                            event_ids.append(message_id)
                        elif topic == TOPIC_METRICS:
                            metric_ids.append(message_id)

                    # Consume span joins the producer's trace via the injected
                    # traceparent; attrs are IDs/locations only — never bodies.
                    with _tracer.start_as_current_span(
                        "atm.event.consume",
                        context=_extract_parent(raw_msg.headers),
                        attributes={
                            "topic": topic,
                            "partition": raw_msg.partition,
                            "offset": raw_msg.offset,
                            "message_id": message_id,
                        },
                    ):
                        if topic == TOPIC_EVENTS:
                            ok = event_handler.handle_event(
                                msg,
                                chroma,
                                row_buffer=event_rows,
                                pending_effects=event_effects,
                            )
                        elif topic == TOPIC_METRICS:
                            ok = metric_handler.handle_metric(
                                msg,
                                row_buffer=metric_rows,
                                pending_effects=metric_effects,
                            )
                        else:
                            log.warning("Unknown topic: %s", topic)
                            ok = False

                    if ok:
                        processed += 1
                    else:
                        errors += 1
                        # Route the failed message to the DLQ before offsets are
                        # committed, so it is not silently dropped (audit KAF-12).
                        # A failed DLQ push suppresses this poll's commit, so
                        # the message is redelivered instead of lost.
                        if not push_to_dlq(
                            msg,
                            "Message handling failed",
                            topic,
                            topic=topic,
                        ):
                            dlq_ok = False

            # Flush buffered rows once per poll batch, before committing
            # offsets (at-least-once: a failed flush leaves the batch
            # uncommitted and the messages are redelivered).
            flush_ok = True
            if event_rows:
                if flush_rows(event_rows, EVENT_BATCH_INSERT_SQL, TOPIC_EVENTS):
                    event_rows.clear()
                    # Mark only after a successful flush: a failed flush must
                    # leave ids unmarked so redelivery reprocesses the batch.
                    dedup.mark_batch(event_ids, TOPIC_EVENTS)
                    _run_pending_effects(event_effects, TOPIC_EVENTS)
                else:
                    processed = max(0, processed - len(event_rows))
                    errors += len(event_rows)
                    event_rows.clear()
                    flush_ok = False
                event_effects.clear()
            if metric_rows:
                if flush_rows(metric_rows, METRIC_BATCH_INSERT_SQL, TOPIC_METRICS):
                    metric_rows.clear()
                    dedup.mark_batch(metric_ids, TOPIC_METRICS)
                    _run_pending_effects(metric_effects, TOPIC_METRICS)
                else:
                    processed = max(0, processed - len(metric_rows))
                    errors += len(metric_rows)
                    metric_rows.clear()
                    flush_ok = False
                metric_effects.clear()

            _consumer_health["last_flush_ok"] = flush_ok

            # Only advance offsets when every non-empty buffer was durably
            # written and every failed message reached the DLQ. A failed
            # flush or DLQ push must be redelivered, not committed away.
            if records and flush_ok and dlq_ok:
                try:
                    consumer.commit()
                except Exception as exc:
                    # A rebalance/fenced generation must not kill the loop;
                    # uncommitted offsets are redelivered (at-least-once).
                    log.error(
                        "Kafka commit failed; offsets will be redelivered: %s", exc
                    )

            now = time.monotonic()
            chroma.flush_if_due(CHROMA_FLUSH_INTERVAL_S)
            if processed > 0 and (now - last_anomaly_trigger) >= ANOMALY_INTERVAL_S:
                should_run, lock_token = _acquire_detection_lock()
                if should_run:
                    try:
                        log.info(
                            "Triggering anomaly detection (processed=%d, last_trigger=%.1fs ago)",
                            processed,
                            now - last_anomaly_trigger,
                        )
                        _trigger_anomaly_detection()
                        _trigger_anomaly_sync()
                    finally:
                        _release_detection_lock(lock_token)
                    last_anomaly_trigger = now
                else:
                    log.debug(
                        "Skipping anomaly detection — another consumer holds the lock"
                    )

            if processed % 500 == 0 and processed > 0:
                log.info("Processed %d messages (%d errors).", processed, errors)

    except KeyboardInterrupt:
        log.info("KeyboardInterrupt — shutting down consumer.")
    finally:
        log.info("Flushing ChromaDB buffer before shutdown...")
        chroma.flush_all(force=True)
        consumer.close()
        log.info(
            "Consumer shut down. Total processed: %d, errors: %d", processed, errors
        )


if __name__ == "__main__":
    run_consumer()
