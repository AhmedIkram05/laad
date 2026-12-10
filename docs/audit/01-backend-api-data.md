> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 01 — Backend API & Data Layer

## Summary

55 findings: **2 Critical, 6 High, 27 Medium, 19 Low (13 code + 6 test-gap), 1 Nit (test-gap)**. The most serious are the seeded `admin/admin` account and the known default JWT secret fallback; both are exploitable in a default deployment. The data layer also has a config-destroying startup seed, an unbounded analysis query, and a connection-pool/worker sizing mismatch that can exhaust PostgreSQL.

Scope reviewed: `backend/src/api/`, `backend/src/auth/`, `backend/src/admin/`, `backend/src/analysis/`, `backend/src/analytics/`, `backend/src/anomalies/`, `backend/src/database/`, `backend/src/cache/`, plus the deployment defaults that directly change their behavior (`backend/Dockerfile`, `docker-compose.yml`, `frontend/nginx.conf`). Tests were read only to identify false confidence. No source files were modified.

---

## Findings

### [Critical] Default admin account is seeded with password "admin"

- **Location:** `backend/src/database/init_db.py:61-76`, `backend/src/api/server.py:68-78`
- **Category:** security
- **Severity:** Critical
- **Evidence:**

```python
def seed_default_admin(conn) -> None:
    password_hash = bcrypt.hashpw(b"admin", bcrypt.gensalt()).decode()
    ...
    ("admin", password_hash, "admin", datetime.now(timezone.utc)),
```

```python
async def lifespan(app: FastAPI):
    logger.info("Starting up — initialising database")
    _ensure_db_initialized()
```

- **Impact:** `init_db()` is called from the app lifespan unconditionally, including when `LAAD_ENV=production` (production only skips the model check). Every fresh deployment therefore gets an administrator account with the publicly known password `admin`. Anyone who can reach the API gets full admin access (retention/wipe/training/user creation) immediately.
- **Fix:** Require an explicit bootstrap secret (e.g. `ADMIN_BOOTSTRAP_PASSWORD`) and refuse to start in production if it is unset; or only seed when the `users` table is empty and force a password change at first login. Never ship a hard-coded default credential.

### [Critical] Known default JWT secret passes the length check

- **Location:** `docker-compose.yml:194`, `backend/src/auth/auth_router.py:41-66`
- **Category:** security
- **Severity:** Critical
- **Evidence:**

```yaml
- JWT_SECRET_KEY=${JWT_SECRET_KEY:-dev-only-secret-change-in-production}
```

```python
secret_key = os.environ.get("JWT_SECRET_KEY")
...
if secret_key_bytes < MIN_SECRET_KEY_BYTES:   # 32
    raise RuntimeError(...)
```

- **Impact:** `dev-only-secret-change-in-production` is longer than 32 bytes, so the validation passes. If the environment variable is unset (the compose fallback, or an ECS task definition that forgot it), the signing key is public. An attacker can mint `{"sub":"admin","role":"admin","exp":...}` and `require_admin` will re-read the seeded admin row and grant access — full authentication bypass. This compounds the default-admin finding above.
- **Fix:** Remove the default entirely and require `JWT_SECRET_KEY` to be supplied; reject the placeholder/any known default in a denylist in production; rotate the secret and invalidate existing tokens if a default was ever used.

### [High] Retention configuration is reset to 7 days on every startup

- **Location:** `backend/src/database/init_db.py:79-91`, `backend/src/api/server.py:71-72`
- **Category:** logic
- **Severity:** High
- **Evidence:**

```python
INSERT INTO retention_config (id, retention_days, updated_at)
VALUES (1, %s, %s)
ON CONFLICT (id) DO UPDATE
SET retention_days = EXCLUDED.retention_days,
    updated_at = EXCLUDED.updated_at
```

- **Impact:** An administrator sets retention to 90/365 days, then the next restart/rescale overwrites it with 7 days. The hourly cleanup then deletes data the operator intended to keep — irreversible data loss after every deploy/restart.
- **Fix:** Use `ON CONFLICT (id) DO NOTHING` (insert only when the row is absent) so startup seeding never mutates an existing admin setting.

### [High] `/analysis/detailed` loads and ranks the entire anomalies table per request

- **Location:** `backend/src/analysis/analysis.py:927-934`, `backend/src/analysis/analysis_router.py:18-31`
- **Category:** resource / concurrency
- **Severity:** High
- **Evidence:**

```python
def main():
    sql_query = "SELECT * FROM anomalies"
    anomalies = query(sql_query)
    ranked_anomaly = rank_algorithm(anomalies)
    data = build_detailed_table(ranked_anomaly)
    return data
```

- **Impact:** Every call fetches every row (including the `explanation` JSON and all columns) and sorts in Python. There is no filter, pagination, or `LIMIT`. A single authenticated user, or a normal growing table, can exhaust API memory/CPU; response size is unbounded. With `--workers 4` and no rate limit this is a straightforward authenticated DoS.
- **Fix:** Push `is_active`/time-range filters and ordering into SQL, paginate (`LIMIT/OFFSET` or keyset), and only fetch the columns the detail table needs. Cache or precompute the ranked view.

### [High] Connection pool sizing × 4 uvicorn workers oversubscribes PostgreSQL

- **Location:** `backend/src/database/connection.py:29-31`, `backend/Dockerfile:45`, `backend/src/api/server.py:80-84`
- **Category:** concurrency / resource
- **Severity:** High
- **Evidence:**

```python
_pool = psycopg2.pool.ThreadedConnectionPool(
    minconn=5, maxconn=50, **DB_CONFIG
)
```

```dockerfile
CMD ["python", "-m", "uvicorn", "backend.src.api.server:app", ..., "--workers", "4"]
```

