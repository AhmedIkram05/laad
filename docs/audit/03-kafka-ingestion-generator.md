> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 03 — Kafka / Ingestion / Generator

## Summary

| Severity | Count |
| --- | --- |
| Critical | 5 |
| High | 10 |
| Medium | 24 |
| Low | 5 |
| Nit | 5 |
| **Total** | **49** |

Scope reviewed: `backend/kafka/` (consumer, producer, deduplicator, dlq, chroma_buffer, anomaly_syncer, handlers), `backend/src/ingestion/` (write_helper, utils, all parsers), `backend/generator/` (config, emitters, anomaly_injectors, continuous_generator, training_dataset), plus the relevant tests and the consuming schema/docs used as evidence.

Notes:

- The global `backend/tests/conftest.py` fixture replaces `kafka` with a `MagicMock`, so almost no test exercises real kafka-python commit/future/header semantics (see F-46).
- Both `event_handler.py` and `metric_handler.py` were exercised directly to confirm F-04/F-05 raise `AttributeError`; the Prometheus value parser was exercised to confirm F-27/F-28/F-29.
- The offline parsers are never imported by a production module (F-37), so parser defects are latent relative to the live Kafka path.

## Findings

### F-01 [CRITICAL] Consumer commits offsets after a failed batch flush

- **Location:** `backend/kafka/consumer.py:440-460`
- **Category:** data-integrity
- **Severity:** Critical
- **Evidence:**

```python
if event_rows:
    if flush_rows(event_rows, EVENT_BATCH_INSERT_SQL, TOPIC_EVENTS):
        event_rows.clear()
        dedup.mark_batch(event_ids)
    else:
        processed -= len(event_rows)
        errors += len(event_rows)
        event_rows.clear()
...
if records:
    consumer.commit()
```

- **Impact:** When Postgres is down or the batch is rejected, the rows are cleared but `consumer.commit()` still advances the offsets. The redelivery the comments promise never happens: the poll batch is permanently lost. This violates the "at-least-once … zero data loss" claim in `docs/README-full.md:322` and silences it in logs (only an error line).
- **Fix:** Commit only when all non-empty buffers flushed successfully. On failure do not commit/clear; retry the batch with backoff (or `seek` back to the batch start). Count/alert instead of decrementing `processed`.

### F-02 [CRITICAL] One non-conforming row poisons the entire poll batch

- **Location:** `backend/kafka/consumer.py:277-296`, `backend/kafka/handlers/metric_handler.py:84-91`
- **Category:** data-integrity
- **Severity:** Critical
- **Evidence:**

```python
# metric_handler.py
row = (
    ts,
    msg["source"],
    msg["entity_id"],
    msg["metric_name"],
    metric_value,
    psycopg2.extras.Json(msg.get("payload") or {}),
)
# consumer.py
conn = get_conn()
write_batch(conn, sql, rows)
```

- **Impact:** `REQUIRED_FIELDS` checks key *presence*, not type/emptiness. A message with `"entity_id": null`, `"source": null`, `"metric_name": null` or `"severity": {"x":1}` passes validation, then fails `execute_values` (NOT NULL/adaptation). Because the whole poll batch is one `execute_values`, every good row in that up-to-500-row batch fails with it; combined with F-01 the offsets are then committed and all rows are lost. This is a poison-message amplification path.
- **Fix:** Validate/coerce every row before buffering (non-empty `str` for `source`, `entity_id`, `metric_name`; primitive for `severity`). On batch failure, retry row-by-row and route only the failing rows to the DLQ so one bad record cannot discard a batch.

### F-03 [CRITICAL] Non-object JSON crashes the consumer

- **Location:** `backend/kafka/consumer.py:384-395`
- **Category:** logic
- **Severity:** Critical
- **Evidence:**

```python
msg = _deserialise(raw_msg.value)
if msg is None:
    ...
    continue

message_id = msg.get("message_id", "")
```

- **Impact:** `_deserialise` only rejects invalid JSON. Valid JSON that is not an object (`[1,2]`, `"text"`, `123`, `true`) returns a list/str/int/bool and the next line calls `.get`, raising `AttributeError` outside any handler `try`. The exception escapes the poll loop, closing the consumer; the offset was not committed, so on restart the same message is redelivered and crashes again — a permanent poison-pill loop.
- **Fix:** After deserialisation, `if not isinstance(msg, dict): route to ingestion_errors/DLQ; continue`.

### F-04 [CRITICAL] Numeric/date timestamp raises `AttributeError` and kills the consumer

- **Location:** `backend/kafka/handlers/event_handler.py:57-63`, `backend/kafka/handlers/metric_handler.py:70-76`
- **Category:** error-handling
- **Severity:** Critical
- **Evidence:**

```python
ts = msg["timestamp"]
if isinstance(ts, str):
    ts = datetime.fromisoformat(ts)
if ts.tzinfo is None:          # int/float/date -> AttributeError
    ts = ts.replace(tzinfo=timezone.utc)
except (ValueError, TypeError) as exc:   # AttributeError not caught
```

- **Impact:** Verified directly: `{"timestamp": 1700000000}` (epoch seconds, a very common producer format) raises `AttributeError: 'int' object has no attribute 'tzinfo'`. The handler's `except` does not catch `AttributeError`, so the exception escapes into `run_consumer`, killing the process. On restart the uncommitted offset redelivers the same message → crash loop.
- **Fix:** Reject any timestamp that is neither `str` nor `datetime` before touching `.tzinfo` (route to ingestion_errors), and widen the catch to include `AttributeError` (or use a single normaliser).

