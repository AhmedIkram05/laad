# API Reference

33 operations in total: 31 router operations across 6 routers, plus 2 health endpoints. Expensive authenticated endpoints (`GET /analysis/detailed`, `GET /analysis/metrics`, `GET /api/analytics/events`, `GET /api/analytics/metrics`, `GET /api/analytics/stats/realtime`) are rate-limited per user at `EXPENSIVE_RATE_LIMIT` requests per minute (default 120, `0` disables), returning 429 when exceeded (API-33). All endpoints return JSON. Authenticated endpoints require an `Authorization: Bearer <jwt>` header (or the auth cookie set by `POST /auth/login`).

Prefixes are as registered in `backend/src/api/server.py`: there is no `/api` prefix on the auth, anomalies, analysis or admin routers.

## Authentication — `/auth` (4 operations)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/auth/login` | None | Validate credentials (OAuth2 password form), issue JWT and set the auth cookie |
| GET | `/auth/me` | JWT | Return the current user profile |
| POST | `/auth/register` | Admin session, unless `ALLOW_OPEN_REGISTRATION=true` | Register a new user account (201). Requires an admin session by default |
| POST | `/auth/logout` | JWT | Blacklist/revoke the current token |

Passwords are bcrypt-hashed; there are two roles (`admin`, `user`). Tokens are blacklisted on logout and rejected thereafter, even before expiry. A token whose user has been deleted is rejected with 401 on every authenticated request; if the user-existence lookup itself fails, the request fails closed with 503 (API-19).

## Anomalies — `/anomalies` (6 operations)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/anomalies` | JWT | Paginated, filterable anomaly list |
| GET | `/anomalies/{anomalyId}` | JWT | Single anomaly by id |
| PATCH | `/anomalies/{anomalyId}/resolve` | JWT | Mark resolved (idempotent; sets `is_active=0`) |
| PATCH | `/anomalies/{anomalyId}/activate` | JWT | Re-open a resolved anomaly (idempotent; sets `is_active=1`) |
| PATCH | `/anomalies/{anomalyId}/star` | JWT | Toggle starred state |
| PATCH | `/anomalies/{anomalyId}/feedback` | JWT | Submit per-user feedback (LIKE/DISLIKE); `feedback_rating`/`false_positive_count` are recomputed from all users' rows, and duplicate feedback is ignored (API-31) |

### Query parameters for `GET /anomalies`

| Parameter | Type | Default | Description |
|---|---|---|---|
| `limit` | int | 200 (max 1000) | Maximum rows to return (`ge=0`, `le=1000`); `offset` defaults to 0 |
| `sort_by` | string | `score` | `score` (criticality), `detected_at` (most recent) or `severity` |
| `severity` | string | — | Filter by severity. The API/ML detector severity values are `CRITICAL`, `MAJOR` and `HIGH` (see `SEVERITY_MAP` in `ml_detector.py`: A1–A2 → `CRITICAL`, A3–A6 → `MAJOR`, A7/UNKNOWN → `HIGH`). Other severities exist in raw event data and in MCP tool descriptions, but they are not values the ML detector assigns |
| `atm_id` | string | — | Filter by ATM ID |
| `anomaly_type` | string | — | Filter by type: `A1`–`A7`, `UNKNOWN` |
| `is_active` | int | — | Filter by active state |
| `group_by` | string | — | Grouping mode |
| `detection_source` | string | — | `ML_ENSEMBLE`, `ZSCORE` or `HEURISTIC` |
| `is_starred` | int | — | `1` = starred, `0` = unstarred |
| `entity_type` | string | — | `atm` (`ATM-GB-*`) or `server` (`ATM-SERVER-*`) |
| `from_date` / `to_date` | datetime | — | Detection-date range (`detected_at`); 422 when `from_date > to_date` (API-18) |

## Analysis — `/analysis` (2 operations)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/analysis/detailed` | JWT | Detailed/ranked anomaly analysis. Params include `limit` (default 100, 1–500) and `offset` |
| GET | `/analysis/metrics` | JWT | Time-bucketed anomaly metrics. Params include `hours`, `bucket_minutes`, `anomaly_type`, `severity`, `is_active` |

## Analytics — `/api/analytics` (5 operations)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/analytics/events` | JWT | Time-bucketed event counts with anomaly markers; buckets containing only anomalies (no events) still surface with empty `sources`, in chronological order (API-30) |
| GET | `/api/analytics/metrics` | JWT | Time-bucketed metric values with anomaly markers; marker-only buckets still surface with an empty `metrics` map, in chronological order (API-30) |
| GET | `/api/analytics/metrics/list` | JWT | List of all unique metric names in the database |
| GET | `/api/analytics/stats/realtime` | JWT | Real-time stats (events by source, anomaly types, unique ATMs) |
| GET | `/api/analytics/entities` | JWT | All entities (`atm_id`, `os_version`, `location_code`) from the `atms` table |

## Admin — `/admin` (8 operations)

All admin endpoints require an admin JWT (`require_admin`).

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/admin/retention` | Admin JWT | Get the current retention period |
| PUT | `/admin/retention` | Admin JWT | Set the retention period |
| GET | `/admin/ingestion-errors` | Admin JWT | List ingestion errors (`limit` default 100, 1–500; `offset` default 0, ≥0; API-13) |
| DELETE | `/admin/ingestion-errors` | Admin JWT | Clear all ingestion errors |
| POST | `/admin/cleanup/wipe` | Admin JWT | Wipe ingested data |
| POST | `/admin/cleanup/run` | Admin JWT | Run retention cleanup |
| POST | `/admin/users` | Admin JWT | Create a user (201) |
| POST | `/admin/training` | Admin JWT | Trigger ML model retraining in the background (409 if already running) |

## RAG — `/api/rag` (6 operations)

All RAG endpoints require a JWT. `POST /api/rag/query` and `POST /api/rag/agent` are rate-limited per user at the router; the LLM client limiter defaults to 20/min via `RAG_RATE_LIMIT` (0 disables it).

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/rag/query` | JWT | Ask the diagnostic assistant (RAG pipeline, with reflexion/self-consistency/citation grounding options) |
| POST | `/api/rag/agent` | JWT | Ask via the agentic loop (`mode: agentic`) or the deterministic hybrid planner (`mode: hybrid`); returns an `agent_trace` |
| POST | `/api/rag/feedback` | JWT | Submit feedback on a RAG answer |
| GET | `/api/rag/history` | JWT | Query history (`limit` default 20, `offset`) |
| GET | `/api/rag/stats` | JWT | RAG collection/usage statistics |
| GET | `/api/rag/anomalies/stats` | JWT | Anomaly statistics (direct DB counts) |

## Health (2 operations, not router ops)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | None | Liveness probe: returns `{"status": "ok"}` |
| GET | `/health/ready` | None | Readiness probe: checks DB connectivity (`SELECT 1`); 503 if not ready. Exempt from `TrustedHostMiddleware` host validation (ALB health checks send the target IP as Host; API-34) |