- **Impact:** Each of the 4 worker processes builds its own pool of up to 50 connections (200 total), plus the generator, ML detector and consumer services each maintain their own pools. PostgreSQL's default `max_connections` is 100, so a load spike (or simply a few slow requests per worker) produces `too many clients`/pool exhaustion. Every worker also starts its own APScheduler, so the hourly cleanup runs 4 times concurrently.
- **Fix:** Make `maxconn` environment-tunable and size it per worker (e.g. 10–15 with 4 workers); run background jobs in one leader only (advisory lock or external scheduler) instead of in every worker.

### [High] Login rate limit uses the proxy IP in production

- **Location:** `backend/src/auth/auth_router.py:165-185,293-296`, `frontend/nginx.conf:56-61`
- **Category:** security / concurrency
- **Severity:** High
- **Evidence:**

```python
client_ip = (
    request.client.host if request is not None and request.client else "unknown"
)
_check_login_rate_limit(client_ip)
```

```nginx
location /api/ {
    proxy_pass http://backend:8000;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
```

- **Impact:** Behind nginx/ALB, `request.client.host` is the proxy container IP unless uvicorn trusts `X-Forwarded-For`. No `FORWARDED_ALLOW_IPS` / `--forwarded-allow-ips` is configured anywhere in the repo, so every user likely shares one bucket: an attacker sends 11 failed logins/minute and locks out *all* users (10/min global). If proxy headers are trusted but the client IP is spoofable without a trusted-proxy allowlist, the limiter is bypassable instead. The in-memory fallback is also per worker, so the effective limit is 4× under Redis failure.
- **Fix:** Configure `FORWARDED_ALLOW_IPS`/`--forwarded-allow-ips` for the actual proxy range, verify the resolved client IP, and key the limiter on `(client_ip, username)` (and per account) so one IP cannot block the whole fleet. Needs verification of the real deployment's proxy-header configuration.

### [High] Redis outage adds up to 2 seconds to every authenticated request

- **Location:** `backend/src/cache/redis_client.py:59-97`, `backend/src/auth/auth_router.py:124-142`
- **Category:** concurrency / resource
- **Severity:** High
- **Evidence:**

```python
_redis_client = redis.Redis(connection_pool=_redis_connection_pool)
_redis_client.ping()
...
except Exception as e:
    logger.warning(...)
    _redis_client = None
    _redis_connection_pool = None
    return None
```

- **Impact:** `get_redis_client()` only short-circuits when `_redis_client is not None`; after a ping failure it resets the globals, so the *next* request re-creates the pool and pings again with `socket_connect_timeout=2`. The JWT blacklist check runs on every authenticated request (`_is_token_blacklisted`), so a Redis outage makes every request pay up to a 2 s connect timeout, cascading into request queue buildup and timeouts.
- **Fix:** Cache an "unavailable until" timestamp and fail fast for a cooldown period (circuit breaker); do not reset the client on every failed ping without backoff. Consider a background reconnect thread.

### [High] All-time analytics (`hours=0`) builds an unbounded bucket list

- **Location:** `backend/src/analytics/analytics_router.py:36-40,58-76,163-167,185-206`
- **Category:** resource
- **Severity:** High
- **Evidence:**

```python
cutoff_time = (
    datetime(2000, 1, 1, tzinfo=timezone.utc)
    if hours == 0
    else datetime.now(timezone.utc) - timedelta(hours=hours)
)
bucket_seconds = bucket_minutes * 60
```

- **Impact:** `hours=0` means "all time" (from 2000-01-01) while `bucket_minutes` can be as low as 5. With years of events/metrics, the query materialises millions of buckets and the handler builds a Python dict plus a giant JSON array in memory. Combined with an unbounded response and no rate limit, this can OOM a worker.
- **Fix:** Cap the number of buckets (reject requests where `(now - cutoff)/bucket > N`) or require a coarser bucket for all-time; add `le` on bucket combinations and a maximum response size.

### [Medium] Group-by representative row ignores the active filters

- **Location:** `backend/src/anomalies/anomalies_router.py:227-235` (also `:281-325`, `:369-377`)
- **Category:** logic / api-contract
- **Severity:** Medium
- **Evidence:**

```sql
SELECT a2.id FROM anomalies a2
WHERE a2.atm_id = g.atm_id
ORDER BY CASE UPPER(a2.severity) ... END DESC, a2.detected_at DESC
LIMIT 1
```

- **Impact:** The outer `groups` CTE applies `where_sql` (e.g. `is_active = 1`, `severity`, `anomaly_type`), but the representative subquery only filters on `atm_id` (and type/title). Result: with `is_active=1`, `representative_id` can point at a resolved anomaly; with a severity/type filter it can point at a row that is not in the filtered group. The UI then opens the wrong record.
- **Fix:** Apply the same alias-qualified `where_sql` inside the representative subqueries, or compute the representative inside the `groups` CTE via `DISTINCT ON`/window function.

### [Medium] MAJOR severity is omitted from the group severity ranking

- **Location:** `backend/src/anomalies/anomalies_router.py:214-217,267-270,372-375`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```sql
MAX(CASE UPPER(severity)
    WHEN 'CRITICAL' THEN 4 WHEN 'HIGH' THEN 3
    WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 1 ELSE 0
END) AS max_severity_rank
```

- **Impact:** The detector emits `CRITICAL`, `MAJOR`, and `HIGH` (`anomaly_detector.py:179/378/743`), but `MAJOR` falls through to `ELSE 0`. In grouped responses `max_severity_rank` understates MAJOR groups (ranking them below `LOW`/unknown), and the representative tie-break can pick a less severe/later row.
- **Fix:** Add `WHEN 'MAJOR' THEN 2`, and centralise the severity-rank mapping so it matches `sort_by=severity` and the score ordering.

### [Medium] `PATCH /resolve` is a toggle, not an idempotent resolve

- **Location:** `backend/src/anomalies/anomalies_router.py:453-480`
- **Category:** logic / api-contract
- **Severity:** Medium
- **Evidence:**