### F-05 [CRITICAL] Null/non-string `entity_id` crashes the metric handler

- **Location:** `backend/kafka/handlers/metric_handler.py:111-113`
- **Category:** error-handling
- **Severity:** Critical
- **Evidence:**

```python
entity_id = msg.get("entity_id", "")
if entity_id.startswith("ATM-"):
    track_unique_atm(entity_id)
```

- **Impact:** `entity_id` being `null` passes `REQUIRED_FIELDS` (key present) and is appended to `metric_rows`, then `.startswith` raises `AttributeError: 'NoneType' object has no attribute 'startswith'`. The consumer exits (poison pill again). Verified directly.
- **Fix:** `if isinstance(entity_id, str) and entity_id.startswith("ATM-"):`, and validate `entity_id`/`metric_name`/`source` as non-empty strings before buffering.

### F-06 [HIGH] Partial Chroma windows are never flushed until process shutdown

- **Location:** `backend/kafka/chroma_buffer.py:107-118,190-192`; `backend/kafka/consumer.py:488-489`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
self._buffers[atm_id].append({...})
if len(self._buffers[atm_id]) >= WINDOW_SIZE:
    self._flush_atm(atm_id)
...
finally:
    chroma.flush_all()
    consumer.close()
```

- **Impact:** Events are embedded only when a single ATM accumulates `WINDOW_SIZE` (10) events, or at process shutdown. A low-traffic ATM (or the A1-A7 trickle) may wait hours, and a crash/restart loses every partial window. RAG answers are stale for recent events, and the consumer's `finally` is the only flush point.
- **Fix:** Add a time-based flush (e.g. periodic `flush_all` in the poll loop / background thread) and cap the total buffer size. Persist to a durable queue or flush each poll batch.

### F-07 [HIGH] `_flush_atm` pops events before the upsert; failures silently discard them

- **Location:** `backend/kafka/chroma_buffer.py:120-177`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
def _flush_atm(self, atm_id: str) -> None:
    events = self._buffers.pop(atm_id, [])
    if not events:
        return
    try:
        ...
        self._collection.upsert(...)
    except Exception as exc:
        log.warning("ChromaDB flush failed for %s: %s", atm_id, exc)
```

- **Impact:** The buffer entry is removed before any network call. If Chroma or Ollama fails, the exception is logged and the events are gone (nothing re-inserts them). This is silent telemetry loss, and the unit test at `test_kafka_chroma_buffer.py:255-286` asserts exactly this lossy behaviour.
- **Fix:** Keep events on failure (`self._buffers[atm_id].extend(events)` or pop only after success), retry with bounded backoff, and dead-letter after N attempts.

### F-08 [HIGH] AnomalySyncer marks rows synced before the Chroma flush succeeds

- **Location:** `backend/kafka/anomaly_syncer.py:186-191`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
if newly_synced:
    self._mark_synced(newly_synced)

if synced_count > 0:
    self._chroma_buffer.flush_all()
    log.info("Synced %d anomalies to ChromaDB", synced_count)
```

- **Impact:** `add_event` only buffers; the actual `upsert` happens in `flush_all`. If `flush_all` fails (Chroma down), every id is already in Redis with a 7-day TTL and in `_synced_ids`, so those anomalies are never retried and are permanently missing from RAG.
- **Fix:** Flush first and mark only the ids that the flush actually persisted; make `flush_all` return success/failure (or raise), and keep unsynced ids pending on failure.

### F-09 [HIGH] `AnomalySyncer` only ever queries the latest 100 rows, starving older unsynced anomalies

- **Location:** `backend/kafka/anomaly_syncer.py:103-109,114-127`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```sql
SELECT id, detected_at, anomaly_type, atm_id, severity, title, explanation
FROM anomalies
WHERE anomaly_type IS NOT NULL
  AND atm_id IS NOT NULL
ORDER BY detected_at DESC LIMIT 100
```

```python
already = self._already_synced([row["id"] for row in rows])
return [... for row in rows if row["id"] not in already]
```

- **Impact:** Once the newest 100 anomalies are synced, the query keeps returning those same 100 and filtering them all out; anomaly #101 and older can never be selected, even though retention keeps 7 days of rows. In this system anomalies are produced frequently, so the RAG index silently stops receiving new anomalies beyond the first 100.
- **Fix:** Use a keyset/cursor over `id`/`detected_at` with a persisted high-water mark, or query `detected_at > last_synced_at ORDER BY detected_at ASC LIMIT N`, or persist `synced_at` in the DB.

### F-10 [HIGH] Producer discards the send Future; asynchronous failures are dropped

- **Location:** `backend/kafka/producer.py:100-106`
- **Category:** error-handling
- **Severity:** High
- **Evidence:**

```python
self._producer.send(
    topic,
    value=msg,
    headers=[(k, v.encode("utf-8")) for k, v in headers.items()],
)
except KafkaError as exc:
    log.error("Failed to send to %s: %s", topic, exc)