```python
new_active = 0 if row["is_active"] else 1
cur.execute(
    "UPDATE anomalies SET is_active = %s WHERE id = %s", (new_active, anomalyId)
)
```

- **Impact:** Calling `/resolve` on an already-resolved anomaly re-activates it. A double-click, retry, or stale UI state silently reverses the operator's action. The endpoint name and REST semantics imply idempotency ("mark resolved"), and the frontend calls it as `toggleComplete`/`/resolve` interchangeably.
- **Fix:** Set `is_active = 0` explicitly (idempotent), and add a separate `/activate`/`/unresolve` endpoint if re-opening is needed.

### [Medium] Anomalies list `limit` has no upper bound

- **Location:** `backend/src/anomalies/anomalies_router.py:110-114,433-442`
- **Category:** resource / api-contract
- **Severity:** Medium
- **Evidence:**

```python
limit: Optional[int] = Query(
    default=200,
    ge=0,
    description="Max rows to return (default 200); pass explicitly to override",
),
```

- **Impact:** `limit=100000000` causes a full scan, a sort of the entire anomalies table, and a huge serialised response. `limit=0` silently returns no rows while `total` remains non-zero. An authenticated client can use this to exhaust memory/DB.
- **Fix:** Add `le=1000` (or a sane cap) and handle `limit == 0` explicitly; keep pagination bounded.

### [Medium] Admin ingestion-errors pagination is unvalidated

- **Location:** `backend/src/admin/admin_router.py:71-80`
- **Category:** resource / api-contract
- **Severity:** Medium
- **Evidence:**

```python
def get_ingestion_errors(
    limit: int = 100, offset: int = 0, conn=Depends(get_db_connection)
):
    cur.execute(
        "... FROM ingestion_errors ORDER BY timestamp DESC LIMIT %s OFFSET %s",
        (limit, offset),
    )
```

- **Impact:** There is no `ge/le`. A negative `limit`/`offset` makes PostgreSQL raise (`LIMIT must not be negative`), surfacing as a 500; a huge `limit` returns the whole table (including `raw_input` blobs) and a huge `offset` forces a slow scan. An admin (or stolen admin token) can exhaust memory or turn a typo into a 500.
- **Fix:** `limit: int = Query(100, ge=1, le=500)`, `offset: int = Query(0, ge=0)`.

### [Medium] Analytics handlers return HTTP 200 with an error object

- **Location:** `backend/src/analytics/analytics_router.py:141-143,275-277,299-301,503-505`
- **Category:** error-handling / api-contract
- **Severity:** Medium
- **Evidence:**

```python
except Exception as e:
    logger.error("Events analytics endpoint failed: %s", e, exc_info=True)
    return {"time_series": [], "error": "Internal error"}
```

- **Impact:** Database failures are reported as success (200) with a different response shape (no `parameters` key). Clients and monitoring cannot distinguish "no data" from "broken backend"; retries/circuit breakers and dashboards that check `response.ok` are misled.
- **Fix:** Raise `HTTPException(503/500)` (or re-raise) and use a consistent error envelope; keep empty-success vs failure distinct.

### [Medium] Realtime stats skips the DB fallback when Redis has partial data

- **Location:** `backend/src/analytics/analytics_router.py:374-465`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
if not all_time and client is not None:
    try:
        ...
        events_by_source[source] = ...
        anomaly_types[atype] = ...
    except Exception as e:
        logger.warning(...)
# DB fallback: all-time query or when Redis returned nothing
if all_time or not events_by_source:
```

- **Impact:** The fallback condition only checks `events_by_source`. If event counters exist but anomaly counters have expired (or vice versa), `anomaly_types` stays empty and is never filled from the DB; if Redis returns only a subset of sources, the DB fallback is skipped and the dashboard under-reports. Results are inconsistent depending on which hash/sorted-set keys happen to survive.
- **Fix:** Fall back per section (`if not events_by_source: ...`, `if not anomaly_types: ...`), or always merge DB + Redis with a de-duplication/window strategy.

### [Medium] Realtime stats uses blocking `KEYS` and N+1 Redis calls

- **Location:** `backend/src/analytics/analytics_router.py:378-412`
- **Category:** concurrency / resource
- **Severity:** Medium
- **Evidence:**

```python
event_keys = client.keys(f"{EVENT_COUNTER_PREFIX}*")
for key in event_keys:
    value = client.get(key)
...
anomaly_keys = client.keys(f"{ANOMALY_COUNTER_PREFIX}type:*")
...
entries = client.zrange(key, 0, -1, withscores=True)
```

- **Impact:** Redis `KEYS` is O(N) and blocks the single-threaded server for the whole keyspace scan; the per-key `GET`/`ZRANGE` adds hundreds of round trips for a 168-hour range. This stalls the same Redis used for JWT blacklisting and login rate limiting, so one dashboard refresh can degrade authentication latency.
- **Fix:** Use `SCAN` with `MATCH`/`COUNT`, pipeline the per-key reads, or maintain a single aggregated sorted set/HLL updated atomically.

### [Medium] `/analysis/metrics` summary ignores the requested filters

- **Location:** `backend/src/analysis/analysis_router.py:47-54`, `backend/src/analysis/metrics.py:130-199`
- **Category:** api-contract / logic
- **Severity:** Medium
- **Evidence:**

```python
time_series = get_time_bucketed_anomalies(
    hours=hours, bucket_minutes=bucket_minutes,
    anomaly_type=anomaly_type, severity=severity, is_active=is_active,
)
summary = get_anomaly_summary()
```

- **Impact:** The chart is filtered by type/severity/active, but the totals, severity breakdown, `by_type`, and hourly trend are global. Users see e.g. "1 point for A1" next to "500 total", which misrepresents the filtered view.
- **Fix:** Pass the same filters into `get_anomaly_summary()` and apply the `WHERE` clause there (or return an explicit global summary labelled as such).

### [Medium] `from_date` / `to_date` are unvalidated strings

- **Location:** `backend/src/anomalies/anomalies_router.py:159-164`
- **Category:** api-contract / error-handling
- **Severity:** Medium
- **Evidence:**

```python
if from_date:
    where_clauses.append("detected_at >= %s")
    params.append(from_date)