```

- **Impact:** `KafkaProducer.send` is asynchronous. Broker-side failures (message too large, timeout after retries, buffer exhaustion surfaced later, auth errors) are stored on the returned Future, which is discarded. `flush()` does not raise them either, so `send_event`/`send_metric` report success while records are lost. `emit_tick` therefore cannot detect a dead pipeline.
- **Fix:** Attach `future.add_errback(...)` (count/metric/log/raise) or `future.get(timeout=...)` and propagate failures; consider `enable_idempotence=True` and a bounded error counter.

### F-11 [HIGH] A3/A6 injectors emit 90/120 minutes of backdated metrics on every live call

- **Location:** `backend/generator/anomaly_injectors.py:234-289,557-599`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
for i in range(90):
    tick_t = t - timedelta(minutes=90 - i)
    ...
for i in range(120):
    tick_t = t - timedelta(minutes=120 - i)
```

- **Impact:** Every A3/A6 injection inserts a fresh 90- or 120-minute historical series (360 metrics) ending ~1 minute before "now". With a 1-hour cooldown, the same windows are repeatedly re-inserted with new values, creating duplicate/overlapping history. Detectors re-fire on stale windows and the DB grows without bound. The module docstring claims "one message per invocation", which is false.
- **Fix:** Emit one progressive step per call (state in `_anomaly_state`, already stubbed) using the current tick's timestamp, or clamp backdating to a single point and emit forward.

### F-12 [HIGH] Dead Letter Queue is never used; failed messages are committed and dropped

- **Location:** `backend/kafka/dlq.py:30-57`; `backend/kafka/consumer.py:459-460`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
# dlq.py — no production caller (only its own docstring/tests reference it)
def push_to_dlq(...)
...
# consumer.py — every processed or failed batch is committed
if records:
    consumer.commit()
```

- **Impact:** `push_to_dlq`/`get_dlq_length` have no callers in `backend/`, so the "failed messages retry 3× before Redis Stream DLQ" claim in `docs/README-full.md:306` is untrue. Deserialisation and validation failures are written to `ingestion_errors` and then the offset is committed; there is no replay path and no retry budget.
- **Fix:** Route deserialise/validation/batch failures to `push_to_dlq` (with `maxlen`) before committing, and add a replay worker; otherwise delete the module and correct the docs.

### F-13 [HIGH] `backoff` is unbound on the first failed tick, crashing the generator

- **Location:** `backend/generator/continuous_generator.py:171-179`
- **Category:** logic
- **Severity:** High
- **Evidence:**

```python
while not _shutdown_requested:
    t = now_utc()
    try:
        emit_tick(producer, t, anomaly_last)
        backoff = TICK_SECONDS
    except Exception as exc:
        log.error("Tick failed: %s", exc, exc_info=True)
        backoff = min(60, backoff * 2)
    time.sleep(backoff)
```

- **Impact:** If the first `emit_tick` raises (Kafka down, DB hiccup, injector bug), the `except` block reads `backoff` before assignment and raises `UnboundLocalError`. The generator process dies instead of backing off. The test at `test_generator_coverage.py:316-348` explicitly documents and works around this.
- **Fix:** Initialise `backoff = TICK_SECONDS` before the loop and reset it only after a successful tick.

### F-14 [HIGH] Chroma embedding/upsert runs inline in the poll loop with no timeout

- **Location:** `backend/kafka/chroma_buffer.py:117-118,164-168`; `backend/kafka/consumer.py:420-435`
- **Category:** concurrency
- **Severity:** High
- **Evidence:**

```python
if len(self._buffers[atm_id]) >= WINDOW_SIZE:
    self._flush_atm(atm_id)   # -> SemanticChunker + Ollama + Chroma upsert
...
if topic == TOPIC_EVENTS:
    ok = event_handler.handle_event(msg, chroma, row_buffer=event_rows)
```

- **Impact:** Every 10th event performs network round-trips (Ollama embeddings, Chroma) synchronously inside message handling, with no explicit timeout. A slow/hung Ollama or Chroma stalls ingestion for the duration; exceeding kafka-python's default `max_poll_interval_ms` (5 min) triggers a rebalance and duplicates via redelivery.
- **Fix:** Move embedding/upsert to a bounded background worker/queue; set connect/read timeouts on the Ollama and Chroma clients; keep the poll loop non-blocking.

### F-15 [HIGH] Producer sends without a message key, so per-ATM ordering is not preserved

- **Location:** `backend/kafka/producer.py:100-104`; `backend/kafka/consumer.py:408-421`
- **Category:** data-integrity
- **Severity:** High
- **Evidence:**

```python
self._producer.send(
    topic,
    value=msg,
    headers=[...],
)   # no key=atm_id/entity_id
```

- **Impact:** Topics have 3 partitions (`docker-compose.yml`), and without a key kafka-python distributes messages round-robin. Events for the same ATM are spread across partitions and interleave arbitrarily; consumers/window queries that implicitly assume arrival order can see out-of-order series. Retries with default `max_in_flight_requests_per_connection > 1` can also reorder. A7 is specifically about out-of-order data, so losing ordering control undermines the detector.
- **Fix:** Pass `key=(msg.get("atm_id") or msg.get("entity_id") or "").encode()` and set `enable_idempotence=True` or `max_in_flight_requests_per_connection=1` where ordering matters.

### F-16 [MEDIUM] Dedup check and mark are separate, non-atomic Redis operations

- **Location:** `backend/kafka/deduplicator.py:117-132`; `backend/kafka/consumer.py:396-406,445`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

```python
if message_id and (message_id in batch_ids or dedup.is_duplicate(message_id)):
    ...
    event_ids.append(message_id)
...
dedup.mark_batch(event_ids)
```

```python
def is_duplicate(self, message_id): ... return bool(client.exists(...))
```

- **Impact:** The consumer does `EXISTS` per message and only `SET`s after the DB flush. Two consumers overlapping during a rebalance (or a retry overlapping a slow flush) can both see "not seen" and both insert. `check_and_mark` (SET NX) exists but is unused.
- **Fix:** Claim each id with `SET NX` at intake, and release/retain claims if the flush fails; or enforce idempotency in the database.

### F-17 [MEDIUM] A crash between flush and commit duplicates the batch; the sink has no idempotency key

- **Location:** `backend/kafka/consumer.py:440-460`; `backend/src/database/schema.sql:11-34`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
if flush_rows(event_rows, EVENT_BATCH_INSERT_SQL, TOPIC_EVENTS):
    event_rows.clear()
    dedup.mark_batch(event_ids)
...
if records:
    consumer.commit()
```

- **Impact:** If the process dies after the Postgres commit but before `consumer.commit()`, the batch is redelivered. Dedup is best-effort (Redis TTL 1 h, in-memory fallback resets on restart) and `events`/`metrics` have no `message_id`/unique constraint, so duplicates land permanently. "At-least-once" is satisfied only by tolerating duplicate rows, which the schema does not.
- **Fix:** Persist `message_id` with a unique index and `ON CONFLICT DO NOTHING`, or use a transactional outbox, so redelivery is idempotent.

### F-18 [MEDIUM] Dedup key namespace, type coercion, TTL and fallback weaknesses

- **Location:** `backend/kafka/deduplicator.py:30,44,80-88,117-132`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
DEDUP_TTL_SECONDS = 3600
self._key_prefix = "kafka:dedup:id"
...
duplicate = message_id in self._seen   # int id vs str keys never matches
```

- **Impact:** Events and metrics share one key namespace (an id reused across topics silently skips the second message). Non-string ids (`123`) never match the `str` in-memory keys and can collide with `"123"` in Redis. TTL 1 h means redelivery after a longer outage duplicates. Redis-down fallback is process-scoped, so restart loses all marks.
- **Fix:** Namespace by topic (`kafka:dedup:{topic}:{id}`), normalise `str(message_id)`, align TTL with Kafka retention, and back the marks with DB uniqueness.

### F-19 [MEDIUM] Detection lock TTL equals the trigger interval and can expire mid-sweep

- **Location:** `backend/kafka/consumer.py:167-204`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

```python
LOCK_TIMEOUT_S = max(ANOMALY_INTERVAL_S, 5)
...
acquired = client.set(LOCK_KEY, token, nx=True, ex=LOCK_TIMEOUT_S)
```

- **Impact:** With the default 30 s interval the lock expires after 30 s. `_trigger_anomaly_detection` + `_trigger_anomaly_sync` run inline and may exceed 30 s on a loaded DB/Chroma, allowing a second consumer to start a concurrent sweep (duplicate anomaly writes/Chroma syncs). The comment claims a longer TTL is safe but the TTL is not longer.
- **Fix:** Set the TTL well above the worst-case sweep (e.g. 5× interval) and periodically extend it, or run detection in a worker fenced by the owner token.

### F-20 [MEDIUM] `consumer.commit()` is unguarded; a rebalance raises and terminates the consumer

- **Location:** `backend/kafka/consumer.py:459-460`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

```python
if records:
    consumer.commit()
```

- **Impact:** `CommitFailedError` (partition revoked mid-commit) is not caught. It propagates out of the loop, the `finally` closes the consumer, and the process exits — requiring container restart on a normal rebalance, with a redelivery window.
- **Fix:** Wrap in `try/except CommitFailedError` and continue (the new owner will process the partition), logging the rebalance.

### F-21 [MEDIUM] Producer singleton creation is not thread-safe

- **Location:** `backend/kafka/producer.py:117-124`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

```python
_producer_instance = None

def get_producer() -> ATMProducer:
    global _producer_instance
    if _producer_instance is None:
        _producer_instance = ATMProducer()
    return _producer_instance
```

- **Impact:** Two threads can both observe `None` and create two `KafkaProducer`s; one is overwritten and leaked (broker connections/threads). The class is documented as "Thread-safe", but construction is not.
- **Fix:** Guard with a module-level `threading.Lock()` (double-checked) or construct at import.

### F-22 [MEDIUM] Live-loop shutdown never flushes/closes the producer

- **Location:** `backend/generator/continuous_generator.py:162-179`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

```python
backfill(producer, BACKFILL_MINUTES)
if _shutdown_requested:
    producer.close()
    return
...
while not _shutdown_requested:
    ...