if to_date:
    where_clauses.append("detected_at <= %s")
    params.append(to_date)
```

- **Impact:** Invalid input (`from_date=abc`) reaches PostgreSQL and raises a `DataError`, which the global handler turns into a 500 instead of a 422. `from_date > to_date` silently returns an empty set, and timezone-less strings are interpreted in the DB session timezone.
- **Fix:** Accept `datetime` via `Query`/Pydantic (FastAPI returns 422 on bad input), normalise to UTC, and validate `from_date <= to_date`.

### [Medium] Deleted users keep valid tokens on non-admin routes

- **Location:** `backend/src/auth/auth_router.py:204-242`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```python
payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
...
if _is_token_blacklisted(token):
    raise HTTPException(...)
return payload
```

- **Impact:** `get_current_user` validates only signature, expiry, and the Redis blacklist. It never checks that the `sub` still exists. `require_admin` re-reads the role, but `/anomalies`, `/analysis`, `/api/analytics` and RAG only use `get_current_user`, so a removed/disabled account can continue using its token for up to 8 hours.
- **Fix:** Verify the user row (and current role) in `get_current_user`, or maintain a revocation epoch/`token_version` per user and shorten access-token lifetime.

### [Medium] Password length is unbounded; bcrypt silently truncates at 72 bytes

- **Location:** `backend/src/auth/auth_router.py:362-369`, `backend/src/admin/admin_router.py:132-146`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```python
if len(request.password) < 6:
    raise HTTPException(...)
password_hash = bcrypt.hashpw(request.password.encode(), bcrypt.gensalt()).decode()
```

- **Impact:** bcrypt only uses the first 72 bytes, so two different passwords sharing a 72-byte prefix both authenticate. The admin-create endpoint has no minimum length at all and accepts an empty password. `len()` counts characters, not bytes, so multi-byte input can exceed the bcrypt limit unexpectedly.
- **Fix:** Enforce `8 <= len(password.encode("utf-8")) <= 72` in both endpoints (and validate username length/format); reject longer passwords with 400 rather than silently truncating.

### [Medium] Anomaly dedup constraint is ineffective for `atm_id IS NULL`

- **Location:** `backend/src/database/schema.sql:54`, `backend/src/anomaly_detection/anomaly_detector.py:974-995`
- **Category:** logic / data
- **Severity:** Medium
- **Evidence:**

```sql
UNIQUE (anomaly_type, atm_id, detected_at)
```

```python
if atm_id is None:
    cur.execute("SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id IS NULL", ...)
...
"ON CONFLICT (anomaly_type, atm_id, detected_at) DO NOTHING"
```

- **Impact:** A7 (and some failed-attribution) anomalies legitimately have `atm_id = None`. PostgreSQL treats `NULL` values as distinct in a plain `UNIQUE` constraint, so `ON CONFLICT` never fires for NULL rows. The `SELECT` guard is check-then-insert, so two detector workers racing on a `NULL` ATM anomaly both insert duplicates. The same applies to the manual `SELECT ... atm_id = %s` path when `atm_id` is NULL.
- **Fix:** Use a unique index with `NULLS NOT DISTINCT` (PG 15+) or `COALESCE(atm_id, '')`, or add a deterministic idempotency key and `ON CONFLICT` on it.

### [Medium] Migrations are never applied automatically

- **Location:** `backend/src/database/init_db.py:94-162`, `backend/src/database/migrations/001_rename_detection_sources.sql`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql`
- **Category:** standards / data
- **Severity:** Medium
- **Evidence:** `init_db()` reads and executes only `schema.sql`; there is no migration runner anywhere in the repo (a repository-wide search for `migrations/` only finds `.coveragerc`).
- **Impact:** Existing databases do not receive migration 002's named `uq_anomalies_type_atm_detected` constraint or migration 001's source rename. On such a database, the detector's `ON CONFLICT (anomaly_type, atm_id, detected_at)` raises "there is no unique or exclusion constraint matching the ON CONFLICT specification", or dedup silently relies on the racy `SELECT` guard. New databases happen to work because `schema.sql` declares the constraint inline, so the drift is invisible in CI. Needs verification against the deployed database.
- **Fix:** Add a `schema_migrations` table and a runner invoked once at startup (or a dedicated job), applying ordered SQL files under an advisory lock; fail readiness if migrations are pending.

### [Medium] `init_db` runs DDL and seeding concurrently in every worker

- **Location:** `backend/src/api/server.py:68-78`, `backend/src/database/init_db.py:136-154`, `backend/Dockerfile:45`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

```python
with conn.cursor() as cur:
    cur.execute(schema_sql)   # includes DROP VIEW / CREATE VIEW
...
seed_atms(conn)
seed_default_admin(conn)
seed_retention_config(conn)
```

- **Impact:** Uvicorn starts 4 independent processes, each running the lifespan. All four execute `DROP VIEW IF EXISTS ...; CREATE VIEW ...` and the seed statements simultaneously. Concurrent `DROP/CREATE VIEW` can deadlock or make the views briefly unavailable to queries; concurrent seeding produces duplicate-key contention. Startup also does 4× the work.
- **Fix:** Run initialisation/migrations in a single leader (PostgreSQL advisory lock or a separate pre-start job) and make the app wait for readiness; avoid DDL in normal app startup.

### [Medium] Missing indexes for timestamp-range analytics

- **Location:** `backend/src/database/schema.sql:127-138`, `backend/src/analytics/analytics_router.py:66,195`, `backend/src/analysis/metrics.py:38`
- **Category:** concurrency / resource
- **Severity:** Medium
- **Evidence:**

```sql
CREATE INDEX ... idx_events_atm_time ON events(atm_id, timestamp);
CREATE INDEX ... idx_events_source ON events(source);
CREATE INDEX ... idx_metrics_source ON metrics(source);
CREATE INDEX ... idx_anomalies_active_time ON anomalies(is_active, detected_at);
CREATE INDEX ... idx_anomalies_type_time ON anomalies(anomaly_type, detected_at);
```

- **Impact:** The analytics queries filter on `timestamp >= cutoff` (events/metrics) and `detected_at >= cutoff` (anomalies) without always supplying `atm_id`, `is_active`, or `anomaly_type`. None of the existing indexes has `timestamp`/`detected_at` as the leading column for those queries, so they fall back to sequential scans over the largest tables. The cost grows linearly with retention and slows every dashboard load.
- **Fix:** Add `events(timestamp)`, `metrics(timestamp)`, `anomalies(detected_at)`; add `(source, timestamp)` for the source-filtered timeline queries; consider `anomalies(is_active, detected_at, severity)` matching common filters.

### [Medium] Redis client singleton is not thread-safe

- **Location:** `backend/src/cache/redis_client.py:59-97`
- **Category:** concurrency / resource
- **Severity:** Medium
- **Evidence:**

```python
if _redis_client is not None:
    return _redis_client
try:
    config = _load_redis_config()
    if _redis_connection_pool is None:
        _redis_connection_pool = redis.ConnectionPool(...)
    _redis_client = redis.Redis(connection_pool=_redis_connection_pool)
```

- **Impact:** There is no lock around the check/create, despite the docstring claiming thread-safety. Two request threads can both create a `ConnectionPool`; the loser's pool is overwritten and its sockets are never closed (leak). `reset_redis_client()` can also race with in-flight use. FastAPI sync endpoints run in a thread pool, so this is reachable.
- **Fix:** Protect initialization/reset with a `threading.Lock` (as `connection.py` does for the DB pool) or initialize Redis at startup before serving.

### [Medium] `get_conn` does not retry pool creation and has no connect timeout

- **Location:** `backend/src/database/connection.py:17-59`, `backend/src/database/config.py:13-19`
- **Category:** error-handling / resource
- **Severity:** Medium
- **Evidence:**

```python
pool = _get_pool()          # outside the retry loop
...
for attempt in range(max_attempts):
    try:
        return pool.getconn()
    except psycopg2.pool.PoolError:
```

- **Impact:** `ThreadedConnectionPool(minconn=5, ...)` connects eagerly. If the database is down or the pool is exhausted while it is being created, `_get_pool()` raises `OperationalError`/`PoolError` before the retry loop exists, so the backoff never applies. `DB_CONFIG` has no `connect_timeout`, `keepalives`, or `sslmode`, so a blackholed host can hang connection attempts. Reused pooled connections are never health-checked, so a stale connection surfaces as a request failure.
- **Fix:** Wrap pool construction in the retry loop, add `connect_timeout`/keepalives (and TLS where required), and validate `conn.closed` (or `SELECT 1` on checkout) before returning.

### [Medium] A7 detail builder reads keys the detector no longer emits

- **Location:** `backend/src/analysis/analysis.py:824-830`, `backend/src/anomaly_detection/anomaly_detector.py:750-757`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
if exp.get("prom_err_id"):
    missing_field_count += 1
    malformed_metric = True
if exp.get("kafka_err_id"):
    missing_field_count += 1
    ooo = True
```

```python
"explanation": _datetime_safe_json_dumps({
    "atm": atm,
    "kafka_missing_count": len(...),
    "out_of_order": has_out_of_order,
    "prom_malformed_count": len(...),
    "offset_minus_one": has_offset_minus_one,
})
```

- **Impact:** For the out-of-order/missing-field A7 path, the explanation contains `kafka_missing_count`/`out_of_order`/`prom_malformed_count`, not `prom_err_id`/`kafka_err_id`. The detail table therefore always reports "0 events missing" with no out-of-order/malformed flags, understating the anomaly's root cause. Only the paired-ingestion-error path uses the keys the analysis expects.
- **Fix:** Read the current keys (or standardise the explanation schema in one shared module) and unit-test both A7 producers.

### [Medium] `build_detailed_table` assumes explanation JSON is an object

- **Location:** `backend/src/analysis/analysis.py:443-445,465,489`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

```python
try:
    exp = json.loads(raw) if raw else {}
except (json.JSONDecodeError, TypeError):
    exp = {}
...
error_seen = exp.get("error_code_correct", False)
```

- **Impact:** `json.loads` can return a list or scalar (e.g. `"[1,2]"`, `"3"`); `exp.get(...)` then raises `AttributeError`, which is not caught. One malformed/legacy `explanation` row takes down the entire `/analysis/detailed` response with a 500, hiding every other anomaly. The `isinstance(exp, dict)` guard used later for `detection_source` comes too late.
- **Fix:** After parsing, coerce non-dict values to `{}` once, before any `.get()` call, and log/skip the bad row.

### [Medium] `run_wipe` leaves active anomalies behind

- **Location:** `backend/src/admin/cleanup.py:18-23,84-111`
- **Category:** logic / api-contract
- **Severity:** Medium
- **Evidence:**

```python
TABLE_CONFIG = [
    ...
    ("anomalies", "detected_at", "AND is_active = 0"),
]
...
count = batched_delete_all(conn, table, extra_cond)
```

- **Impact:** `run_wipe()` is documented and exposed as "Permanently deletes all rows from cleanup tables", but it reuses the retention config's `AND is_active = 0`, so every active anomaly survives a full wipe. An operator performing a data reset still has live anomaly data, and the endpoint's counts imply otherwise.
- **Fix:** Give `run_wipe` its own table list without the `is_active` predicate (or an explicit `force` flag), and align the docstring/response with what is deleted.

### [Medium] Anomaly markers disappear for buckets with no events/metrics

- **Location:** `backend/src/analytics/analytics_router.py:127-129,262-264`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
for key in buckets:
    if key in anomaly_markers_by_bucket:
        buckets[key]["anomaly_markers"] = anomaly_markers_by_bucket[key]
```