```

- **Impact:** `producer.close()` is only called in the post-backfill early return. A SIGTERM during the live loop exits the loop and returns without `flush()`/`close()`, so in-flight async sends are lost and the producer's sockets/threads are abandoned. `emit_tick` flushes each tick, but messages produced after the last flush (anomaly injection path also calls flush via emit_tick) and errors are not observed.
- **Fix:** Wrap the live loop in `try/finally: producer.close()`.

### F-23 [MEDIUM] `GENERATOR_SEED` does not seed the emitters/injectors

- **Location:** `backend/generator/continuous_generator.py:54-55`; `backend/generator/emitters.py:20`; `backend/generator/anomaly_injectors.py:21`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

```python
seed_val = int(GENERATOR_SEED) if GENERATOR_SEED else None
rng = random.Random(seed_val)
# emitters.py
if random.random() < 0.35:   # module-global random, not rng
```

- **Impact:** The seed only controls anomaly selection/cooldown (`rng`), while all baseline emission and entity selection use the unseeded module-level `random`. Runs logged as `seed=42` are not reproducible, defeating the stated purpose of `GENERATOR_SEED`.
- **Fix:** Thread the seeded `rng` into emitters/injectors, or `random.seed(seed_val)` at startup (and use one source of randomness).

### F-24 [MEDIUM] The "exponential" backoff never grows

- **Location:** `backend/generator/continuous_generator.py:174-178`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
try:
    emit_tick(producer, t, anomaly_last)
    backoff = TICK_SECONDS        # reset every success
except Exception:
    backoff = min(60, backoff * 2)  # always 2*TICK_SECONDS when failing repeatedly
```

- **Impact:** Each failure computes `backoff * 2` from the last successful `TICK_SECONDS`, so repeated failures retry every 2 seconds instead of backing off to 60 s. Even after F-13 is fixed, the retry is not exponential.
- **Fix:** Keep `backoff` outside the try, reset to `TICK_SECONDS` only on success, and sleep after the except.

### F-25 [MEDIUM] A1 always uses the same hard-coded correlation id

- **Location:** `backend/generator/anomaly_injectors.py:49`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
atm = random.choice(ATMS)
corr_id = "corr-0030-nnet-disc-0001"
```

- **Impact:** Every A1 injection for every ATM at every time shares `corr-0030-nnet-disc-0001`. Correlation-based grouping (`idx_events_correlation`, detection and RAG queries) conflates unrelated incidents across the fleet and history. A2-A7 generate per-injection UUIDs.
- **Fix:** `corr_id = str(uuid4())` per injection (optionally keep a stable prefix), matching the other injectors.

### F-26 [MEDIUM] `transaction_success_rate` uses inconsistent units

- **Location:** `backend/generator/anomaly_injectors.py:455,474,493,526`; `:201-202`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
"transaction_success_rate": 100,  # A5 (percent)
"transaction_success_rate": 0.0,  # A2 (fraction)
```

- **Impact:** A value of 100 and a value of 0.0 are both interpreted by detectors/ML features as the same column. A model trained on one convention misclassifies the other (A2 "0.0" and A5 "100" are indistinguishable scales). `training_dataset.py` also emits 100/72/50.
- **Fix:** Standardise on one scale (prefer 0.0–1.0) across `anomaly_injectors`, `training_dataset`, and detectors; add a validation assertion.

### F-27 [MEDIUM] Prometheus parser turns a thousands separator into a decimal

- **Location:** `backend/src/ingestion/parsers/prometheus.py:80-85`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
if "," in cleaned and "." not in cleaned:
    cleaned2 = cleaned.replace(",", ".")   # "1,234" -> 1.234
else:
    cleaned2 = cleaned.replace(",", "")
```

- **Impact:** A quoted value `"1,234"` (a thousands separator) is parsed as 1.234, off by 1000×. The existing tests only cover `"1,234.56"` (which takes the else branch), so the bug is untested. Metrics silently corrupt downstream thresholds/anomalies.
- **Fix:** Disambiguate: a single comma followed by exactly 3 digits with no dot is a thousands separator; otherwise treat it as a decimal separator (or reject ambiguous input explicitly).

### F-28 [MEDIUM] CSV parsers silently shift columns on unquoted commas

- **Location:** `backend/src/ingestion/parsers/prometheus.py:37-52,70-95` (same pattern in `gcp_cloud_metrics.py:41-57`, `windows_os.py:41-53`)
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
reader = csv.reader(StringIO(line))
row = next(reader)
if len(row) < len(PROMETHEUS_HEADERS):
    raise ValueError("incomplete row")
data = dict(zip(PROMETHEUS_HEADERS, row))
```

- **Impact:** Verified: an unquoted `metric_value=1,5` splits into two CSV fields, shifting every subsequent column; the parser happily returns `metric_value=1.0` with the wrong `service_name`/`pod_name`/`help_text`. The comma-decimal support added at lines 80-85 only works when the value is quoted, and the parser does not validate that the expected field count/positions match.
- **Fix:** Reject rows with more than the header count or with a non-numeric `metric_value` after CSV parsing (before zip), or require quoted text fields; consider pandas/`csv.DictReader` over the whole file instead of per-line parsing.

### F-29 [MEDIUM] NaN/inf accepted as metric values

- **Location:** `backend/src/ingestion/parsers/prometheus.py:64-68`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
try:
    return float(s)   # float("NaN") and float("inf") succeed
except Exception:
    pass