- **Impact:** Markers are only attached to buckets already present in `buckets` (built from event or metric rows). An anomaly in an hour with no events/metrics — exactly the kind of outage the dashboard should highlight — is silently dropped. Both the events and metrics timelines have this behavior.
- **Fix:** Build the response from the union of event/metric buckets and anomaly buckets, or append anomaly-only buckets with empty source/metric maps.

### [Medium] Global `feedback_rating` is last-writer-wins; false-positive counts go stale

- **Location:** `backend/src/anomalies/anomalies_router.py:541-582`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

```python
INSERT INTO anomaly_feedback (user_id, anomaly_id, feedback_type)
VALUES (%s, %s, %s) ON CONFLICT (user_id, anomaly_id, feedback_type) DO NOTHING
...
UPDATE anomalies SET feedback_rating = %s,
    false_positive_count = COALESCE(false_positive_count, 0) + %s
```

- **Impact:** Feedback is stored per user, but `anomalies.feedback_rating` is a single global column overwritten by whichever user acted last, so the UI shows one user's opinion as the anomaly's consensus. A user who DISLIKEs then LIKEs leaves a `LIKE` rating while the false-positive count still includes their earlier DISLIKE (the delete-branch is never removed). (Needs product confirmation that the count is intended to be historical.)
- **Fix:** Derive rating/FP counts from `anomaly_feedback` (or update/delete the prior row for `(user, anomaly)` and recompute); don't store a single global rating.

### [Medium] Secure cookie defaults to false; production only logs a warning

- **Location:** `backend/src/auth/auth_router.py:74-80,89-98`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```python
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"

if os.getenv("LAAD_ENV") == "production" and not COOKIE_SECURE:
    logger.warning(...)
```

- **Impact:** If `COOKIE_SECURE` is forgotten in production, the httpOnly auth cookie is sent over plaintext HTTP and can be captured by a network attacker. A warning is easy to miss and does not stop the service.
- **Fix:** Default `secure=True` when `LAAD_ENV=production` (fail closed), or refuse to start in production with `COOKIE_SECURE=false`.

### [Medium] No rate limiting on expensive authenticated endpoints

- **Location:** `backend/src/api/server.py:319-325`, `backend/src/analysis/analysis_router.py:18-31`, `backend/src/analytics/analytics_router.py`
- **Category:** concurrency / security
- **Severity:** Medium
- **Evidence:** Only `/auth/login` (and the RAG router, outside this scope) has a limiter. `/analysis/detailed`, `/analysis/metrics`, and the analytics timelines have none.
- **Impact:** Any authenticated user (or a compromised low-privilege account) can loop the full-table `/analysis/detailed` query and all-time analytics to saturate DB CPU and API memory. There is no per-user quota or concurrency cap.
- **Fix:** Add a shared per-user/IP rate-limit dependency to heavy endpoints, ideally with a concurrency semaphore around full-table queries.

### [Medium] `/health/ready` is not exempt from TrustedHost validation

- **Location:** `backend/src/api/server.py:149-161`
- **Category:** api-contract
- **Severity:** Medium
- **Evidence:**

```python
if scope["type"] == "http" and scope["path"] == "/health":
    await self.app(scope, receive, send)
    return
await super().__call__(scope, receive, send)
```

- **Impact:** The middleware is explicitly exempted for `/health` because the ALB health check sends the target's private IP as `Host`. If the target group also checks `/health/ready` (the DB-connectivity probe), that request is validated strictly and returns 400, marking every target unhealthy. Needs verification of the actual target-group paths.
- **Fix:** Exempt both `/health` and `/health/ready`, or configure the load balancer to send an allowed `Host` header for readiness.

### [Medium] Cleanup/wipe triggers can overlap with the hourly scheduler

- **Location:** `backend/src/admin/admin_router.py:111-123`, `backend/src/api/server.py:80-84`, `backend/src/admin/cleanup.py`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

```python
@router.post("/cleanup/wipe", dependencies=[Depends(require_admin)])
def trigger_wipe():
    return run_wipe()
...
scheduler.add_job(run_cleanup, "interval", hours=1, id="cleanup", ...)
```

- **Impact:** There is no shared lock between the admin-triggered cleanup/wipe and the scheduler (which runs independently in every worker). Concurrent batched `DELETE`s on `events`/`metrics`/`anomalies` contend for row locks and can deadlock or produce long admin requests; a wipe racing a scheduled cleanup can also interleave commits.
- **Fix:** Serialize with a PostgreSQL advisory lock (or a process-wide lock per worker plus a leader-elected scheduler); return 409 if a cleanup is already running.

### [Low] A1 analysis keys do not match the detector state

- **Location:** `backend/src/analysis/analysis.py:465-468`, `backend/src/anomaly_detection/anomaly_detector.py:128-140`
- **Category:** logic
- **Severity:** Low
- **Evidence:**

```python
error_seen = exp.get("error_code_correct", False)
max_timeout = 30000 if exp.get("timeout") else max_timeout
kafka_offline = exp.get("kafka_offline", False)
terminal_timeout = exp.get("terminal_timeout", False)
```

- **Impact:** The detector's A1 state uses `terminal_network_error` and never writes `error_code_correct` or `terminal_timeout`. The detailed A1 explanation therefore never mentions error-code or terminal-timeout evidence, understating confirmed cross-source failures.
- **Fix:** Read `terminal_network_error` (and the actual error-code fields) or standardise the A1 explanation schema.

### [Low] Timeseries cutoff uses a naive datetime