```

- **Impact:** Verified: `"NaN"` → `nan`, `"inf"` → `inf`. These are written to `metrics.metric_value DOUBLE PRECISION`; downstream aggregations, z-scores and model features propagate NaN/inf (or silently drop rows). The same hazard exists for JSON input, since Python's `json.loads` accepts the non-standard `NaN`/`Infinity` and `float()` passes them through in `metric_handler.py:61`.
- **Fix:** Use `math.isfinite(metric_value)` before buffering/inserting (and reject non-finite in both parser and handler paths).

### F-30 [MEDIUM] `ingestion_errors.raw_input` is unbounded

- **Location:** `backend/kafka/handlers/event_handler.py:48-54,128-140`; `backend/kafka/handlers/metric_handler.py:51-58,123-135`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```python
_route_to_ingestion_errors(
    source=msg.get("source", "UNKNOWN"),
    error_detail=f"Missing required fields: {missing}",
    raw_input=json.dumps(msg),   # entire message
)
```

- **Impact:** The consumer accepts messages up to `max_partition_fetch_bytes=10485760` (10 MB) and does not bound the JSON. A malformed or hostile 10 MB message is serialised and stored verbatim in `ingestion_errors`, per message; repeated failures bloat the DB and can exhaust memory/disk. Only the deserialise path truncates to 500 bytes.
- **Fix:** Truncate `raw_input` to a fixed size (e.g. 4–8 KB) in one shared helper, and cap consumer message size.

### F-31 [MEDIUM] Unbounded payload text is embedded into Chroma/RAG context

- **Location:** `backend/kafka/chroma_buffer.py:137,202-205`; `backend/kafka/handlers/event_handler.py:102-117`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```python
text_with_prefix = "\n".join(f"ATM: {atm_id} | {e['text']}" for e in events)
...
kv = ", ".join(f"{k}={v}" for k, v in list(payload.items())[:5])
```

- **Impact:** Payload values are attacker/producer-controlled and unbounded; they are embedded and returned as RAG context. A large payload inflates embedding cost/latency, and injected instructions ("ignore previous…") become part of the model context (prompt injection/data poisoning). No length or content sanitisation exists on the event path.
- **Fix:** Truncate each payload value and the total document length; sanitise/control characters; consider excluding free-text payload from embeddings or marking it untrusted in the prompt.

### F-32 [MEDIUM] Anomaly sync state does N+1 Redis calls and grows without bound

- **Location:** `backend/kafka/anomaly_syncer.py:64-95`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

```python
return known | {aid for aid in anomaly_ids if client.exists(self._sync_state_key(aid))}
...
for aid in anomaly_ids:
    client.set(self._sync_state_key(aid), 1, ex=SYNC_STATE_TTL_SECONDS)
```

- **Impact:** Every 30 s cycle performs up to 100 `EXISTS` round-trips plus up to 100 `SET` round-trips while holding a DB connection; `self._synced_ids` is never pruned, so memory grows for the life of the consumer. As anomaly volume grows this becomes a measurable latency/memory leak.
- **Fix:** Use a pipeline for `exists`/`set` (or `mget`), and prune `_synced_ids` by TTL/age or rely on Redis/DB state.

### F-33 [MEDIUM] Health endpoint reports healthy regardless of pipeline state

- **Location:** `backend/kafka/consumer.py:247-274,303-306`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

```python
if self.path == "/health":
    self.send_response(200)
    ...
    self.wfile.write(b'{"status":"ok"}')
```

- **Impact:** The `/health` handler always returns 200; it does not check the Kafka poll loop, DB, Redis, or Chroma. A consumer stalled in a long detection sweep or unable to reach Postgres (but still looping) is reported healthy, so ECS keeps routing/not restarting it. (If `run_consumer` exits, the process dies and the container restarts, so this is mainly a liveness blind spot for stalls.)
- **Fix:** Track a last-successful-poll/heartbeat timestamp and return 503 if stale, or expose readiness separately from liveness.

### F-34 [MEDIUM] Lenient/ambiguous dateutil timestamp parsing in the parsers

- **Location:** `backend/src/ingestion/utils.py:28-33`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
if _dateutil_parser is not None:
    dt = _dateutil_parser.parse(timestamp_str)
    if _dateutil_tz is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dateutil_tz.UTC)
```

- **Impact:** Verified with the pinned `python-dateutil`: `"2026"` → `2026-12-03 00:00` (today's month/day), `"09:15"` → today's date at 09:15, `"03/05/2026"` → March 5 (US order), `"05/03/2026"` → May 3. Malformed or DD/MM/YYYY timestamps silently become plausible but wrong instants instead of being rejected, corrupting windows and anomaly timing. (`dateutil` is a required dependency in `backend/requirements.txt:1`, so this path is always active.)
- **Fix:** Require ISO-8601 (`datetime.fromisoformat`, `Z` normalisation) and a documented short list of explicit formats; reject ambiguous/partial input rather than guessing.

### F-35 [MEDIUM] `sync_once` reports buffered anomalies as synced

- **Location:** `backend/kafka/anomaly_syncer.py:159-193`; `backend/kafka/chroma_buffer.py:176-177`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
self._chroma_buffer.add_event(...)
newly_synced.append(anomaly["id"])
synced_count += 1
...
return {"synced": synced_count, "status": "success"}
```

- **Impact:** `add_event` only appends to an in-memory buffer; the upsert can fail later inside `flush_all`, which swallows the exception. Monitoring and the consumer log ("N anomalies synced") therefore report success while Chroma received nothing. Combined with F-08 this hides permanent data loss.
- **Fix:** Return actual upsert counts from `flush_all` (or raise) and report those; log/skip failed ids.

### F-36 [MEDIUM] A non-string severity drops the whole Chroma window

- **Location:** `backend/kafka/chroma_buffer.py:126-135,179-188`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

```python
severities = [e.get("severity") for e in events if e.get("severity")]
...
p = priority.get(sev.upper(), 0)   # sev may be int/dict
```

- **Impact:** `sev.upper()` raises `AttributeError` for a non-string severity (e.g. a producer sends `"severity": 3` or an object). Because `_flush_atm` already popped the events and catches all exceptions, the whole window (up to 10 events) is discarded for one bad field.
- **Fix:** Guard `isinstance(sev, str)` in `_get_dominant_severity` (and coerce in `handle_event`), so one field cannot drop the window.

### F-37 [MEDIUM] The offline parsers are not wired into any production path

- **Location:** `backend/src/ingestion/parsers/*.py` (no production importer)
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

```text
$ grep -rn "ingestion.parsers" backend --include=*.py | grep -v backend/tests
(no output)
```

- **Impact:** `docs/README-full.md:197` and the module docstrings describe a pipeline where the consumer "parses via 7 source-specific parsers"; in reality the consumer calls `event_handler`/`metric_handler`, which do ad-hoc mapping, and the parsers/`write_helper` batch classes are only used by tests. Consequently the extensive parser test suite gives confidence about code that never runs in production, while real mapping lives elsewhere.
- **Fix:** Either wire the parsers into an ingestion loader/consumers (and share validation with the handlers), or delete/mark them as offline tooling and correct the docs.

### F-38 [MEDIUM] `EventDataParser`/`MetricDataParser` flush is all-or-nothing and clears on failure

- **Location:** `backend/src/ingestion/parsers/base_parser.py:194-240,250-294`
- **Category:** data-integrity
- **Severity:** Medium
- **Evidence:**

```python
except Exception:
    logger.exception("Failed to flush EventDataParser buffer")
    for row in self._buffer:
        self.insert_ingestion_error("flush_failed", str(row), ...)
finally:
    ...
    self._buffer.clear()
```

- **Impact:** One bad row fails the whole `execute_values` batch; the loop then writes each row's `str(...)` to `ingestion_errors` (not the original payload, and not replayable) and the buffer is cleared unconditionally. There is no retry and no partial success, so the data is lost from the events/metrics tables even though it is logged.
- **Fix:** Retry the batch, then fall back to row-by-row inserts so only the failing rows are rejected; retain rejected rows in a dead-letter structure rather than a `str(row)` log line.

### F-39 [MEDIUM] `write_helper` classifies transients by substring matching

- **Location:** `backend/src/ingestion/write_helper.py:58-84`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

```python
except (psycopg2.OperationalError, psycopg2.DatabaseError) as e:
    msg = str(e).lower()
    transient = any(k in msg for k in ("deadlock", "could not serialize",
        "could not obtain lock", "canceling statement due to user request", "lock"))
```

- **Impact:** `psycopg2.DatabaseError` is the parent of every data error, and matching on localized/English substrings is brittle: it can retry non-retryable errors (wasting up to 5 attempts) and miss transient ones whose message wording differs (other locales, new server versions). The broad `Exception` branch below also silently converts programming errors into "unexpected write_batch" retries.
- **Fix:** Inspect `e.pgcode`/`e.diag.sqlstate` against the known transient codes (`40001`, `40P01`, `55P03`, `57014`) and retry only those; keep the generic branch non-retrying.

### F-40 [LOW] Module-level `signal.signal` in the generator

- **Location:** `backend/generator/continuous_generator.py:50-51`
- **Category:** concurrency
- **Severity:** Low
- **Evidence:**

```python
signal.signal(signal.SIGTERM, _graceful_shutdown)
signal.signal(signal.SIGINT, _graceful_shutdown)
```

- **Impact:** Importing this module from a non-main thread (e.g. a worker, a test runner, an embedding host) raises `ValueError: signal only works in main thread`. Any future reuse from a thread breaks at import.
- **Fix:** Register handlers inside `main()`.

### F-41 [LOW] Dead `_in_backfill` flag and `BACKFILL_MODE` config

- **Location:** `backend/generator/continuous_generator.py:41,99-106,135`; `backend/generator/config.py:13-17`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```python
_in_backfill = False
...
_in_backfill = True
...
_in_backfill = False
```

```python
BACKFILL_MODE = os.getenv("BACKFILL_MODE", "false").lower() in (...)
```

- **Impact:** `_in_backfill` is written but never read; `BACKFILL_MODE` is never imported. They suggest controls that do not exist and mislead operators.
- **Fix:** Remove both, or use them to gate backfill/anomaly behaviour.

### F-42 [LOW] Dead progressive-anomaly state in the injectors

- **Location:** `backend/generator/anomaly_injectors.py:16,26-34`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```python
_anomaly_state: dict[str, dict] = {}

def _get_progressive_state(key: str) -> dict:
    if key not in _anomaly_state:
        _anomaly_state[key] = {"atm": random.choice(ATMS), ...}
    return _anomaly_state[key]
```

- **Impact:** Nothing calls `_get_progressive_state`; the "progressive" throttling described in the docstring does not exist (A3/A6 emit all 90/120 steps at once, F-11). Dead code hides the discrepancy.
- **Fix:** Implement the state machine (and fix F-11) or delete the dead code and update the docstring.

### F-43 [LOW] `config.py` crashes at import on malformed numeric env vars

- **Location:** `backend/generator/config.py:9-17`
- **Category:** robustness
- **Severity:** Low
- **Evidence:**

```python
TICK_SECONDS = int(os.getenv("TICK_SECONDS", "1"))
...
ANOMALY_PROB = float(os.getenv("ANOMALY_PROB", "0.002"))
```

- **Impact:** A typo such as `TICK_SECONDS=1s` raises `ValueError` at module import, before `main()` can log or default; the container exits with no useful message. Same for `CHROMA_PORT`/`CHROMA_WINDOW_SIZE` in `chroma_buffer.py:34-37`.
- **Fix:** Parse with a helper that logs and falls back to the default on invalid values.

### F-44 [LOW] `training_dataset` writes non-atomically and uses duplicated/inconsistent constants

- **Location:** `backend/generator/training_dataset.py:32-33,872-920`
- **Category:** resource
- **Severity:** Low
- **Evidence:**

```python
with open(out, "w") as f:
    f.write("[\n")
    ...
    f.write("\n]\n")
```

- **Impact:** An exception/OOM/interrupt mid-generation leaves a truncated, invalid JSON file at the final path (next run overwrites it, but readers may see a corrupt file meanwhile). Default encoding is locale-dependent, and `TICK_SECONDS = 1` duplicates (but ignores) `generator.config.TICK_SECONDS`, so the dataset can disagree with runtime generation.
- **Fix:** Write to a temp file and `os.replace` on success; pass `encoding="utf-8"`; import the shared constants.

### F-45 [NIT] Stale/misleading docstrings and docs

- **Location:** `backend/generator/anomaly_injectors.py:1-7`; `backend/kafka/chroma_buffer.py:1-8`; `docs/README-full.md:306,322`
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

```python
"""...A3 and A6 throttle to one message per invocation..."""
"""...Uses LangChain SemanticChunker with nomic-embed-text to chunk..."""
```

- **Impact:** A3/A6 emit 360 messages per call (tests assert this); Chroma is upserted without embeddings, so Chroma's own default embedding function is used, not `nomic-embed-text` (Ollama is only used for chunking). The README claims retry+DLQ and zero data loss. These misdescriptions make the audit/ops picture wrong.
- **Fix:** Update the docstrings/README to match the implementation (or fix the implementation).

### F-46 [NIT] Test fixture globally replaces the `kafka` module with a MagicMock

- **Location:** `backend/tests/conftest.py:68-84`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

```python
for mod_name in ["kafka", "kafka.errors", "kafka.producer", "kafka.consumer"]:
    sys.modules[mod_name] = _kafka_mock
```

- **Impact:** No test exercises real `KafkaConsumer.commit`, `KafkaProducer.send` Future semantics, rebalance errors, or header encoding. The consumer/producer bugs above (F-01, F-03, F-10, F-20) cannot be caught by this suite.
- **Fix:** Keep mocks for unit tests but add a broker-backed integration suite (testcontainers) that asserts commit/redelivery and send-failure behaviour.

### F-47 [NIT] A test encodes the generator `backoff` crash as expected behaviour

- **Location:** `backend/tests/unit/test_generator_coverage.py:316-348`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

```python
"""...the source code has ``backoff = min(60, backoff * 2)`` in the
except block, but ``backoff`` is only assigned on the *success* path.
So the first tick *must* succeed to initialise ``backoff``..."""
```

- **Impact:** The suite deliberately avoids the crash path instead of failing on it, so a production first-tick failure (F-13) ships green. This is false confidence.
- **Fix:** Fix the bug and add a test where the very first tick raises and the loop still continues.

### F-48 [NIT] "Stress"/concurrency tests use mocked producers and in-memory dedup only

- **Location:** `backend/tests/stress/test_kafka_throughput.py:1-8,70-100`; `backend/tests/unit/test_generator_concurrent_writes.py:19-33`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

```python
def test_concurrent_writes():
    mock = _mock_producer()   # MagicMock, not ATMProducer
    ...
    assert mock.flush.call_count == 5
```

- **Impact:** These do not test real producer thread-safety, backpressure, broker throughput, or dedup under concurrency. The test names and docstrings imply coverage that does not exist.
- **Fix:** Rename to "interface smoke tests", and add real-broker concurrency/backpressure tests for `ATMProducer` and the consumer group.

### F-49 [NIT] Chroma/parser tests lock in lossy behaviour and count-only assertions

- **Location:** `backend/tests/unit/test_kafka_chroma_buffer.py:255-286`; `backend/tests/unit/test_kafka_infra_coverage.py:113-120`; `backend/tests/unit/test_atm_app_parser.py:8-27`; `backend/tests/unit/test_prometheus_parser.py:6-34`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

```python
def test_flush_all_handles_upsert_error(self):
    ...
    buffer.flush_all()
    assert "ATM-GB-0001" not in buffer._buffers   # asserts silent loss
```

```python
cur.execute("SELECT COUNT(*) FROM events")
assert count == 3    # never checks which fields were mapped
```

- **Impact:** The tests assert that failed upserts discard data (F-07), and parser tests only assert row counts/acceptance, so wrong field mapping (e.g. `log_level` vs `severity`, entity fallback) passes. This is exactly the "false confidence" pattern the audit targets.
- **Fix:** Assert that failed flushes do not lose events (retry/requeue), and assert mapped column values (timestamp UTC, source, severity, entity, metric value) for each parser.