- **Location:** `backend/src/analysis/metrics.py:37`
- **Category:** logic
- **Severity:** Low
- **Evidence:**

```python
cutoff_time = datetime.now() - timedelta(hours=hours)
where_clauses.append("detected_at >= %s")
```

- **Impact:** `detected_at` is `TIMESTAMPTZ`. A naive Python datetime is bound as `timestamp without time zone` and compared using the session `TimeZone`, so the window shifts if the DB session is not UTC. The analytics router correctly uses `datetime.now(timezone.utc)`.
- **Fix:** Use `datetime.now(timezone.utc)` for consistency.

### [Low] Logout returns 500 on Redis errors and on tokens without `exp`

- **Location:** `backend/src/auth/auth_router.py:145-154,409-421`
- **Category:** error-handling
- **Severity:** Low
- **Evidence:**

```python
payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM], options={"verify_exp": False})
expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
_blacklist_token(token, expires_at)
...
except jwt.PyJWTError:
    raise HTTPException(status_code=401, ...)
```

- **Impact:** `_blacklist_token` does not catch Redis errors (a timeout or write failure propagates as 500), and `payload["exp"]` raises `KeyError` for a validly signed token without `exp`. The cookie is already deleted, so the client sees a failure even though logout effectively happened.
- **Fix:** Use `payload.get("exp")` with a default TTL, catch Redis exceptions and log/return success (or 503) without failing the cookie clear.

### [Low] JWT decode does not require `exp` or `sub`

- **Location:** `backend/src/auth/auth_router.py:224`
- **Category:** security
- **Severity:** Low
- **Evidence:**

```python
payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
```

- **Impact:** PyJWT verifies `exp` only if present; a signed token without `exp` is accepted forever. A token without `sub` later raises `KeyError` in `require_admin`/`get_me`. Exploiting this requires the signing key, so it is defense-in-depth rather than a standalone bypass.
- **Fix:** Add `options={"require": ["exp", "sub"]}` and validate claim types.

### [Low] Counter increments are non-atomic

- **Location:** `backend/src/analytics/analytics_router.py:306-341`
- **Category:** error-handling / concurrency
- **Severity:** Low
- **Evidence:**

```python
client.incr(key)
client.expire(key, 86400 * 7)
...
client.zincrby(key, 1, anomaly_type)
client.expire(key, 86400 * 7)
```

- **Impact:** If the process dies between `incr` and `expire`, the key is left without a TTL and becomes permanent; concurrent updates also reset the TTL. The analytics query then parses an ever-growing keyspace.
- **Fix:** Use a pipeline/`MULTI` for increment+expire, or `SET ... EX` idempotently.

### [Low] HyperLogLog unique-ATM tracking is dead; `unique_atms` ignores it

- **Location:** `backend/src/analytics/analytics_router.py:332-354,471-488`
- **Category:** standards / logic
- **Severity:** Low
- **Evidence:**

```python
def track_unique_atm(atm_id: str) -> None:
    client.pfadd(UNIQUE_ATMS_KEY, atm_id)
...
def get_unique_atm_count() -> int:
    ...
    return client.pfcount(UNIQUE_ATMS_KEY)
```

```python
cur.execute("SELECT COUNT(*) as cnt FROM atms")
unique_atms = row["cnt"] if row else 0
```

- **Impact:** The handlers call `track_unique_atm`, but `get_unique_atm_count()` is never used by the API; `unique_atms` is always overwritten with the static `atms` row count. The HLL key grows for 30 days for no consumer, and the docstring ("unique ATM count from HyperLogLog") is false.
- **Fix:** Either use `pfcount` (defining its all-time semantics) or remove the HLL tracking and correct the docstring.

### [Low] Large commented-out blocks and stale design notes in analysis

- **Location:** `backend/src/analysis/analysis.py:108-209,229-248,427-430`
- **Category:** standards
- **Severity:** Low
- **Evidence:** `rank_algorithm` retains ~80 lines of commented ATM-frequency ranking that is not implemented; `get_age_score` and `get_reference_now` contain commented alternative approaches; `main`/`build_detailed_table` carry a note about deleted queries.
- **Impact:** The docstrings claim an ATM-frequency ranking algorithm that the code does not implement, which is misleading during maintenance and future audits.
- **Fix:** Delete the dead comments and document the actual score formula in one place.

### [Low] Repeated row-dict construction in `build_detailed_table`

- **Location:** `backend/src/analysis/analysis.py:474-493` (repeated 8×)
- **Category:** standards
- **Severity:** Low
- **Evidence:** The same 20-key dictionary literal is duplicated in every `A_code` branch.
- **Impact:** Adding/removing a response field requires editing all eight copies; the `detection_source` guard was already added inconsistently, which is how drift starts.
- **Fix:** Build the common row once and merge the type-specific fields.

### [Low] Inconsistent severity ordering (HIGH vs MAJOR)

- **Location:** `backend/src/analysis/analysis.py:141`, `backend/src/anomalies/anomalies_router.py:214-217,408-411`, `backend/src/analysis/metrics.py:146-149`
- **Category:** logic
- **Severity:** Low
- **Evidence:**

```python
severity_map = {"CRITICAL": 3, "HIGH": 2, "MAJOR": 1, "WARNING": 0}
```

```sql
WHEN 'CRITICAL' THEN 3 WHEN 'HIGH' THEN 2 WHEN 'MAJOR' THEN 1 ELSE 0
```

- **Impact:** Everywhere HIGH is ranked above MAJOR, while the detector/UI treat MAJOR as a distinct (often higher-impact) level and grouped queries omit it entirely. Criticality ordering is therefore ambiguous. Needs product confirmation of the canonical order.
- **Fix:** Centralise one severity-rank constant (and include all emitted values) used by Python and SQL.

### [Low] CORS/ALLOWED_HOSTS env parsing has no trim or wildcard guard

- **Location:** `backend/src/api/server.py:166-172,278-284`
- **Category:** security / api-contract
- **Severity:** Low
- **Evidence:**

```python
allowed_hosts=os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(","),
...
allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
allow_credentials=True,
```

- **Impact:** `CORS_ORIGINS="https://a.com, https://b.com"` produces a second origin with a leading space that never matches. Setting `CORS_ORIGINS=*` together with `allow_credentials=True` either breaks credentialed requests (browsers reject `*`) or, depending on the Starlette version, reflects the origin unsafely.
- **Fix:** Strip each entry, drop empty entries, and reject `*` when `allow_credentials` is true.

### [Low] `release_conn` can leak a broken connection

- **Location:** `backend/src/database/connection.py:62-70`
- **Category:** resource
- **Severity:** Low
- **Evidence:**

```python
try:
    conn.rollback()
except Exception:
    pass
_get_pool().putconn(conn)
```

- **Impact:** `putconn` is called even for a closed/broken connection. If `putconn` raises (e.g. unknown key after a reset), the connection is never returned and the exception masks the request's original error, shrinking the pool over time.
- **Fix:** Check `conn.closed`; wrap `putconn` in try/except and close/discard the connection on failure.

### [Low] `clear_ingestion_errors` deletes the whole table in one statement

- **Location:** `backend/src/admin/admin_router.py:101-108`
- **Category:** concurrency / resource
- **Severity:** Low
- **Evidence:**

```python
cur.execute("DELETE FROM ingestion_errors")
deleted = cur.rowcount
```

- **Impact:** On a large `ingestion_errors` table this holds a long transaction and row locks, which can time out the admin request and block ingestion writers. The cleanup module already has a batched helper.
- **Fix:** Reuse `batched_delete_all` (or `LIMIT` loops) and commit between batches.

### [Low] Cleanup docstring claims VACUUM but the code skips it

- **Location:** `backend/src/admin/cleanup.py:1-5,140-145`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```python
"""Data retention cleanup module.
Deletes records ... then VACUUMs to reclaim disk space.
"""
...
# Step 3: VACUUM — must run outside any active transaction
# VACUUM is skipped in automated cleanup (see run_wipe note)
```

- **Impact:** Operators expect disk to be reclaimed after cleanup; in reality dead tuples accumulate. The misleading docstring makes this easy to miss during capacity work.
- **Fix:** Correct the docstring or schedule `VACUUM (ANALYZE)` separately (e.g. autovacuum tuning).

### [Low] Retention-seed test asserts only the INSERT text

- **Location:** `backend/tests/unit/test_db_init.py:84-96`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```python
call_args = mock_cursor.execute.call_args
assert "INSERT INTO retention_config" in call_args[0][0]
```

- **Impact:** The test passes even though the statement contains the destructive `DO UPDATE SET retention_days = EXCLUDED.retention_days`. This green test provides false confidence that seeding is safe.
- **Fix:** Assert the conflict clause is `DO NOTHING` (or that a pre-existing `retention_days` is preserved).

### [Low] No test that production seeding does not create default credentials

- **Location:** `backend/tests/integration/test_auth_security.py:248-280`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The auth security tests log in with `admin`/`admin` and depend on the seeded default rather than asserting a secure bootstrap path.
- **Impact:** The dangerous default is encoded in the test suite, so a fix that removes it would require test changes and the risk is not visible.
- **Fix:** Add a test that `init_db`/startup seeds no known-password admin in production and that bootstrap credentials must come from configuration.

### [Low] Resolve endpoint is tested in only one direction

- **Location:** `backend/tests/integration/test_anomalies_endpoints.py:101-104`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```python
res = client.patch(f"/anomalies/{aid}/resolve", headers=headers)
assert res.status_code in (200, 400, 404)
if res.status_code == 200:
    assert res.json()["is_active"] == 0
```

- **Impact:** The test never calls `/resolve` twice, so the non-idempotent toggle behavior (F "PATCH /resolve is a toggle") is not caught.
- **Fix:** Assert that a second `/resolve` keeps `is_active == 0`.

### [Low] All-time analytics is only tested on an empty database

- **Location:** `backend/tests/integration/test_analytics_router_endpoints.py:68-75`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```python
def test_events_all_time(self, auth_headers):
    resp = client.get("/api/analytics/events?hours=0")
    assert "time_series" in data
```

- **Impact:** The test cannot expose the unbounded bucket/response problem because the test DB has little or no data.
- **Fix:** Seed a few years of sparse events/metrics and assert a bucket cap or a bounded response.

### [Low] Summary filter behavior is untested

- **Location:** `backend/tests/unit/test_analysis_metrics.py:90-121`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The summary test calls `get_anomaly_summary()` and checks the returned keys, not whether filters from `/analysis/metrics` are applied.
- **Impact:** The "summary ignores filters" bug is invisible to CI.
- **Fix:** Add an integration test filtering to one anomaly type/severity and assert the summary counts match the filtered set.

### [Low] Rate-limit tests never exercise proxy/forwarded IP mapping

- **Location:** `backend/tests/unit/test_rate_limiting.py:140-160`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The login limiter tests pass synthetic Redis counts and call the limiter directly; no test sends requests through `X-Forwarded-For` or asserts what `request.client.host` resolves to behind a proxy.
- **Impact:** The production-wide login lockout (all users sharing the proxy IP) is not covered.
- **Fix:** Add a TestClient/ASGI test with proxy headers and the configured `forwarded-allow-ips`, asserting distinct clients get distinct buckets.

### [Nit] Redis singleton race is untested

- **Location:** `backend/tests/unit/test_redis_client.py`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:** Tests reset the module globals and exercise single-threaded creation; there is no barrier/concurrency test like `test_db_connection_pool.py` has for the DB pool.
- **Impact:** A future regression in thread-safety (or a fix) would not be validated.
- **Fix:** Add a two-thread barrier test asserting one pool is created and the loser is not leaked.
