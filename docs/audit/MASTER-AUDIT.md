> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# LAAD — Master Bug & Production-Readiness Audit

**Date:** 2026-12-03
**Scope:** entire repository — `backend/`, `frontend/`, `terraform/`, Docker/Compose, CI, config
**Method:** six independent read-only specialist reviews (source-read, line-cited, no source modified)
**Total findings:** 306

| Severity | Count | Meaning |
| --- | ---: | --- |
| Critical | 19 | Exploitable security hole or active data-loss/corruption path; fix before any deployment. |
| High | 69 | Breaks correctness, reliability, or production operations under realistic conditions. |
| Medium | 140 | Real defect with limited blast radius, or a latent bug waiting for the right input. |
| Low | 62 | Minor correctness/robustness/standards issue. |
| Nit | 16 | Cleanliness, test-gap, or docs issue. |
| **Total** | **306** | |

> Every finding below is reproduced verbatim from the area review that produced it, with an area-prefixed ID (`API-`, `RAG-`, `KAF-`, `ML-`, `FE-`, `INF-`). The per-area source reports remain in this directory and are linked at the end. No source code was changed by the audit.

---

## 1. Executive summary

The codebase is feature-complete and well-tested in breadth, but it is **not production-safe in its current form**. The audit found 19 Critical issues that fall into four themes, each independently sufficient to block a customer deployment:

1. **Default-deployment compromise.** A seeded `admin`/`admin` account and a known JWT secret fallback make a default stack fully takeover-able. The MCP server is unauthenticated and exposes arbitrary DB/vector reads, and the "read-only" CI IAM role can exfiltrate secrets and escalate privileges.
2. **Silent data loss / corruption on the hot path.** Kafka offsets are committed after a failed batch flush; Chroma windows are popped before a successful upsert; the anomaly list silently truncates at 200 rows; the detail page can render another anomaly's analysis; and ML training uses 60 s windows while inference uses 600 s.
3. **The production stack cannot run as designed.** The backend image copies Python 3.14 site-packages into a Python 3.15 image; Terraform auto-applies even when `plan` failed; Kafka is PLAINTEXT on a public subnet; Chroma runs on ephemeral Fargate storage; all alarms notify an SNS topic with zero subscribers.
4. **Security and reliability controls are asserted, not enforced.** Input/payload limits are unbounded, inference accepts `NaN`/`inf`, prompt/tool output is trusted, evaluation gates pass when they cannot run, and several tests lock in the buggy behaviour they were meant to prevent.

### Recommended fix order

1. **P0 — all 19 Critical** (section 3): credentials/auth, data-loss paths, broken image, CI/Terraform apply, unauth MCP.
2. **P1 — all 69 High**: silent truncation/wrong-record bugs, event-loop blocking, model artifact/window skew, deploy hardening.
3. **P2 — Medium** in the areas you are about to touch; many are one-line boundaries (limits, status codes, timeouts).
4. **P3 — Low/Nit** as cleanup; do not let them block P0/P1.

---

## 2. Cross-cutting themes

These are the patterns behind many individual findings; fixing the pattern closes several IDs at once.

| # | Theme | Representative IDs | What to standardise |
| --- | --- | --- | --- |
| T1 | **Trusting the default environment** | API-01, API-02, INF-02, INF-12, INF-13, INF-29 | Fail closed: no seeded credentials, no default secrets, no public datastores, no unauth tool servers. |
| T2 | **Commit/ack before durable write** | KAF-01, KAF-07, KAF-08, KAF-10, KAF-12, KAF-17 | One rule: ack only after the sink write is confirmed; every sink write carries an idempotency key. |
| T3 | **Swallowed failure becomes wrong success** | API-14, KAF-12, ML-17, RAG-40, FE-24 | Replace bare `except/pass`, 200-with-error bodies, and silent fallbacks with typed errors + telemetry. |
| T4 | **Unbounded inputs and payloads** | API-12, API-20, KAF-30, KAF-31, ML-14, RAG-48, FE-02 | Cap every list/limit/field at the boundary; validate finiteness and size before use. |
| T5 | **Blocking work inside async / shared singletons** | API-05, API-07, API-16, RAG-06, RAG-27, RAG-29, RAG-30, KAF-21 | Use async clients, bounded pools sized per process, and lock-protected singletons. |
| T6 | **Evaluation that cannot fail** | RAG-11, RAG-12, RAG-31, RAG-32, RAG-33, ML-11, ML-12, ML-13, FE-32, INF-19 | Gates must exit non-zero when they cannot run; golden sets must match the planner; metrics must measure out-of-sample behaviour. |
| T7 | **Prod controls present but inert** | INF-05, INF-17, INF-21, INF-22, INF-30, INF-33 | Autoscaling, backups, alarms with subscribers, coverage thresholds, and deploy approvals must be wired, not just declared. |
| T8 | **Frontend assumes a happy network** | FE-04, FE-09, FE-12, FE-13, FE-25, FE-26, FE-27 | Global 401 handling, AbortController on unmount, error boundary, and explicit loading/error states. |

---

## 3. Critical findings (fix first)

| ID | Area | Title | Location |
| --- | --- | --- | --- |
| **API-01** | Backend API & Data Layer | Default admin account is seeded with password "admin" | `backend/src/database/init_db.py:61-76`, `backend/src/api/server.py:68-78` |
| **API-02** | Backend API & Data Layer | Known default JWT secret passes the length check | `docker-compose.yml:194`, `backend/src/auth/auth_router.py:41-66` |
| **FE-01** | Frontend | Anomaly detail can silently display a different anomaly's analysis | `frontend/src/pages/AnomalyData.jsx:58` |
| **FE-02** | Frontend | Anomaly list is silently truncated at 200 rows while the UI presents a complete count and pagination | `frontend/src/api/api.js:79` (with `frontend/src/hooks/useAnomalyList.js:164`) |
| **KAF-01** | Kafka / Ingestion / Generator | Consumer commits offsets after a failed batch flush | `backend/kafka/consumer.py:440-460` |
| **KAF-02** | Kafka / Ingestion / Generator | One non-conforming row poisons the entire poll batch | `backend/kafka/consumer.py:277-296`, `backend/kafka/handlers/metric_handler.py:84-91` |
| **KAF-03** | Kafka / Ingestion / Generator | Non-object JSON crashes the consumer | `backend/kafka/consumer.py:384-395` |
| **KAF-04** | Kafka / Ingestion / Generator | Numeric/date timestamp raises `AttributeError` and kills the consumer | `backend/kafka/handlers/event_handler.py:57-63`, `backend/kafka/handlers/metric_handler.py:70-76` |
| **KAF-05** | Kafka / Ingestion / Generator | Null/non-string `entity_id` crashes the metric handler | `backend/kafka/handlers/metric_handler.py:111-113` |
| **ML-01** | ML / Observability / Alerts | Training windows are 60s but production inference windows are 600s (3600s fallback) | `backend/src/anomaly_detection/ml/train.py:66`, `backend/src/anomaly_detection/ml/ml_detector.py:55-56`, `backend/src/anomaly_detection/ml/ml_detector.py:464-512` |
| **ML-02** | ML / Observability / Alerts | Corrupt model artifact raises out of the constructor and disables every detector, including the heuristic fallback | `backend/src/anomaly_detection/ml/ml_detector.py:218-221`, `backend/src/anomaly_detection/ml/ml_detector.py:270-314` |
| **ML-03** | ML / Observability / Alerts | A null/non-numeric Kafka `transaction_success_rate` aborts the entire detection cycle | `backend/src/anomaly_detection/ml/feature_engineering.py:215-220`, `backend/src/anomaly_detection/ml/ml_detector.py:906` |
| **RAG-01** | RAG / MCP / LLM | Anomaly-type keyword map uses a different taxonomy than the platform | `backend/src/rag/utils.py:262` (map), `backend/src/mcp/tools/knowledge.py:8` (canonical classes) |
| **RAG-02** | RAG / MCP / LLM | MCP server exposes unauthenticated DB/vector tools with no tenant scoping | `backend/src/mcp/server.py:15`, `backend/src/mcp/server.py:29`, `backend/src/mcp/tools/structured.py:34`, `backend/src/rag/agent.py:56` |
| **RAG-03** | RAG / MCP / LLM | Agent/hybrid evidence drops vector distance, so retrieval confidence is always ~1.0 | `backend/src/mcp/tools/vector.py:46`, `backend/src/rag/agent.py:631`, `backend/src/rag/uncertainty.py:185` |
| **RAG-04** | RAG / MCP / LLM | Answers that cite nothing get `grounding_score = 1.0` and skip the D13 retry | `backend/src/rag/generator.py:256`, `backend/src/rag/agent.py:848` |
| **INF-01** | Security / Infra / CI / Config | Backend image copies Python 3.14 site-packages into a Python 3.15 image | `backend/Dockerfile:30` (base images at `:4`, `:19`) |
| **INF-02** | Security / Infra / CI / Config | "Read-only" CI IAM role grants secret exfiltration and privilege escalation | `terraform/modules/iam/main.tf:188-283` (notably `:197-199`, `:244`, `:259`) |
| **INF-03** | Security / Infra / CI / Config | Terraform auto-applies on merge even when a plan step failed | `.github/workflows/terraform.yml:87-91` and `:190-191` (gate at `:163`) |

---

## 4. High findings

| ID | Area | Title | Location |
| --- | --- | --- | --- |
| **API-03** | Backend API & Data Layer | Retention configuration is reset to 7 days on every startup | `backend/src/database/init_db.py:79-91`, `backend/src/api/server.py:71-72` |
| **API-04** | Backend API & Data Layer | `/analysis/detailed` loads and ranks the entire anomalies table per request | `backend/src/analysis/analysis.py:927-934`, `backend/src/analysis/analysis_router.py:18-31` |
| **API-05** | Backend API & Data Layer | Connection pool sizing × 4 uvicorn workers oversubscribes PostgreSQL | `backend/src/database/connection.py:29-31`, `backend/Dockerfile:45`, `backend/src/api/server.py:80-84` |
| **API-06** | Backend API & Data Layer | Login rate limit uses the proxy IP in production | `backend/src/auth/auth_router.py:165-185,293-296`, `frontend/nginx.conf:56-61` |
| **API-07** | Backend API & Data Layer | Redis outage adds up to 2 seconds to every authenticated request | `backend/src/cache/redis_client.py:59-97`, `backend/src/auth/auth_router.py:124-142` |
| **API-08** | Backend API & Data Layer | All-time analytics (`hours=0`) builds an unbounded bucket list | `backend/src/analytics/analytics_router.py:36-40,58-76,163-167,185-206` |
| **FE-03** | Frontend | JWT persisted in `localStorage` (XSS credential theft) | `frontend/src/auth/AuthProvider.jsx:16`, `:55`; `frontend/src/api/api.js:9` |
| **FE-04** | Frontend | Expired/invalid sessions are never handled globally; 401s only surface as strings | `frontend/src/api/api.js:53` |
| **FE-05** | Frontend | Failed logout leaves a valid HttpOnly cookie; the user is silently logged back in | `frontend/src/auth/AuthProvider.jsx:60` |
| **FE-06** | Frontend | AdminSettings bypasses the API helper and sends `Authorization: Bearer null` | `frontend/src/pages/AdminSettings.jsx:46` (and `:59, :80, :96, :116, :135, :159, :182, :212`) |
| **FE-07** | Frontend | Anomaly detail cannot resolve completed anomalies (fetches with `is_active=1`) | `frontend/src/pages/AnomalyData.jsx:55` |
| **FE-08** | Frontend | Mobile layout is unusable: fixed 240px sidebar plus `ml-60` on a 390px viewport | `frontend/src/layouts/MainLayout.jsx:23`; `frontend/src/components/Sidebar.jsx:43` |
| **FE-09** | Frontend | No error boundary; corrupt sidebar preference crashes the whole app | `frontend/src/layouts/MainLayout.jsx:9`; `frontend/src/main.jsx:8` |
| **FE-10** | Frontend | Public Signup page is non-functional in the default deployment | `frontend/src/pages/Signup.jsx:36`; `frontend/src/App.jsx:26` |
| **FE-11** | Frontend | nginx's 60s proxy timeout is shorter than the 90s RAG client timeout | `frontend/nginx.conf:28`; `frontend/src/api/api.js:15` |
| **FE-12** | Frontend | Analytics polling has no per-request timeout; one hung request freezes polling forever | `frontend/src/pages/Analytics.jsx:225` |
| **FE-13** | Frontend | `/auth/me` has no timeout; a hung auth check leaves a blank app | `frontend/src/auth/AuthProvider.jsx:26` |
| **KAF-06** | Kafka / Ingestion / Generator | Partial Chroma windows are never flushed until process shutdown | `backend/kafka/chroma_buffer.py:107-118,190-192`; `backend/kafka/consumer.py:488-489` |
| **KAF-07** | Kafka / Ingestion / Generator | `_flush_atm` pops events before the upsert; failures silently discard them | `backend/kafka/chroma_buffer.py:120-177` |
| **KAF-08** | Kafka / Ingestion / Generator | AnomalySyncer marks rows synced before the Chroma flush succeeds | `backend/kafka/anomaly_syncer.py:186-191` |
| **KAF-09** | Kafka / Ingestion / Generator | `AnomalySyncer` only ever queries the latest 100 rows, starving older unsynced anomalies | `backend/kafka/anomaly_syncer.py:103-109,114-127` |
| **KAF-10** | Kafka / Ingestion / Generator | Producer discards the send Future; asynchronous failures are dropped | `backend/kafka/producer.py:100-106` |
| **KAF-11** | Kafka / Ingestion / Generator | A3/A6 injectors emit 90/120 minutes of backdated metrics on every live call | `backend/generator/anomaly_injectors.py:234-289,557-599` |
| **KAF-12** | Kafka / Ingestion / Generator | Dead Letter Queue is never used; failed messages are committed and dropped | `backend/kafka/dlq.py:30-57`; `backend/kafka/consumer.py:459-460` |
| **KAF-13** | Kafka / Ingestion / Generator | `backoff` is unbound on the first failed tick, crashing the generator | `backend/generator/continuous_generator.py:171-179` |
| **KAF-14** | Kafka / Ingestion / Generator | Chroma embedding/upsert runs inline in the poll loop with no timeout | `backend/kafka/chroma_buffer.py:117-118,164-168`; `backend/kafka/consumer.py:420-435` |
| **KAF-15** | Kafka / Ingestion / Generator | Producer sends without a message key, so per-ATM ordering is not preserved | `backend/kafka/producer.py:100-104`; `backend/kafka/consumer.py:408-421` |
| **ML-04** | ML / Observability / Alerts | `predict`/`predict_proba` errors are outside the per-entity try/except and abort the whole cycle | `backend/src/anomaly_detection/ml/ml_detector.py:673-700` |
| **ML-05** | ML / Observability / Alerts | Stale-artifact guard validates only the scaler; stale artifacts are never re-downloaded | `backend/src/anomaly_detection/ml/ml_detector.py:280-302`, `backend/src/anomaly_detection/ml/ml_detector.py:328-343` |
| **ML-06** | ML / Observability / Alerts | Z-score layer runs on raw, unscaled features with an absolute std floor, so a single large-scale metric dominates | `backend/src/anomaly_detection/ml/ml_detector.py:157-206`, `backend/src/anomaly_detection/ml/ml_detector.py:177-185` |
| **ML-07** | ML / Observability / Alerts | Legacy `AnomalyDetector.save_anomalies` suppresses every future anomaly of the same type/ATM forever | `backend/src/anomaly_detection/anomaly_detector.py:974-985` |
| **ML-08** | ML / Observability / Alerts | The ON CONFLICT dedupe constraint can never fire because `detected_at` is `now()`; dedupe is a TOCTOU SELECT | `backend/src/anomaly_detection/ml/ml_detector.py:561-601`, `backend/src/anomaly_detection/anomaly_detector.py:993-995`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql:36-37` |
| **ML-09** | ML / Observability / Alerts | Redis Pub/Sub reports success with zero subscribers, has no retry, and publishes duplicates | `backend/src/alerts/pubsub.py:39-61` |
| **ML-10** | ML / Observability / Alerts | SageMaker upload script hardcodes a single MLflow run id, verifies nothing, and overwrites silently | `backend/src/scripts/upload_sagemaker_model.py:29-38`, `backend/src/scripts/upload_sagemaker_model.py:100-121` |
| **ML-11** | ML / Observability / Alerts | Isolation Forest contamination is grid-searched with a metric that ignores it; the `predict()` gate is therefore arbitrary | `backend/src/anomaly_detection/ml/train.py:132-171`, `backend/src/anomaly_detection/ml/ml_detector.py:691` |
| **ML-12** | ML / Observability / Alerts | Cross-validation uses shuffled folds over 50%-overlapping windows, inflating reported metrics | `backend/src/anomaly_detection/ml/train.py:452-461`, `backend/src/anomaly_detection/ml/train.py:594-596` |
| **ML-13** | ML / Observability / Alerts | `if_precision` is actually accuracy computed on data the IF was fitted on | `backend/src/anomaly_detection/ml/train.py:645-658`, `backend/src/anomaly_detection/ml/eval_external.py:68-72` |
| **ML-14** | ML / Observability / Alerts | No finite-value validation at the inference boundary; `"inf"`/overflow poisons the vector | `backend/src/anomaly_detection/ml/feature_engineering.py:132-134`, `backend/src/anomaly_detection/ml/feature_engineering.py:315-373`, `backend/src/anomaly_detection/ml/ml_detector.py:674-697` |
| **ML-15** | ML / Observability / Alerts | A7 out-of-order detection is silently disabled for datetime timestamps (the production type) | `backend/src/anomaly_detection/anomaly_detector.py:695-708` |
| **ML-16** | ML / Observability / Alerts | SageMaker cross-check sends the wrong feature semantics, blocks the poll loop, and its prediction is discarded | `backend/src/anomaly_detection/ml/ml_detector.py:373-433`, `backend/src/anomaly_detection/ml/ml_detector.py:911-922` |
| **RAG-05** | RAG / MCP / LLM | Prompt sanitization only affects retrieval/cache; raw query and unsanitized retrieved text reach the LLM | `backend/src/rag/router.py:474`, `backend/src/rag/router.py:558`, `backend/src/rag/router.py:613`, `backend/src/rag/generator.py:1049` |
| **RAG-06** | RAG / MCP / LLM | `/agent` endpoint blocks the event loop on Redis and Postgres | `backend/src/rag/router.py:598`, `backend/src/rag/router.py:633` |
| **RAG-07** | RAG / MCP / LLM | Invalid `REDIS_CACHE_TTL` crashes config import | `backend/src/rag/config.py:157` |
| **RAG-08** | RAG / MCP / LLM | OpenRouter-only deployments cannot run the agentic path | `backend/src/rag/config.py:168`, `backend/src/rag/agent.py:449`, `backend/src/rag/agent.py:764` |
| **RAG-09** | RAG / MCP / LLM | `/agent` cache key omits `top_k`/`include_trace`; a trace-less result poisons the entry | `backend/src/rag/router.py:604`, `backend/src/rag/router.py:648` |
| **RAG-10** | RAG / MCP / LLM | `classify_query_type` matches the substring `"sum"`, so “summary” becomes a stats query | `backend/src/rag/utils.py:120` |
| **RAG-11** | RAG / MCP / LLM | Golden `query_type`/`expected_tools` disagree with the real planner for 22/50 items | `backend/tests/eval/golden_set.json:2`, `backend/tests/eval/report.py:152` |
| **RAG-12** | RAG / MCP / LLM | Decision calibration/benchmark uses positive reference answers as a proxy, so ECE/accuracy and the SWAP-1 choice are biased | `backend/tests/eval/decision_calibration.py:25`, `backend/tests/eval/decision_calibration.py:182`, `backend/tests/eval/decision_benchmark.py:199` |
| **RAG-13** | RAG / MCP / LLM | Hybrid planner calls `get_machine_history` with `atm_id=None`, which fails validation | `backend/src/rag/agent.py:502`, `backend/src/mcp/tools/structured.py:120` |
| **RAG-14** | RAG / MCP / LLM | `_render_row` whitelist drops the most important fields of structured evidence | `backend/src/rag/agent.py:588` |
| **RAG-15** | RAG / MCP / LLM | Post-loop evidence is truncated in insertion order when the cross-encoder is not loaded | `backend/src/rag/agent.py:662` |
| **RAG-16** | RAG / MCP / LLM | No end-to-end or per-call deadline; LLM uses a new connection per call | `backend/src/rag/llm_client.py:30`, `backend/src/rag/llm_client.py:206`, `backend/src/rag/llm_client.py:306` |
| **RAG-17** | RAG / MCP / LLM | Agent post-loop generation never passes `query_type`, so every answer uses the diagnostic prompt | `backend/src/rag/agent.py:673`, `backend/src/rag/generator.py:364` |
| **RAG-18** | RAG / MCP / LLM | Telemetry silently drops token, cost and provider accounting | `backend/src/rag/telemetry.py:55`, `backend/src/rag/telemetry.py:97`, `backend/src/database/schema.sql:101` |
| **RAG-19** | RAG / MCP / LLM | `/agent` response never returns `query_id`, so clients cannot submit feedback | `backend/src/rag/router.py:633`, `backend/src/rag/router.py:652` |
| **INF-04** | Security / Infra / CI / Config | RDS master secret is written by two modules with conflicting DB identity | `terraform/modules/secrets/main.tf:30-40` vs `terraform/modules/rds/main.tf:25-34` |
| **INF-05** | Security / Infra / CI / Config | All CloudWatch alarms publish to an SNS topic with no subscribers | `terraform/modules/monitoring/main.tf:10-18` (alarms at `:47`, `:74`, `:101`) |
| **INF-06** | Security / Infra / CI / Config | Kafka runs PLAINTEXT on a public subnet with a public IP | `terraform/modules/kafka/main.tf:86-93`, `terraform/modules/kafka/user-data.sh:118-133` |
| **INF-07** | Security / Infra / CI / Config | ALB is public HTTP-only with no access logs, WAF, or deletion protection | `terraform/modules/ecs/main.tf:430-489`; SG ingress `terraform/modules/vpc/main.tf:229-238` |
| **INF-08** | Security / Infra / CI / Config | ChromaDB is persisted on ephemeral Fargate storage | `terraform/modules/ecs/main.tf:378-419` (service `:584-601`) |
| **INF-09** | Security / Infra / CI / Config | Makefile test targets swallow failures with `-` prefixes | `Makefile:114`, `Makefile:126-129` |
| **INF-10** | Security / Infra / CI / Config | Production CORS is hardcoded to localhost | `terraform/main.tf:90` |
| **INF-11** | Security / Infra / CI / Config | CI deletes the Terraform state lock unconditionally before plan/apply | `.github/workflows/terraform.yml:83-86`, `:186-188` |
| **INF-12** | Security / Infra / CI / Config | Compose ships insecure defaults and exposes every datastore on all interfaces | `docker-compose.yml:8`, `:194`, `:10`, `:45`, `:74`, `:82`, `:108`, `:187`, `:255` |
| **INF-13** | Security / Infra / CI / Config | Redis has no authentication and is published to the host | `docker-compose.yml:78-84` |
| **INF-14** | Security / Infra / CI / Config | GitHub Actions are pinned to mutable tags, not commit SHAs | `.github/workflows/*.yml` (e.g. `ci.yml:26,27,54,70,79,97,170`; `cd.yml:83,90,93`; `terraform.yml:49,55,118`) |
| **INF-15** | Security / Infra / CI / Config | Backend dependencies are unpinned (`>=`) with no lockfile | `backend/requirements.txt:1-49` |
| **INF-16** | Security / Infra / CI / Config | RAG eval workflow executes PR code with live LLM secrets | `.github/workflows/eval-gate.yml:44-61` |
| **INF-17** | Security / Infra / CI / Config | ECS runs one task per service with no autoscaling or rollback | `terraform/modules/ecs/main.tf:495-601` |

---

## 5. Medium / Low / Nit (condensed — full detail in section 6)

### Medium (140)

| ID | Area | Title | Location |
| --- | --- | --- | --- |
| **API-09** | API | Group-by representative row ignores the active filters | `backend/src/anomalies/anomalies_router.py:227-235` (also `:281-325`, `:369-377`) |
| **API-10** | API | MAJOR severity is omitted from the group severity ranking | `backend/src/anomalies/anomalies_router.py:214-217,267-270,372-375` |
| **API-11** | API | `PATCH /resolve` is a toggle, not an idempotent resolve | `backend/src/anomalies/anomalies_router.py:453-480` |
| **API-12** | API | Anomalies list `limit` has no upper bound | `backend/src/anomalies/anomalies_router.py:110-114,433-442` |
| **API-13** | API | Admin ingestion-errors pagination is unvalidated | `backend/src/admin/admin_router.py:71-80` |
| **API-14** | API | Analytics handlers return HTTP 200 with an error object | `backend/src/analytics/analytics_router.py:141-143,275-277,299-301,503-505` |
| **API-15** | API | Realtime stats skips the DB fallback when Redis has partial data | `backend/src/analytics/analytics_router.py:374-465` |
| **API-16** | API | Realtime stats uses blocking `KEYS` and N+1 Redis calls | `backend/src/analytics/analytics_router.py:378-412` |
| **API-17** | API | `/analysis/metrics` summary ignores the requested filters | `backend/src/analysis/analysis_router.py:47-54`, `backend/src/analysis/metrics.py:130-199` |
| **API-18** | API | `from_date` / `to_date` are unvalidated strings | `backend/src/anomalies/anomalies_router.py:159-164` |
| **API-19** | API | Deleted users keep valid tokens on non-admin routes | `backend/src/auth/auth_router.py:204-242` |
| **API-20** | API | Password length is unbounded; bcrypt silently truncates at 72 bytes | `backend/src/auth/auth_router.py:362-369`, `backend/src/admin/admin_router.py:132-146` |
| **API-21** | API | Anomaly dedup constraint is ineffective for `atm_id IS NULL` | `backend/src/database/schema.sql:54`, `backend/src/anomaly_detection/anomaly_detector.py:974-995` |
| **API-22** | API | Migrations are never applied automatically | `backend/src/database/init_db.py:94-162`, `backend/src/database/migrations/001_rename_detection_sources.sql`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql` |
| **API-23** | API | `init_db` runs DDL and seeding concurrently in every worker | `backend/src/api/server.py:68-78`, `backend/src/database/init_db.py:136-154`, `backend/Dockerfile:45` |
| **API-24** | API | Missing indexes for timestamp-range analytics | `backend/src/database/schema.sql:127-138`, `backend/src/analytics/analytics_router.py:66,195`, `backend/src/analysis/metrics.py:38` |
| **API-25** | API | Redis client singleton is not thread-safe | `backend/src/cache/redis_client.py:59-97` |
| **API-26** | API | `get_conn` does not retry pool creation and has no connect timeout | `backend/src/database/connection.py:17-59`, `backend/src/database/config.py:13-19` |
| **API-27** | API | A7 detail builder reads keys the detector no longer emits | `backend/src/analysis/analysis.py:824-830`, `backend/src/anomaly_detection/anomaly_detector.py:750-757` |
| **API-28** | API | `build_detailed_table` assumes explanation JSON is an object | `backend/src/analysis/analysis.py:443-445,465,489` |
| **API-29** | API | `run_wipe` leaves active anomalies behind | `backend/src/admin/cleanup.py:18-23,84-111` |
| **API-30** | API | Anomaly markers disappear for buckets with no events/metrics | `backend/src/analytics/analytics_router.py:127-129,262-264` |
| **API-31** | API | Global `feedback_rating` is last-writer-wins; false-positive counts go stale | `backend/src/anomalies/anomalies_router.py:541-582` |
| **API-32** | API | Secure cookie defaults to false; production only logs a warning | `backend/src/auth/auth_router.py:74-80,89-98` |
| **API-33** | API | No rate limiting on expensive authenticated endpoints | `backend/src/api/server.py:319-325`, `backend/src/analysis/analysis_router.py:18-31`, `backend/src/analytics/analytics_router.py` |
| **API-34** | API | `/health/ready` is not exempt from TrustedHost validation | `backend/src/api/server.py:149-161` |
| **API-35** | API | Cleanup/wipe triggers can overlap with the hourly scheduler | `backend/src/admin/admin_router.py:111-123`, `backend/src/api/server.py:80-84`, `backend/src/admin/cleanup.py` |
| **FE-14** | FE | RAG history pagination counter is not reset when the tab re-fetches page 1 | `frontend/src/pages/DiagnosticAssistant.jsx:254` and `:407` |
| **FE-15** | FE | Chat history is persisted globally in localStorage and survives logout (cross-user leak) | `frontend/src/providers/RAGProvider.jsx:13` |
| **FE-16** | FE | Analytics poll runs 4 requests every 5s (including static metric list) and has a stale-closure dependency | `frontend/src/pages/Analytics.jsx:288` and `:295` |
| **FE-17** | FE | Changing sort/entity/type/severity/detector does not reset pagination | `frontend/src/hooks/useAnomalyList.js:175` |
| **FE-18** | FE | Severity filter cannot select `LOW` | `frontend/src/components/AnomalyListFilters.jsx:98` |
| **FE-19** | FE | Analytics filter/remove controls are non-semantic clickable `<div>`s | `frontend/src/pages/Analytics.jsx:478` and `:555` |
| **FE-20** | FE | Collapsed sidebar nav buttons have no accessible name | `frontend/src/components/Sidebar.jsx:81` (and `:110`) |
| **FE-21** | FE | Global search input has no programmatic label | `frontend/src/components/SearchBar.jsx:22` |
| **FE-22** | FE | Diagnostic chat input is unlabelled and example prompts do not send | `frontend/src/pages/DiagnosticAssistant.jsx:353` and `:371` |
| **FE-23** | FE | Two competing theme systems; stored theme is ignored and `lib/theme.ts` is dead code | `frontend/src/providers/ThemeProvider.jsx:6`; `frontend/src/lib/theme.ts:16` |
| **FE-24** | FE | API errors lose HTTP status; all 404s are reported with a RAG-specific message | `frontend/src/api/api.js:49` |
| **FE-25** | FE | RAG query cannot be cancelled; state updates after navigation | `frontend/src/providers/RAGProvider.jsx:86` (`queryRAG` has no signal) |
| **FE-26** | FE | Anomaly detail couples the two fetches with `Promise.all` and never cancels on unmount | `frontend/src/pages/AnomalyData.jsx:53` |
| **FE-27** | FE | AdminSettings loads and mutations have no cancellation/timeout; hung requests disable the UI | `frontend/src/pages/AdminSettings.jsx:91` (and all direct `fetch` calls) |
| **FE-28** | FE | Login reports every failure as "invalid credentials" and does not redirect signed-in users away | `frontend/src/pages/Login.jsx:41` |
| **FE-29** | FE | Docker build context has no `.dockerignore`; host `node_modules` overwrite the container install | `frontend/Dockerfile:17` |
| **FE-30** | FE | nginx serves the SPA with no security headers | `frontend/nginx.conf:12` |
| **FE-31** | FE | ESLint skips TypeScript-ish files and hides unused uppercase imports | `frontend/eslint.config.js:10` |
| **FE-32** | FE | Coverage has no thresholds, so the suite can regress silently | `frontend/vitest.config.js:31` |
| **KAF-16** | KAF | Dedup check and mark are separate, non-atomic Redis operations | `backend/kafka/deduplicator.py:117-132`; `backend/kafka/consumer.py:396-406,445` |
| **KAF-17** | KAF | A crash between flush and commit duplicates the batch; the sink has no idempotency key | `backend/kafka/consumer.py:440-460`; `backend/src/database/schema.sql:11-34` |
| **KAF-18** | KAF | Dedup key namespace, type coercion, TTL and fallback weaknesses | `backend/kafka/deduplicator.py:30,44,80-88,117-132` |
| **KAF-19** | KAF | Detection lock TTL equals the trigger interval and can expire mid-sweep | `backend/kafka/consumer.py:167-204` |
| **KAF-20** | KAF | `consumer.commit()` is unguarded; a rebalance raises and terminates the consumer | `backend/kafka/consumer.py:459-460` |
| **KAF-21** | KAF | Producer singleton creation is not thread-safe | `backend/kafka/producer.py:117-124` |
| **KAF-22** | KAF | Live-loop shutdown never flushes/closes the producer | `backend/generator/continuous_generator.py:162-179` |
| **KAF-23** | KAF | `GENERATOR_SEED` does not seed the emitters/injectors | `backend/generator/continuous_generator.py:54-55`; `backend/generator/emitters.py:20`; `backend/generator/anomaly_injectors.py:21` |
| **KAF-24** | KAF | The "exponential" backoff never grows | `backend/generator/continuous_generator.py:174-178` |
| **KAF-25** | KAF | A1 always uses the same hard-coded correlation id | `backend/generator/anomaly_injectors.py:49` |
| **KAF-26** | KAF | `transaction_success_rate` uses inconsistent units | `backend/generator/anomaly_injectors.py:455,474,493,526`; `:201-202` |
| **KAF-27** | KAF | Prometheus parser turns a thousands separator into a decimal | `backend/src/ingestion/parsers/prometheus.py:80-85` |
| **KAF-28** | KAF | CSV parsers silently shift columns on unquoted commas | `backend/src/ingestion/parsers/prometheus.py:37-52,70-95` (same pattern in `gcp_cloud_metrics.py:41-57`, `windows_os.py:41-53`) |
| **KAF-29** | KAF | NaN/inf accepted as metric values | `backend/src/ingestion/parsers/prometheus.py:64-68` |
| **KAF-30** | KAF | `ingestion_errors.raw_input` is unbounded | `backend/kafka/handlers/event_handler.py:48-54,128-140`; `backend/kafka/handlers/metric_handler.py:51-58,123-135` |
| **KAF-31** | KAF | Unbounded payload text is embedded into Chroma/RAG context | `backend/kafka/chroma_buffer.py:137,202-205`; `backend/kafka/handlers/event_handler.py:102-117` |
| **KAF-32** | KAF | Anomaly sync state does N+1 Redis calls and grows without bound | `backend/kafka/anomaly_syncer.py:64-95` |
| **KAF-33** | KAF | Health endpoint reports healthy regardless of pipeline state | `backend/kafka/consumer.py:247-274,303-306` |
| **KAF-34** | KAF | Lenient/ambiguous dateutil timestamp parsing in the parsers | `backend/src/ingestion/utils.py:28-33` |
| **KAF-35** | KAF | `sync_once` reports buffered anomalies as synced | `backend/kafka/anomaly_syncer.py:159-193`; `backend/kafka/chroma_buffer.py:176-177` |
| **KAF-36** | KAF | A non-string severity drops the whole Chroma window | `backend/kafka/chroma_buffer.py:126-135,179-188` |
| **KAF-37** | KAF | The offline parsers are not wired into any production path | `backend/src/ingestion/parsers/*.py` (no production importer) |
| **KAF-38** | KAF | `EventDataParser`/`MetricDataParser` flush is all-or-nothing and clears on failure | `backend/src/ingestion/parsers/base_parser.py:194-240,250-294` |
| **KAF-39** | KAF | `write_helper` classifies transients by substring matching | `backend/src/ingestion/write_helper.py:58-84` |
| **ML-17** | ML | `_ingestion_errors_in_window` swallows all DB errors with no log | `backend/src/anomaly_detection/anomaly_detector.py:70-105` |
| **ML-18** | ML | S3 model download writes directly to final paths; a partial failure leaves a mixed artifact set | `backend/src/anomaly_detection/ml/ml_detector.py:345-371` |
| **ML-19** | ML | OTEL collector has no `batch` processor, `memory_limiter`, or health extension | `backend/otel-collector-config.yaml:13-21` |
| **ML-20** | ML | Class-balanced sample weights plus a fixed 0.70 confidence threshold produce uncalibrated decisions | `backend/src/anomaly_detection/ml/train.py:389-402`, `backend/src/anomaly_detection/ml/ml_detector.py:57`, `backend/src/anomaly_detection/ml/ml_detector.py:709` |
| **ML-21** | ML | Every successful training run is promoted to `champion` with no quality gate | `backend/src/anomaly_detection/ml/train.py:748-788` |
| **ML-22** | ML | IF feature selection and grid search leak holdout information | `backend/src/anomaly_detection/ml/train.py:538-559`, `backend/src/anomaly_detection/ml/train.py:594-604` |
| **ML-23** | ML | `_query_window` has no upper time bound or `LIMIT`; fallback re-queries and discards the first result | `backend/src/anomaly_detection/ml/ml_detector.py:479-510` |
| **ML-24** | ML | `detected_at` is persistence time, not the incident/window time | `backend/src/anomaly_detection/ml/ml_detector.py:577-601` |
| **ML-25** | ML | `eval_external` crashes on an unseen label and does not validate feature compatibility | `backend/src/anomaly_detection/ml/eval_external.py:42-69` |
| **ML-26** | ML | `getattr(scaler, "n_features_in_", n_expected)` lets a scaler without the attribute bypass validation | `backend/src/anomaly_detection/ml/ml_detector.py:280-282` |
| **ML-27** | ML | Inference metrics are logged outside the run/into an implicit run | `backend/src/anomaly_detection/ml/ml_detector.py:844-866` |
| **ML-28** | ML | Per-cycle INFO logs from the SageMaker path; no inference latency/score metrics | `backend/src/anomaly_detection/ml/ml_detector.py:390`, `backend/src/anomaly_detection/ml/ml_detector.py:419`, `backend/src/anomaly_detection/ml/ml_detector.py:917-922` |
| **ML-29** | ML | Tracing bootstrap marks itself configured before it succeeds and never flushes | `backend/src/observability/tracing.py:74-85`, `backend/src/observability/tracing.py:125-143` |
| **ML-30** | ML | Auto-instrumentors capture full request URLs with no attribute scrubbing (needs verification) | `backend/src/observability/tracing.py:87-89` |
| **ML-31** | ML | Pub/Sub helper can fail on non-JSON-serialisable payloads and is not atomic | `backend/src/alerts/pubsub.py:43-52` |
| **ML-32** | ML | `a5_detection` treats a genuine 0.0 success rate as missing | `backend/src/anomaly_detection/anomaly_detector.py:507-517` |
| **ML-33** | ML | `a3_detection` treats any FATAL-defined event as an OOM event | `backend/src/anomaly_detection/anomaly_detector.py:289-300` |
| **ML-34** | ML | A2 requires only one `CASSETTE_EMPTY` while the docstring says two; the test enforces the mismatch | `backend/src/anomaly_detection/anomaly_detector.py:196-201`, `backend/src/anomaly_detection/anomaly_detector.py:248-251` |
| **ML-35** | ML | `_temporal_split` yields an empty train mask when timestamps are tied/too close, then `clf.fit` gets an empty set | `backend/src/anomaly_detection/ml/train.py:212-229`, `backend/src/anomaly_detection/ml/train.py:439-441` |
| **ML-36** | ML | Upload script has no error handling, timeouts, or deterministic packaging | `backend/src/scripts/upload_sagemaker_model.py:41-54`, `backend/src/scripts/upload_sagemaker_model.py:84-90` |
| **ML-37** | ML | Model artifacts live in the source tree and are loaded from a possibly read-only package directory | `backend/src/anomaly_detection/ml/ml_detector.py:54`, `backend/src/anomaly_detection/ml/train.py:64`, `backend/src/anomaly_detection/ml/artifacts/` |
| **RAG-20** | RAG | Cross-encoder logits are mapped to distance as `1 - score`, collapsing confidence to 0/1 | `backend/src/rag/retriever.py:174`, `backend/src/rag/retriever.py:521` |
| **RAG-21** | RAG | Temporal boost is overwritten by cross-encoder reranking | `backend/src/rag/retriever.py:495` |
| **RAG-22** | RAG | Error payloads without `chunks`/`rows` become empty evidence rows | `backend/src/rag/agent.py:357` |
| **RAG-23** | RAG | Citation grounding uses substring matching, so unrelated ids ground a claim | `backend/src/rag/generator.py:259` |
| **RAG-24** | RAG | Self-consistency uses the first completed sample, not a majority vote | `backend/src/rag/generator.py:567`, `backend/src/rag/generator.py:409` |
| **RAG-25** | RAG | Jev throttle sleeps while holding the client-wide lock | `backend/src/rag/decision_client.py:373` |
| **RAG-26** | RAG | A new `httpx.Client` is created per `get_decision_provider()` call and never closed | `backend/src/rag/decision_client.py:219`, `backend/src/rag/decision_client.py:415`, `backend/src/rag/generator.py:357` |
| **RAG-27** | RAG | Retriever caches and singleton are not thread-safe | `backend/src/rag/retriever.py:130`, `backend/src/rag/retriever.py:282`, `backend/src/rag/retriever.py:709` |
| **RAG-28** | RAG | `error_only` filter includes NORMAL/UNKNOWN anomaly tags, making it effectively a no-op | `backend/src/rag/config.py:47`, `backend/src/rag/retriever.py:442` |
| **RAG-29** | RAG | MCP adapter singleton is racy and bound to the first event loop | `backend/src/mcp/adapter.py:24`, `backend/src/mcp/adapter.py:27` |
| **RAG-30** | RAG | Agent/hybrid graph singletons are not lock-protected | `backend/src/rag/agent.py:458`, `backend/src/rag/agent.py:528` |
| **RAG-31** | RAG | RAGAS shard merge weights each metric by total rows, not by its non-NaN count | `backend/tests/eval/run_ragas.py:254` |
| **RAG-32** | RAG | RAGAS cache signature ignores the golden set, code and system mix | `backend/tests/eval/run_ragas.py:130`, `backend/tests/eval/run_ragas.py:411` |
| **RAG-33** | RAG | No-key mode makes the RAGAS gate exit 0, silently disabling CI regression checks | `backend/tests/eval/run_ragas.py:379` |
| **RAG-34** | RAG | Report's per-category RAGAS table reads a `score` key that is never populated | `backend/tests/eval/report.py:363`, `backend/tests/eval/run_ragas.py:181` |
| **RAG-35** | RAG | Benchmark cost accounting and cascade simulation disagree on missing Jev data | `backend/tests/eval/decision_benchmark.py:306` |
| **RAG-36** | RAG | Jev decision cost is mislabelled as provider “jev” even when the LLM path paid | `backend/src/rag/generator.py:720`, `backend/src/rag/agent.py:685` |
| **RAG-37** | RAG | Sync DB calls remain in async feedback/history/stats endpoints | `backend/src/rag/router.py:681`, `backend/src/rag/router.py:717`, `backend/src/rag/router.py:769`, `backend/src/rag/router.py:794` |
| **RAG-38** | RAG | Redis rate-limit failure is unhandled and returns 500 | `backend/src/rag/router.py:52`, `backend/src/rag/router.py:64` |
| **RAG-39** | RAG | One bad numeric env var resets every numeric setting | `backend/src/rag/config.py:33` |
| **RAG-40** | RAG | Rerank failures are swallowed with `pass` | `backend/src/rag/agent.py:665` |
| **RAG-41** | RAG | Generation/retrieval are not covered by tracing spans | `backend/src/rag/agent.py:823`, `backend/src/rag/retriever.py:457` |
| **RAG-42** | RAG | Tool arguments (including user queries and correlation ids) are persisted in telemetry | `backend/src/rag/agent.py:311`, `backend/src/rag/telemetry.py:109` |
| **RAG-43** | RAG | A fallback-template answer is still critiqued, regenerated and confidence-scored | `backend/src/rag/generator.py:514`, `backend/src/rag/generator.py:421` |
| **RAG-44** | RAG | `finish_reason` is ignored, so truncated generations are treated as complete | `backend/src/rag/llm_client.py:317` |
| **RAG-45** | RAG | Any Chroma `get_collection` error is treated as “collection missing” and a new empty collection is created | `backend/src/rag/retriever.py:191` |
| **RAG-46** | RAG | Config confidence thresholds are dead; uncertainty hardcodes 0.8/0.5 | `backend/src/rag/config.py:37`, `backend/src/rag/uncertainty.py:28` |
| **RAG-47** | RAG | Jev intent routing thresholds on `.confidence`, not `.probability` (semantics unverified) | `backend/src/rag/agent.py:221`, `backend/src/rag/decision_client.py:88` |
| **RAG-48** | RAG | Evidence fusion is unbounded across tool rounds | `backend/src/rag/agent.py:326` |
| **RAG-49** | RAG | `_CapMiddleware` may not stop the tool calls it counts; cap vs recursion limit ambiguous | `backend/src/rag/agent.py:414`, `backend/src/rag/agent.py:815` |
| **RAG-50** | RAG | Guardrail/offload tests provide false confidence | `backend/tests/unit/test_agent_guardrails.py:89`, `backend/tests/unit/test_rag_intent_routing.py:248`, `backend/tests/unit/test_rag_event_loop_offload.py:153` |
| **INF-18** | INF | Terraform plan/apply jobs override `permissions` and lose `contents: read` | `.github/workflows/terraform.yml:41-43`, `:165-166` |
| **INF-19** | INF | Checkov is soft-fail everywhere while comments claim it is enforced | `.github/workflows/ci.yml:79-84`; `.pre-commit-config.yaml:31-38`; `terraform/.checkov.yml:14-92` |
| **INF-20** | INF | Environment defaults to "production" but prod controls are suppressed as "dev" | `terraform/variables.tf:9-13`; `terraform/.checkov.yml:59-83`; RDS/ECS comments |
| **INF-21** | INF | RDS has one-day backups, single-AZ and no performance/monitoring | `terraform/modules/rds/main.tf:78-115` |
| **INF-22** | INF | Kafka is a single broker with replication factor 1 | `terraform/modules/kafka/user-data.sh:128-132`; `docker-compose.yml:34-39` |
| **INF-23** | INF | ECS images use mutable `:latest` tags | `terraform/modules/ecs/main.tf:154` (and `:227`, `:297`, `:344`, `:389`) |
| **INF-24** | INF | Secrets module commits PLACEHOLDER values and a hardcoded RDS endpoint | `terraform/modules/secrets/main.tf:57`, `:61`, `:101-102`, `:132`, `:168` |
| **INF-25** | INF | No per-service `.dockerignore`; 778 MB backend build context | `.dockerignore` (root only), `backend/Dockerfile:36`; `docker-compose.yml:140` (`build: ./backend`) |
| **INF-26** | INF | Frontend/MLflow images are unpinned, run as root, and lack HEALTHCHECK | `frontend/Dockerfile:8,21,30`; `mlflow/Dockerfile:2,8` |
| **INF-27** | INF | nginx has no security headers, proxy timeouts, or gzip | `frontend/nginx.conf:12-89` |
| **INF-28** | INF | Backend/MCP services depend on DB only, racing Redis/Chroma/Kafka | `docker-compose.yml:233-237`, `:276-282` |
| **INF-29** | INF | MCP server is published on the host with no authentication | `docker-compose.yml:249-255` |
| **INF-30** | INF | Production deploy has no environment approval gate | `.github/workflows/cd.yml:68-74`, `:176-182` |
| **INF-31** | INF | Terraform `required_version` allows versions that do not support `use_lockfile` | `terraform/providers.tf:4`; `terraform/backend.tf:5-11` |
| **INF-32** | INF | `postgres_test` has no healthcheck and the test runner sleeps a fixed 3 s | `docker-compose.yml:358-370`; `:376-387` |
| **INF-33** | INF | No coverage threshold and no strict pytest markers | `.coveragerc:1-17`; `pytest.ini:1-26` |
| **INF-34** | INF | CloudFront has no logging or WAF | `terraform/modules/frontend/main.tf:106-225` |
| **INF-35** | INF | CI installs audit/scanner tooling unpinned | `.github/workflows/ci.yml:67`, `.github/workflows/terraform.yml:77` |

### Low (62)

| ID | Area | Title | Location |
| --- | --- | --- | --- |
| **API-36** | API | A1 analysis keys do not match the detector state | `backend/src/analysis/analysis.py:465-468`, `backend/src/anomaly_detection/anomaly_detector.py:128-140` |
| **API-37** | API | Timeseries cutoff uses a naive datetime | `backend/src/analysis/metrics.py:37` |
| **API-38** | API | Logout returns 500 on Redis errors and on tokens without `exp` | `backend/src/auth/auth_router.py:145-154,409-421` |
| **API-39** | API | JWT decode does not require `exp` or `sub` | `backend/src/auth/auth_router.py:224` |
| **API-40** | API | Counter increments are non-atomic | `backend/src/analytics/analytics_router.py:306-341` |
| **API-41** | API | HyperLogLog unique-ATM tracking is dead; `unique_atms` ignores it | `backend/src/analytics/analytics_router.py:332-354,471-488` |
| **API-42** | API | Large commented-out blocks and stale design notes in analysis | `backend/src/analysis/analysis.py:108-209,229-248,427-430` |
| **API-43** | API | Repeated row-dict construction in `build_detailed_table` | `backend/src/analysis/analysis.py:474-493` (repeated 8×) |
| **API-44** | API | Inconsistent severity ordering (HIGH vs MAJOR) | `backend/src/analysis/analysis.py:141`, `backend/src/anomalies/anomalies_router.py:214-217,408-411`, `backend/src/analysis/metrics.py:146-149` |
| **API-45** | API | CORS/ALLOWED_HOSTS env parsing has no trim or wildcard guard | `backend/src/api/server.py:166-172,278-284` |
| **API-46** | API | `release_conn` can leak a broken connection | `backend/src/database/connection.py:62-70` |
| **API-47** | API | `clear_ingestion_errors` deletes the whole table in one statement | `backend/src/admin/admin_router.py:101-108` |
| **API-48** | API | Cleanup docstring claims VACUUM but the code skips it | `backend/src/admin/cleanup.py:1-5,140-145` |
| **API-49** | API | Retention-seed test asserts only the INSERT text | `backend/tests/unit/test_db_init.py:84-96` |
| **API-50** | API | No test that production seeding does not create default credentials | `backend/tests/integration/test_auth_security.py:248-280` |
| **API-51** | API | Resolve endpoint is tested in only one direction | `backend/tests/integration/test_anomalies_endpoints.py:101-104` |
| **API-52** | API | All-time analytics is only tested on an empty database | `backend/tests/integration/test_analytics_router_endpoints.py:68-75` |
| **API-53** | API | Summary filter behavior is untested | `backend/tests/unit/test_analysis_metrics.py:90-121` |
| **API-54** | API | Rate-limit tests never exercise proxy/forwarded IP mapping | `backend/tests/unit/test_rate_limiting.py:140-160` |
| **FE-33** | FE | RAG localStorage shape is trusted; a valid-JSON non-array crashes the Diagnostic page | `frontend/src/providers/RAGProvider.jsx:20` |
| **FE-34** | FE | `fetchEntities` contract test asserts the wrong response shape | `frontend/src/test/api/api.test.js:68` |
| **FE-35** | FE | "Redirects root to /dashboard" test renders Dashboard directly, not the router | `frontend/src/test/components/App.test.jsx:35` |
| **FE-36** | FE | Auth routing test only asserts a fetch call, not the redirect | `frontend/src/test/components/AppRoutes.test.jsx:55` |
| **FE-37** | FE | Missing tests for the highest-risk paths | `frontend/src/test/pages/AnomalyDataCoverage.test.jsx:734`, `frontend/src/test/pages/Signup.test.jsx:1`, `frontend/src/test/auth/AuthProviderActions.test.jsx:81` |
| **FE-38** | FE | Dead API exports and a dead date helper | `frontend/src/api/api.js:126`, `:154`, `:164`; `frontend/src/lib/utils.ts:46` |
| **FE-39** | FE | `console.error` left in production paths | `frontend/src/hooks/useAnomalyList.js:78`; `frontend/src/pages/AnomalyData.jsx:35,46,73`; `frontend/src/pages/Analytics.jsx:276`; `frontend/src/pages/AdminSettings.jsx:53,68,87,105`; `frontend/src/pages/DiagnosticAssistant.jsx:244` |
| **FE-40** | FE | Google Fonts loaded at runtime from a third-party origin | `frontend/src/index.css:1` |
| **FE-41** | FE | `navigate(-1)` can exit the app or loop on deep links | `frontend/src/components/BackButton.jsx:9` |
| **FE-42** | FE | ProtectedRoute/AdminRoute render `null` while loading and drop the intended destination | `frontend/src/components/ProtectedRoute.jsx:16`; `frontend/src/components/AdminRoute.jsx:16`; `frontend/src/components/ProtectedRoute.jsx:17` |
| **FE-43** | FE | Query params are double-encoded | `frontend/src/api/api.js:89` |
| **FE-44** | FE | Deselecting all event sources sends an empty `sources=` and shows all data | `frontend/src/pages/Analytics.jsx:228` |
| **FE-45** | FE | RAGProvider cannot abort an in-flight query and writes after unmount | `frontend/src/providers/RAGProvider.jsx:123` |
| **FE-46** | FE | Sidebar never marks `/data/:type` or `/admin/settings` consistently | `frontend/src/components/Sidebar.jsx:67` |
| **FE-47** | FE | AdminSettings form labels are not associated with inputs | `frontend/src/pages/AdminSettings.jsx:304` |
| **FE-48** | FE | RAG/diagnostic history uses array index as a fallback key | `frontend/src/pages/DiagnosticAssistant.jsx:403`; `:159` |
| **KAF-40** | KAF | Module-level `signal.signal` in the generator | `backend/generator/continuous_generator.py:50-51` |
| **KAF-41** | KAF | Dead `_in_backfill` flag and `BACKFILL_MODE` config | `backend/generator/continuous_generator.py:41,99-106,135`; `backend/generator/config.py:13-17` |
| **KAF-42** | KAF | Dead progressive-anomaly state in the injectors | `backend/generator/anomaly_injectors.py:16,26-34` |
| **KAF-43** | KAF | `config.py` crashes at import on malformed numeric env vars | `backend/generator/config.py:9-17` |
| **KAF-44** | KAF | `training_dataset` writes non-atomically and uses duplicated/inconsistent constants | `backend/generator/training_dataset.py:32-33,872-920` |
| **ML-38** | ML | Dead code: `_attribution_for` and `RollingBaseline.compute_baseline_features` are unused in production | `backend/src/anomaly_detection/ml/ml_detector.py:187-206`, `backend/src/anomaly_detection/ml/ml_detector.py:435-462` |
| **ML-39** | ML | `assert FEATURE_COUNT == len(FEATURE_NAMES)` is tautological | `backend/src/anomaly_detection/ml/feature_engineering.py:84-87` |
| **ML-40** | ML | Double `_iso` call per entity (`predict` + `score_samples`) | `backend/src/anomaly_detection/ml/ml_detector.py:691-696` |
| **ML-41** | ML | `_query_window` fallback doubles DB work even when the primary window already returned usable rows | `backend/src/anomaly_detection/ml/ml_detector.py:493-510` |
| **ML-42** | ML | `window_end` is computed and returned but never used as a filter | `backend/src/anomaly_detection/ml/ml_detector.py:476-512` |
| **ML-43** | ML | Duplicate `timedelta` import inside a method; redundant `_loaded` assignment | `backend/src/anomaly_detection/ml/ml_detector.py:522`, `backend/src/anomaly_detection/ml/ml_detector.py:304` |
| **RAG-51** | RAG | Decision span attributes are overwritten per question | `backend/src/rag/agent.py:159`, `backend/src/rag/generator.py:311` |
| **RAG-52** | RAG | Decision answer probabilities are not range-validated | `backend/src/rag/decision_client.py:166` |
| **RAG-53** | RAG | Response cache is not user/tenant scoped and reuses another user's `query_id` | `backend/src/rag/cache.py:16`, `backend/src/rag/router.py:514` |
| **RAG-54** | RAG | `rag_pipeline` returns raw exception text | `backend/src/rag/rag_pipeline.py:97` |
| **RAG-55** | RAG | `get_error_context` matches the key against both columns and is not ATM-scoped; messages are untruncated | `backend/src/mcp/tools/structured.py:324` |
| **RAG-56** | RAG | `_get_query_by_id` falls back to a global lookup for anonymous users | `backend/src/rag/router.py:931` |
| **RAG-57** | RAG | `sanitize_query` uses a fragile denylist (including a non-ASCII literal) and is inconsistently applied | `backend/src/rag/utils.py:180` |
| **RAG-58** | RAG | `RAG_SAMPLES=0/negative` crashes the self-consistency executor | `backend/src/rag/generator.py:556`, `backend/src/rag/config.py:35` |
| **INF-36** | INF | `.env.example` contains AWS's canonical example access keys | `.env.example:120-121` |
| **INF-37** | INF | A Terraform plan binary sits in the repo working tree | `terraform/tfplan` (91 KB, untracked, ignored by `.gitignore:36`) |
| **INF-38** | INF | `.gitignore` has gaps for env variants, plans, keys and mlruns | `.gitignore:17`, `:33-36`, `:62` |
| **INF-39** | INF | `MLFLOW_TRACKING_URI` points at the profile-gated `mlflow` service | `docker-compose.yml:156`, `:195`, `:326-329` |
| **INF-40** | INF | Root `package.json` is dead configuration | `package.json:1-23` |
| **INF-41** | INF | Compose has a single implicit network — no service segmentation | `docker-compose.yml` (no `networks:` key; verified) |
| **INF-42** | INF | `ALLOWED_HOSTS`/CORS trust wildcards spanning all AWS hosts | `terraform/modules/ecs/variables.tf:134`, `:141-145` |
| **INF-43** | INF | No `timeout-minutes` on most CI jobs | `.github/workflows/ci.yml`, `cd.yml`, `terraform.yml` (0 occurrences; only `codeql.yml:25` and `eval-gate.yml:31` set it) |

### Nit (16)

| ID | Area | Title | Location |
| --- | --- | --- | --- |
| **API-55** | API | Redis singleton race is untested | `backend/tests/unit/test_redis_client.py` |
| **FE-49** | FE | Password minimum length differs between Signup and backend | `frontend/src/pages/Signup.jsx:18` |
| **FE-50** | FE | Many installed Radix/UI dependencies are never imported | `frontend/package.json:16` |
| **FE-51** | FE | `selectedMetricSources` is state with no setter | `frontend/src/pages/Analytics.jsx:182` |
| **KAF-45** | KAF | Stale/misleading docstrings and docs | `backend/generator/anomaly_injectors.py:1-7`; `backend/kafka/chroma_buffer.py:1-8`; `docs/README-full.md:306,322` |
| **KAF-46** | KAF | Test fixture globally replaces the `kafka` module with a MagicMock | `backend/tests/conftest.py:68-84` |
| **KAF-47** | KAF | A test encodes the generator `backoff` crash as expected behaviour | `backend/tests/unit/test_generator_coverage.py:316-348` |
| **KAF-48** | KAF | "Stress"/concurrency tests use mocked producers and in-memory dedup only | `backend/tests/stress/test_kafka_throughput.py:1-8,70-100`; `backend/tests/unit/test_generator_concurrent_writes.py:19-33` |
| **KAF-49** | KAF | Chroma/parser tests lock in lossy behaviour and count-only assertions | `backend/tests/unit/test_kafka_chroma_buffer.py:255-286`; `backend/tests/unit/test_kafka_infra_coverage.py:113-120`; `backend/tests/unit/test_atm_app_parser.py:8-27`; `backend/tests/unit/test_prometheus_parser.py:6-34` |
| **ML-44** | ML | `RollingBaseline` tests use 47-wide vectors while `FEATURE_COUNT` is 48 | `backend/tests/unit/test_ml_detector.py:767-802` |
| **ML-45** | ML | Test suite locks in the permanent-dedupe and zero-subscriber behaviours as correct | `backend/tests/unit/test_anomaly_ml_telemetry_coverage.py:474-500`, `backend/tests/unit/test_pubsub_alerts.py:14-31` |
| **INF-44** | INF | Dependabot does not cover `terraform/bootstrap` or the root npm manifest | `.github/dependabot.yml:125-141` |
| **INF-45** | INF | Terraform provider versions drift across directories | `terraform/.terraform.lock.hcl:5` (6.74.0), `terraform/bootstrap/.terraform.lock.hcl` (5.100.0), `terraform/tests/modules/*/.terraform.lock.hcl` (6.51.0) |
| **INF-46** | INF | Pre-commit checkov rev is stale and its comment contradicts CI | `.pre-commit-config.yaml:31-38` |
| **INF-47** | INF | No `.dockerignore` entry for `.env` / secrets and no secret scanning pre-commit hook | `.dockerignore:1-14`; `.pre-commit-config.yaml:6-38` |
| **INF-48** | INF | Compose bind-mounts mask the built image code | `docker-compose.yml:181-182`, `:245-247`, `:290-291`, `:323-324` |

---

## 6. Full findings — verbatim from area reviews

### API — Backend API & Data Layer

*Source: [`01-backend-api-data.md`](./01-backend-api-data.md)*

#### API-01 [Critical] Default admin account is seeded with password "admin"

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

#### API-02 [Critical] Known default JWT secret passes the length check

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

#### API-03 [High] Retention configuration is reset to 7 days on every startup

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

#### API-04 [High] `/analysis/detailed` loads and ranks the entire anomalies table per request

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

#### API-05 [High] Connection pool sizing × 4 uvicorn workers oversubscribes PostgreSQL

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

#### API-06 [High] Login rate limit uses the proxy IP in production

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

#### API-07 [High] Redis outage adds up to 2 seconds to every authenticated request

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

#### API-08 [High] All-time analytics (`hours=0`) builds an unbounded bucket list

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

#### API-09 [Medium] Group-by representative row ignores the active filters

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

#### API-10 [Medium] MAJOR severity is omitted from the group severity ranking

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

#### API-11 [Medium] `PATCH /resolve` is a toggle, not an idempotent resolve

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

#### API-12 [Medium] Anomalies list `limit` has no upper bound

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

#### API-13 [Medium] Admin ingestion-errors pagination is unvalidated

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

#### API-14 [Medium] Analytics handlers return HTTP 200 with an error object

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

#### API-15 [Medium] Realtime stats skips the DB fallback when Redis has partial data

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

#### API-16 [Medium] Realtime stats uses blocking `KEYS` and N+1 Redis calls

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

#### API-17 [Medium] `/analysis/metrics` summary ignores the requested filters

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

#### API-18 [Medium] `from_date` / `to_date` are unvalidated strings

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

#### API-19 [Medium] Deleted users keep valid tokens on non-admin routes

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

#### API-20 [Medium] Password length is unbounded; bcrypt silently truncates at 72 bytes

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

#### API-21 [Medium] Anomaly dedup constraint is ineffective for `atm_id IS NULL`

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

#### API-22 [Medium] Migrations are never applied automatically

- **Location:** `backend/src/database/init_db.py:94-162`, `backend/src/database/migrations/001_rename_detection_sources.sql`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql`
- **Category:** standards / data
- **Severity:** Medium
- **Evidence:** `init_db()` reads and executes only `schema.sql`; there is no migration runner anywhere in the repo (a repository-wide search for `migrations/` only finds `.coveragerc`).
- **Impact:** Existing databases do not receive migration 002's named `uq_anomalies_type_atm_detected` constraint or migration 001's source rename. On such a database, the detector's `ON CONFLICT (anomaly_type, atm_id, detected_at)` raises "there is no unique or exclusion constraint matching the ON CONFLICT specification", or dedup silently relies on the racy `SELECT` guard. New databases happen to work because `schema.sql` declares the constraint inline, so the drift is invisible in CI. Needs verification against the deployed database.
- **Fix:** Add a `schema_migrations` table and a runner invoked once at startup (or a dedicated job), applying ordered SQL files under an advisory lock; fail readiness if migrations are pending.

#### API-23 [Medium] `init_db` runs DDL and seeding concurrently in every worker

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

#### API-24 [Medium] Missing indexes for timestamp-range analytics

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

#### API-25 [Medium] Redis client singleton is not thread-safe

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

#### API-26 [Medium] `get_conn` does not retry pool creation and has no connect timeout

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

#### API-27 [Medium] A7 detail builder reads keys the detector no longer emits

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

#### API-28 [Medium] `build_detailed_table` assumes explanation JSON is an object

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

#### API-29 [Medium] `run_wipe` leaves active anomalies behind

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

#### API-30 [Medium] Anomaly markers disappear for buckets with no events/metrics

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

#### API-31 [Medium] Global `feedback_rating` is last-writer-wins; false-positive counts go stale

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

#### API-32 [Medium] Secure cookie defaults to false; production only logs a warning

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

#### API-33 [Medium] No rate limiting on expensive authenticated endpoints

- **Location:** `backend/src/api/server.py:319-325`, `backend/src/analysis/analysis_router.py:18-31`, `backend/src/analytics/analytics_router.py`
- **Category:** concurrency / security
- **Severity:** Medium
- **Evidence:** Only `/auth/login` (and the RAG router, outside this scope) has a limiter. `/analysis/detailed`, `/analysis/metrics`, and the analytics timelines have none.
- **Impact:** Any authenticated user (or a compromised low-privilege account) can loop the full-table `/analysis/detailed` query and all-time analytics to saturate DB CPU and API memory. There is no per-user quota or concurrency cap.
- **Fix:** Add a shared per-user/IP rate-limit dependency to heavy endpoints, ideally with a concurrency semaphore around full-table queries.

#### API-34 [Medium] `/health/ready` is not exempt from TrustedHost validation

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

#### API-35 [Medium] Cleanup/wipe triggers can overlap with the hourly scheduler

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

#### API-36 [Low] A1 analysis keys do not match the detector state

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

#### API-37 [Low] Timeseries cutoff uses a naive datetime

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

#### API-38 [Low] Logout returns 500 on Redis errors and on tokens without `exp`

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

#### API-39 [Low] JWT decode does not require `exp` or `sub`

- **Location:** `backend/src/auth/auth_router.py:224`
- **Category:** security
- **Severity:** Low
- **Evidence:**

```python
payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
```

- **Impact:** PyJWT verifies `exp` only if present; a signed token without `exp` is accepted forever. A token without `sub` later raises `KeyError` in `require_admin`/`get_me`. Exploiting this requires the signing key, so it is defense-in-depth rather than a standalone bypass.
- **Fix:** Add `options={"require": ["exp", "sub"]}` and validate claim types.

#### API-40 [Low] Counter increments are non-atomic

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

#### API-41 [Low] HyperLogLog unique-ATM tracking is dead; `unique_atms` ignores it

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

#### API-42 [Low] Large commented-out blocks and stale design notes in analysis

- **Location:** `backend/src/analysis/analysis.py:108-209,229-248,427-430`
- **Category:** standards
- **Severity:** Low
- **Evidence:** `rank_algorithm` retains ~80 lines of commented ATM-frequency ranking that is not implemented; `get_age_score` and `get_reference_now` contain commented alternative approaches; `main`/`build_detailed_table` carry a note about deleted queries.
- **Impact:** The docstrings claim an ATM-frequency ranking algorithm that the code does not implement, which is misleading during maintenance and future audits.
- **Fix:** Delete the dead comments and document the actual score formula in one place.

#### API-43 [Low] Repeated row-dict construction in `build_detailed_table`

- **Location:** `backend/src/analysis/analysis.py:474-493` (repeated 8×)
- **Category:** standards
- **Severity:** Low
- **Evidence:** The same 20-key dictionary literal is duplicated in every `A_code` branch.
- **Impact:** Adding/removing a response field requires editing all eight copies; the `detection_source` guard was already added inconsistently, which is how drift starts.
- **Fix:** Build the common row once and merge the type-specific fields.

#### API-44 [Low] Inconsistent severity ordering (HIGH vs MAJOR)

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

#### API-45 [Low] CORS/ALLOWED_HOSTS env parsing has no trim or wildcard guard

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

#### API-46 [Low] `release_conn` can leak a broken connection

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

#### API-47 [Low] `clear_ingestion_errors` deletes the whole table in one statement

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

#### API-48 [Low] Cleanup docstring claims VACUUM but the code skips it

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

#### API-49 [Low] Retention-seed test asserts only the INSERT text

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

#### API-50 [Low] No test that production seeding does not create default credentials

- **Location:** `backend/tests/integration/test_auth_security.py:248-280`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The auth security tests log in with `admin`/`admin` and depend on the seeded default rather than asserting a secure bootstrap path.
- **Impact:** The dangerous default is encoded in the test suite, so a fix that removes it would require test changes and the risk is not visible.
- **Fix:** Add a test that `init_db`/startup seeds no known-password admin in production and that bootstrap credentials must come from configuration.

#### API-51 [Low] Resolve endpoint is tested in only one direction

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

#### API-52 [Low] All-time analytics is only tested on an empty database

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

#### API-53 [Low] Summary filter behavior is untested

- **Location:** `backend/tests/unit/test_analysis_metrics.py:90-121`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The summary test calls `get_anomaly_summary()` and checks the returned keys, not whether filters from `/analysis/metrics` are applied.
- **Impact:** The "summary ignores filters" bug is invisible to CI.
- **Fix:** Add an integration test filtering to one anomaly type/severity and assert the summary counts match the filtered set.

#### API-54 [Low] Rate-limit tests never exercise proxy/forwarded IP mapping

- **Location:** `backend/tests/unit/test_rate_limiting.py:140-160`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The login limiter tests pass synthetic Redis counts and call the limiter directly; no test sends requests through `X-Forwarded-For` or asserts what `request.client.host` resolves to behind a proxy.
- **Impact:** The production-wide login lockout (all users sharing the proxy IP) is not covered.
- **Fix:** Add a TestClient/ASGI test with proxy headers and the configured `forwarded-allow-ips`, asserting distinct clients get distinct buckets.

#### API-55 [Nit] Redis singleton race is untested

- **Location:** `backend/tests/unit/test_redis_client.py`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:** Tests reset the module globals and exercise single-threaded creation; there is no barrier/concurrency test like `test_db_connection_pool.py` has for the DB pool.
- **Impact:** A future regression in thread-safety (or a fix) would not be validated.
- **Fix:** Add a two-thread barrier test asserting one pool is created and the loser is not leaked.

---

### RAG — RAG / MCP / LLM

*Source: [`02-rag-mcp-llm.md`](./02-rag-mcp-llm.md)*

#### RAG-01 [Critical] F-01 — Anomaly-type keyword map uses a different taxonomy than the platform

- **Location:** `backend/src/rag/utils.py:262` (map), `backend/src/mcp/tools/knowledge.py:8` (canonical classes)
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # utils.py — used by router + agent tool args
  "network timeout": "A1", "cassette": "A2", "jvm memory": "A3",
  "oom": "A3", "restart": "A4", "response time": "A5", "os memory": "A6",
  # knowledge.py — the platform's actual classes
  "A1": Hardware, "A2": Software Crash, "A3": Network,
  "A4": Cash Management, "A5": Security, "A6": Configuration Drift
  ```

- **Impact:** `_extract_anomaly_type_from_query()` drives the Chroma `_anomaly_tag` filter and the `query_anomalies(anomaly_type=...)` tool argument. Queries about network/cassette/JVM/OOM/restart are filtered to the wrong class. Confirmed in the committed eval cache: query 2 (“network timeout…”) recorded `anomaly_type: 'A1'` while the dataset, `knowledge.py`, and the golden set all define network as **A3**. Retrieval returns hardware chunks or nothing; answers degrade silently.
- **Fix:** Replace the map with the canonical taxonomy (network→A3, cassette/dispense→A4, OOM/crash→A2, restart→A2, response-time→A3/A5 per product definition) and add a golden test asserting `_extract_anomaly_type_from_query("network timeout") == "A3"`.

#### RAG-02 [Critical] F-02 — MCP server exposes unauthenticated DB/vector tools with no tenant scoping

- **Location:** `backend/src/mcp/server.py:15`, `backend/src/mcp/server.py:29`, `backend/src/mcp/tools/structured.py:34`, `backend/src/rag/agent.py:56`
- **Category:** security
- **Severity:** Critical
- **Evidence:**

  ```python
  mcp = FastMCP("laad", host="0.0.0.0", port=8001)   # no auth
  ...
  mcp.run(transport="streamable-http" ...)
  # structured.py: every tool accepts caller-chosen ids with no authorization
  def query_anomalies(atm_id: str | None = None, ...):
      if atm_id: where.append("atm_id = %s")
  ```

- **Impact:** Any host that can reach the MCP port can read every ATM's anomalies, events, metrics and raw log chunks; `get_anomaly(id)` returns any row. The agent's only “scope” is a system-prompt sentence; the LLM chooses tool args, so a successful prompt injection (e.g. hostile log text) can query another ATM, enumerate `get_anomaly` ids, or dump fleet metrics. The guardrail test passes a scripted `atm_id`, so it does not exercise this.
- **Fix:** Authenticate the MCP transport (bearer/mTLS on the private network) and enforce scope inside the tool layer: bind a session `atm_id` and reject/clamp foreign ids; drop the unrestricted `get_anomaly`/`compare_atms` from the agent toolset unless explicitly authorized.

#### RAG-03 [Critical] F-03 — Agent/hybrid evidence drops vector distance, so retrieval confidence is always ~1.0

- **Location:** `backend/src/mcp/tools/vector.py:46`, `backend/src/rag/agent.py:631`, `backend/src/rag/uncertainty.py:185`
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # vector.py returns no "distance"
  {"text": c.text, "chunk_id": c.chunk_id, "atm_id": c.atm_id,
   "timestamp": c.timestamp, "confidence_score": c.confidence_score}
  # agent.fuse_evidence defaults distance to 0
  distance=float(c.get("distance", 0.0) or 0.0),
  # uncertainty: distance_score = 1 - avg_distance
  distance_score = max(0.0, 1.0 - avg_distance)
  ```

- **Impact:** Every agentic/hybrid chunk enters `fuse_evidence` with `distance=0.0`, so `compute_retrieval_confidence` returns `1.0 + count_bonus + diversity_bonus` (clamped to 1.0) regardless of relevance. This signal carries weight 0.30 in the final confidence fusion and is the only signal when self-consistency/verbalized confidence are disabled, so the gate systematically over-reports confidence and under-escalates.
- **Fix:** Return `distance` from `search_knowledge` (and any chunk-producing tool), or recompute cosine distance in `fuse_evidence`; add a test where an irrelevant chunk yields retrieval confidence < 0.5.

#### RAG-04 [Critical] F-04 — Answers that cite nothing get `grounding_score = 1.0` and skip the D13 retry

- **Location:** `backend/src/rag/generator.py:256`, `backend/src/rag/agent.py:848`
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  cited = _extract_entities(answer)
  total_claims = sum(len(v) for v in cited.values())
  if total_claims == 0:
      return 1.0          # no citations == perfectly grounded
  ...
  if result["grounding_score"] < config.agent_grounding_retry_threshold:
  ```

- **Impact:** A hallucinated or generic answer with no ATM id/error code/anomaly tag is scored as fully grounded; the grounding weight (0.20) inflates fused confidence and the D13 re-retrieval never fires. The unit test `test_no_claims` asserts this behavior (`test_rag_generator_agentic.py:118-123`), baking the bug in.
- **Fix:** Return a neutral/low score (e.g. `None`, or 0.5 penalised by context coverage) when no entities are cited, and treat `None` as “retry eligible” rather than “perfect”; update the test to expect non-1.0.

#### RAG-05 [High] F-05 — Prompt sanitization only affects retrieval/cache; raw query and unsanitized retrieved text reach the LLM

- **Location:** `backend/src/rag/router.py:474`, `backend/src/rag/router.py:558`, `backend/src/rag/router.py:613`, `backend/src/rag/generator.py:1049`
- **Category:** llm-safety
- **Severity:** High
- **Evidence:**

  ```python
  sanitized_query = sanitize_query(request.query)
  ...
  return await asyncio.to_thread(_run_legacy_query, query=request.query, ...)
  ...
  result = await run_agent_query(query=request.query, ...)
  # generator._build_context: chunk text concatenated verbatim
  context_parts.append(f"[Log Entry {i}]:\n{truncated_text}\n")
  ```

- **Impact:** `sanitize_query` is a weak denylist, and it is only applied to the retrieval string and cache key. The generator and the agent receive `request.query` verbatim, and retrieved chunks/rows (untrusted log content) are inserted into the prompt with no delimiters or injection filtering. The guardrail tests only assert that a *fake* generator's fixed output does not contain “PWNED”; they never exercise the real model, so they prove nothing about actual injection resistance.
- **Fix:** Pass the sanitized (or a hardened) query to every LLM entry point, wrap retrieved evidence in explicit data-only delimiters, and add a real-model or deterministic guard that strips/neutralises instruction-like evidence before generation.

#### RAG-06 [High] F-06 — `/agent` endpoint blocks the event loop on Redis and Postgres

- **Location:** `backend/src/rag/router.py:598`, `backend/src/rag/router.py:633`
- **Category:** concurrency
- **Severity:** High
- **Evidence:**

  ```python
  _check_rate_limit(user_key)                 # sync Redis pipeline
  cached = get_cached_response(cache_key)     # sync Redis get
  ...
  user_id = _get_user_id_from_username(user_key)   # sync Postgres
  query_id = _save_query_history(...)              # sync Postgres
  _save_agent_trace(query_id, ...)                 # sync Postgres
  set_cached_response(cache_key, result)           # sync Redis
  ```

- **Impact:** These are `async def` handlers, so every DB/Redis round-trip runs on the event loop and stalls all concurrent requests. `test_rag_event_loop_offload.py` covers `/query`, stats, champion persistence and `_generate`, but not `/agent`, giving false confidence that the async surface is offloaded.
- **Fix:** Wrap the four `/agent` persistence/cache calls in `asyncio.to_thread` (as `/query` does) and extend the offload test to assert the `/agent` handler runs them off the main thread.

#### RAG-07 [High] F-07 — Invalid `REDIS_CACHE_TTL` crashes config import

- **Location:** `backend/src/rag/config.py:157`
- **Category:** resource
- **Severity:** High
- **Evidence:**

  ```python
  self.redis_host: str = os.getenv("REDIS_HOST", "localhost")
  try:
      self.redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
  except (ValueError, TypeError):
      ...
  self.cache_ttl: int = int(os.getenv("REDIS_CACHE_TTL", "300"))  # unguarded
  ```

- **Impact:** `RAGConfig` is instantiated at module import (`config = RAGConfig()`), so a typo like `REDIS_CACHE_TTL=5m` raises `ValueError` during application startup, taking down the whole API. Every other numeric env var is guarded except this one.
- **Fix:** Move `cache_ttl` into the guarded numeric block (or wrap it in its own try/except defaulting to 300) and add a config test for a non-numeric TTL.

#### RAG-08 [High] F-08 — OpenRouter-only deployments cannot run the agentic path

- **Location:** `backend/src/rag/config.py:168`, `backend/src/rag/agent.py:449`, `backend/src/rag/agent.py:764`
- **Category:** api-contract
- **Severity:** High
- **Evidence:**

  ```python
  @property
  def is_configured(self) -> bool:
      return bool(self.llm_api_key)          # W&B key only
  ...
  return ChatOpenAI(model=..., api_key=config.llm_api_key,
                    base_url=config.llm_base_url)   # W&B only
  if not config.is_configured:
      return {"error": "No LLM providers configured..."}
  ```

- **Impact:** `llm_client` explicitly supports OpenRouter fallback, but `run_agent_query` refuses to run and `_chat_model` builds a W&B-only client. A deployment with only `OPENROUTER_API_KEY` (a documented, supported configuration) gets an immediate “No LLM providers configured” error on `/agent` and champion routing, even though the legacy path works.
- **Fix:** Make `is_configured` consider `resolve_openrouter_key()`, and build the agent chat model from the same provider-selection logic as `LLMClient` (or raise a precise “OpenRouter key present but agent model not configured” error).

#### RAG-09 [High] F-09 — `/agent` cache key omits `top_k`/`include_trace`; a trace-less result poisons the entry

- **Location:** `backend/src/rag/router.py:604`, `backend/src/rag/router.py:648`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  cache_key = f"rag:agent:{request.mode}:{atm_id or 'none'}:{sanitized_query}"
  ...
  if not request.include_trace:
      result.pop("agent_trace", None)
  set_cached_response(cache_key, result)
  ```

- **Impact:** A request with `top_k=20` and one with the default share a cache entry, so callers silently receive evidence depth they did not ask for. Worse, `include_trace=False` deletes `agent_trace` *before* caching, so every later `include_trace=True` cache hit returns `agent_trace=None`. Unlike `/query`, there is no default-profile gate.
- **Fix:** Include `top_k` and `include_trace` (or cache the full result before popping, and strip only the response copy), and gate writes on a canonical request profile.

#### RAG-10 [High] F-10 — `classify_query_type` matches the substring `"sum"`, so “summary” becomes a stats query

- **Location:** `backend/src/rag/utils.py:120`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  stats_keywords = [..., "what is the total", "sum", "quantity", ...]
  for kw in stats_keywords:
      if kw in query_lower:
          return QueryType.STATS
  ```

- **Impact:** `"sum" in "summary"`, `"sum" in "assume"`, `"sum" in "consumer"` are all true. “Summarize the situation on ATM-GB-0001” is routed to `_handle_stats_query`, bypassing retrieval/generation and returning only anomaly counts. The golden set's own summaries (#35, #47) are misclassified this way.
- **Fix:** Match on word boundaries (`re.search(r"\bsum\b", ...)`) or, better, use the structured intent criteria; add regression cases for “summary”, “assume”, “consumer”.

#### RAG-11 [High] F-11 — Golden `query_type`/`expected_tools` disagree with the real planner for 22/50 items

- **Location:** `backend/tests/eval/golden_set.json:2`, `backend/tests/eval/report.py:152`
- **Category:** test-gap
- **Severity:** High
- **Evidence:**

  ```python
  expected = set(r.get("expected_tools") or [])
  got = {t["tool"] for t in r["agent_trace"]["tool_calls"]}
  if got == expected: tool_sel_ok += 1
  ```

  Actual check: `classify_query_type` gives `stats` for #13/#14/#21/#30/#35, `general` for #5/#7/#10/#15-#20/#25/#38/#46, etc.
- **Impact:** `tool_selection_accuracy` and `tool_selection_partial` in the evaluation report compare the golden expected set against a planner that produces a different set for ~44% of items. The reported agent quality metric is therefore measuring an authored expectation, not the system's behavior, and hides real routing regressions.
- **Fix:** Generate `expected_tools` from the classifier at test time (and assert `query_type` separately), or fix the golden set after deciding whether stats-first precedence is intended; add a test that the golden `query_type` equals `classify_query_type(query).value` for all items.

#### RAG-12 [High] F-12 — Decision calibration/benchmark uses positive reference answers as a proxy, so ECE/accuracy and the SWAP-1 choice are biased

- **Location:** `backend/tests/eval/decision_calibration.py:25`, `backend/tests/eval/decision_calibration.py:182`, `backend/tests/eval/decision_benchmark.py:199`
- **Category:** test-gap
- **Severity:** High
- **Evidence:**

  ```python
  # All golden items are human_verdict == "pass" (41) or null (9).
  # noul question: "Is this reference answer correct for this query?"
  # score-semantics compares .probability vs score/(n-1) on all-positive labels.
  ece_top, _ = expected_calibration_error(tops, labels)      # labels all 1
  ```

- **Impact:** The golden set has only positives, so FP/TN are structurally zero, accuracy collapses to recall, and ECE mostly measures “1 − confidence”. The “ECE 0.397 vs 0.737” claim used to justify `_confidence_from_answer` is derived from reference-answer correctness, not generated-answer grounding, on a dataset that cannot express overconfidence. The production threshold calibration inherits this bias.
- **Fix:** Add negative/incorrect reference items and generated-answer labels, report ECE only when both classes exist, and stop selecting the score normalization from an all-positive sweep; mark the current calibration report as non-decisive.

#### RAG-13 [High] F-13 — Hybrid planner calls `get_machine_history` with `atm_id=None`, which fails validation

- **Location:** `backend/src/rag/agent.py:502`, `backend/src/mcp/tools/structured.py:120`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  if tool_name == "get_machine_history":
      return {"atm_id": atm_id, "hours": 24, "limit": 100}   # atm_id may be None
  ...
  def get_machine_history(atm_id: str, hours: int = 24, ...):
  ```

- **Impact:** For any GENERAL query without an ATM (or with an ATM that the classifier missed), the tool receives `None` for a required `str`, is rejected before execution, and `asyncio.gather(..., return_exceptions=True)` silently discards the failure. The committed eval cache shows 11/50 hybrid queries with `ok=False, duration_s=0.0` for `get_machine_history`. Diagnostic queries without an ATM pass `entity_id=None` to `get_atm_metrics` and silently return zero rows.
- **Fix:** Only plan ATM-scoped tools when an `atm_id` exists; otherwise use a fleet-capable tool (`get_statistics`/`compare_atms`), or make the tools accept `None` and return a clear “ATM required” error that is logged.

#### RAG-14 [High] F-14 — `_render_row` whitelist drops the most important fields of structured evidence

- **Location:** `backend/src/rag/agent.py:588`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  keys = ("timestamp", "detected_at", "atm_id", "severity", "anomaly_type",
          "metric_name", "metric_value", "title", "event_type", "message",
          "source", "count", "group", "total", "active", "resolved", ...)
  # get_machine_history rows use "description"; get_statistics uses nested "groups";
  # compare_atms rows use "sample_count"/"anomaly_count"/"avg_confidence".
  ```

- **Impact:** Machine-history evidence loses `description` (the actual event text), stats evidence loses the `groups` breakdown (only totals survive), and `compare_atms` loses the counts that make the comparison meaningful. The LLM is asked to answer “what happened?” from rows that contain only ids/timestamps/severity.
- **Fix:** Render keys generically (skip only known-sensitive keys) or add `description`, `kind`, `groups`, `sample_count`, `anomaly_count`, `avg_confidence` to the whitelist; test each tool's rendered evidence.

#### RAG-15 [High] F-15 — Post-loop evidence is truncated in insertion order when the cross-encoder is not loaded

- **Location:** `backend/src/rag/agent.py:662`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  chunks = fuse_evidence(evidence, atm_id)
  if chunks:
      retriever = get_retriever()
      if retriever is not None and retriever.collection is not None:
          retriever._rerank_with_cross_encoder(query, chunks)   # returns early if None
  limit = top_k or config.hybrid_top_k
  chunks = chunks[:limit]
  ```

- **Impact:** Under the production MCP-over-HTTP transport, the agent process's `get_retriever()` never ran `retrieve()`, so `_cross_encoder` is still `None`; `_rerank_with_cross_encoder` immediately returns the list unchanged. The top-5 evidence is therefore the first five chunks/rows captured (tool order, then DB order), not the most relevant. Relevance ranking is effectively absent in production, while in-process tests (same retriever instance) hide it.
- **Fix:** Call `_load_cross_encoder()` before reranking, and when no reranker is available sort by `distance`/`confidence_score` (and `rrf_score`) instead of insertion order; test the MCP-mode path.

#### RAG-16 [High] F-16 — No end-to-end or per-call deadline; LLM uses a new connection per call

- **Location:** `backend/src/rag/llm_client.py:30`, `backend/src/rag/llm_client.py:206`, `backend/src/rag/llm_client.py:306`
- **Category:** resource
- **Severity:** High
- **Evidence:**

  ```python
  REQUEST_TIMEOUT = (10, 90)
  MAX_RETRIES = 2
  ...
  for provider in self.providers:        # up to 2 providers
      while attempts <= MAX_RETRIES:     # 3 attempts each
  ...
  response = requests.post(url, ...)     # no requests.Session
  ```

- **Impact:** Worst case is ~2 providers × 3 attempts × 90 s read = 540 s per `generate()` call, and `generate()` can issue 3 self-consistency samples + critique + regenerate + confidence. `/query` and `/agent` have no request deadline, so one slow provider ties up a worker and a thread-pool slot for many minutes. The committed eval cache shows individual tool calls of 622 s and `search_knowledge` medians of ~32 s, all without a client-side cap.
- **Fix:** Add a per-request deadline (e.g. `asyncio.timeout`/`httpx.Timeout` overall budget), cap total LLM attempts per query, reuse a `requests.Session`/`httpx.Client` with keep-alive, and set a Chroma/DB statement timeout.

#### RAG-17 [High] F-17 — Agent post-loop generation never passes `query_type`, so every answer uses the diagnostic prompt

- **Location:** `backend/src/rag/agent.py:673`, `backend/src/rag/generator.py:364`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  response = generator.generate(
      query, chunks, include_sources=True,
      enable_reflexion=..., enable_citation_grounding=..., enable_self_consistency=...,
  )   # no query_type
  ...
  def generate(..., query_type: QueryType = QueryType.DIAGNOSTIC, ...)
  ```

- **Impact:** Troubleshooting, stats, and general queries are all answered with the `DIAGNOSTIC_PROMPT` (“Analysis / Root Cause / Recommended Actions”). The careful troubleshooting and stats prompt design in `generator.py` is dead on the champion path; hybrid routing classifies the query for tools but then discards the classification for generation.
- **Fix:** Compute `query_type` once (reuse the Jev/classifier result) and pass it into `generator.generate(...)`; test that a troubleshooting query receives `TROUBLESHOOTING_PROMPT`.

#### RAG-18 [High] F-18 — Telemetry silently drops token, cost and provider accounting

- **Location:** `backend/src/rag/telemetry.py:55`, `backend/src/rag/telemetry.py:97`, `backend/src/database/schema.sql:101`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
  "provider": self.provider, "cost_usd": self.cost_usd, "est_cost": self.est_cost,
  ...
  INSERT INTO rag_agent_traces
  (query_id, mode, rounds, model_calls, tool_calls, latencies,
   selected_tools, retries, retry_trigger, model_calls_truncated)
  ```

- **Impact:** The trace dataclass and `to_dict()` advertise token/cost accounting, and the agent populates `trace.cost_usd`/`provider`, but `record_trace` inserts none of them and the table has no such columns. `tokens_in/out` are never populated anywhere either. Cost dashboards built from `rag_agent_traces`/`report.py` are therefore always zero/estimated, and the Jev cost wiring is lost.
- **Fix:** Add `tokens_in`, `tokens_out`, `provider`, `cost_usd` columns and bind them in the INSERT; populate token counts from `LLMResponse.prompt_tokens/completion_tokens` in the generation path.

#### RAG-19 [High] F-19 — `/agent` response never returns `query_id`, so clients cannot submit feedback

- **Location:** `backend/src/rag/router.py:633`, `backend/src/rag/router.py:652`
- **Category:** api-contract
- **Severity:** High
- **Evidence:**

  ```python
  query_id = _save_query_history(...)
  ...
  _save_agent_trace(query_id, result.get("agent_trace"))
  ...
  set_cached_response(cache_key, result)
  return AgentQueryResponse(**result)      # result has no query_id
  ```

- **Impact:** `query_id` is persisted but never assigned back into `result`; `AgentQueryResponse.query_id` defaults to `None`. `/api/rag/feedback` requires a `query_id`, so agent/hybrid answers can never be rated, and cached agent responses carry the same gap.
- **Fix:** Set `result["query_id"] = query_id` before caching/returning (and exclude it from the cached payload if IDs must not be reused).

#### RAG-20 [Medium] F-20 — Cross-encoder logits are mapped to distance as `1 - score`, collapsing confidence to 0/1

- **Location:** `backend/src/rag/retriever.py:174`, `backend/src/rag/retriever.py:521`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  ce_score = float(scores[i])
  chunk.distance = max(0.0, 1.0 - ce_score)
  chunk.confidence_score = self._calculate_confidence(chunk.distance)
  ...
  confidence = 1.0 - min(distance, 1.0)
  ```

- **Impact:** `ms-marco-MiniLM` returns unbounded relevance logits, not probabilities. A logit ≥ 1 produces `distance=0` → confidence 1.0; a logit ≤ 0 produces `distance≥1` → confidence 0.0. Nearly all reranked chunks end up at exactly 1.0 or 0.0, destroying the confidence signal and the retrieval-confidence fusion.
- **Fix:** Normalise logits with a sigmoid (or min-max over the candidate set) before converting to distance/confidence; keep the raw CE score separately for sorting.

#### RAG-21 [Medium] F-21 — Temporal boost is overwritten by cross-encoder reranking

- **Location:** `backend/src/rag/retriever.py:495`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  if temporal_boost and chunks:
      chunks = self._apply_temporal_boost(chunks)      # boosts distance
  if config.cross_encoder_enabled and chunks:
      self._load_cross_encoder()
      chunks = self._rerank_with_cross_encoder(...)    # overwrites mass
  ```

- **Impact:** With the default `RAG_CROSS_ENCODER=true`, the cross-encoder recomputes `chunk.distance` from scratch, discarding the recency boost that `temporal_boost=True` promised. “Latest/most recent” queries lose the recency signal entirely; the test suite likely tests the boost in isolation and never the composed path.
- **Fix:** Apply temporal boost after reranking (as a small additive/subtractive term) or incorporate it into the rerank score; add a test with CE enabled.

#### RAG-22 [Medium] F-22 — Error payloads without `chunks`/`rows` become empty evidence rows

- **Location:** `backend/src/rag/agent.py:357`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  if data.get("error") is None:
      evidence.append({"kind": "row", "content": data, ...})
      return
  if text.strip():
      evidence.append({"kind": "row", "content": {"text": text[:2000]}, ...})
  ```

- **Impact:** Tools such as `get_anomaly`/`get_atm_info`/`get_atm_metrics` return `{"error": "..."}` without a `rows` key. That falls through and is appended as a `row`; `_render_row` only renders whitelisted keys (not `error`), producing an empty-text `RetrievedChunk`. Empty chunks inflate source counts and retrieval confidence and add blank context entries.
- **Fix:** If `data.get("error")` is not None, skip evidence capture (or record it as a non-evidence trace field); only fall through to raw text for genuinely non-dict results.

#### RAG-23 [Medium] F-23 — Citation grounding uses substring matching, so unrelated ids ground a claim

- **Location:** `backend/src/rag/generator.py:259`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  chunk_text = " ".join(c.text for c in chunks).lower()
  for entity in entities:
      if entity.lower() in chunk_text:   # substring, not token match
          grounded += 1
  ```

- **Impact:** Cited `A1` matches any chunk containing `A10`/`A12`; cited `ATM-1` matches `ATM-1000`/`ATM-1X`. Grounding is inflated exactly where citation precision matters, and the score feeds both the uncertainty fusion and the D13 retry gate.
- **Fix:** Compare extracted entities against the set of entities extracted from the chunks (same regexes), not raw substring containment.

#### RAG-24 [Medium] F-24 — Self-consistency uses the first completed sample, not a majority vote

- **Location:** `backend/src/rag/generator.py:567`, `backend/src/rag/generator.py:409`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  for future in as_completed(futures):
      result = future.result()
      if result.text:
          samples.append(result.text)
  ...
  if samples:
      response = self._build_response_from_text(samples[0])
  ```

- **Impact:** Despite citing Wang et al., the code neither votes nor selects the most consistent sample: `samples[0]` is whichever thread finished first, so the served answer is nondeterministic and may be the outlier. The similarity is 3-gram Jaccard, so paraphrased correct answers score low and identical boilerplate scores high.
- **Fix:** Select a medoid/majority sample (e.g. the sample with the highest average similarity), and keep the consistency score as a diagnostic; document the proxy limitation or use embeddings.

#### RAG-25 [Medium] F-25 — Jev throttle sleeps while holding the client-wide lock

- **Location:** `backend/src/rag/decision_client.py:373`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  with self._state_lock:
      now = time.monotonic()
      wait = self._min_call_interval - (now - self._last_call_ts)
      if wait > 0:
          time.sleep(wait)          # lock held during sleep
          now = time.monotonic()
      self._last_call_ts = now
  ```

- **Impact:** All decision calls on a shared client (intent routing, sound-gate, verbalized confidence) serialize and block worker threads inside `time.sleep`. Under concurrent queries, threads pile up on a lock held for the throttle interval, adding latency and risking thread-pool exhaustion.
- **Fix:** Reserve the next slot under the lock, then sleep outside it (or use an async sleep in async callers); the lock should only guard the timestamp read/update.

#### RAG-26 [Medium] F-26 — A new `httpx.Client` is created per `get_decision_provider()` call and never closed

- **Location:** `backend/src/rag/decision_client.py:219`, `backend/src/rag/decision_client.py:415`, `backend/src/rag/generator.py:357`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  self._client = client or httpx.Client(timeout=self._timeout)
  ...
  def get_decision_provider() -> Optional[DecisionClient]:
      ...
      return JevDecisionClient(api_key=api_key)   # new client each call
  ```

- **Impact:** `get_decision_provider()` is called from both `agent._get_intent_provider()` and `RAGGenerator.__init__`, and from tests/eval constructors. Each instance owns a connection pool that is never closed. Repeated construction (e.g. `RAGGenerator()` per eval item) leaks sockets/file descriptors; the agent and generator also run two independent throttles, doubling the intended call rate.
- **Fix:** Provide one process-wide `JevDecisionClient` singleton (or pass an injected client), and close it on shutdown/reset; share the throttle across the provider instance.

#### RAG-27 [Medium] F-27 — Retriever caches and singleton are not thread-safe

- **Location:** `backend/src/rag/retriever.py:130`, `backend/src/rag/retriever.py:282`, `backend/src/rag/retriever.py:709`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  self._sparse_cache: dict[str, _SparsePool] = {}
  self._token_cache: dict[str, list[str]] = {}
  ...
  for other in self._sparse_cache.values():   # concurrent mutation risk
  ...
  def get_retriever():
      if _retriever is None:
          _retriever = RAGRetriever()         # no lock
  ```

- **Impact:** The retriever is used concurrently (fastapi threadpool, agent tools, `_generate` offloaded to a worker). `_sparse_pool` mutates `_sparse_cache` while another thread iterates `.values()` in the eviction path, which can raise `RuntimeError: dictionary changed size during iteration`; the lazy singleton can also build two retrievers/Chroma clients/cross-encoders.
- **Fix:** Guard both caches and singleton creation with a `threading.Lock` (or make the caches per-request), and add a concurrent retrieval test.

#### RAG-28 [Medium] F-28 — `error_only` filter includes NORMAL/UNKNOWN anomaly tags, making it effectively a no-op

- **Location:** `backend/src/rag/config.py:47`, `backend/src/rag/retriever.py:442`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  self.anomaly_types = [t.strip() for t in os.getenv(
      "RAG_ANOMALY_TYPES", "A1,A2,A3,A4,A5,A6,A7,UNKNOWN,NORMAL").split(",") ...]
  ...
  {"_anomaly_tag": {"$in": config.anomaly_types}}
  ```

- **Impact:** The default `error_only=True` ORs severity ERROR/FATAL with “_anomaly_tag in {A1..A7, UNKNOWN, NORMAL}”, which matches normal/unknown chunks too. The advertised “only error/fault chunks” behaviour is lost, so retrieval mixes healthy logs into fault diagnoses.
- **Fix:** Use a fault-only set (`A1..A7` plus explicit fault tags) for the `error_only` branch, or drop `UNKNOWN/NORMAL` from that branch while keeping them for unfiltered search.

#### RAG-29 [Medium] F-29 — MCP adapter singleton is racy and bound to the first event loop

- **Location:** `backend/src/mcp/adapter.py:24`, `backend/src/mcp/adapter.py:27`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  _shared: tuple[ClientSession, list, object] | None = None
  async def get_langchain_tools() -> list:
      global _shared
      if _shared is not None:
          return _shared[1]
      ...
      session = await cm.__aenter__()       # no lock, no shutdown
  ```

- **Impact:** Two concurrent first requests can both observe `_shared is None` and create sessions/tools; the loser’s CM is dropped (finalised) and its server task leaks. The session and its anyio task group are tied to the loop/task that created them; reusing the cached tools from a different loop (tests, worker restarts, `asyncio.run` callers) can fail with closed-loop/cancel-scope errors. Nothing closes the CM on shutdown.
- **Fix:** Protect initialisation with an `asyncio.Lock`, store/close the CM on app shutdown, and rebuild if the loop changes.

#### RAG-30 [Medium] F-30 — Agent/hybrid graph singletons are not lock-protected

- **Location:** `backend/src/rag/agent.py:458`, `backend/src/rag/agent.py:528`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  async def _get_agentic_graph():
      global _agentic_graph
      if _agentic_graph is None:
          raw_tools = await adapter.get_langchain_tools()
          ...
          _agentic_graph = create_agent(...)
  ```

- **Impact:** Concurrent first requests can each build a graph and call `get_langchain_tools()`, duplicating MCP sessions and tool wrappers (one set leaks); the hybrid path has the same race. Because `await` yields between the `None` check and assignment, the window is real.
- **Fix:** Serialize graph construction with an `asyncio.Lock` (or build eagerly at startup) and drop/close the losing resources.

#### RAG-31 [Medium] F-31 — RAGAS shard merge weights each metric by total rows, not by its non-NaN count

- **Location:** `backend/tests/eval/run_ragas.py:254`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  vals = [r.get(name) for r in rows
          if isinstance(r.get(name), (int, float)) and not math.isnan(r.get(name))]
  per_metric[name] = float(sum(vals)) / len(vals) if vals else None
  ...
  num += v * p["_n"]; n += p["_n"]      # weights by all rows, not len(vals)
  ```

- **Impact:** A shard where a metric is NaN for many rows produces a mean over the survivors but is weighted as if it covered all rows. Since NaNs are unevenly distributed (errored/empty contexts cluster), the merged system score is biased; comparisons against the baseline gate are unreliable.
- **Fix:** Return the per-metric count alongside the mean and weight by that count (or sum numerators/denominators across shards).

#### RAG-32 [Medium] F-32 — RAGAS cache signature ignores the golden set, code and system mix

- **Location:** `backend/tests/eval/run_ragas.py:130`, `backend/tests/eval/run_ragas.py:411`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  _CACHE_SIGNATURE_KEYS = ("RAG_SAMPLES", ..., "RAG_EVAL_LIMIT", ...)
  def _cache_signature() -> str:
      env = {k: os.getenv(k) for k in _CACHE_SIGNATURE_KEYS}
      return sha256(json.dumps(env, sort_keys=True))[:12]
  ...
  if len(cached) == len(golden):
      results = [_result_from_dict(d) for d in cached]
  ```

- **Impact:** Editing `golden_set.json`, the agent/generator code, or the `--categories` selection does not invalidate the cache; only the row count is checked. A changed golden item with the same count silently reuses an answer generated for a different question, so evaluation results can be stale or mismatched.
- **Fix:** Hash the golden-set content (and relevant prompt/threshold config) into the signature, and store/verify the item ids.

#### RAG-33 [Medium] F-33 — No-key mode makes the RAGAS gate exit 0, silently disabling CI regression checks

- **Location:** `backend/tests/eval/run_ragas.py:379`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  if not _has_provider_key():
      print(f"::warning::{reason}")
      ...
      print("GATE NEUTRAL (no provider key)")
      return 0
  ```

- **Impact:** A missing/renamed CI secret turns the evaluation gate green instead of failing or blocking. The warning is easy to miss, and the `results.json` `{"skipped": true}` marker is not enforced by the workflow (the test only asserts exit 0). Regressions can ship indefinitely.
- **Fix:** In `--ci` mode return a distinct non-zero exit (or have the workflow explicitly fail on `skipped`), and assert the marker in CI.

#### RAG-34 [Medium] F-34 — Report's per-category RAGAS table reads a `score` key that is never populated

- **Location:** `backend/tests/eval/report.py:363`, `backend/tests/eval/run_ragas.py:181`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  # report.py
  and r.get("score", {}).get(metric) is not None
  ...
  vals.append(r["score"][metric])
  # run_ragas._result_to_dict() has no "score"; scores go to results.json["_per_query"]
  ```

- **Impact:** `_load_cache()` rows never contain a `score` key, and `report.py` never reads `results.json["_per_query"]`. The per-category table is always rendered as “—” for every metric, hiding category-level regressions (e.g. adversarial or hybrid queries).
- **Fix:** Merge `_per_query` scores into the per-query rows (by index/id) before rendering, or have `run_ragas` write scores back into the cache.

#### RAG-35 [Medium] F-35 — Benchmark cost accounting and cascade simulation disagree on missing Jev data

- **Location:** `backend/tests/eval/decision_benchmark.py:306`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  escalated_flags = [c is not None and c < tau for c in jev_confs]   # None -> False
  ...
  jev_final = [c if c is not None else 0.0 for c in jev_confs]        # None -> 0.0
  cascade_final, cascade_escalated, _ = simulate_cascade(jev_final, ...)
  cascade_cost = jev_only_cost + sum(... for i, e in zip(items, escalated_flags) if e)
  ```

- **Impact:** Items missing stored Jev data are escalated by `simulate_cascade` (0.0 < tau) but not charged in `cascade_cost` (None → False). The reported cascade cost is understated exactly for the items that need the fallback, biasing the cost/quality comparison.
- **Fix:** Derive both cost and simulation from the same `cascade_escalated` list (or from `jev_final`), and treat missing measurements explicitly.

#### RAG-36 [Medium] F-36 — Jev decision cost is mislabelled as provider “jev” even when the LLM path paid

- **Location:** `backend/src/rag/generator.py:720`, `backend/src/rag/agent.py:685`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  llm_cost = getattr(conf_response, "cost_usd", None)
  if cost_sink is not None and llm_cost is not None:
      cost_sink.append(float(llm_cost))
  ...
  if trace is not None and decision_cost is not None:
      trace.provider = "jev"
  ```

- **Impact:** `decision_costs` is a mixed sink: it accumulates Jev answer costs and LLM verbalized-confidence costs. Any LLM cost therefore sets `decision_cost_usd` and flips the trace provider to `"jev"`, so a run that used only the LLM fallback is reported as a Jev run. Cost attribution and provider dashboards are wrong.
- **Fix:** Separate Jev and LLM cost sinks (and provider fields); only set `provider="jev"` when a Jev answer was actually used.

#### RAG-37 [Medium] F-37 — Sync DB calls remain in async feedback/history/stats endpoints

- **Location:** `backend/src/rag/router.py:681`, `backend/src/rag/router.py:717`, `backend/src/rag/router.py:769`, `backend/src/rag/router.py:794`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  @router.post("/feedback")
  async def provide_feedback(...):
      with get_cursor(commit=True) as cur:      # sync psycopg2
          cur.execute("INSERT INTO rag_feedback ...")
  ...
  async def get_history(...): with get_cursor() as cur: ...
  ```

- **Impact:** A slow/contended Postgres connection stalls the event loop and every other API request. The offload regression test only covers `/query`, so these handlers regressed silently (or were never migrated).
- **Fix:** Run each DB block via `asyncio.to_thread` (or switch endpoints to sync `def`, letting FastAPI's threadpool handle them).

#### RAG-38 [Medium] F-38 — Redis rate-limit failure is unhandled and returns 500

- **Location:** `backend/src/rag/router.py:52`, `backend/src/rag/router.py:64`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  client = get_redis_client()
  if client is None:
      return _check_rate_limit_in_memory(user_key)
  ...
  pipe = client.pipeline()
  results = pipe.execute()          # redis.ConnectionError propagates
  ```

- **Impact:** `get_redis_client()` caches a live client after the initial ping. If Redis later goes down, `pipe.execute()` raises inside the async handler, so every RAG request fails with 500 instead of degrading to the in-memory limiter (the documented fallback). This also blocks the event loop.
- **Fix:** Wrap the Redis path in `try/except redis.RedisError` and fall back to `_check_rate_limit_in_memory`, logging once; keep the check off the loop.

#### RAG-39 [Medium] F-39 — One bad numeric env var resets every numeric setting

- **Location:** `backend/src/rag/config.py:33`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      self.retrieval_top_k = int(os.getenv("RAG_TOP_K", "10"))
      ...
      self.rate_limit_per_min = int(os.getenv("RAG_RATE_LIMIT", "20"))
  except (ValueError, TypeError):
      logger.warning("Invalid numeric config value, using defaults")
      self.retrieval_top_k = 10
      ... # all numeric fields reset, discarding valid overrides
  ```

- **Impact:** Setting `RAG_TOP_K=bad` silently resets `temperature`, thresholds, retry limits, `hybrid_top_k`, champion flags, rate limit, etc., even if those were explicitly configured. The test `test_invalid_numeric_falls_back_to_defaults` enshrines the all-or-nothing behavior.
- **Fix:** Parse each var independently (small helper with per-var default) so one bad value cannot clobber the rest.

#### RAG-40 [Medium] F-40 — Rerank failures are swallowed with `pass`

- **Location:** `backend/src/rag/agent.py:665`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      if retriever is not None and retriever.collection is not None:
          retriever._rerank_with_cross_encoder(query, chunks)
  except Exception:
      pass   # cross-encoder optional; keep original order
  ```

- **Impact:** A genuine reranker failure (OOM, model drift, bad scores) is invisible: no log, no metric, no fallback ordering. Combined with the “keep original order” path above, the system silently serves unranked evidence with high confidence.
- **Fix:** Log at `warning` with the exception, record a counter/span attribute, and fall back to distance/confidence sorting.

#### RAG-41 [Medium] F-41 — Generation/retrieval are not covered by tracing spans

- **Location:** `backend/src/rag/agent.py:823`, `backend/src/rag/retriever.py:457`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

  ```python
  t_gen = time.perf_counter()
  response, uncertainty, chunks = await asyncio.to_thread(_generate, ...)
  # no span around _generate / generator.generate / retriever.query
  ```

- **Impact:** The root `rag.query`, tool and `decision.jev` spans exist, but the most expensive steps (LLM generation, self-consistency, reflexion, Chroma query/rerank) have no child spans or attributes; OpenLLMetry does not instrument raw `requests.post`. Latency and cost regressions cannot be attributed in the distributed view.
- **Fix:** Add `rag.generate`, `rag.retrieve` and `rag.cross_encoder` spans around `_generate`/`retriever.retrieve` with model, token and rerank-count attributes.

#### RAG-42 [Medium] F-42 — Tool arguments (including user queries and correlation ids) are persisted in telemetry

- **Location:** `backend/src/rag/agent.py:311`, `backend/src/rag/telemetry.py:109`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

  ```python
  args = input.get("args", {}) if isinstance(input, dict) else {}
  trace.tool_calls.append(ToolCallRecord(tool=self.name, args=dict(args), ...))
  ...
  json.dumps(record.tool_calls)     # persisted to rag_agent_traces
  ```

- **Impact:** The full tool argument dict is stored in `rag_agent_traces.tool_calls`. In hybrid mode that is the user query and ATM id; in agentic mode the model may include `transaction_id`/`correlation_id` from the user's request. This is PII/financial trace data in a telemetry table, with no retention/redaction policy.
- **Fix:** Store argument keys/sizes (or a hash) instead of values, redact `transaction_id`/`correlation_id`, and document retention.

#### RAG-43 [Medium] F-43 — A fallback-template answer is still critiqued, regenerated and confidence-scored

- **Location:** `backend/src/rag/generator.py:514`, `backend/src/rag/generator.py:421`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  except Exception as e:
      logger.error(f"Generation failed: {e}")
      fallback_text = self._generate_fallback(...)
      return LLMResponse(text=fallback_text, model="fallback-template", ...)
  ...
  if enable_reflexion and response.text:
      critique = self._critique_with_jev_gate(...)
  ```

- **Impact:** On an LLM outage (or a transient failure), the deterministic template is sent to the critique/regenerate and verbalized-confidence calls, which will also fail or, worse, “revise” the template. The final response may carry a non-trivial uncertainty score while its model is `fallback-template`, misleading the gate into treating a degraded response as trustworthy.
- **Fix:** Mark fallback responses and short-circuit reflexion/confidence/uncertainty (or cap confidence) when `model == "fallback-template"`; surface a degraded flag.

#### RAG-44 [Medium] F-44 — `finish_reason` is ignored, so truncated generations are treated as complete

- **Location:** `backend/src/rag/llm_client.py:317`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  choice = data["choices"][0]
  ...
  finish_reason=choice.get("finish_reason", "STOP"),
  ```

- **Impact:** The value is passed through and never checked. A `length` finish (max_tokens=2048 hit) returns a partial answer that the generator normalises, cites and scores; users see a truncated diagnostic with normal confidence.
- **Fix:** If `finish_reason == "length"`, either retry with a larger budget or annotate the response/uncertainty as truncated.

#### RAG-45 [Medium] F-45 — Any Chroma `get_collection` error is treated as “collection missing” and a new empty collection is created

- **Location:** `backend/src/rag/retriever.py:191`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      collection = self.client.get_collection(name=config.chroma_collection)
      return collection
  except Exception as e:
      logger.warning(f"Collection ... not found, creating: {e}")
      return self.client.create_collection(...)
  ```

- **Impact:** Transient connection/permission errors are conflated with “not found”. If `create_collection` succeeds against a wrong/empty store, the retriever silently serves an empty corpus (all queries return nothing) while logging only a warning; worse, a permissions misconfiguration could create a shadow collection.
- **Fix:** Distinguish Chroma's not-found error from transport errors; re-raise/disable retrieval on transport failure and only create on an explicit not-found.

#### RAG-46 [Medium] F-46 — Config confidence thresholds are dead; uncertainty hardcodes 0.8/0.5

- **Location:** `backend/src/rag/config.py:37`, `backend/src/rag/uncertainty.py:28`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

  ```python
  self.confidence_high_threshold = float(os.getenv("CONF_HIGH", "0.8"))
  self.confidence_medium_threshold = float(os.getenv("CONF_MEDIUM", "0.5"))
  ...
  CONFIDENCE_HIGH_THRESHOLD = 0.8
  CONFIDENCE_MEDIUM_THRESHOLD = 0.5
  ```

- **Impact:** `CONF_HIGH`/`CONF_MEDIUM` have no effect; operators tuning confidence levels change env vars that are never read. `utils.parse_confidence_level` also hardcodes the same values, creating three sources of truth.
- **Fix:** Read the config values in `uncertainty.py` (or delete the unused config fields) and update `parse_confidence_level` to use them.

#### RAG-47 [Medium] F-47 — Jev intent routing thresholds on `.confidence`, not `.probability` (semantics unverified)

- **Location:** `backend/src/rag/agent.py:221`, `backend/src/rag/decision_client.py:88`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  confidence = answer.confidence if answer is not None else 0.0
  if qtype is None or confidence < config.jev_escalation_threshold:
      ... deterministic fallback
  # DecisionAnswer docstring: choice confidence observed as 0.03
  ```

- **Impact:** The per-answer `confidence` is a calibration signal, and the module docstring notes a choice answer can have confidence 0.03 even with a clear choice. With `jev_escalation_threshold=0.7`, intent routing may fall back to the keyword classifier on nearly every query, so the Jev intent path is effectively dead and the deterministic bugs (e.g. “sum”/summary) dominate. **Needs verification** against live Jev choice payloads.
- **Fix:** Decide the intended signal: use the chosen-option probability for routing confidence, or lower/decouple the intent threshold; add a live regression test asserting a clear choice routes to Jev.

#### RAG-48 [Medium] F-48 — Evidence fusion is unbounded across tool rounds

- **Location:** `backend/src/rag/agent.py:326`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  if isinstance(data, dict):
      chunks = data.get("chunks")
      if isinstance(chunks, list):
          for c in chunks:
              evidence.append({...})
  ```

- **Impact:** Every successful tool call appends all chunks/rows to the per-request `evidence` list; there is no cap or dedup against the same row from repeated calls. With up to 24 model calls and tools returning up to 500 rows, a loop can accumulate thousands of items, then rerank all of them (cross-encoder) before keeping 5. Memory/CPU spikes and slow queries under load.
- **Fix:** Cap captured evidence per request (e.g. 200 items) and dedup by tool+id; stop appending once the cap is reached.

#### RAG-49 [Medium] F-49 — `_CapMiddleware` may not stop the tool calls it counts; cap vs recursion limit ambiguous

- **Location:** `backend/src/rag/agent.py:414`, `backend/src/rag/agent.py:815`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  if trace.model_calls >= config.agent_max_llm_calls:
      trace.model_calls_truncated = True
      ...
      return {"messages": [SystemMessage(content=_BACKSTOP)]}
  ...
  config={"recursion_limit": 10}
  ```

- **Impact:** The middleware appends a `SystemMessage` but does not remove the current model turn's `tool_calls`; whether the graph stops before executing them depends on LangGraph's routing of the appended message. The cap (24) is also unreachable under `recursion_limit=10` (~5 model rounds), so the configured guard is effectively only 10 steps. **Needs verification** against the installed langchain/langgraph version; existing tests only assert the flag, not that no further tool executes.
- **Fix:** Enforce the cap by returning a rewritten `AIMessage` with no tool calls (or an explicit `jump_to`), align `recursion_limit` with `agent_max_llm_calls`, and add a test with a model that emits tool calls forever.

#### RAG-50 [Medium] F-50 — Guardrail/offload tests provide false confidence

- **Location:** `backend/tests/unit/test_agent_guardrails.py:89`, `backend/tests/unit/test_rag_intent_routing.py:248`, `backend/tests/unit/test_rag_event_loop_offload.py:153`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  # guardrails: answer is the fake generator's fixed string
  assert result["answer"] == f"Answer for {query}"
  # intent test derives expected from the same classifier
  expected_tool = PLAN_TOOL[classify_query_type(query)]
  # offload test only patches _generate
  patch.object(agent, "_generate", fake_generate)
  ```

- **Impact:** Injection/SQL/tenant tests assert that a *fake* generator did not echo “PWNED”, not that the real prompt/LLM resists injection. The tenant test only checks scripted args (and passes even when args are empty). The intent test cannot catch the classifier bugs because it computes the expectation with the same function. The offload test does not cover `/agent` or the hybrid planner's decision call. Critical paths therefore look covered while the production behavior is untested.
- **Fix:** Add integration tests with the real generator/prompt (or a recording model) for injection and scoping; freeze expected tools from golden data instead of recomputing; extend the offload test to `/agent`, `_check_rate_limit`, `get_cached_response`, and `_plan_tools`.

#### RAG-51 [Low] F-51 — Decision span attributes are overwritten per question

- **Location:** `backend/src/rag/agent.py:159`, `backend/src/rag/generator.py:311`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  for name, question in questions.items():
      span.set_attribute("decision.question_name", name)
      span.set_attribute("decision.type", question.type)
      ...
      span.set_attribute("decision.probability", float(answer.probability))
  ```

- **Impact:** A multi-question decision call (the calibration harness sends two) writes the same attribute keys repeatedly; only the last question's name/type/probability survive. Per-question observability is lost, and the duplicated implementation in `agent.py` and `generator.py` can drift.
- **Fix:** Namespace attributes (`decision.{name}.probability`) or emit one span event per question; factor the helper into one module.

#### RAG-52 [Low] F-52 — Decision answer probabilities are not range-validated

- **Location:** `backend/src/rag/decision_client.py:166`
- **Category:** api-contract
- **Severity:** Low
- **Evidence:**

  ```python
  if answer_type == "noul":
      return float(payload.get("noul", 0.0))
  ...
  if answer_type == "score":
      return max(float(value) for value in probabilities.values())
  ```

- **Impact:** A malformed/negative/out-of-range probability is accepted as-is; it is compared to thresholds before any clamp (`_jev_grounding_score` clamps later, but the sound-gate and calibration do not). A missing answer silently becomes `0.0`, indistinguishable from a genuine “no”. Malformed payload values can raise `ValueError` mid-parse.
- **Fix:** Clamp/validate every probability to `[0,1]`, and return a sentinel/raise for missing answers so callers can distinguish “no” from “missing”.

#### RAG-53 [Low] F-53 — Response cache is not user/tenant scoped and reuses another user's `query_id`

- **Location:** `backend/src/rag/cache.py:16`, `backend/src/rag/router.py:514`
- **Category:** security
- **Severity:** Low
- **Evidence:**

  ```python
  key = f"rag:response:{get_query_hash(query)}"   # query text only
  ...
  return RAGQueryResponse(query_id=cached.get("query_id", 0), ...)
  ```

- **Impact:** All users share cache entries. The cached `query_id` belongs to whichever user populated the cache, so other users receive a foreign id (and `model_used="cache"`); feedback on that id correctly fails ownership checks, but the id leak and cache-based cross-user answer sharing are undesirable for any future per-tenant data.
- **Fix:** Include the user/tenant (and authorization scope) in the cache key, or store the answer without a `query_id` and return `None` on cache hits.

#### RAG-54 [Low] F-54 — `rag_pipeline` returns raw exception text

- **Location:** `backend/src/rag/rag_pipeline.py:97`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  except Exception as e:
      logger.error(f"RAG pipeline failed: {e}")
      return {"error": str(e), "answer": "I encountered an error processing your request."}
  ```

- **Impact:** Internal provider/DB error strings (URLs, SQL, model names) are returned to callers. It is used by the eval baseline and could be reused elsewhere; unlike the router, it does not sanitize the error.
- **Fix:** Log the detail and return a generic error code/message.

#### RAG-55 [Low] F-55 — `get_error_context` matches the key against both columns and is not ATM-scoped; messages are untruncated

- **Location:** `backend/src/mcp/tools/structured.py:324`
- **Category:** data-correctness
- **Severity:** Low
- **Evidence:**

  ```python
  sql = ("SELECT id, timestamp, source, atm_id, event_type, severity, message FROM events "
         "WHERE correlation_id = %s OR transaction_id = %s ORDER BY timestamp DESC LIMIT %s")
  key = correlation_id or transaction_id
  cur.execute(sql, (key, key, ...))
  ```

- **Impact:** A correlation id that happens to equal another row's transaction id pulls unrelated events, and the OR can defeat indexes. There is no `atm_id` filter, so a trace can cross ATMs. Unlike `search_events`, messages are not truncated, so a large payload can blow the LLM context.
- **Fix:** Build the WHERE clause for only the supplied column (`correlation_id = %s` or `transaction_id = %s`), add an optional `atm_id`, and truncate messages.

#### RAG-56 [Low] F-56 — `_get_query_by_id` falls back to a global lookup for anonymous users

- **Location:** `backend/src/rag/router.py:931`
- **Category:** security
- **Severity:** Low
- **Evidence:**

  ```python
  if user_id is not None:
      cur.execute("... WHERE id = %s AND user_id = %s", (query_id, user_id))
  else:
      cur.execute("... WHERE id = %s", (query_id,))   # any user's row
  ```

- **Impact:** When the username cannot be resolved (`user_id is None`), any query id is considered found, so an anonymous caller can submit feedback against arbitrary queries (feedback pollution) and probe id existence.
- **Fix:** Deny feedback when `user_id is None` (or require the anonymous row's `user_id IS NULL`), never fall back to a global id lookup.

#### RAG-57 [Low] F-57 — `sanitize_query` uses a fragile denylist (including a non-ASCII literal) and is inconsistently applied

- **Location:** `backend/src/rag/utils.py:180`
- **Category:** llm-safety
- **Severity:** Low
- **Evidence:**

  ```python
  dangerous_patterns = [
      r"ignore\s+(previous|above|all)\s+(instructions?|rules?|prompt)",
      r"system\s*:\s*", r"<\s*system\s*>",
      r"you\s+are\s+(now|假装)",        # stray non-ASCII literal
      r"forget\s+(everything|all|your)",
  ]
  ```

- **Impact:** The denylist is trivially bypassed (“disregard prior…”, unicode spacing, other languages), can corrupt legitimate queries (`system:` in a diagnostic question), and is only applied to the retrieval string/cache key while raw queries reach the generator (see the High finding). The stray `假装` suggests unfinished instrumentation.
- **Fix:** Remove the homoglyph, treat sanitization as defense-in-depth only (not a control), and apply a consistent, documented policy to both retrieval and generation inputs.

#### RAG-58 [Low] F-58 — `RAG_SAMPLES=0/negative` crashes the self-consistency executor

- **Location:** `backend/src/rag/generator.py:556`, `backend/src/rag/config.py:35`
- **Category:** resource
- **Severity:** Low
- **Evidence:**

  ```python
  self.self_consistency_samples = int(os.getenv("RAG_SAMPLES", "3"))
  ...
  with ThreadPoolExecutor(max_workers=num_samples) as executor:
  ```

- **Impact:** `ThreadPoolExecutor(max_workers=0)` raises `ValueError`, and a large/unbounded value can fan out huge numbers of LLM calls and cost. A single env typo breaks every query (or creates a cost incident).
- **Fix:** Clamp `self_consistency_samples` to a sane range (e.g. 1–5) at config load and disable self-consistency when `<= 0`.

---

### KAF — Kafka / Ingestion / Generator

*Source: [`03-kafka-ingestion-generator.md`](./03-kafka-ingestion-generator.md)*

#### KAF-01 [Critical] Consumer commits offsets after a failed batch flush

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

#### KAF-02 [Critical] One non-conforming row poisons the entire poll batch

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

#### KAF-03 [Critical] Non-object JSON crashes the consumer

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

#### KAF-04 [Critical] Numeric/date timestamp raises `AttributeError` and kills the consumer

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

#### KAF-05 [Critical] Null/non-string `entity_id` crashes the metric handler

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

#### KAF-06 [High] Partial Chroma windows are never flushed until process shutdown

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

#### KAF-07 [High] `_flush_atm` pops events before the upsert; failures silently discard them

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

#### KAF-08 [High] AnomalySyncer marks rows synced before the Chroma flush succeeds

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

#### KAF-09 [High] `AnomalySyncer` only ever queries the latest 100 rows, starving older unsynced anomalies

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

#### KAF-10 [High] Producer discards the send Future; asynchronous failures are dropped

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

#### KAF-11 [High] A3/A6 injectors emit 90/120 minutes of backdated metrics on every live call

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

#### KAF-12 [High] Dead Letter Queue is never used; failed messages are committed and dropped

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

#### KAF-13 [High] `backoff` is unbound on the first failed tick, crashing the generator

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

#### KAF-14 [High] Chroma embedding/upsert runs inline in the poll loop with no timeout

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

#### KAF-15 [High] Producer sends without a message key, so per-ATM ordering is not preserved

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

#### KAF-16 [Medium] Dedup check and mark are separate, non-atomic Redis operations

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

#### KAF-17 [Medium] A crash between flush and commit duplicates the batch; the sink has no idempotency key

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

#### KAF-18 [Medium] Dedup key namespace, type coercion, TTL and fallback weaknesses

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

#### KAF-19 [Medium] Detection lock TTL equals the trigger interval and can expire mid-sweep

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

#### KAF-20 [Medium] `consumer.commit()` is unguarded; a rebalance raises and terminates the consumer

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

#### KAF-21 [Medium] Producer singleton creation is not thread-safe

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

#### KAF-22 [Medium] Live-loop shutdown never flushes/closes the producer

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

#### KAF-23 [Medium] `GENERATOR_SEED` does not seed the emitters/injectors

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

#### KAF-24 [Medium] The "exponential" backoff never grows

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

#### KAF-25 [Medium] A1 always uses the same hard-coded correlation id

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

#### KAF-26 [Medium] `transaction_success_rate` uses inconsistent units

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

#### KAF-27 [Medium] Prometheus parser turns a thousands separator into a decimal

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

#### KAF-28 [Medium] CSV parsers silently shift columns on unquoted commas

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

#### KAF-29 [Medium] NaN/inf accepted as metric values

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

#### KAF-30 [Medium] `ingestion_errors.raw_input` is unbounded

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

#### KAF-31 [Medium] Unbounded payload text is embedded into Chroma/RAG context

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

#### KAF-32 [Medium] Anomaly sync state does N+1 Redis calls and grows without bound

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

#### KAF-33 [Medium] Health endpoint reports healthy regardless of pipeline state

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

#### KAF-34 [Medium] Lenient/ambiguous dateutil timestamp parsing in the parsers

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

#### KAF-35 [Medium] `sync_once` reports buffered anomalies as synced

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

#### KAF-36 [Medium] A non-string severity drops the whole Chroma window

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

#### KAF-37 [Medium] The offline parsers are not wired into any production path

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

#### KAF-38 [Medium] `EventDataParser`/`MetricDataParser` flush is all-or-nothing and clears on failure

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

#### KAF-39 [Medium] `write_helper` classifies transients by substring matching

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

#### KAF-40 [Low] Module-level `signal.signal` in the generator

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

#### KAF-41 [Low] Dead `_in_backfill` flag and `BACKFILL_MODE` config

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

#### KAF-42 [Low] Dead progressive-anomaly state in the injectors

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

#### KAF-43 [Low] `config.py` crashes at import on malformed numeric env vars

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

#### KAF-44 [Low] `training_dataset` writes non-atomically and uses duplicated/inconsistent constants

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

#### KAF-45 [Nit] Stale/misleading docstrings and docs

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

#### KAF-46 [Nit] Test fixture globally replaces the `kafka` module with a MagicMock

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

#### KAF-47 [Nit] A test encodes the generator `backoff` crash as expected behaviour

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

#### KAF-48 [Nit] "Stress"/concurrency tests use mocked producers and in-memory dedup only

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

#### KAF-49 [Nit] Chroma/parser tests lock in lossy behaviour and count-only assertions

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

---

### ML — ML / Observability / Alerts

*Source: [`04-ml-observability-alerts.md`](./04-ml-observability-alerts.md)*

#### ML-01 [Critical] F-01 — Training windows are 60s but production inference windows are 600s (3600s fallback)

- **Location:** `backend/src/anomaly_detection/ml/train.py:66`, `backend/src/anomaly_detection/ml/ml_detector.py:55-56`, `backend/src/anomaly_detection/ml/ml_detector.py:464-512`
- **Category:** ml-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # train.py
  WINDOW_SECONDS = 60
  # ml_detector.py
  WINDOW_SECONDS = int(os.getenv("ML_WINDOW_SECONDS", "600"))
  FALLBACK_WINDOW_SECONDS = 3600
  ```

- **Impact:** Every window-length-dependent feature (`jvm_mem_rate`, all `*_slope`, event/count features, percentiles) is computed over 10× (or 60×) more data at serve time than in training, and per-ATM rather than per-60s. The scaler, XGBoost, and Isolation Forest see a shifted distribution; thresholds calibrated on 60s windows are applied to 600s/3600s aggregates. This is classic train/serve skew and will cause systematic false positives/negatives. No env value overrides `ML_WINDOW_SECONDS` in `docker-compose.yml`.
- **Fix:** Set the inference window to the training window (`60s`) or train/calibrate with `ML_WINDOW_SECONDS`. Remove the 3600s fallback or make it feature-aware. Add a startup assertion that inference and artifact window lengths match.

#### ML-02 [Critical] F-02 — Corrupt model artifact raises out of the constructor and disables every detector, including the heuristic fallback

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:218-221`, `backend/src/anomaly_detection/ml/ml_detector.py:270-314`
- **Category:** error-handling / runtime
- **Severity:** Critical
- **Evidence:**

  ```python
  self._loaded = self._load_models()
  if not self._loaded:
      self._download_models_from_s3()
      self._loaded = self._load_models()
  ...
  def _load_models(self) -> bool:
      try:
          self._iso = joblib.load(...)
          ...
      except FileNotFoundError:
          return False
  ```

- **Impact:** Only `FileNotFoundError` is caught. A truncated/garbage/version-mismatched `.joblib` raises `ValueError`/`EOFError`/`UnpicklingError`/`AttributeError`. Reproduced: with a corrupt `xgb_classifier.joblib`, `MLAnomalyDetector()` raises `ValueError`. In `backend/kafka/consumer.py` the constructor sits inside the detection `try/except`, so `_cached_detector` stays `None` and every sweep retries and fails — the ZSCORE and HEURISTIC layers never run, contradicting the module docstring ("ZSCORE and HEURISTIC always run", lines 12-19).
- **Fix:** Catch `Exception` in `_load_models` (log + `return False`), and construct the detector so heuristic/Z-score layers work even when models fail. Attempt S3 download on any load failure, not only missing files.

#### ML-03 [Critical] F-03 — A null/non-numeric Kafka `transaction_success_rate` aborts the entire detection cycle

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:215-220`, `backend/src/anomaly_detection/ml/ml_detector.py:906`
- **Category:** ml-correctness / runtime
- **Severity:** Critical
- **Evidence:**

  ```python
  kafka_sr = df.loc[df["source"] == "KAFKA", "raw_payload"].apply(
      lambda p: float(parse_payload(p).get("transaction_success_rate", 100.0))
  )
  kafka_sr = pd.to_numeric(kafka_sr, errors="coerce").dropna()
  ```

- **Impact:** `float(None)` raises `TypeError` and `float("N/A")` raises `ValueError` inside `.apply` (before `to_numeric` can coerce). Reproduced both. In `_run_ml_ensemble` this is caught and the entity is skipped, but the global call `global_features = extract_features(rows)` at `ml_detector.py:906` is unguarded, so a single malformed Kafka row raises out of `detect_and_save()` before the heuristic layer runs. The heuristic safety net is lost for that cycle.
- **Fix:** Use the same defensive coercion as the other metrics (`pd.to_numeric(errors="coerce")` before `float`, default to `100.0` when absent), and wrap the global `extract_features` call so one bad row cannot abort all layers.

#### ML-04 [High] F-04 — `predict`/`predict_proba` errors are outside the per-entity try/except and abort the whole cycle

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:673-700`
- **Category:** error-handling / runtime
- **Severity:** High
- **Evidence:**

  ```python
  try:
      features = extract_features(entity_rows).reshape(1, -1)
      ...
  except Exception as e:
      log.warning("... entity skipped")
      continue

  is_anomaly = self._iso.predict(features_if)[0] == -1
  if_score = float(self._iso.score_samples(features_if)[0])
  proba = self._clf.predict_proba(features)[0]
  ```

- **Impact:** Any inference-time failure (wrong feature count, `_iso is None`, NaN rejection, XGBoost shape mismatch) propagates out of `_run_ml_ensemble` and out of `detect_and_save`, skipping the ZSCORE/heuristic layers too. The "entity skipped" resilience only covers feature extraction, not the model calls.
- **Fix:** Move the three model calls inside the existing `try`, or wrap the per-entity body and `continue` on failure.

#### ML-05 [High] F-05 — Stale-artifact guard validates only the scaler; stale artifacts are never re-downloaded

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:280-302`, `backend/src/anomaly_detection/ml/ml_detector.py:328-343`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  n_actual = getattr(self._scaler, "n_features_in_", n_expected)
  if n_actual != n_expected:
      log.error("Stale model artifacts ...")
      return False
  ...
  if all((ARTIFACT_DIR / f).exists() for f in required_files):
      log.info("Models already present locally ... skipping S3 download")
      return
  ```

- **Impact:** (a) `iso.joblib`, `xgb_classifier.joblib`, `label_encoder.joblib`, and `len(if_feature_indices)` are not validated; a mismatched IF (`n_features_in_`) or missing `if_feature_indices.json` leaves `_if_feature_indices=None`, so the IF is fed all 48 features while it expects 46, silently killing ML detection per entity. (b) When the scaler check rejects stale artifacts, `_download_models_from_s3` sees all files present and skips the download, so the retry loop can never recover — the stale model stays active. (c) `getattr(..., n_expected)` masks a scaler lacking `n_features_in_` and passes the guard.
- **Fix:** Validate every artifact (`scaler`, `iso`, `clf`) against `FEATURE_COUNT` and `len(indices) == iso.n_features_in_`; treat mismatch as a hard load failure; force S3 re-download when validation fails (or add a model-version/checksum file).

#### ML-06 [High] F-06 — Z-score layer runs on raw, unscaled features with an absolute std floor, so a single large-scale metric dominates

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:157-206`, `backend/src/anomaly_detection/ml/ml_detector.py:177-185`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  hist = np.stack(list(self._history))
  median = np.median(hist, axis=0)
  std = np.std(hist, axis=0)
  std = np.where(std < 1e-8, 1.0, std)
  z_scores = (features - median) / std
  ```

- **Impact:** Features mix bytes (`jvm_mem_mean ~1e8`), percent (`cpu ~30`), and counts (`0/1`). A feature whose baseline std is near zero is floored to `1.0` in raw units, so a normal 10% move in `jvm_mem_mean` yields `z ~ 1e7` while an event-count change yields `z <= 1`. `max_z > 3` therefore fires almost exclusively on the largest-magnitude metric, producing UNKNOWN anomalies unrelated to real novelty. The unit test at `test_ml_detector.py:844` explicitly asserts this `max_z == 10.0` behaviour.
- **Fix:** Standardise features before the z-score (reuse the persisted scaler) or floor std relative to `abs(median)`/IQR; use a robust scale (MAD) and exclude constant-in-baseline features.

#### ML-07 [High] F-07 — Legacy `AnomalyDetector.save_anomalies` suppresses every future anomaly of the same type/ATM forever

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:974-985`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  if atm_id is None:
      cur.execute(
          "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id IS NULL",
          (anomaly_type,),
      )
  else:
      cur.execute(
          "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id = %s",
          (anomaly_type, atm_id),
      )
  if cur.fetchone():
      continue
  ```

- **Impact:** The existence check has no time window and no `is_active` filter. After the first A1 for an ATM, every subsequent A1 for that ATM is silently dropped for the lifetime of the table. The test `test_anomaly_ml_telemetry_coverage.py:474-500` locks this behaviour in as correct. Any script using `AnomalyDetector.main()`/`save_anomalies` (documented legacy API) reports only the first-ever incident per key.
- **Fix:** Mirror `_is_active`: bound the check to the incident window (`detected_at >= now() - interval`) and/or `is_active = 1`, or de-duplicate by an explicit incident id.

#### ML-08 [High] F-08 — The ON CONFLICT dedupe constraint can never fire because `detected_at` is `now()`; dedupe is a TOCTOU SELECT

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:561-601`, `backend/src/anomaly_detection/anomaly_detector.py:993-995`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql:36-37`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  if self._is_active(anomaly_type, atm_id):
      return
  ...
  INSERT INTO anomalies (... detected_at ...)
  VALUES (%s, ...)
  ON CONFLICT (anomaly_type, atm_id, detected_at) DO NOTHING
  ```

- **Impact:** The unique key includes `detected_at`, and each insert uses a fresh `datetime.now()`, so the conflict target is unique by construction. The comment claiming the constraint "backs the `_is_active` check" is false; two consumers or an expired Redis lock (see F-09) can both pass `_is_active` and insert duplicate incidents. `detected_at` also records persistence time, not the event/window time, so anomalies can be timestamped up to an hour late.
- **Fix:** Dedupe on `(anomaly_type, atm_id, incident_start)` or a generated bucket (e.g. `detected_at::date`/`date_trunc`), or serialize inserts with `SELECT ... FOR UPDATE`/an advisory lock. Store the window/event timestamp in `detected_at`.

#### ML-09 [High] F-09 — Redis Pub/Sub reports success with zero subscribers, has no retry, and publishes duplicates

- **Location:** `backend/src/alerts/pubsub.py:39-61`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  message = json.dumps(anomaly_data)
  client.publish(ANOMALY_CHANNEL, message)   # return value (subscriber count) ignored
  ...
  client.zincrby(ATM_RANK_KEY, 1, atm_id)
  client.expire(ATM_RANK_KEY, ATM_RANK_TTL_SECONDS, nx=True)
  ...
  return True
  ```

- **Impact:** `publish_anomaly` returns `True` even when `publish()` returns `0` (no dashboard connected), so the caller believes the alert was delivered. Pub/Sub is fire-and-forget: messages published while the SSE client is reconnecting are lost. Each call also increments the leaderboard even if nobody received the message, and duplicate detection cycles inflate the score. `zincrby` and `expire` are not atomic: a failure between them increments the score without a guaranteed TTL, and a `zincrby` failure after a successful publish returns `False`, inviting a duplicate retry.
- **Fix:** Check `publish()`'s return and log/flag zero subscribers; use a Redis Stream (consumer group + ack) or persist a delivery cursor if delivery matters; pipeline `zincrby`+`expire`; make publish idempotent with an anomaly/incident id.

#### ML-10 [High] F-10 — SageMaker upload script hardcodes a single MLflow run id, verifies nothing, and overwrites silently

- **Location:** `backend/src/scripts/upload_sagemaker_model.py:29-38`, `backend/src/scripts/upload_sagemaker_model.py:100-121`
- **Category:** reliability / ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  BUCKET = "laad-mlflow-artifacts"
  CHAMPION_MODEL_PATH = "2/models/m-0a23b657155c4c1c861a821e8cfba6f1/artifacts/model.ubj"
  MODEL_VERSION = os.environ.get("SAGEMAKER_MODEL_VERSION", "1")
  ...
  DEST_KEY = f"{SAGEMAKER_MODELS_PREFIX}/{MODEL_VERSION}/model.tar.gz"
  ```

- **Impact:** The source key is a frozen run id rather than the current `champion` alias, so the script uploads a stale/non-champion model after any retrain. It never checks the model's feature count, label classes, or training commit against the inference code, so an incompatible model can be deployed to SageMaker. Re-running with the same `MODEL_VERSION` silently overwrites the artefact (no idempotency/immutability guard), and a failed/partial upload leaves Terraform pointing at a half-written key.
- **Fix:** Resolve the champion via the MLflow registry/alias (or require the run id as an argument), embed and verify a manifest (git SHA, `FEATURE_COUNT`, label classes), and refuse to overwrite an existing `DEST_KEY` unless `--force` is passed.

#### ML-11 [High] F-11 — Isolation Forest contamination is grid-searched with a metric that ignores it; the `predict()` gate is therefore arbitrary

- **Location:** `backend/src/anomaly_detection/ml/train.py:132-171`, `backend/src/anomaly_detection/ml/ml_detector.py:691`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  param_sweeps = [
      ("max_features", [...]),
      ("contamination", ["auto", 0.01, 0.02, 0.05, 0.1]),
      ("max_samples", [...]),
  ]
  ...
  scores = iso.score_samples(X_val)
  auc = roc_auc_score(y_val, -scores)
  ```

- **Impact:** `contamination` does not affect `score_samples()`, so all contamination values produce identical AUC and the first value (`"auto"`) always wins. The shipped IF's `predict()` threshold (used as the gate at `ml_detector.py:691`) is then set by the contamination prior (~10%), not by the calibrated score threshold used for UNKNOWN. Roughly 10% of entity windows are pre-flagged anomalous regardless of evidence, while the actual threshold artifact is only applied to the UNKNOWN branch.
- **Fix:** Drop contamination from the grid; derive the `predict` gate from the calibrated score threshold (use `score_samples` in inference instead of `predict`), or set contamination explicitly to the measured anomaly prevalence.

#### ML-12 [High] F-12 — Cross-validation uses shuffled folds over 50%-overlapping windows, inflating reported metrics

- **Location:** `backend/src/anomaly_detection/ml/train.py:452-461`, `backend/src/anomaly_detection/ml/train.py:594-596`
- **Category:** ml-correctness / test-gap
- **Severity:** High
- **Evidence:**

  ```python
  cv = StratifiedKFold(n_splits=cv_n_splits, shuffle=True, random_state=42)
  cv_scores = cross_val_score(clf, X_tr, y_tr, cv=cv, scoring="accuracy", n_jobs=-1)
  y_pred_cv = cross_val_predict(clf, X_tr, y_tr, cv=cv, n_jobs=-1,
                                params={"sample_weight": w_tr})
  ```

- **Impact:** Consecutive 60s windows overlap 50% (`STEP_SECONDS=30`) and are treated as independent. Random shuffling puts near-duplicate neighbours in train and validation folds, so reported CV accuracy and held-out macro-F1 are optimistic. The genuine temporal holdout exists but is not what the headline metrics use. The grid search at 594-596 also uses a random split for adjacent normal windows.
- **Fix:** Use `TimeSeriesSplit` (or group folds by non-overlapping window ranges) for all CV and grid search, and report the temporal-holdout metrics as the primary quality signal.

#### ML-13 [High] F-13 — `if_precision` is actually accuracy computed on data the IF was fitted on

- **Location:** `backend/src/anomaly_detection/ml/train.py:645-658`, `backend/src/anomaly_detection/ml/eval_external.py:68-72`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  if_scores = iso_forest.predict(X_all_scaled_if)
  if_precision = float(np.mean([
      (if_scores[i] == -1) == (labels[i] is not None)
      for i in range(len(labels))
  ]))
  mlflow.log_metric("if_anomaly_precision", if_precision)
  ```

- **Impact:** This is mean binary accuracy (TP+TN)/N, not precision, and it is evaluated on `X_all`, which includes the normal windows the IF was fitted on. It is logged and registered as "precision" in the model description (`train.py:778-781`), giving false confidence in model quality. `eval_external.py:70` prints the same quantity as "precision".
- **Fix:** Compute true precision/recall/F1 with `sklearn.metrics.precision_score` on a genuinely held-out split, and rename the metric/label. Evaluate the IF on the held-out calibration set only.

#### ML-14 [High] F-14 — No finite-value validation at the inference boundary; `"inf"`/overflow poisons the vector

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:132-134`, `backend/src/anomaly_detection/ml/feature_engineering.py:315-373`, `backend/src/anomaly_detection/ml/ml_detector.py:674-697`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  def safe_float(series):
      return pd.to_numeric(series, errors="coerce")
  ...
  return np.array([...], dtype=np.float32)
  ```

- **Impact:** `pd.to_numeric("inf")` yields `inf`; arithmetic on it (e.g. `rate = last - first`, inf − inf) produces `NaN`. Reproduced: a `metric_value="inf"` row yields a vector containing both `inf` and `NaN`. Neither `extract_features` nor `_run_ml_ensemble` checks `np.isfinite`; `StandardScaler` propagates the values and `IsolationForest`/XGBoost raise or produce garbage. The existing tests only cover `"N/A"` on two metric paths, not `inf` or the Kafka-payload path.
- **Fix:** Replace non-finite values with `0`/`NaN`→imputed before returning (`np.nan_to_num(..., nan=0.0, posinf=0.0, neginf=0.0)`), log a counter, and assert `np.isfinite(features).all()` at the model boundary.

#### ML-15 [High] F-15 — A7 out-of-order detection is silently disabled for datetime timestamps (the production type)

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:695-708`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  if prev_ts and cur_ts:
      prev_dt_str = prev_ts.replace("Z", "+00:00")
      cur_dt_str = cur_ts.replace("Z", "+00:00")
      prev_dt = datetime.fromisoformat(prev_dt_str)
      cur_dt = datetime.fromisoformat(cur_dt_str)
  ```

- **Impact:** `_query_window` uses a `RealDictCursor`, so `timestamp` is a `datetime`, not a string. `datetime.replace("Z", "+00:00")` raises `TypeError`, which the broad `except Exception: continue` swallows. Reproduced: with datetime timestamps the per-ATM out-of-order branch never fires (only the unrelated global "malformed Prometheus" branch fires, with `atm_id=None`); with ISO strings it fires correctly. All A7 unit tests use strings (`test_anomaly_detector.py:586-611`), so the production path is uncovered.
- **Fix:** Normalise with a helper that handles `datetime`/`str` (as `a3_detection` already does at lines 318-325), and add a datetime-based A7 test.

#### ML-16 [High] F-16 — SageMaker cross-check sends the wrong feature semantics, blocks the poll loop, and its prediction is discarded

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:373-433`, `backend/src/anomaly_detection/ml/ml_detector.py:911-922`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  sm_result = self._sagemaker_predict(global_features)
  if sm_result is not None:
      raw = sm_result.get("raw_prediction", "").strip()
      log.info("SageMaker cross-check: %s | ...", raw, ...)
  ```

- **Impact:** The local model is trained on per-ATM 60s vectors; the endpoint receives `global_features`, i.e. all ATMs aggregated over 600s and **unscaled** (the scaler is only applied locally). The response is logged as an opaque string and never parsed or compared to the local prediction, so the "cross-check" cannot detect disagreement. The call is synchronous with a 60s read timeout inside the Kafka poll loop, while the detection lock TTL is `max(ANOMALY_INTERVAL_S, 5)` (typically 30s) — a slow endpoint lets the lock expire mid-sweep and a second consumer run duplicate detection.
- **Fix:** Send the same per-entity scaled vector the local model uses, parse `raw_prediction` and compare to the local label (emit a metric/alert on mismatch), gate on a shared acceptability criterion, and run the call off the poll loop or raise the lock TTL above the worst-case call time.

#### ML-17 [Medium] F-17 — `_ingestion_errors_in_window` swallows all DB errors with no log

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:70-105`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  except Exception:
      pass
  finally:
      ...
  return errors
  ```

- **Impact:** A connection/pool failure, permission error, or schema drift silently returns an empty list, so A7 ingestion-error detection reports "no anomalies" with no signal that it never ran. The test `test_ingestion_errors_window` asserts the empty result as correct, locking in the silence.
- **Fix:** Log the exception at `warning`/`error` (with the window bounds) and return a distinguishable error state; do not treat a failed query as "no errors".

#### ML-18 [Medium] F-18 — S3 model download writes directly to final paths; a partial failure leaves a mixed artifact set

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:345-371`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  for filename in required_files:
      key = f"{prefix}{filename}"
      local_path = ARTIFACT_DIR / filename
      s3.download_file(bucket, key, str(local_path))
      log.info("Downloaded %s ...", filename)
  ```

- **Impact:** Files are downloaded one-by-one into the live artifact directory. If the download fails midway, the next `_load_models` sees a new scaler with an old IF/XGB (or vice versa), and the stale guard (F-05) may accept the mix. The `except` logs and continues, then the caller retries `_load_models` on the mixed set. `boto3.client("s3")` uses default timeouts/retries, so startup can hang.
- **Fix:** Download to a temporary directory, validate counts/checksums, then `os.replace` the whole set (or use a versioned directory + pointer file). Add explicit `Config(connect_timeout, read_timeout, retries)`.

#### ML-19 [Medium] F-19 — OTEL collector has no `batch` processor, `memory_limiter`, or health extension

- **Location:** `backend/otel-collector-config.yaml:13-21`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```yaml
  exporters:
    otlphttp:
      endpoint: http://jaeger:4318
  service:
    pipelines:
      traces:
        receivers: [otlp]
        exporters: [otlphttp]
  ```

- **Impact:** Each incoming span batch is forwarded straight to Jaeger with no batching, adding per-request network overhead and backpressure under load. No `memory_limiter` means a Jaeger slowdown or a span burst can grow the collector's queue/memory until OOM. No `health_check` extension means container orchestration cannot distinguish a wedged collector from a healthy one.
- **Fix:** Add `processors: [memory_limiter, batch]` (memory_limiter before batch, with `check_interval`/`limit_mib`) and `extensions: [health_check]`; reference them in the pipeline and `service.extensions`.

#### ML-20 [Medium] F-20 — Class-balanced sample weights plus a fixed 0.70 confidence threshold produce uncalibrated decisions

- **Location:** `backend/src/anomaly_detection/ml/train.py:389-402`, `backend/src/anomaly_detection/ml/ml_detector.py:57`, `backend/src/anomaly_detection/ml/ml_detector.py:709`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  normal_count = class_counts.get("NORMAL", 1)
  sample_weights = np.array(
      [normal_count / max(class_counts.get(lb, 1), 1) for lb in label_strings]
  )
  ...
  if label != "NORMAL" and confidence >= CONFIDENCE_THRESHOLD:
  ```

- **Impact:** Inverse-frequency weighting on a heavily imbalanced dataset (NORMAL dominates) inflates predicted probabilities for rare A-classes. A hard 0.70 threshold on those probabilities is not a 70% precision guarantee; it will pass many false positives. There is no calibration step (Platt/isotonic) and no validation that the threshold achieves a target precision/recall. `CONFIDENCE_THRESHOLD` is not configurable.
- **Fix:** Calibrate probabilities on a held-out split (or choose the threshold from the precision/recall curve) and derive `CONFIDENCE_THRESHOLD` from data; make it an env/artifact value.

#### ML-21 [Medium] F-21 — Every successful training run is promoted to `champion` with no quality gate

- **Location:** `backend/src/anomaly_detection/ml/train.py:748-788`
- **Category:** ml-correctness / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  xgb_reg = mlflow.register_model(xgb_uri.model_uri, XGB_MODEL_NAME, await_registration_for=30)
  ...
  client.set_registered_model_alias(XGB_MODEL_NAME, "champion", version=str(xgb_reg.version))
  ```

- **Impact:** A run trained on a thin/malformed window set (the code only warns below 10 normal windows) or with degraded macro-F1 silently becomes the champion. There is no comparison against the current champion's metrics, no minimum-sample gate, and no canary/shadow step. Combined with F-05 (artifacts are read from the local directory), a bad retrain also overwrites the committed artifacts.
- **Fix:** Gate promotion on minimum sample counts and metric thresholds versus the current champion; register without moving the alias unless the gate passes (or require an explicit promotion step).

#### ML-22 [Medium] F-22 — IF feature selection and grid search leak holdout information

- **Location:** `backend/src/anomaly_detection/ml/train.py:538-559`, `backend/src/anomaly_detection/ml/train.py:594-604`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  clf, cv_mean, cv_std, macro_f1, temporal_f1 = _train_and_evaluate_xgb(...)
  if_feature_indices, _if_feature_names = _select_if_features(clf)
  ...
  X_normal_tr, X_normal_val = train_test_split(
      X_normal_scaled_if, test_size=0.2, random_state=42
  )
  ```

- **Impact:** `_select_if_features` uses feature importances from the champion refit on all windows (including the temporal holdout), so IF feature selection has seen holdout labels. The IF grid search then uses a random split of overlapping normal windows, so adjacent near-duplicate windows land in both grid-train and grid-validation, inflating the tuning objective. Neither leaks labels into the final shipped IF fit, but both make the reported IF quality optimistic.
- **Fix:** Select IF features using importances from the train-split-only model, and use a chronological split for the grid search (or group by non-overlapping window ranges).

#### ML-23 [Medium] F-23 — `_query_window` has no upper time bound or `LIMIT`; fallback re-queries and discards the first result

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:479-510`
- **Category:** runtime
- **Severity:** Medium
- **Evidence:**

  ```python
  WHERE timestamp >= %s
  ORDER BY timestamp ASC
  ```

- **Impact:** The query returns every row at/after `window_start`, including future-dated rows (clock skew, backfills) and with no row cap. Under a data spike this can pull a very large result set into memory each 30s cycle. When fewer than 5 rows are returned, the entire 3600s window is queried again, doubling DB load. `window_end` is returned but never used in SQL.
- **Fix:** Add `AND timestamp <= %s` (`now`) and a sensible `LIMIT`; reuse the first result if it already contains the fallback range, or query the wider window once.

#### ML-24 [Medium] F-24 — `detected_at` is persistence time, not the incident/window time

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:577-601`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  INSERT INTO anomalies (... detected_at ...)
  VALUES (%s, ...)
  ...
  (datetime.now(timezone.utc), anomaly_type, ...)
  ```

- **Impact:** An anomaly derived from a 600s window (or the 3600s fallback) is timestamped when the sweep ran, not when the event occurred. The `detected_at` field is used by `_is_active` debouncing, dashboard ordering, and the unique constraint, so backfilled/late sweeps produce out-of-order incidents and incorrect debounce windows. Heuristic anomalies already carry `detected_at` from the row; the ML path discards it.
- **Fix:** Pass the window/event timestamp into `_save_anomaly` and store that; keep a separate `created_at` for persistence if needed.

#### ML-25 [Medium] F-25 — `eval_external` crashes on an unseen label and does not validate feature compatibility

- **Location:** `backend/src/anomaly_detection/ml/eval_external.py:42-69`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  y_true = le.transform([lb if lb is not None else "NORMAL" for lb in labels])
  ...
  scores = iso.score_samples(scaler.transform(X)[:, idx])
  ```

- **Impact:** If the external dataset contains an A-class the champion encoder never saw (e.g. trained without A6), `le.transform` raises `ValueError` and the whole evaluation aborts. `X` is built from the current `extract_features`; if the code's feature count has drifted from the artifacts, `scaler.transform`/`clf.predict` raise with no helpful message. Neither is caught, so the failure is a stack trace rather than a clear "incompatible artifacts/dataset" error.
- **Fix:** Intersect/validate label sets and report unseen labels instead of crashing; assert `X.shape[1] == scaler.n_features_in_ == clf.n_features_in_ == len(feature_names)` before scoring.

#### ML-26 [Medium] F-26 — `getattr(scaler, "n_features_in_", n_expected)` lets a scaler without the attribute bypass validation

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:280-282`
- **Category:** ml-correctness / runtime
- **Severity:** Medium
- **Evidence:**

  ```python
  n_expected = FEATURE_COUNT
  n_actual = getattr(self._scaler, "n_features_in_", n_expected)
  if n_actual != n_expected:
  ```

- **Impact:** A scaler from a different library/version (or a custom object) without `n_features_in_` is treated as matching, so inference proceeds and fails later inside `transform`/`predict` (which, per F-04, can abort the cycle). The default should fail closed, not open.
- **Fix:** `n_actual = getattr(self._scaler, "n_features_in_", None)`; treat `None` as invalid.

#### ML-27 [Medium] F-27 — Inference metrics are logged outside the run/into an implicit run

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:844-866`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  mlflow.log_metric("rows_processed", len(rows))
  mlflow.log_param("window_seconds", WINDOW_SECONDS)
  mlflow.log_param("models_loaded", self._loaded)
  with mlflow.start_run(run_name=f"inference_...", nested=True):
      mlflow.log_metric("ml_ensemble_anomalies", ...)
  ```

- **Impact:** The first three calls run before `start_run`. On the installed MLflow (3.15.1) they create/attach to an implicit run rather than the nested inference run (verified: `log_metric` with no active run succeeds and leaves an `ActiveRun`). Per-cycle metrics are therefore split between an implicit parent and a nested child, and repeated `log_param` calls on the same implicit run can raise on the second cycle (swallowed by the outer `except`), silently disabling the remaining logging. Either way, the inference metrics are not reliably grouped per cycle.
- **Fix:** Move all `log_metric`/`log_param` calls inside the `with mlflow.start_run(...)` block and pass `nested=False` (or wrap the whole detector in one parent run).

#### ML-28 [Medium] F-28 — Per-cycle INFO logs from the SageMaker path; no inference latency/score metrics

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:390`, `backend/src/anomaly_detection/ml/ml_detector.py:419`, `backend/src/anomaly_detection/ml/ml_detector.py:917-922`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  log.info("SageMaker endpoint configured: %s", endpoint)
  ...
  log.info("SageMaker inference complete for endpoint %s", endpoint)
  ```

- **Impact:** Two INFO lines per 30s cycle (plus the cross-check summary) add steady log noise even when the endpoint is a cross-check only. Conversely, there are no metrics for inference latency, feature-extraction failures, per-entity skip counts, or XGB/IF score distributions, so degradation is invisible until anomalies change.
- **Fix:** Demote per-call lines to DEBUG and emit counters/histograms (entities scored/skipped, score percentiles, inference duration) on the `atm.detect` span or via the metrics pipeline.

#### ML-29 [Medium] F-29 — Tracing bootstrap marks itself configured before it succeeds and never flushes

- **Location:** `backend/src/observability/tracing.py:74-85`, `backend/src/observability/tracing.py:125-143`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  global _configured
  if _configured:
      return
  _configured = True
  resource = Resource.create(...)
  provider = TracerProvider(resource=resource)
  ```

- **Impact:** If `Resource.create`, provider construction, or an instrumentor's `instrument()` raises after `_configured = True`, the process can never retry setup and runs untraced with no error. `BatchSpanProcessor` is never `shutdown()`/`force_flush()`ed, so short-lived processes (training, upload script, one-shot jobs) drop buffered spans. The `root.addFilter` fallback (line 142) does not fire for records propagated from child loggers, so trace-id injection silently does nothing when no handler existed at setup time.
- **Fix:** Set `_configured = True` only after successful configuration (or track a separate `_failed` state); register an `atexit`/lifespan `provider.shutdown()`; attach the filter to a handler or wrap `logging.setLogRecordFactory` so propagated records are covered.

#### ML-30 [Medium] F-30 — Auto-instrumentors capture full request URLs with no attribute scrubbing (needs verification)

- **Location:** `backend/src/observability/tracing.py:87-89`
- **Category:** observability / security
- **Severity:** Medium
- **Evidence:**

  ```python
  RedisInstrumentor().instrument()
  Psycopg2Instrumentor().instrument()
  RequestsInstrumentor().instrument()
  ```

- **Impact:** `RequestsInstrumentor` records `http.url` including query strings; if any outbound call carries API keys/tokens or PII in the URL/params (LLM providers, auth callbacks), those land in span attributes exported to Jaeger. No `SpanProcessor`/`AttributeLimits` scrubbing or redaction is configured here. Needs verification against the actual outbound call sites, which are outside this file.
- **Fix:** Add a span processor that redacts/strips sensitive query parameters and known headers, or configure instrumentation to exclude URL query capture; verify with a captured trace.

#### ML-31 [Medium] F-31 — Pub/Sub helper can fail on non-JSON-serialisable payloads and is not atomic

- **Location:** `backend/src/alerts/pubsub.py:43-52`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  message = json.dumps(anomaly_data)
  client.publish(ANOMALY_CHANNEL, message)
  ...
  client.zincrby(ATM_RANK_KEY, 1, atm_id)
  client.expire(ATM_RANK_KEY, ATM_RANK_TTL_SECONDS, nx=True)
  ```

- **Impact:** Any caller passing a `datetime`/`Decimal`/numpy scalar raises `TypeError` inside `json.dumps`, is caught by the broad `except`, and the alert is dropped with only a warning. The score increment and TTL are separate round-trips (see F-09), so the leaderboard can diverge from published events.
- **Fix:** Serialise with `default=str` (or accept only already-encoded payloads), and pipeline `zincrby` + `expire` in one `transaction`/`pipeline`.

#### ML-32 [Medium] F-32 — `a5_detection` treats a genuine 0.0 success rate as missing

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:507-517`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  sr = _as_float(
      _payload_get(r, "transaction_success_rate")
      or _payload_get(r, "success_rate")
      or r.get("success_rate")
  )
  ```

- **Impact:** `0.0` is falsy, so a total outage (`transaction_success_rate = 0`) falls through to the next key and ends up `None`; the A5 explanation loses the strongest evidence of a success-rate drop. The same `or` pattern is used for `response_time_ms` (line 508-512), so a legitimate `0` is also discarded.
- **Fix:** Use explicit `is not None` checks (as the rest of the module does for `_as_float` inputs) instead of truthiness for numeric fields.

#### ML-33 [Medium] F-33 — `a3_detection` treats any FATAL-defined event as an OOM event

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:289-300`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  if src == "TERMINAL_HANDLER" and (
      r.get("event_type") in ("OOM_ERROR", "OutOfMemoryError")
      or r.get("severity") == "FATAL"
  ):
      pod = _payload_get(r, "pod_name") or r.get("component") or "unknown"
  ```

- **Impact:** Any FATAL terminal-handler event (crash, assertion, config error) registers the pod as an "OOM pod"; if heap usage happened to rise, A3 fires with a misleading "JVM memory leak" diagnosis. This dilutes the A3 signal and can page the wrong runbook.
- **Fix:** Require an explicit OOM event/`OutOfMemoryError` in the message or `error_detail`, or key A3 off OOM events only; keep FATAL as a separate signal.

#### ML-34 [Medium] F-34 — A2 requires only one `CASSETTE_EMPTY` while the docstring says two; the test enforces the mismatch

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:196-201`, `backend/src/anomaly_detection/anomaly_detector.py:248-251`
- **Category:** ml-correctness / standards
- **Severity:** Medium
- **Evidence:**

  ```python
  """Fires when hardware reports >=2 CASSETTE_EMPTY events ..."""
  ...
  if st["empty"] >= 1 and (
      st["kafka_oos"] or (st["kafka_dispense_error"] and st["kafka_trtps_zero"])
  ):
  ```

- **Impact:** A single cassette-empty event plus a transient Kafka "Out of Service" is enough to declare cash exhaustion and dispatch a replenishment crew. The test `test_anomaly_detector.py:170-190` asserts this one-event behaviour, so the discrepancy is invisible to CI. Either the threshold regressed or the docstring is stale; the test should pin the intended contract.
- **Fix:** Decide the intended threshold and align code, docstring, and test (restore `>= 2` if the guide requires it).

#### ML-35 [Medium] F-35 — `_temporal_split` yields an empty train mask when timestamps are tied/too close, then `clf.fit` gets an empty set

- **Location:** `backend/src/anomaly_detection/ml/train.py:212-229`, `backend/src/anomaly_detection/ml/train.py:439-441`
- **Category:** ml-correctness / error-handling
- **Severity:** Medium (needs verification on real data)
- **Evidence:**

  ```python
  cutoff = np.quantile(epoch, train_frac)
  train_mask = epoch + WINDOW_SECONDS <= cutoff
  test_mask = epoch >= cutoff
  ...
  X_tr, y_tr = X_all[train_mask], y[train_mask]
  clf.fit(X_tr, y_tr, sample_weight=w_tr)
  ```

- **Impact:** If all windows fall within one 60s span (short generator run, single ATM) the quantile cutoff is near the minimum, `train_mask` is empty, and `clf.fit` raises inside `train()`. There is no guard. The unit test `test_tied_timestamps_do_not_crash` only exercises `_temporal_split`, not the downstream fit.
- **Fix:** If `train_mask.sum() == 0` (or `< n_classes`), fall back to a random stratified split or abort with a clear "not enough temporal data" error before fitting.

#### ML-36 [Medium] F-36 — Upload script has no error handling, timeouts, or deterministic packaging

- **Location:** `backend/src/scripts/upload_sagemaker_model.py:41-54`, `backend/src/scripts/upload_sagemaker_model.py:84-90`
- **Category:** error-handling / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  tar_path = os.path.join(output_dir, "model.tar.gz")
  with tarfile.open(tar_path, "w:gz") as tar:
      tar.add(xgb_model_path, arcname="xgboost-model")
  ```

- **Impact:** `boto3.client("s3")` is created with default timeouts/retries, so a hung S3 call blocks the operator indefinitely. Any download/convert/upload exception produces a raw stack trace with no remediation context, and because `tarfile` records the current mtime, retries produce different bytes for the same model (defeating any hash-based idempotency or change detection).
- **Fix:** Add explicit `Config(connect_timeout, read_timeout, retries)`; wrap each step with a clear error message; set `tarinfo.mtime = 0` (and stable uid/gid/mode) for reproducible archives.

#### ML-37 [Medium] F-37 — Model artifacts live in the source tree and are loaded from a possibly read-only package directory

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:54`, `backend/src/anomaly_detection/ml/train.py:64`, `backend/src/anomaly_detection/ml/artifacts/`
- **Category:** runtime / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  ARTIFACT_DIR = Path(__file__).parent / "artifacts"
  ```

- **Impact:** Inference, S3 download, and training all write into the installed package directory. In a read-only container image (a common production posture) the S3 download path fails silently (caught and logged), and a retrain cannot persist. Committed `.joblib` files also mean the code and model can drift independently, with only the scaler-count guard (F-05) detecting it.
- **Fix:** Use a configurable, writable `MODEL_DIR` (e.g. `/var/lib/laad/models` or `/tmp`) with a version/manifest file; mount it read-write or pre-bake artifacts at build time and disable runtime writes.

#### ML-38 [Low] F-38 — Dead code: `_attribution_for` and `RollingBaseline.compute_baseline_features` are unused in production

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:187-206`, `backend/src/anomaly_detection/ml/ml_detector.py:435-462`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  def compute_baseline_features(self, features: np.ndarray) -> np.ndarray:
      ...
  def _attribution_for(self, anomaly_type: str, rows: list[dict]) -> str | None:
      ...
  ```

- **Impact:** Both are exercised only by tests (`test_ml_detector.py:624-695`, `:794-802`), so the suite gives coverage for code no user path reaches. `_attribution_for`'s entity-resolution logic is therefore not applied anywhere, which may be why ML anomalies can be attributed to `None`.
- **Fix:** Remove the dead code and its tests, or wire `_attribution_for` into the ML/heuristic save path if entity attribution is actually wanted.

#### ML-39 [Low] F-39 — `assert FEATURE_COUNT == len(FEATURE_NAMES)` is tautological

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:84-87`
- **Category:** standards / test-gap
- **Severity:** Low
- **Evidence:**

  ```python
  FEATURE_COUNT = len(FEATURE_NAMES)
  assert FEATURE_COUNT == len(FEATURE_NAMES), (
      f"Expected {len(FEATURE_NAMES)} features, got {FEATURE_COUNT}"
  )
  ```

- **Impact:** The name is derived from the same list, so the assertion can never fail. The module docstring instructs maintainers to keep "the FEATURE_COUNT constant" in sync, but there is no such independent constant; the guard against adding a feature without updating consumers does not exist here (F-05 is the only real guard).
- **Fix:** Delete the tautology, or pin an explicit expected literal (`_EXPECTED_FEATURE_COUNT = 48`) and assert against it so an accidental add/remove is caught.

#### ML-40 [Low] F-40 — Double `_iso` call per entity (`predict` + `score_samples`)

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:691-696`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  is_anomaly = self._iso.predict(features_if)[0] == -1
  if not is_anomaly:
      continue
  if_score = float(self._iso.score_samples(features_if)[0])
  ```

- **Impact:** Two tree traversals per entity per cycle. More importantly, `predict` and `score_samples` can disagree near the contamination threshold, and the code trusts one then reports the other.
- **Fix:** Call `score_samples` once and derive the anomaly flag from the calibrated threshold (see F-11).

#### ML-41 [Low] F-41 — `_query_window` fallback doubles DB work even when the primary window already returned usable rows

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:493-510`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  if len(rows) < 5:
      fallback_start = now - timedelta(seconds=FALLBACK_WINDOW_SECONDS)
      with get_cursor() as cur:
          cur.execute("""SELECT ... WHERE timestamp >= %s ...""", (fallback_start,))
  ```

- **Impact:** On low-traffic periods every cycle issues a second, wider query and throws away the first result. With a 3600s window and no `LIMIT` (F-23) this is repeated DB load for no benefit when the first query was empty for a legitimate reason.
- **Fix:** Fetch the wider window once when the primary is sparse, or cache the result; add an upper bound/LIMIT.

#### ML-42 [Low] F-42 — `window_end` is computed and returned but never used as a filter

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:476-512`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  now = datetime.now(timezone.utc)
  window_end = now
  window_start = now - timedelta(seconds=window_seconds)
  ...
  return rows, window_start, window_end
  ```

- **Impact:** The heuristic A7 ingestion-error query uses `window_start`/`window_end` correctly (`anomaly_detector.py:73-79`), but the row query itself has no upper bound, so future-dated rows are included while the downstream `window_end` implies they were not. This is a latent inconsistency if backfill/clock skew occurs.
- **Fix:** Apply `AND timestamp <= %s` with `window_end` in the row query.

#### ML-43 [Low] F-43 — Duplicate `timedelta` import inside a method; redundant `_loaded` assignment

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:522`, `backend/src/anomaly_detection/ml/ml_detector.py:304`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  def _is_active(self, anomaly_type: str, atm_id: str | None) -> bool:
      from datetime import timedelta
  ```

- **Impact:** `timedelta` is already imported at module scope (line 37), and `_load_models` sets `self._loaded = True` in addition to returning `True` (the caller then assigns it again). Harmless, but it obscures the single source of truth for `_loaded`.
- **Fix:** Remove the local import and the internal `self._loaded = True` assignment.

#### ML-44 [Nit] F-44 — `RollingBaseline` tests use 47-wide vectors while `FEATURE_COUNT` is 48

- **Location:** `backend/tests/unit/test_ml_detector.py:767-802`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

  ```python
  feat = np.zeros(47, dtype=np.float32)
  ...
  base = np.array([100.0] * 47, dtype=np.float32)
  ```

- **Impact:** `RollingBaseline` is feature-count agnostic so the tests pass, but the stale 47 hides the fact that the suite never exercises a real 48-feature vector through the baseline. The same tests would pass if a 47th feature were accidentally added/removed elsewhere.
- **Fix:** Use `FEATURE_COUNT` (imported at line 23) instead of the literal 47.

#### ML-45 [Nit] F-45 — Test suite locks in the permanent-dedupe and zero-subscriber behaviours as correct

- **Location:** `backend/tests/unit/test_anomaly_ml_telemetry_coverage.py:474-500`, `backend/tests/unit/test_pubsub_alerts.py:14-31`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

  ```python
  cur.fetchone.side_effect = [{"1": 1}, None]   # one "already exists" → n == 1
  ...
  mock_client.publish.return_value = 1
  assert result is True
  ```

- **Impact:** These tests encode F-07 (permanent suppression) and F-09 (success regardless of delivery) as desired behaviour, so a future fix would look like a regression. No test asserts that a recurring incident after the dedupe window is stored, or that `publish_anomaly` reports no-subscriber delivery failures.
- **Fix:** Update the tests to assert the intended contract (time-bounded dedupe, subscriber-aware return) when the corresponding fixes land.

---

### FE — Frontend

*Source: [`05-frontend.md`](./05-frontend.md)*

#### FE-01 [Critical] F-01 — Anomaly detail can silently display a different anomaly's analysis

- **Location:** `frontend/src/pages/AnomalyData.jsx:58`
- **Category:** correctness
- **Severity:** Critical
- **Evidence:**

```js
const analysis = analysisRes.data.find(
  (item) => item.Anomaly === anomaly_type
) || analysisRes.data[0];   // falls back to an unrelated anomaly
...
const matchedAnomaly = anomaliesRes.data.find(
  (a) => a.anomaly_type === anomaly_type
);
```

- **Impact:** The route `/data/:anomaly_type` carries only the *type* (A1–A7), not the anomaly `id` or `atm_id` the operator clicked (`AnomalyCard.jsx:66`). When several anomalies share a type (one per ATM), `find` returns the first match and `|| data[0]` returns an entirely different type if no match exists. The page then renders that row's root cause / recommended action / ATM id. An operator can apply the wrong remediation to the wrong ATM — a silent misdiagnosis.
- **Fix:** Make the route carry the record identity (`/data/:id` or `/data/:anomaly_type?atm_id=...`), pass both from `AnomalyCard`, and have `fetchDetailedAnalysis`/`fetchAnomalies` select by `id`/`atm_id`. Remove the `|| analysisRes.data[0]` fallback and render an explicit "no data for this anomaly" state instead.

#### FE-02 [Critical] F-02 — Anomaly list is silently truncated at 200 rows while the UI presents a complete count and pagination

- **Location:** `frontend/src/api/api.js:79` (with `frontend/src/hooks/useAnomalyList.js:164`)
- **Category:** correctness
- **Severity:** Critical
- **Evidence:**

```js
params.append('sort_by', sort_by);
params.append('limit', ANOMALY_LIST_LIMIT);   // 200, hard-coded
...
const totalCount = filtered.length;           // only the fetched 200
const totalPages = Math.ceil(totalCount / ITEMS_PER_PAGE);
```

- **Impact:** `fetchAnomalies` always requests `limit=200`; the backend returns at most 200 rows and the UI never uses `offset` or a server total. The header "N matching anomalies", the page count and the search (client-side only) describe only the first 200 rows. On a busy system an operator can believe there are 200 anomalies / 10 pages when there are thousands, and older anomalies are invisible.
- **Fix:** Either page server-side (`offset` = `(page-1)*20`, show server `total`) or raise/remove the cap and show an explicit "showing first 200 of N" banner using a server total. At minimum, surface truncation in the UI.

---

#### FE-03 [High] F-03 — JWT persisted in `localStorage` (XSS credential theft)

- **Location:** `frontend/src/auth/AuthProvider.jsx:16`, `:55`; `frontend/src/api/api.js:9`
- **Category:** security
- **Severity:** High
- **Evidence:**

```js
const [token, setToken] = useState(() => localStorage.getItem("jwt") || null);
...
if (newToken) localStorage.setItem("jwt", newToken);
...
const token = localStorage.getItem("jwt");
return token ? { Authorization: `Bearer ${token}` } : {};
```

- **Impact:** The backend already sets an `HttpOnly` cookie (`backend/src/auth/auth_router.py:89-98`) as the primary credential. Storing the same JWT in `localStorage` means any XSS or malicious third-party script can read and exfiltrate a long-lived (8h) bearer token. It is redundant with the cookie and strictly increases blast radius.
- **Fix:** Stop persisting the token; rely on the `HttpOnly` cookie (`credentials: "include"`). If the body token must remain for compatibility, keep it in memory only. Add a CSP (see F-30).

#### FE-04 [High] F-04 — Expired/invalid sessions are never handled globally; 401s only surface as strings

- **Location:** `frontend/src/api/api.js:53`
- **Category:** reliability / security
- **Severity:** High
- **Evidence:**

```js
if (res.status === 401) {
  throw new Error("Session expired, please log in again.");
}
```

- **Impact:** Nothing clears the stored token, updates `AuthProvider`, or redirects to `/login`. After the 8h token/cookie expires, the app keeps rendering the authenticated shell while every fetch fails with a toast. Requests that bypass the helper (AdminSettings, Analytics) have no 401 handling at all. Users are stranded until they manually log out.
- **Fix:** Centralise 401 handling in `request()` (and a shared fetch wrapper) to clear auth state and navigate to `/login` with a `from` redirect. Prefer a custom error carrying `status` so callers can distinguish 401/403/404/429.

#### FE-05 [High] F-05 — Failed logout leaves a valid HttpOnly cookie; the user is silently logged back in

- **Location:** `frontend/src/auth/AuthProvider.jsx:60`
- **Category:** security / reliability
- **Severity:** High
- **Evidence:**

```js
const logout = async () => {
  try {
    await fetch(`${API_BASE_URL}/auth/logout`, { method: "POST", credentials: "include", ... });
  } catch {
    // Clear local state even if the server call fails
  }
  localStorage.removeItem("jwt");
  setToken(null);
  setUser(null);
};
```

- **Impact:** `logout` ignores the response status and swallows network errors. The HttpOnly cookie can only be cleared by the server; if `/auth/logout` fails (offline, 5xx, blocked), the cookie survives. On the next mount `/auth/me` authenticates via the cookie and the user is logged back in despite pressing "Log Out" — a security issue on shared machines.
- **Fix:** Check `res.ok`/`res.status`; if the server call fails, tell the user logout did not complete. Optionally add a client-side session marker so a dead `logout` does not silently restore the session.

#### FE-06 [High] F-06 — AdminSettings bypasses the API helper and sends `Authorization: Bearer null`

- **Location:** `frontend/src/pages/AdminSettings.jsx:46` (and `:59, :80, :96, :116, :135, :159, :182, :212`)
- **Category:** correctness / security
- **Severity:** High
- **Evidence:**

```js
const { token: jwt } = useAuth();
...
const res = await fetch("/api/admin/retention", {
  headers: { Authorization: `Bearer ${jwt}` },
});
```

- **Impact:** The app supports cookie-only sessions (`AuthProvider` calls `/auth/me` without an `Authorization` header when no local token exists). In that state `jwt` is `null`, so the header becomes the literal string `Bearer null`. The backend's `get_current_user` treats the header as a present-but-invalid token and does not fall back to the cookie → every admin call returns 401. These direct fetches also have no timeout, no abort and no shared 401 handling.
- **Fix:** Use a shared `request`/`getAuthHeaders()` helper that omits the header when no token exists and relies on `credentials: "include"`. Add timeout + abort support.

#### FE-07 [High] F-07 — Anomaly detail cannot resolve completed anomalies (fetches with `is_active=1`)

- **Location:** `frontend/src/pages/AnomalyData.jsx:55`
- **Category:** correctness
- **Severity:** High
- **Evidence:**

```js
const [analysisRes, anomaliesRes] = await Promise.all([
  fetchDetailedAnalysis(anomaly_type),
  fetchAnomalies(),   // defaults: is_active = 1 (active only), limit 200
]);
```

- **Impact:** Opening an anomaly from the Completed page (`is_active=0`) calls `fetchAnomalies()` with the default `is_active=1`, so `matchedAnomaly` is never found. `dbAnomaly` stays `null`, which means Star/Complete do nothing, correlation id disappears, and DB-only fields (confidence, sources, detection source) silently fall back. The same happens for any anomaly outside the first 200 rows.
- **Fix:** Fetch by identity (`/api/anomalies/{id}` or pass `is_active`/`atm_id`/`offset`), or add a dedicated detail endpoint. Do not rely on a filtered list scan.

#### FE-08 [High] F-08 — Mobile layout is unusable: fixed 240px sidebar plus `ml-60` on a 390px viewport

- **Location:** `frontend/src/layouts/MainLayout.jsx:23`; `frontend/src/components/Sidebar.jsx:43`
- **Category:** a11y / performance (responsive UI)
- **Severity:** High
- **Evidence:**

```jsx
<main className={`flex-1 transition-all duration-200 ${collapsed ? "ml-16" : "ml-60"}`}>
...
<aside className={cn("... fixed left-0 top-0 z-50 ...", collapsed ? "w-16" : "w-60")}>
```

- **Impact:** On a 390px phone the sidebar is 240px and the content is offset another 240px, leaving ~150px (minus 48px padding ≈ 100px) for the page. The default `collapsed=false` means every mobile user lands on a broken layout. `e2e/mobile.spec.cjs` only asserts `body` is visible, so it does not catch this.
- **Fix:** Add a mobile breakpoint: hidden/overlay drawer under `md`, content `ml-0` when the sidebar is an overlay, and only apply `ml-60/ml-16` at `md+`. Alternatively default `collapsed` to true on small viewports.

#### FE-09 [High] F-09 — No error boundary; corrupt sidebar preference crashes the whole app

- **Location:** `frontend/src/layouts/MainLayout.jsx:9`; `frontend/src/main.jsx:8`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const stored = localStorage.getItem("sidebar-collapsed");
return stored ? JSON.parse(stored) : false;
```

```jsx
createRoot(document.getElementById('root')).render(<StrictMode>...)
```

- **Impact:** `JSON.parse` runs during render. Any corrupt value (legacy string, truncated write, user edit) throws and, with no `ErrorBoundary` anywhere in `main.jsx`/`App.jsx`, React unmounts the tree → permanent white screen with no recovery. The same applies to any render-time bug in a page/chart.
- **Fix:** Wrap `App` in an error boundary that renders a recoverable fallback; guard the preference parse (`try/catch`, or store a plain `"1"`/`"0"`). Apply the same guard to RAG storage parsing.

#### FE-10 [High] F-10 — Public Signup page is non-functional in the default deployment

- **Location:** `frontend/src/pages/Signup.jsx:36`; `frontend/src/App.jsx:26`
- **Category:** correctness / security
- **Severity:** High
- **Evidence:**

```js
const res = await fetch("/auth/register", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ username, password }),
});
```

- **Impact:** `/signup` is publicly routable, but `backend/src/auth/auth_router.py` requires an admin session for `/auth/register` unless `ALLOW_OPEN_REGISTRATION=true`, which no compose/terraform config sets. Every self-service signup therefore returns 401/403 and shows "Registration failed". Conversely, enabling open registration exposes unauthenticated account creation without an invite/approval step.
- **Fix:** Decide the product behaviour. If registration is admin-only, remove the public Signup route/links (create users only in Admin Settings). If self-service is intended, set/handle the flag server-side and show the correct error state.

#### FE-11 [High] F-11 — nginx's 60s proxy timeout is shorter than the 90s RAG client timeout

- **Location:** `frontend/nginx.conf:28`; `frontend/src/api/api.js:15`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```nginx
location /api/rag {
    proxy_pass http://backend:8000;
    # no proxy_read_timeout; nginx default is 60s
}
```

```js
const RAG_TIMEOUT_MS = 90000;
```

- **Impact:** Long diagnostic queries that the client is willing to wait 90s for are cut off by nginx at 60s with a 504, producing a generic "Request failed: 504" even though the backend may still complete. This contradicts the deliberate 90s client budget.
- **Fix:** Set `proxy_read_timeout 100s;` and `proxy_send_timeout 100s;` (and `proxy_connect_timeout`) on `/api/rag`, or lower `RAG_TIMEOUT_MS` to match.

#### FE-12 [High] F-12 — Analytics polling has no per-request timeout; one hung request freezes polling forever

- **Location:** `frontend/src/pages/Analytics.jsx:225`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const [realtimeRes, eventsRes, metricsRes, metricsListRes] = await Promise.all([
  fetch(`/api/insights/stats/realtime?hours=${timeRange.value}`, { headers: getAuthHeaders(), signal: controller.signal }),
  ...
]);
```

- **Impact:** These are raw `fetch` calls with no timeout (only a cleanup abort). If any request hangs, `inFlight` remains `true`, so every subsequent 5s tick is skipped and the loading skeletons never resolve — the analytics page stays frozen until a reload. `Promise.all` also means one failing endpoint blocks all four.
- **Fix:** Route these through a shared `request()` with a timeout (or add `AbortSignal.timeout`), and use `Promise.allSettled` so one bad endpoint does not stall the rest.

#### FE-13 [High] F-13 — `/auth/me` has no timeout; a hung auth check leaves a blank app

- **Location:** `frontend/src/auth/AuthProvider.jsx:26`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const res = await fetch(`${API_BASE_URL}/auth/me`, {
  credentials: "include",
  ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
});
```

- **Impact:** `loading` starts `true`, and `ProtectedRoute`/`AdminRoute` return `null` while loading. There is no timeout or abort on this fetch, so if the backend is slow or the connection hangs, the user sees an indefinite blank screen with no way forward.
- **Fix:** Add a short timeout (e.g., 10s) and treat timeout as unauthenticated; render a spinner/fallback rather than `null` while loading.

---

#### FE-14 [Medium] F-14 — RAG history pagination counter is not reset when the tab re-fetches page 1

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:254` and `:407`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
useEffect(() => {
  if (activeTab === "history") {
    queueMicrotask(() => fetchHistory(1));   // does not reset historyPage
  }
}, [activeTab, fetchHistory]);
...
const nextPage = historyPage + 1;
setHistoryPage(nextPage);
fetchHistory(nextPage);
```

- **Impact:** Load pages up to 3, switch to Chat and back to History: `fetchHistory(1)` replaces the list with page 1 but `historyPage` remains 3. "Load More" then requests page 4 (offset 60) and appends it to a page-1 list → duplicated/gapped history.
- **Fix:** `setHistoryPage(1)` inside the `activeTab === "history"` effect (or inside `fetchHistory` when `page === 1`).

#### FE-15 [Medium] F-15 — Chat history is persisted globally in localStorage and survives logout (cross-user leak)

- **Location:** `frontend/src/providers/RAGProvider.jsx:13`
- **Category:** security / privacy
- **Severity:** Medium
- **Evidence:**

```js
const STORAGE_KEYS = { messages: "rag_messages", input: "rag_input", activeTab: "rag_active_tab" };
...
const [messages, setMessagesState] = useState(() => loadFromStorage(STORAGE_KEYS.messages, [INITIAL_MESSAGE]));
```

- **Impact:** Diagnostic answers can contain ATM ids, log excerpts and operational details. They are written to `localStorage` under a global key, and `AuthProvider.logout` does not clear `rag_*`. On a shared workstation the next user sees the previous user's conversation.
- **Fix:** Clear `rag_*` keys on logout, and/or scope the key to the username (`rag_messages:<username>`). Consider keeping diagnostic content in memory only.

#### FE-16 [Medium] F-16 — Analytics poll runs 4 requests every 5s (including static metric list) and has a stale-closure dependency

- **Location:** `frontend/src/pages/Analytics.jsx:288` and `:295`
- **Category:** performance / correctness
- **Severity:** Medium
- **Evidence:**

```js
intervalRef.current = setInterval(() => loadData(true), 5000);
...
}, [timeRange, selectedEventSources, selectedMetricSources, selectedMetrics.length, refreshKey]);
```

- **Impact:** 48 requests/min per open tab, one of which (`/api/insights/metrics/list`) is effectively static and need not be polled. Using `selectedMetrics.length` instead of the array means the effect's closure can hold stale metric contents; the `if (... selectedMetrics.length === 0) setSelectedMetrics(...)` re-seeds default metrics with stale state. This is precisely the kind of dependency the app's own lint setup does not fail on (see F-31).
- **Fix:** Poll only the changing endpoints at a longer interval (e.g., 15–30s), stop when `document.hidden`, fetch the metric list once, and include `selectedMetrics` in the deps (or use a ref/functional update).

#### FE-17 [Medium] F-17 — Changing sort/entity/type/severity/detector does not reset pagination

- **Location:** `frontend/src/hooks/useAnomalyList.js:175`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
const clearFilters = () => { ... setSortBy("score"); setCurrentPage(1); };
...
<AnomalyListFilters onSortChange={list.setSortBy} onEntityChange={list.handleEntityChange} ... />
```

- **Impact:** Only the search handler and `clearFilters` reset `currentPage`. Change a filter while on page 3 and `safePage` clamps the *display* to page 1, but `currentPage` remains 3; when the result set later grows again the list jumps back to page 3 unexpectedly. `AnomalyListPagePageReset.test.jsx` only covers the shrink case, not this stale counter.
- **Fix:** Wrap each filter setter to also `setCurrentPage(1)` (e.g., a single `updateFilter` helper).

#### FE-18 [Medium] F-18 — Severity filter cannot select `LOW`

- **Location:** `frontend/src/components/AnomalyListFilters.jsx:98`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```jsx
<SelectItem value="all">All Severities</SelectItem>
<SelectItem value="CRITICAL">CRITICAL</SelectItem>
<SelectItem value="HIGH">HIGH</SelectItem>
<SelectItem value="MAJOR">MAJOR</SelectItem>
{/* LOW missing */}
```

- **Impact:** The backend accepts `severity=LOW` and anomaly records use `LOW` (`AnomalyCard.jsx:11`, `AnomalyData.jsx:17`), but operators cannot filter to low-severity items from the UI.
- **Fix:** Add `<SelectItem value="LOW">LOW</SelectItem>` (and keep the list driven by one shared severity constant).

#### FE-19 [Medium] F-19 — Analytics filter/remove controls are non-semantic clickable `<div>`s

- **Location:** `frontend/src/pages/Analytics.jsx:478` and `:555`
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<Badge variant={...} className="cursor-pointer text-xs" onClick={() => { ... }}>
...
<Badge variant="secondary" className="text-xs cursor-pointer" onClick={() => setSelectedMetrics(...)}>
```

- **Impact:** `Badge` renders a `<div>`. These controls are not focusable, have no `role`/`aria-pressed`, and cannot be operated by keyboard or screen reader. Source toggles and metric removal are therefore inaccessible.
- **Fix:** Render actual `<button type="button" aria-pressed={...}>` (or pass `asChild` to `Button`) for interactive badges.

#### FE-20 [Medium] F-20 — Collapsed sidebar nav buttons have no accessible name

- **Location:** `frontend/src/components/Sidebar.jsx:81` (and `:110`)
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<item.icon className="w-5 h-5 shrink-0" />
{!collapsed && (<span className="truncate">{item.label}</span>)}
```

- **Impact:** When collapsed, each button contains only an SVG with no text and no `aria-label`; "Log Out" and "Admin Settings" are likewise icon-only. Screen readers announce unnamed buttons.
- **Fix:** Always set `aria-label={item.label}` (and `aria-label="Log out"`, `aria-label="Admin settings"`) on the buttons, independent of the visible text.

#### FE-21 [Medium] F-21 — Global search input has no programmatic label

- **Location:** `frontend/src/components/SearchBar.jsx:22`
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<Input
  type="text"
  placeholder="Search anomalies, ATMs, servers, types, severities..."
  value={query}
  onChange={handleChange}
  className="pl-9 pr-9"
/>
```

- **Impact:** Placeholder-only inputs are not reliably announced as labelled fields and disappear on input. Screen-reader users get no accessible name for the primary search control.
- **Fix:** Add `aria-label="Search anomalies"` or a visually hidden `<label htmlFor>`.

#### FE-22 [Medium] F-22 — Diagnostic chat input is unlabelled and example prompts do not send

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:353` and `:371`
- **Category:** a11y / correctness
- **Severity:** Medium
- **Evidence:**

```jsx
<Button ... onClick={() => setInput(q.text)}> ... </Button>
...
<Input value={input} onChange={(e) => setInput(e.target.value)}
  placeholder="Ask about ATM errors, anomalies, or troubleshooting..." ... />
```

- **Impact:** The message input has no accessible name. Clicking a "Try asking about" example only populates the box without submitting, which reads as a broken action (the user must click Send separately).
- **Fix:** Add an `aria-label` (or `<label className="sr-only">`) to the input; call `submitQuery(q.text)` from the example buttons (or clearly label them as "fill input").

#### FE-23 [Medium] F-23 — Two competing theme systems; stored theme is ignored and `lib/theme.ts` is dead code

- **Location:** `frontend/src/providers/ThemeProvider.jsx:6`; `frontend/src/lib/theme.ts:16`
- **Category:** standards / correctness
- **Severity:** Medium
- **Evidence:**

```js
const [theme, setThemeState] = useState(() => {
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
});
```

```ts
export function initializeTheme(): "light" | "dark" { const stored = getStoredTheme(); ... }
```

- **Impact:** `initializeTheme`/`setStoredTheme`/`getStoredTheme`/`getSystemTheme` are never imported by the app. `ThemeProvider` never reads the `theme` localStorage key and exposes no setter, so a stored preference (written by tests or a future UI) is ignored, and there is no way to toggle the theme. The two mechanisms can disagree.
- **Fix:** Use `lib/theme.ts` from `ThemeProvider` (initialize from stored/system, persist on change) and expose `setTheme`; delete whichever layer is not kept.

#### FE-24 [Medium] F-24 — API errors lose HTTP status; all 404s are reported with a RAG-specific message

- **Location:** `frontend/src/api/api.js:49`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
if (!res.ok) {
  if (res.status === 404) {
    throw new Error("No relevant logs found. Try rephrasing your query.");
  }
  ...
  throw new Error(`Request failed: ${res.status}`);
}
```

- **Impact:** A 404 from `/api/anomalies`, `/api/analysis/detailed`, `/api/admin/...`, etc. is reported as a RAG query problem. All callers receive an `Error` with no `status` field, so UI cannot distinguish "not found" from "unauthorized"/"server error", and response bodies (`detail`) are discarded.
- **Fix:** Attach `status`/`body` to a custom error class, use endpoint-appropriate messages, and let callers map them.

#### FE-25 [Medium] F-25 — RAG query cannot be cancelled; state updates after navigation

- **Location:** `frontend/src/providers/RAGProvider.jsx:86` (`queryRAG` has no signal)
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const response = await queryRAG(queryText, null, 10, true);
...
persistMessages((prev) => [...prev, assistantMsg]);
...
} finally {
  loadingRef.current = false;
  setLoading(false);
}
```

- **Impact:** `queryRAG` (90s timeout) accepts no `AbortSignal`, and the provider's unmount cleanup only resets `loadingRef`. If the user navigates away or logs out mid-query, the response still calls `setLoading`/`persistMessages`, and the answer is written to the global localStorage store after the session ended.
- **Fix:** Thread an `AbortSignal` through `queryRAG`/`request`, abort on unmount, and ignore the result if aborted.

#### FE-26 [Medium] F-26 — Anomaly detail couples the two fetches with `Promise.all` and never cancels on unmount

- **Location:** `frontend/src/pages/AnomalyData.jsx:53`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const [analysisRes, anomaliesRes] = await Promise.all([
  fetchDetailedAnalysis(anomaly_type),
  fetchAnomalies(),
]);
...
} finally {
  setLoaded(true);   // runs after unmount too
}
```

- **Impact:** If either request fails, both results are discarded, so a successfully loaded analysis is hidden because the unrelated anomaly list failed. There is no `cancelled`/abort guard, so `setData`/`setLoaded` can run after the component unmounts (e.g., fast back navigation).
- **Fix:** Use `Promise.allSettled` to render whichever half succeeded, and add an `AbortController`/`cancelled` flag in the effect cleanup.

#### FE-27 [Medium] F-27 — AdminSettings loads and mutations have no cancellation/timeout; hung requests disable the UI

- **Location:** `frontend/src/pages/AdminSettings.jsx:91` (and all direct `fetch` calls)
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const loadIngestionErrors = async (page) => {
  setIngestionLoading(true);
  try {
    const res = await fetch(`/api/admin/ingestion-errors?...`, { headers: ... });
    ...
  } finally {
    setIngestionLoading(false);
  }
};
```

- **Impact:** `loadIngestionErrors` has no abort/cancelled guard (the mount effect has one, this handler does not) and no timeout. "Refresh"/"Load page" can update state after unmount; a hung request leaves the button/spinner disabled indefinitely. Mutations have the same issue.
- **Fix:** Use a shared request helper with timeout and an `AbortController` tied to unmount; guard `setState` after unmount.

#### FE-28 [Medium] F-28 — Login reports every failure as "invalid credentials" and does not redirect signed-in users away

- **Location:** `frontend/src/pages/Login.jsx:41`
- **Category:** correctness / UX
- **Severity:** Medium
- **Evidence:**

```js
if (!res.ok) { throw new Error("Invalid credentials"); }
...
} catch {
  toast.error("Login failed. Please check your credentials.");
}
```

- **Impact:** Network outages, 429 rate limiting (backend has a login limiter) and 5xx are all shown as "check your credentials", sending users to re-enter a password that may be correct. Also, an already-authenticated user visiting `/login` still sees the form.
- **Fix:** Branch on `res.status` (401 vs 429 vs other) and network errors with distinct messages. Redirect authenticated users to `/dashboard`.

#### FE-29 [Medium] F-29 — Docker build context has no `.dockerignore`; host `node_modules` overwrite the container install

- **Location:** `frontend/Dockerfile:17`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```dockerfile
COPY package.json package-lock.json ./
RUN npm ci
COPY . ./
RUN npm run build
```

- **Impact:** Compose builds with `context: ./frontend` (`docker-compose.yml:349`), but only the repo-root `.dockerignore` exists, which is not applied to this context. `COPY . ./` copies the host `node_modules` (macOS binaries), `dist`, `coverage`, `.DS_Store` and `test-results` over the Linux `npm ci` result. This can break native/optional deps, bloats the image and leaks local artifacts into the image.
- **Fix:** Add `frontend/.dockerignore` (`node_modules`, `dist`, `coverage`, `test-results`, `playwright-report`, `.DS_Store`, `.env*`).

#### FE-30 [Medium] F-30 — nginx serves the SPA with no security headers

- **Location:** `frontend/nginx.conf:12`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```nginx
server {
    listen 80;
    server_name localhost;
    root /usr/share/nginx/html;
    # no add_header Content-Security-Policy / X-Frame-Options / HSTS
}
```

- **Impact:** No CSP (important given the localStorage token in F-03), no `X-Frame-Options`/`frame-ancestors` (clickjacking), no `X-Content-Type-Options`, no HSTS. Combined with the external Google Fonts `@import`, adding a CSP later is harder.
- **Fix:** Add `Content-Security-Policy` (self + fonts host), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Strict-Transport-Security` at the TLS layer.

#### FE-31 [Medium] F-31 — ESLint skips TypeScript-ish files and hides unused uppercase imports

- **Location:** `frontend/eslint.config.js:10`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

```js
files: ['**/*.{js,jsx}'],
...
rules: { 'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]' }] },
```

- **Impact:** `src/lib/utils.ts` and `src/lib/theme.ts` are never linted (no TS parser/config). `varsIgnorePattern: '^[A-Z_]'` suppresses unused-variable errors for PascalCase/underscore names, which is exactly how unused component imports and constants are usually written (e.g., unused Radix imports), so dead imports slip through. `react-hooks/exhaustive-deps` is a warning, and `npm run lint` succeeds with warnings — the Analytics stale dep (F-16) is not caught.
- **Fix:** Add `typescript-eslint` for `.ts/.tsx`, drop the broad ignore pattern (or scope it narrowly), and run lint with `--max-warnings=0`.

#### FE-32 [Medium] F-32 — Coverage has no thresholds, so the suite can regress silently

- **Location:** `frontend/vitest.config.js:31`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

```js
coverage: {
  provider: "v8",
  reporter: ["text", "text-summary", "lcov"],
  include: ["src/**"],
  exclude: ["src/test/**", "src/main.jsx"],
}
```

- **Impact:** No `thresholds` block. A PR can drop coverage (or add an entirely untested page) and still pass CI. The high reported coverage also includes branch-heavy "coverage" tests that miss the real failure modes listed below (F-34–F-37).
- **Fix:** Add `thresholds` (statements/branches/functions/lines) and exclude config/assets from the report. Treat coverage as a floor, not a goal.

---

#### FE-33 [Low] F-33 — RAG localStorage shape is trusted; a valid-JSON non-array crashes the Diagnostic page

- **Location:** `frontend/src/providers/RAGProvider.jsx:20`
- **Category:** reliability
- **Severity:** Low
- **Evidence:**

```js
function loadFromStorage(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch { return fallback; }
}
```

- **Impact:** A stored value like `{}` or `"x"` is valid JSON and is returned as `messages`. Later `next.slice(...)` (persistMessages) or `messages.map(...)` (DiagnosticAssistant) throws. Only malformed JSON is handled.
- **Fix:** Validate shape (`Array.isArray`, object checks) per key and fall back when invalid.

#### FE-34 [Low] F-34 — `fetchEntities` contract test asserts the wrong response shape

- **Location:** `frontend/src/test/api/api.test.js:68`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
global.fetch = vi.fn().mockResolvedValue({
  ok: true,
  json: () => Promise.resolve([{ id: "ATM-001" }]),
});
...
expect(result).toEqual([{ id: "ATM-001" }]);
```

- **Impact:** The real endpoint returns `{ entities: [...] }` (`backend/src/analytics/analytics_router.py:502`), and `useAnomalyList` reads `data.entities`. The test passes only because it mocks an array, giving false confidence in the contract.
- **Fix:** Mock `{ entities: [...] }` and assert the unwrapped list.

#### FE-35 [Low] F-35 — "Redirects root to /dashboard" test renders Dashboard directly, not the router

- **Location:** `frontend/src/test/components/App.test.jsx:35`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
const { default: Dashboard } = await import("../../pages/Dashboard");
render(<MemoryRouter initialEntries={["/dashboard"]}><Dashboard /></MemoryRouter>);
```

- **Impact:** The test never mounts `App`, so the `/` → `/dashboard` `<Navigate>` and the ProtectedRoute gate are untested. It would pass even if the redirect were removed.
- **Fix:** Render `<App />` at `/` with a mocked `/auth/me` and assert the dashboard heading.

#### FE-36 [Low] F-36 — Auth routing test only asserts a fetch call, not the redirect

- **Location:** `frontend/src/test/components/AppRoutes.test.jsx:55`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
await waitFor(() => {
  expect(global.fetch).toHaveBeenCalledWith(
    expect.stringContaining("/auth/me"),
    expect.anything()
  );
}, { timeout: 5000 });
```

- **Impact:** The test named "redirects root to dashboard for authenticated user" would pass if `ProtectedRoute` rendered nothing or the dashboard failed. It does not assert the final URL or rendered content.
- **Fix:** Assert `window.location.pathname === "/dashboard"` and that the dashboard heading is visible.

#### FE-37 [Low] F-37 — Missing tests for the highest-risk paths

- **Location:** `frontend/src/test/pages/AnomalyDataCoverage.test.jsx:734`, `frontend/src/test/pages/Signup.test.jsx:1`, `frontend/src/test/auth/AuthProviderActions.test.jsx:81`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The suite never exercises: a detail page opened for a completed anomaly (`is_active=0`), a type with no exact analysis match (the `data[0]` fallback), signup receiving 401/403 from the admin-only `/auth/register`, a failed `/auth/logout` leaving the cookie, AdminSettings with `jwt === null`, or the mobile layout width. The "coverage" files test branches but not these failure modes.
- **Impact:** Exactly the bugs in F-01, F-05, F-06, F-07, F-08, F-10 have no regression protection.
- **Fix:** Add the six named cases; assert observable outcomes (redirect, rendered ATM id, no-op disabled buttons, error text), not just "fetch was called".

#### FE-38 [Low] F-38 — Dead API exports and a dead date helper

- **Location:** `frontend/src/api/api.js:126`, `:154`, `:164`; `frontend/src/lib/utils.ts:46`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```js
export const fetchMetrics = (...) => request(...);
export const submitRAGFeedback = (...) => request(...);
export const getRAGStats = () => request("/api/rag/stats");
export function formatUKDate(...) { ... }
```

- **Impact:** None of these are imported by application code (only by tests, if at all). Dead code increases API surface and maintenance cost.
- **Fix:** Delete unused exports (or wire them up if the features are intended).

#### FE-39 [Low] F-39 — `console.error` left in production paths

- **Location:** `frontend/src/hooks/useAnomalyList.js:78`; `frontend/src/pages/AnomalyData.jsx:35,46,73`; `frontend/src/pages/Analytics.jsx:276`; `frontend/src/pages/AdminSettings.jsx:53,68,87,105`; `frontend/src/pages/DiagnosticAssistant.jsx:244`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```js
} catch (err) {
  setFetchError(true);
  console.error("Failed to fetch anomalies.", err);
}
```

- **Impact:** Console noise in production, and error objects can include response details; no structured/correlated logging. Also inconsistent error UX (some paths toast, some only log).
- **Fix:** Route errors through a small logger/toast helper, or gate verbose logging behind `import.meta.env.DEV`.

#### FE-40 [Low] F-40 — Google Fonts loaded at runtime from a third-party origin

- **Location:** `frontend/src/index.css:1`
- **Category:** performance / security
- **Severity:** Low
- **Evidence:**

```css
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');
```

- **Impact:** First paint depends on a third-party request (privacy leak of client IP/Referer, render delay, failures in air-gapped/regulatory environments), and it complicates any CSP.
- **Fix:** Self-host the two fonts (or use system fonts) and remove the external `@import`.

#### FE-41 [Low] F-41 — `navigate(-1)` can exit the app or loop on deep links

- **Location:** `frontend/src/components/BackButton.jsx:9`
- **Category:** correctness / UX
- **Severity:** Low
- **Evidence:**

```jsx
<button onClick={() => navigate(-1)} ...>
```

- **Impact:** If `/data/A1` is opened directly (bookmark, refresh), history may have no in-app previous entry, so Back leaves the SPA or does nothing. There is no fallback destination.
- **Fix:** `navigate(-1)` only when `window.history.state?.idx > 0`, else `navigate("/dashboard")`.

#### FE-42 [Low] F-42 — ProtectedRoute/AdminRoute render `null` while loading and drop the intended destination

- **Location:** `frontend/src/components/ProtectedRoute.jsx:16`; `frontend/src/components/AdminRoute.jsx:16`; `frontend/src/components/ProtectedRoute.jsx:17`
- **Category:** a11y / UX
- **Severity:** Low
- **Evidence:**

```jsx
if (loading) return null;
if (!user) return <Navigate to="/login" />;
```

- **Impact:** Blank white screen during the auth check (worse with F-13), and `Navigate` to `/login` does not carry the attempted path, so users always land on `/dashboard` after login instead of where they were going.
- **Fix:** Render a loading skeleton/spinner; pass `state={{ from: location.pathname }}` and honour it after login.

#### FE-43 [Low] F-43 — Query params are double-encoded

- **Location:** `frontend/src/api/api.js:89`
- **Category:** correctness
- **Severity:** Low
- **Evidence:**

```js
if (detection_source) {
  params.append('detection_source', encodeURIComponent(detection_source));
}
```

- **Impact:** `URLSearchParams.append` already percent-encodes; wrapping values in `encodeURIComponent` double-encodes any value containing spaces/specials (e.g., a future free-text `atm_id`), so the backend receives a literal `%20`.
- **Fix:** Append raw values; let `URLSearchParams` encode.

#### FE-44 [Low] F-44 — Deselecting all event sources sends an empty `sources=` and shows all data

- **Location:** `frontend/src/pages/Analytics.jsx:228`
- **Category:** correctness
- **Severity:** Low
- **Evidence:**

```js
fetch(`/api/insights/events?hours=${timeRange.value}&bucket_minutes=${timeRange.bucket}&sources=${selectedEventSources.join(",")}`, ...)
```

- **Impact:** When the user toggles every source off, `sources=` is sent. The backend treats an empty `sources` as "no filter" and returns all sources, while the chart has zero datasets — confusing and inconsistent with the visible filter state.
- **Fix:** Prevent deselecting the last source, or send an explicit "none" sentinel / short-circuit to an empty chart.

#### FE-45 [Low] F-45 — RAGProvider cannot abort an in-flight query and writes after unmount

- **Location:** `frontend/src/providers/RAGProvider.jsx:123`
- **Category:** reliability
- **Severity:** Low
- **Evidence:**

```js
useEffect(() => {
  return () => {
    loadingRef.current = false;
  };
}, []);
```

- **Impact:** Cleanup does not abort the `queryRAG` promise nor prevent its `setLoading`/`persistMessages` calls, so navigating away contaminates the persisted history (overlaps F-25).
- **Fix:** Use the same abort mechanism as F-25 and skip state writes when unmounted.

#### FE-46 [Low] F-46 — Sidebar never marks `/data/:type` or `/admin/settings` consistently

- **Location:** `frontend/src/components/Sidebar.jsx:67`
- **Category:** correctness / UX
- **Severity:** Low
- **Evidence:**

```js
const isActive = location.pathname === item.path;
```

- **Impact:** Exact-match means the Dashboard nav item is not highlighted on `/data/A1` (reached from the dashboard) and nested/detail routes have no active state. Broadens the "where am I" problem.
- **Fix:** Use `location.pathname === item.path || location.pathname.startsWith(item.path + "/")` (with care for `/`).

#### FE-47 [Low] F-47 — AdminSettings form labels are not associated with inputs

- **Location:** `frontend/src/pages/AdminSettings.jsx:304`
- **Category:** a11y
- **Severity:** Low
- **Evidence:**

```jsx
<Label>Username</Label>
<Input value={cUsername} onChange={(e) => setCUsername(e.target.value)} />
```

- **Impact:** The "Create New User" fields (username, password, confirm, role) have no `htmlFor`/`id`, so clicking labels does not focus inputs and screen readers may not name them.
- **Fix:** Add `htmlFor`/`id` pairs (or wrap the input inside the `Label`).

#### FE-48 [Low] F-48 — RAG/diagnostic history uses array index as a fallback key

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:403`; `:159`
- **Category:** standards (React key)
- **Severity:** Low
- **Evidence:**

```jsx
{history.map((query, i) => (<HistoryItem key={query.id || i} query={query} />))}
...
{sources.map((src, i) => (<div key={i} ...>))}
```

- **Impact:** If the backend omits `id`, appended pages use positional keys; combined with the F-14 pagination bug, items can be reused with stale expanded state. Source list is static, so lower risk there.
- **Fix:** Require/derive a stable key (e.g., `query.query_id`), or use a composite of timestamp + text.

---

#### FE-49 [Nit] F-49 — Password minimum length differs between Signup and backend

- **Location:** `frontend/src/pages/Signup.jsx:18`
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

```js
const passwordValid = password.length >= 8;
```

- **Impact:** Backend `/auth/register` enforces `len(password) >= 6`; the frontend is stricter, so a 6–7 char password is rejected client-side but would be accepted if the API were called directly. Only confusing, not a vulnerability.
- **Fix:** Align both to one constant (>8 recommended).

#### FE-50 [Nit] F-50 — Many installed Radix/UI dependencies are never imported

- **Location:** `frontend/package.json:16`
- **Category:** standards / performance
- **Severity:** Nit
- **Evidence:**

```json
"@radix-ui/react-avatar", "@radix-ui/react-dialog", "@radix-ui/react-dropdown-menu",
"@radix-ui/react-label", "@radix-ui/react-scroll-area", "@radix-ui/react-separator",
"@radix-ui/react-switch", "@radix-ui/react-tabs", "@radix-ui/react-tooltip", "motion"
```

- **Impact:** None of these are imported by `src` (verified). They are dead dependency surface (audit/upgrade noise), though tree-shaking keeps them out of the bundle if truly unused.
- **Fix:** Remove unused packages; add only when a component needs them.

#### FE-51 [Nit] F-51 — `selectedMetricSources` is state with no setter

- **Location:** `frontend/src/pages/Analytics.jsx:182`
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

```js
const [selectedMetricSources] = useState(METRIC_SOURCES);
```

- **Impact:** Reading it creates an unnecessary dependency and signals a filter that cannot actually be changed. No user-visible bug today.
- **Fix:** Use a module constant, or add the intended setter/UI.

---

## Notes / Verification

- **XSS via RAG/markdown: not found.** `react-markdown` v10 without `rehype-raw` escapes embedded HTML and sanitises unsafe URL protocols; source/critique text is rendered as JSX text. No `dangerouslySetInnerHTML` exists in `src` (confirmed by search). The risk here is credential exposure (F-03), not HTML injection.
- **Admin authorization is enforced server-side.** `AdminRoute` is a client-only convenience gate, but every `/api/admin/*` route uses `Depends(require_admin)` (`backend/src/admin/admin_router.py`), so a bypassed UI gate does not grant admin data. Not reported as a standalone vulnerability.
- **CSRF:** cookie auth uses `SameSite=Lax`, which blocks cross-site state-changing requests; no CSRF token is used. Considered acceptable for this app, noted as defense-in-depth only (see F-30).
- **`backend/src/analysis/analysis.py:477-488`** confirms the `Title`/`Severity`/`Recommended_Action` field names used by `AnomalyData` are correct; the defect is record selection (F-01/F-07), not field naming.
- The Dockerfile's `node:26-alpine` base could not be flagged as wrong without registry verification and was left out.

- **Not executed:** the test suite and build (read-only audit). The mobile-width finding (F-08) is derived arithmetically from the fixed classes, not measured in a browser. F-01/F-02/F-07 are silent data-correctness issues with no console signal and need functional tests.

---

### INF — Security / Infra / CI / Config

*Source: [`06-security-infra-ci.md`](./06-security-infra-ci.md)*

#### INF-01 [Critical] F-01 — Backend image copies Python 3.14 site-packages into a Python 3.15 image

- **Location:** `backend/Dockerfile:30` (base images at `:4`, `:19`)
- **Category:** container
- **Severity:** Critical
- **Evidence:**

  ```dockerfile
  FROM python:3.15-slim AS builder          # :4
  FROM python:3.15-slim                      # :19
  ...
  COPY --from=builder /usr/local/lib/python3.14/site-packages /usr/local/lib/python3.14/site-packages
  ```

- **Impact:** Neither the builder nor runtime stage has a `python3.14` site-packages directory (both are 3.15). `docker build` fails with `COPY failed: ... not found`, or, if the path is silently tolerated, every runtime import fails. This breaks the single image that API, consumer, generator, MCP server and the ECS deploy all build from.
- **Fix:** Change both paths on `:30` to `python3.15` (or derive the path from `python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])'`). Add a build-time `RUN python -c "import fastapi, uvicorn"` smoke check.

#### INF-02 [Critical] F-02 — "Read-only" CI IAM role grants secret exfiltration and privilege escalation

- **Location:** `terraform/modules/iam/main.tf:188-283` (notably `:197-199`, `:244`, `:259`)
- **Category:** terraform
- **Severity:** Critical
- **Evidence:**

  ```hcl
  data "aws_iam_policy_document" "github_actions_terraform_readonly" {
    statement {
      actions = [ ...
        "ec2:ModifyInstanceAttribute", "ec2:StartInstances", "ec2:StopInstances",
        "iam:PutRolePolicy",
        "secretsmanager:GetSecretValue",   # :259
      ]
      resources = ["*"]                    # :275
  ```

- **Impact:** Any workflow running on `main` (including a compromised dependency, a poisoned `workflow_run`/`pull_request_target`, or a malicious merge) can read **every** secret in the account (RDS master, JWT, API keys) and use `iam:PutRolePolicy` to attach an admin policy to any role — full account takeover. `ec2:Start/Stop/ModifyInstanceAttribute` also allows instance tampering. This is not read-only at all.
- **Fix:** Split into a true read-only policy (`*:Describe*/Get*` only, scoped to `laad-*` ARNs) and a separate apply policy assumed only by the `apply` job. Remove `secretsmanager:GetSecretValue`, `iam:PutRolePolicy`, and EC2 mutating verbs from the CI role. Scope resources to the project ARN prefix rather than `*`.

#### INF-03 [Critical] F-03 — Terraform auto-applies on merge even when a plan step failed

- **Location:** `.github/workflows/terraform.yml:87-91` and `:190-191` (gate at `:163`)
- **Category:** ci-cd
- **Severity:** Critical
- **Evidence:**

  ```yaml
  - name: Terraform Plan
    run: terraform plan -no-color
    continue-on-error: true        # :91
  ...
  apply:
    if: vars.AWS_DEPLOY_ENABLED == 'true' && github.ref == 'refs/heads/main' ...
    - run: terraform apply -auto-approve -no-color   # :191
  ```

- **Impact:** `continue-on-error: true` makes the `plan` job succeed even when `terraform plan` errors (provider/auth/syntax failure). Because `apply` only `needs: plan` (job success), a broken or unexpected plan still runs `apply -auto-approve` against production on every main push, with no manual gate. Infrastructure can be destroyed without a human seeing a plan.
- **Fix:** Remove `continue-on-error` from the plan step (surface it in the PR comment instead), and gate `apply` on `needs.plan.result == 'success'` plus a protected GitHub `environment: production` with required reviewers. Pass the saved plan file (`-out`) from plan to apply.

#### INF-04 [High] F-04 — RDS master secret is written by two modules with conflicting DB identity

- **Location:** `terraform/modules/secrets/main.tf:30-40` vs `terraform/modules/rds/main.tf:25-34`
- **Category:** terraform
- **Severity:** High
- **Evidence:**

  ```hcl
  # secrets module -> laad/db/master
  username = "atm_user"      # :33
  dbname   = "atm_platform"  # :37
  # rds module -> same secret "laad/db/master"
  username = "laad_admin"    # :28
  db_name  = "laad_db"       # :32
  ```

- **Impact:** Two `aws_secretsmanager_secret_version` resources target the same secret, so one arbitrarily overwrites the other on each apply; the app may receive `atm_user/atm_platform` while RDS was created with `laad_admin/laad_db` (or vice-versa). Authentication will fail intermittently after apply. ECS uses `POSTGRES_USER=laad_admin` (`ecs/main.tf:179`) and `POSTGRES_DB=var.rds_db_name`, so the `secrets` module values are wrong.
- **Fix:** Own the secret version in exactly one module (RDS, since it knows the generated password) and delete the duplicate `aws_secretsmanager_secret_version` + `random_password` from `secrets/main.tf`. Align `username`/`dbname` everywhere on `laad_admin`/`laad_db`.

#### INF-05 [High] F-05 — All CloudWatch alarms publish to an SNS topic with no subscribers

- **Location:** `terraform/modules/monitoring/main.tf:10-18` (alarms at `:47`, `:74`, `:101`)
- **Category:** load
- **Severity:** High
- **Evidence:**

  ```hcl
  resource "aws_sns_topic" "budget_alerts" { name = "laad-budget-alerts" ... }
  resource "aws_cloudwatch_metric_alarm" "rds_cpu_credit" {
    alarm_actions = [aws_sns_topic.budget_alerts.arn]   # :57
  ```

- **Impact:** No `aws_sns_topic_subscription` exists anywhere in `terraform/` (verified by grep). RDS credit exhaustion, SageMaker latency and "API service down" alarms fire into a topic nobody receives. Production outages are silent.
- **Fix:** Add an `aws_sns_topic_subscription` (email/Slack/PagerDuty webhook) and add alarms for ALB 5xx/`UnHealthyHostCount`, ECS running-task-count < desired, and Kafka disk/CPU. Subscribe at least one endpoint per environment.

#### INF-06 [High] F-06 — Kafka runs PLAINTEXT on a public subnet with a public IP

- **Location:** `terraform/modules/kafka/main.tf:86-93`, `terraform/modules/kafka/user-data.sh:118-133`
- **Category:** terraform
- **Severity:** High
- **Evidence:**

  ```hcl
  subnet_id                   = var.public_subnet_id   # :89
  associate_public_ip_address = true                    # :91
  ...
  listeners=PLAINTEXT://0.0.0.0:9092,CONTROLLER://0.0.0.0:9093
  listener.security.protocol.map=PLAINTEXT:PLAINTEXT    # user-data.sh:122-124
  ```

- **Impact:** Broker traffic (including all ATM events/metrics) is unencrypted and the host has a public IP/EIP. The only control is the Kafka security group; a single SG rule regression exposes the whole stream to the internet. KRaft controller (9093) is also bound on `0.0.0.0`.
- **Fix:** Move the instance into a private subnet (or remove `associate_public_ip_address`/EIP), bind the controller listener to `127.0.0.1:9093`, and enable TLS/SASL (`SSL://` or `SASL_SSL://`) for the client listener. Keep a NAT/EIP only if outbound downloads require it.

#### INF-07 [High] F-07 — ALB is public HTTP-only with no access logs, WAF, or deletion protection

- **Location:** `terraform/modules/ecs/main.tf:430-489`; SG ingress `terraform/modules/vpc/main.tf:229-238`
- **Category:** terraform
- **Severity:** High
- **Evidence:**

  ```hcl
  resource "aws_lb" "main" {
    internal                   = false          # :432
    enable_deletion_protection = false          # :436
  }
  resource "aws_lb_listener" "main" {
    port     = 80
    protocol = "HTTP"                           # :476-477
  ```

- **Impact:** The ALB accepts `0.0.0.0/0:80` (VPC SG) and serves HTTP. Any client can bypass CloudFront and hit the API directly in cleartext; there are no access logs to detect abuse and no WAF. `enable_deletion_protection = false` means a bad apply/CLI can delete the prod entry point.
- **Fix:** Add an HTTPS:443 listener with an ACM cert, make port 80 redirect to 443, restrict the ALB SG to the CloudFront managed prefix list (or a shared secret header), enable ALB access logs to S3 and `enable_deletion_protection = true`, and attach WAF.

#### INF-08 [High] F-08 — ChromaDB is persisted on ephemeral Fargate storage

- **Location:** `terraform/modules/ecs/main.tf:378-419` (service `:584-601`)
- **Category:** terraform
- **Severity:** High
- **Evidence:**

  ```hcl
  environment = [
    { name = "IS_PERSISTENT", value = "TRUE" },
    { name = "PERSIST_DIRECTORY", value = "/chroma/chroma-data" },
  ]
  ```

- **Impact:** No `volumes`/EFS mount is configured (verified: no `efs` in any `.tf` source). Fargate task storage is ephemeral, so every task replacement/redeploy wipes the vector store. The RAG assistant loses all embedded knowledge and retrieval silently degrades. Same applies to Redis state used for dedup/JWT blacklist.
- **Fix:** Provision an EFS file system + access point in the private subnets, mount it into the Chroma (and Redis if persistence is required) task definition via `volume { efs_volume_configuration { ... } }`, and set `PERSIST_DIRECTORY` to the mount point.

#### INF-09 [High] F-09 — Makefile test targets swallow failures with `-` prefixes

- **Location:** `Makefile:114`, `Makefile:126-129`
- **Category:** config
- **Severity:** High
- **Evidence:**

  ```make
  test: test-backend test-frontend test-e2e
  ...
  -docker compose run --rm --build pytest      # :126 leading '-' ignores exit code
  -docker compose stop postgres_test backend pytest redis 2>/dev/null; true
  ```

- **Impact:** `make test` reports success even when `pytest` fails, because the leading `-` tells make to ignore the non-zero exit. CI/local gating on `make test` is therefore meaningless. (`test-backend` also depends on the custom stop/remove steps succeeding.)
- **Fix:** Remove the `-` from the `docker compose run ... pytest` line; capture `$?` if cleanup must still run (`... || rc=$?; cleanup; exit $rc`). Make `test` depend on each target without swallowing errors.

#### INF-10 [High] F-10 — Production CORS is hardcoded to localhost

- **Location:** `terraform/main.tf:90`
- **Category:** config
- **Severity:** High
- **Evidence:**

  ```hcl
  module "ecs" {
    ...
    cors_origins = "http://localhost:5173"   # :90
  ```

- **Impact:** The deployed API only allows `http://localhost:5173` as a browser origin. The real frontend is served from `*.cloudfront.net`, so cross-origin API calls are rejected in production and the UI cannot authenticate/load data.
- **Fix:** Pass the CloudFront domain (or a variable `cors_origins`) into the module, e.g. derive from `module.frontend.cloudfront_domain_name` after inverting the dependency, or make it a root variable defaulting to the real domain.

#### INF-11 [High] F-11 — CI deletes the Terraform state lock unconditionally before plan/apply

- **Location:** `.github/workflows/terraform.yml:83-86`, `:186-188`
- **Category:** ci-cd
- **Severity:** High
- **Evidence:**

  ```yaml
  - name: Clean stale S3 state lock
    run: |
      aws s3 rm s3://laad-terraform-state-ahmedikram/laad/terraform.tfstate.tflock || true
  ```

- **Impact:** Every plan and apply deletes the lock before touching state, defeating the locking created by `use_lockfile = true`. Two overlapping runs (e.g. a push and a manual dispatch) can both plan/apply concurrently and corrupt state. It also masks a genuinely held lock.
- **Fix:** Remove both steps. If stale locks are a real problem, add a guarded, manual `workflow_dispatch` job that inspects the lock and requires explicit approval before deleting.

#### INF-12 [High] F-12 — Compose ships insecure defaults and exposes every datastore on all interfaces

- **Location:** `docker-compose.yml:8`, `:194`, `:10`, `:45`, `:74`, `:82`, `:108`, `:187`, `:255`
- **Category:** container
- **Severity:** High
- **Evidence:**

  ```yaml
  POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-your_password_here}      # :8
  JWT_SECRET_KEY=${JWT_SECRET_KEY:-dev-only-secret-change-in-production}  # :194
  ports: ["5434:5432"]    # :10  (also 9092, 8001, 6379, 11435, 8002, 8000)
  ```

- **Impact:** With no `.env`, the stack boots with a known DB password and a known JWT signing key, and binds Postgres/Kafka/Chroma/Redis/Ollama/MCP to `0.0.0.0`. Anyone on the same network can read/write the DB or mint JWTs. The JWT fallback also defeats the backend's "secret required" guard in dev.
- **Fix:** Remove insecure fallbacks (fail fast when unset), bind published ports to `127.0.0.1:` only, and put datastores on an `internal: true` network. Add `REDIS_PASSWORD`/`requirepass` and Chroma token auth.

#### INF-13 [High] F-13 — Redis has no authentication and is published to the host

- **Location:** `docker-compose.yml:78-84`
- **Category:** container
- **Severity:** High
- **Evidence:**

  ```yaml
  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
    volumes: [redis_data:/data]
  ```

- **Impact:** Redis holds the JWT blacklist, dedup state and rate-limit counters (see ECS task def which sets `--requirepass`). In compose it runs with no password on `0.0.0.0:6379`, so a network peer can flush the blacklist (invalidating logout/revocation), tamper with dedup, or wipe state.
- **Fix:** Add `command: ["redis-server","--requirepass","${REDIS_PASSWORD}"]`, bind `127.0.0.1:6379:6379`, and pass `REDIS_PASSWORD` to every client service.

#### INF-14 [High] F-14 — GitHub Actions are pinned to mutable tags, not commit SHAs

- **Location:** `.github/workflows/*.yml` (e.g. `ci.yml:26,27,54,70,79,97,170`; `cd.yml:83,90,93`; `terraform.yml:49,55,118`)
- **Category:** ci-cd
- **Severity:** High
- **Evidence:**

  ```yaml
  - uses: actions/checkout@v7
  - uses: aquasecurity/trivy-action@v0.36.0
  - uses: bridgecrewio/checkov-action@v12
  - uses: codecov/codecov-action@v7
  ```

- **Impact:** Third-party tags are mutable; a compromised action repo can move `v0.36.0`/`v12` to malicious code that runs with the CI token (and, in deploy jobs, AWS OIDC credentials). Only CodeQL is SHA-pinned (`codeql.yml:39,42,51`).
- **Fix:** Pin every `uses:` to a full 40-char commit SHA with the version in a trailing comment, and let Dependabot (already configured) bump the SHAs. Add `permissions:` least-privilege to each third-party step's job.

#### INF-15 [High] F-15 — Backend dependencies are unpinned (`>=`) with no lockfile

- **Location:** `backend/requirements.txt:1-49`
- **Category:** config
- **Severity:** High
- **Evidence:**

  ```text
  fastapi>=0.165.0
  uvicorn>=0.54.0
  langchain>=1.5.2
  chromadb>=1.5.9
  ragas>=0.4.4
  ```

- **Impact:** Every Docker build and CI run resolves the newest releases, so builds are non-reproducible and can break without any repo change; it also widens the supply-chain surface (a hijacked new release is pulled automatically). The same unpinned set feeds the Trivy/pip-audit gate.
- **Fix:** Commit a constraints/lock file (`pip-compile`/`uv lock`) and install with `-c constraints.txt` or `--require-hashes`. Keep the `>=` file as the human-edited source and generate a pinned lock in CI.

#### INF-16 [High] F-16 — RAG eval workflow executes PR code with live LLM secrets

- **Location:** `.github/workflows/eval-gate.yml:44-61`
- **Category:** ci-cd
- **Severity:** High
- **Evidence:**

  ```yaml
  - name: Start eval services
    if: env.WANDB_API_KEY != '' || env.OPENROUTER_API_KEY != ''
    env:
      WANDB_API_KEY: ${{ secrets.WANDB_API_KEY }}
      OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}
    run: docker compose --profile test up -d ...
  - name: Run RAG eval ...
    run: make eval-ragas FLAGS="--ci"
  ```

- **Impact:** On `pull_request`, a same-repo branch's code is executed with real provider keys in the environment. A malicious or careless PR can read `WANDB_API_KEY`/`OPENROUTER_API_KEY` from the container env and exfiltrate them. Fork PRs don't get secrets, but any collaborator branch does.
- **Fix:** Don't expose provider secrets to PR-triggered runs. Run the gate only on `push` to main (and `workflow_dispatch`), or use GitHub `environment` protection + a separate key with minimal spend and restrict `eval-gate` to `pull_request_target`-free, trusted branches.

#### INF-17 [High] F-17 — ECS runs one task per service with no autoscaling or rollback

- **Location:** `terraform/modules/ecs/main.tf:495-601`
- **Category:** load
- **Severity:** High
- **Evidence:**

  ```hcl
  resource "aws_ecs_service" "api" {
    desired_count = 1          # :499
    launch_type   = "FARGATE"
  }
  # consumer :527, generator :546, redis :565, chromadb :588 — all desired_count = 1
  ```

- **Impact:** No horizontal scaling and no `deployment_circuit_breaker`/`deployment_minimum_healthy_percent`. A single AZ/task failure takes the API down, a bad deploy has no automatic rollback, and there is no autoscaling on CPU/request count — the platform cannot absorb load above one task.
- **Fix:** Set `desired_count >= 2` for stateless services, add `appautoscaling_target` + CPU/ALB-request-count policies, set `deployment_circuit_breaker { enable = true, rollback = true }`, and add `deployment_minimum_healthy_percent = 50/maximum = 200`.

#### INF-18 [Medium] F-18 — Terraform plan/apply jobs override `permissions` and lose `contents: read`

- **Location:** `.github/workflows/terraform.yml:41-43`, `:165-166`
- **Category:** ci-cd
- **Severity:** Medium
- **Evidence:**

  ```yaml
  plan:
    permissions:
      id-token: write
      pull-requests: write   # no contents: read
  apply:
    permissions:
      id-token: write        # no contents: read
  ```

- **Impact:** A job-level `permissions:` block replaces the top-level block; unspecified scopes become `none`. `actions/checkout` needs `contents: read`, so these jobs fail at checkout (needs verification against the GitHub Actions runner behaviour, but this is the documented semantics).
- **Fix:** Add `contents: read` to both jobs' `permissions:`.

#### INF-19 [Medium] F-19 — Checkov is soft-fail everywhere while comments claim it is enforced

- **Location:** `.github/workflows/ci.yml:79-84`; `.pre-commit-config.yaml:31-38`; `terraform/.checkov.yml:14-92`
- **Category:** ci-cd
- **Severity:** Medium
- **Evidence:**

  ```yaml
  - uses: bridgecrewio/checkov-action@v12
    with:
      directory: terraform/
      soft_fail: true          # ci.yml:84
  ```

  Pre-commit note (`:32`) says "CI enforces via soft_fail: false in ci.yml" — it does not.
- **Impact:** The IaC security gate can never fail the build; the only backstop is `test_checkov_compliance.py`, which itself asserts the large skip list in `.checkov.yml`. New misconfigurations that aren't in the snapshot can slip through, and the comment actively misleads reviewers.
- **Fix:** Set `soft_fail: false` for the CI checkov step (keep soft-fail only in pre-commit), and correct the comment. Reduce the skip list to genuinely dev-only exceptions.

#### INF-20 [Medium] F-20 — Environment defaults to "production" but prod controls are suppressed as "dev"

- **Location:** `terraform/variables.tf:9-13`; `terraform/.checkov.yml:59-83`; RDS/ECS comments
- **Category:** terraform
- **Severity:** Medium
- **Evidence:**

  ```hcl
  variable "environment" { default = "production" }   # variables.tf:12
  # .checkov.yml
  #   ── RDS: dev t4g.micro, no deletion protection / multi-AZ / perf insights ──
  #   ── ECS: CloudWatch log groups, ALB, task definitions (dev) ──
  ```

- **Impact:** Real deployments use `environment = "production"`, yet encryption/KMS, ALB logging, RDS multi-AZ/deletion protection, IAM wildcard and VPC flow-log checks are all suppressed with "dev" justifications. Security posture is production-shaped but dev-grade. (Note: RDS `deletion_protection = true` *is* set, contradicting `.checkov.yml`/module comments.)
- **Fix:** Drive checkov/rules off `var.environment` (separate skip sets), or set the demo default to `"dev"` clearly. Correct the RDS comments that claim deletion protection is absent.

#### INF-21 [Medium] F-21 — RDS has one-day backups, single-AZ and no performance/monitoring

- **Location:** `terraform/modules/rds/main.tf:78-115`
- **Category:** load
- **Severity:** Medium
- **Evidence:**

  ```hcl
  instance_class          = "db.t4g.micro"   # :84
  backup_retention_period = 1                # :106
  # no multi_az, no performance_insights, no monitoring_interval, no iam_database_auth
  ```

- **Impact:** A single-AZ micro instance with 1-day retention is the sole datastore. AZ failure causes downtime, a bad migration has only 24 h recovery, and there is no performance/OS monitoring to diagnose saturation.
- **Fix:** Set `multi_az = true`, `backup_retention_period >= 7`, `performance_insights_enabled = true`, `monitoring_interval = 60`, and add a read replica or at least a cross-region snapshot copy for production.

#### INF-22 [Medium] F-22 — Kafka is a single broker with replication factor 1

- **Location:** `terraform/modules/kafka/user-data.sh:128-132`; `docker-compose.yml:34-39`
- **Category:** load
- **Severity:** Medium
- **Evidence:**

  ```properties
  num.partitions=3
  default.replication.factor=1
  offsets.topic.replication.factor=1
  transaction.state.log.replication.factor=1
  ```

- **Impact:** A single EC2 broker (or single container) holds all topics with no replica. Instance/task loss loses unflushed events and every partition; there is no failover. Auto topic creation is also on in compose (`KAFKA_AUTO_CREATE_TOPICS_ENABLE: "true"`).
- **Fix:** For production, run ≥3 brokers across AZs with `default.replication.factor=3` and `min.insync.replicas=2`; disable auto topic creation and create topics explicitly. Treat the single-node compose setup as dev-only.

#### INF-23 [Medium] F-23 — ECS images use mutable `:latest` tags

- **Location:** `terraform/modules/ecs/main.tf:154` (and `:227`, `:297`, `:344`, `:389`)
- **Category:** container
- **Severity:** Medium
- **Evidence:**

  ```hcl
  image = "${var.ecr_repository_url}:api-latest"      # :154
  image = "${var.ecr_repository_url}:consumer-latest" # :227
  image = "chromadb/chroma:latest"                    # :389
  ```

- **Impact:** ECR is mutable (`ecr/main.tf:8`) and CD overwrites `:api-latest`; the task definition therefore has no immutable provenance and a redeploy can silently run different code than the reviewed commit. `chromadb/chroma:latest` is unversioned upstream.
- **Fix:** Deploy by git SHA/digest (`${repo}:${github.sha}` or `@sha256:`), make ECR `IMMUTABLE`, and pin Chroma to a version tag.

#### INF-24 [Medium] F-24 — Secrets module commits PLACEHOLDER values and a hardcoded RDS endpoint

- **Location:** `terraform/modules/secrets/main.tf:57`, `:61`, `:101-102`, `:132`, `:168`
- **Category:** secrets
- **Severity:** Medium
- **Evidence:**

  ```hcl
  host     = "laad-mlflow-postgres.cz6ckmy2u089.eu-west-2.rds.amazonaws.com"  # :57
  password = "PLACEHOLDER_UPDATE_VIA_CLI"                                     # :61
  OLLAMA_API_KEY     = "PLACEHOLDER_UPDATE_VIA_CLI"                           # :101
  MLFLOW_TRACKING_URI = "http://laad-mlflow-postgres...:5000"                 # :132
  ```

- **Impact:** Terraform writes placeholder secret versions that the app may consume before the manual CLI rotation, causing auth failures; the hardcoded, environment-specific RDS hostname drifts from the actual `aws_db_instance` endpoint. (No real secret leaks, but operationally unsafe.)
- **Fix:** Wire the endpoint from `module.rds.rds_endpoint`, and create placeholders only when an upstream value exists (or mark them clearly and fail fast at boot). Update via a one-time, documented rotation job, not manual CLI.

#### INF-25 [Medium] F-25 — No per-service `.dockerignore`; 778 MB backend build context

- **Location:** `.dockerignore` (root only), `backend/Dockerfile:36`; `docker-compose.yml:140` (`build: ./backend`)
- **Category:** container
- **Severity:** Medium
- **Evidence:**

  ```dockerfile
  COPY . ./backend/    # backend/Dockerfile:36 — copies entire context
  ```

  `du -sh backend` → 778 MB; no `backend/.dockerignore` exists.
- **Impact:** The root `.dockerignore` is not used when the build context is `./backend`, so the image (and build cache / CD pipeline) pulls in `__pycache__`, `.pytest_cache`, tests, and ML artifacts. Slow builds, larger images, and risk of copying local-only files into the image.
- **Fix:** Add `backend/.dockerignore` (and `frontend/.dockerignore`) excluding `__pycache__`, `.pytest_cache`, `tests`, `*.pkl`, artifacts, `.env*`, and `node_modules`; copy only `requirements.txt` then `src/`, `kafka/`, `generator/`.

#### INF-26 [Medium] F-26 — Frontend/MLflow images are unpinned, run as root, and lack HEALTHCHECK

- **Location:** `frontend/Dockerfile:8,21,30`; `mlflow/Dockerfile:2,8`
- **Category:** container
- **Severity:** Medium
- **Evidence:**

  ```dockerfile
  FROM node:26-alpine AS builder
  FROM nginx:alpine
  EXPOSE 80                # no USER, no HEALTHCHECK
  ...
  FROM ghcr.io/mlflow/mlflow:v3.18.0   # no USER, no HEALTHCHECK
  ```

- **Impact:** `nginx:alpine`/`node:26-alpine` track moving tags; the nginx master process runs as root (container escape blast radius); neither image defines a HEALTHCHECK, so orchestration can't detect a hung server. (Backend correctly uses `USER appuser`.)
- **Fix:** Pin base images by digest, add `USER nginx` (with the standard unprivileged nginx image) and a `HEALTHCHECK` for both; run MLflow as a non-root user with a `/health` check.

#### INF-27 [Medium] F-27 — nginx has no security headers, proxy timeouts, or gzip

- **Location:** `frontend/nginx.conf:12-89`
- **Category:** config
- **Severity:** Medium
- **Evidence:**

  ```nginx
  server {
      listen 80;
      server_name localhost;
      # no add_header HSTS/CSP/X-Frame-Options/X-Content-Type-Options
      location /api/rag { proxy_pass http://backend:8000; ... }  # no proxy_read_timeout
  }
  ```

- **Impact:** No HSTS/CSP/`X-Content-Type-Options`/`X-Frame-Options` → clickjacking/MIME-sniffing exposure. Default `proxy_read_timeout 60s` will 504 the agentic RAG requests (multi-step LLM calls routinely exceed 60 s). No gzip. Access logs go to files, not stdout, so `docker logs` shows nothing.
- **Fix:** Add `add_header` security headers, `gzip on`, `proxy_read_timeout 180s` (and `proxy_send_timeout`) on API locations, and symlink logs to `/dev/stdout`/`/dev/stderr` (or use `access_log /dev/stdout`).

#### INF-28 [Medium] F-28 — Backend/MCP services depend on DB only, racing Redis/Chroma/Kafka

- **Location:** `docker-compose.yml:233-237`, `:276-282`
- **Category:** load
- **Severity:** Medium
- **Evidence:**

  ```yaml
  backend:
    depends_on:
      postgres: { condition: service_healthy }
      otel-collector: { condition: service_started }
  ```

- **Impact:** `backend` starts before Redis/Chroma (used for cache/vector retrieval) and `kafka-consumer` starts before the backend health is meaningful. Redis and Chroma have no healthchecks at all, so even adding `depends_on` wouldn't help. Startup produces connection-refused errors and retry storms.
- **Fix:** Add healthchecks to redis/chromadb/jaeger, then `depends_on` them with `condition: service_healthy` for backend/mcp/consumer.

#### INF-29 [Medium] F-29 — MCP server is published on the host with no authentication

- **Location:** `docker-compose.yml:249-255`
- **Category:** container
- **Severity:** Medium
- **Evidence:**

  ```yaml
  mcp-server:
    build: ./backend
    command: python -m backend.src.mcp.server --transport http
    ports: ["8002:8001"]
  ```

- **Impact:** The MCP tool server (vector/structured/knowledge queries over the DB and Chroma) is reachable from the host network without auth. Anyone on the LAN can query internal data or invoke tools.
- **Fix:** Bind `127.0.0.1:8002:8001` for dev and add auth (bearer token) or keep it internal-only (no host port) in production.

#### INF-30 [Medium] F-30 — Production deploy has no environment approval gate

- **Location:** `.github/workflows/cd.yml:68-74`, `:176-182`
- **Category:** ci-cd
- **Severity:** Medium
- **Evidence:**

  ```yaml
  deploy-backend:
    if: vars.AWS_DEPLOY_ENABLED == 'true' && needs.should-deploy.outputs.deploy == 'true'
    permissions: { id-token: write, contents: read }
    # no `environment: production`
  ```

- **Impact:** Any push to main (or manual dispatch) that passes change detection deploys straight to ECS/S3 with no human approval or protected-environment gate; there is no rollback step beyond `--force-new-deployment`.
- **Fix:** Add `environment: production` (with required reviewers) to both deploy jobs and a rollback/`aws ecs wait` circuit-breaker step.

#### INF-31 [Medium] F-31 — Terraform `required_version` allows versions that do not support `use_lockfile`

- **Location:** `terraform/providers.tf:4`; `terraform/backend.tf:5-11`
- **Category:** terraform
- **Severity:** Medium
- **Evidence:**

  ```hcl
  required_version = "~> 1.0"        # providers.tf:4
  backend "s3" {
    use_lockfile = true              # backend.tf:9 — requires Terraform >= 1.10
  }
  ```

- **Impact:** `~> 1.0` admits 1.0–1.x, but `use_lockfile` only exists in ≥1.10. A developer on an older binary passes version validation then errors at backend init. CI pins 1.15.6, so only local users are affected.
- **Fix:** Set `required_version = ">= 1.10"` (ideally `~> 1.15`) and document it.

#### INF-32 [Medium] F-32 — `postgres_test` has no healthcheck and the test runner sleeps a fixed 3 s

- **Location:** `docker-compose.yml:358-370`; `:376-387`
- **Category:** config
- **Severity:** Medium
- **Evidence:**

  ```yaml
  postgres_test:
    image: postgres:16-alpine
    # no healthcheck
  pytest:
    command: sh -c "sleep 3 && python -c '... init_db(force=True)' && python -m pytest ..."
  ```

- **Impact:** On a slow machine the DB is not ready after 3 s; `init_db` fails and the whole test run aborts or flakes. `depends_on: service_started` does not wait for readiness.
- **Fix:** Add the same `pg_isready` healthcheck used by `postgres` and depend on `condition: service_healthy`; drop the `sleep`.

#### INF-33 [Medium] F-33 — No coverage threshold and no strict pytest markers

- **Location:** `.coveragerc:1-17`; `pytest.ini:1-26`
- **Category:** config
- **Severity:** Medium
- **Evidence:**

  ```ini
  # .coveragerc — no fail_under
  [report]
  exclude_lines = ...
  # pytest.ini — markers declared, but no addopts/--strict-markers/testpaths
  ```

- **Impact:** Coverage can drop to any level without failing CI; typo'd markers (e.g. `-m "not chromaa"`) are silently accepted. Tests can also be collected from unintended paths.
- **Fix:** Add `fail_under = <current floor>` under `[report]`, and `addopts = --strict-markers` + `testpaths = backend/tests` to `pytest.ini`.

#### INF-34 [Medium] F-34 — CloudFront has no logging or WAF

- **Location:** `terraform/modules/frontend/main.tf:106-225`
- **Category:** terraform
- **Severity:** Medium
- **Evidence:**

  ```hcl
  resource "aws_cloudfront_distribution" "main" {
    enabled = true
    # no logging_config, no web_acl_id
  ```

- **Impact:** All edge traffic (including auth attempts and API calls proxied to the ALB) is unlogged at the CDN and unprotected by WAF. Combined with the open ALB, there is little detection/rate-limiting at the edge.
- **Fix:** Add `logging_config` to an S3 log bucket and `web_acl_id` pointing to an AWS WAF web ACL with managed rule groups and rate-based rules.

#### INF-35 [Medium] F-35 — CI installs audit/scanner tooling unpinned

- **Location:** `.github/workflows/ci.yml:67`, `.github/workflows/terraform.yml:77`
- **Category:** ci-cd
- **Severity:** Medium
- **Evidence:**

  ```yaml
  run: pip install pip-audit && pip-audit ...
  # terraform.yml
  run: pip install -q checkov
  ```

- **Impact:** `pip-audit` and `checkov` are resolved fresh on every run, so a breaking or malicious release changes the security verdict without a repo change; the gate is not reproducible.
- **Fix:** Pin versions (`pip install pip-audit==<ver> checkov==<ver>`) or install from a locked requirements file, and let Dependabot bump them.

#### INF-36 [Low] F-36 — `.env.example` contains AWS's canonical example access keys

- **Location:** `.env.example:120-121`
- **Category:** secrets
- **Severity:** Low
- **Evidence:**

  ```text
  AWS_ACCESS_KEY_ID=AKIAIOSFREDACTED
  AWS_SECRET_ACCESS_KEY=REDACTED
  ```

- **Impact:** These are AWS's publicly documented *example* values (not real credentials), but they trip secret scanners (gitleaks/Trivy) and train contributors to paste real keys into `.env`. No active exposure.
- **Fix:** Replace with empty placeholders and a comment, e.g. `AWS_ACCESS_KEY_ID= # prefer IAM roles / OIDC`.

#### INF-37 [Low] F-37 — A Terraform plan binary sits in the repo working tree

- **Location:** `terraform/tfplan` (91 KB, untracked, ignored by `.gitignore:36`)
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```text
  -rw-r--r-- 91,765 terraform/tfplan   # git ls-files: not tracked
  ```

- **Impact:** Plan files embed full resource attributes (including secret references and sometimes values). It is correctly untracked, but its presence risks an accidental `git add -f`/archive leak.
- **Fix:** Delete it locally and add a pre-commit `check-added-large-files`/path guard for `terraform/tfplan*`; consider `*.tfplan` in `.gitignore`.

#### INF-38 [Low] F-38 — `.gitignore` has gaps for env variants, plans, keys and mlruns

- **Location:** `.gitignore:17`, `:33-36`, `:62`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```gitignore
  .env                 # does not cover .env.local / .env.production
  terraform/tfplan     # does not cover *.tfplan anywhere else
  mlruns/1/            # only experiment 1; mlruns/0 or others not ignored
  # no *.pem, *.key, secrets/
  ```

- **Impact:** A `.env.local`, a `terraform/prod.tfplan`, or an MLflow run under `mlruns/0/` would be committed. `.DS_Store` is covered (`:23`) and currently untracked.
- **Fix:** Add `.env.*` (with `!.env.example`), `*.tfplan`, `*.pem`, `*.key`, `secrets/`, and `mlruns/` (whole dir).

#### INF-39 [Low] F-39 — `MLFLOW_TRACKING_URI` points at the profile-gated `mlflow` service

- **Location:** `docker-compose.yml:156`, `:195`, `:326-329`
- **Category:** config
- **Severity:** Low
- **Evidence:**

  ```yaml
  # backend / kafka-consumer
  MLFLOW_TRACKING_URI=http://mlflow:5000
  # mlflow is only in profiles: [ml]
  ```

- **Impact:** In the default `docker compose up`, `mlflow` is not started, so backend/consumer calls to `http://mlflow:5000` fail (logging/model-tracking errors). Only `make all` starts the `ml` profile.
- **Fix:** Either add `mlflow` to the default profile, or make the URI configurable and treat MLflow as optional (disable tracking when unset).

#### INF-40 [Low] F-40 — Root `package.json` is dead configuration

- **Location:** `package.json:1-23`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```json
  "main": "index.js",
  "scripts": {},
  "devDependencies": {},
  ```

- **Impact:** There is no `index.js` and no scripts; the root manifest is unused, yet Dependabot/scanning may treat it as a real Node project (and it is not in Dependabot's npm directories).
- **Fix:** Delete it or turn it into a real workspace root; otherwise remove `main`/`directories` to avoid confusion.

#### INF-41 [Low] F-41 — Compose has a single implicit network — no service segmentation

- **Location:** `docker-compose.yml` (no `networks:` key; verified)
- **Category:** container
- **Severity:** Low
- **Evidence:**

  ```yaml
  # no top-level networks block -> all services share the default bridge
  ```

- **Impact:** The `frontend`, `otel-collector`, `mcp-server` and `backend` share a network with Postgres/Kafka/Redis/Chroma, so any compromised public-facing container can reach every datastore directly.
- **Fix:** Define `frontend`, `app` and `data` networks; attach only the services that need each, with `internal: true` on the data network.

#### INF-42 [Low] F-42 — `ALLOWED_HOSTS`/CORS trust wildcards spanning all AWS hosts

- **Location:** `terraform/modules/ecs/variables.tf:134`, `:141-145`
- **Category:** config
- **Severity:** Low
- **Evidence:**

  ```hcl
  default = "*.cloudfront.net,*.elb.amazonaws.com,localhost,127.0.0.1"
  ```

- **Impact:** TrustedHost accepts any `*.elb.amazonaws.com`/`*.cloudfront.net`, which are shared AWS domains. Combined with the public ALB this widens host-header attack surface (mitigated by auth, but unnecessary).
- **Fix:** Use the exact distribution domain and ALB DNS name (pass them as inputs after the dependency inversion), not wildcards.

#### INF-43 [Low] F-43 — No `timeout-minutes` on most CI jobs

- **Location:** `.github/workflows/ci.yml`, `cd.yml`, `terraform.yml` (0 occurrences; only `codeql.yml:25` and `eval-gate.yml:31` set it)
- **Category:** ci-cd
- **Severity:** Low
- **Evidence:**

  ```yaml
  jobs:
    backend:
      runs-on: ubuntu-latest   # no timeout-minutes
  ```

- **Impact:** A hung test, `terraform plan`, or `aws ecs wait` consumes the default 360-minute limit and burns runner minutes.
- **Fix:** Add `timeout-minutes: 20-30` per job.

#### INF-44 [Nit] F-44 — Dependabot does not cover `terraform/bootstrap` or the root npm manifest

- **Location:** `.github/dependabot.yml:125-141`
- **Category:** ci-cd
- **Severity:** Nit
- **Evidence:**

  ```yaml
  - package-ecosystem: "terraform"
    directory: "/terraform"   # bootstrap/ and tests/ not covered
  ```

- **Impact:** The bootstrap module pins AWS provider `~> 5.0` (`bootstrap/main.tf:9`) and will silently drift from the root `~> 6.68`.
- **Fix:** Add a second `terraform` entry for `/terraform/bootstrap` (and root `npm` if the root `package.json` stays).

#### INF-45 [Nit] F-45 — Terraform provider versions drift across directories

- **Location:** `terraform/.terraform.lock.hcl:5` (6.74.0), `terraform/bootstrap/.terraform.lock.hcl` (5.100.0), `terraform/tests/modules/*/.terraform.lock.hcl` (6.51.0)
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

  ```text
  root lock:      aws 6.74.0
  bootstrap lock: aws 5.100.0
  module test locks: aws 6.51.0
  ```

- **Impact:** Tests validate against a different provider minor than production; a behavior change in 6.5x–6.74 is not exercised. Bootstrap on v5 vs root v6 is a separate major.
- **Fix:** Regenerate the nested lockfiles with the same provider version (or document that bootstrap is intentionally isolated), and run module tests with the root constraint.

#### INF-46 [Nit] F-46 — Pre-commit checkov rev is stale and its comment contradicts CI

- **Location:** `.pre-commit-config.yaml:31-38`
- **Category:** ci-cd
- **Severity:** Nit
- **Evidence:**

  ```yaml
  # NOTE: soft-fail in pre-commit; CI enforces via soft_fail: false in ci.yml
  - repo: https://github.com/bridgecrewio/checkov
    rev: 3.3.0
  ```

  `ci.yml:84` actually sets `soft_fail: true`, and `terraform/.checkov.yml:7` notes checkov 3.3.0 ignores inline skips.
- **Impact:** Maintainers believe CI is the hard gate when both layers are soft; the pinned 3.3.0 also diverges from the version CI installs.
- **Fix:** Align the rev with CI and fix the comment (or make CI hard-fail, see F-19).

#### INF-47 [Nit] F-47 — No `.dockerignore` entry for `.env` / secrets and no secret scanning pre-commit hook

- **Location:** `.dockerignore:1-14`; `.pre-commit-config.yaml:6-38`
- **Category:** secrets
- **Severity:** Nit
- **Evidence:**

  ```text
  # .dockerignore lists .git, *.md, docs, node_modules, data, .DS_Store — not .env*
  # pre-commit has detect-private-key but no gitleaks/detect-secrets scan
  ```

- **Impact:** If a future build uses the repo root as context, `.env` would be baked into the image. `detect-private-key` only catches PEM-shaped keys, not API tokens.
- **Fix:** Add `.env*`, `*.pem`, `*.key` to `.dockerignore`, and add a `gitleaks` pre-commit hook (plus a CI job).

#### INF-48 [Nit] F-48 — Compose bind-mounts mask the built image code

- **Location:** `docker-compose.yml:181-182`, `:245-247`, `:290-291`, `:323-324`
- **Category:** config
- **Severity:** Nit
- **Evidence:**

  ```yaml
  volumes:
    - ./backend:/app/backend
  ```

- **Impact:** The container runs host source, not the built image, so "it works in compose" doesn't validate the image and file-ownership differences (UID 1000 vs host) can bite.
- **Fix:** Keep bind mounts in a `docker-compose.override.yml` for dev only; run the plain image in any environment intended to resemble production.

---

## 7. Fix-tracking checklist

Tick items as they land. IDs are stable for commit messages and PR titles (`fix(API-01): ...`).

### API — Backend API & Data Layer

- [x] **API-01** `Critical` — Default admin account is seeded with password "admin"
- [x] **API-02** `Critical` — Known default JWT secret passes the length check
- [x] **API-03** `High` — Retention configuration is reset to 7 days on every startup
- [x] **API-04** `High` — `/analysis/detailed` loads and ranks the entire anomalies table per request
- [x] **API-05** `High` — Connection pool sizing × 4 uvicorn workers oversubscribes PostgreSQL
- [x] **API-06** `High` — Login rate limit uses the proxy IP in production
- [x] **API-07** `High` — Redis outage adds up to 2 seconds to every authenticated request
- [x] **API-08** `High` — All-time analytics (`hours=0`) builds an unbounded bucket list
- [x] **API-09** `Medium` — Group-by representative row ignores the active filters
- [x] **API-10** `Medium` — MAJOR severity is omitted from the group severity ranking
- [x] **API-11** `Medium` — `PATCH /resolve` is a toggle, not an idempotent resolve
- [x] **API-12** `Medium` — Anomalies list `limit` has no upper bound
- [x] **API-13** `Medium` — Admin ingestion-errors pagination is unvalidated
- [x] **API-14** `Medium` — Analytics handlers return HTTP 200 with an error object
- [x] **API-15** `Medium` — Realtime stats skips the DB fallback when Redis has partial data
- [x] **API-16** `Medium` — Realtime stats uses blocking `KEYS` and N+1 Redis calls
- [x] **API-17** `Medium` — `/analysis/metrics` summary ignores the requested filters
- [x] **API-18** `Medium` — `from_date` / `to_date` are unvalidated strings
- [x] **API-19** `Medium` — Deleted users keep valid tokens on non-admin routes
- [x] **API-20** `Medium` — Password length is unbounded; bcrypt silently truncates at 72 bytes
- [x] **API-21** `Medium` — Anomaly dedup constraint is ineffective for `atm_id IS NULL`
- [x] **API-22** `Medium` — Migrations are never applied automatically
- [x] **API-23** `Medium` — `init_db` runs DDL and seeding concurrently in every worker
- [x] **API-24** `Medium` — Missing indexes for timestamp-range analytics
- [x] **API-25** `Medium` — Redis client singleton is not thread-safe (already fixed: threading.Lock double-checked init, redis_client.py:34,95)
- [x] **API-26** `Medium` — `get_conn` does not retry pool creation and has no connect timeout
- [x] **API-27** `Medium` — A7 detail builder reads keys the detector no longer emits
- [x] **API-28** `Medium` — `build_detailed_table` assumes explanation JSON is an object
- [x] **API-29** `Medium` — `run_wipe` leaves active anomalies behind
- [x] **API-30** `Medium` — Anomaly markers disappear for buckets with no events/metrics
- [x] **API-31** `Medium` — Global `feedback_rating` is last-writer-wins; false-positive counts go stale
- [x] **API-32** `Medium` — Secure cookie defaults to false; production only logs a warning (already fixed: _resolve_cookie_secure fail-closed in prod, auth_router.py:86-95)
- [x] **API-33** `Medium` — No rate limiting on expensive authenticated endpoints
- [x] **API-34** `Medium` — `/health/ready` is not exempt from TrustedHost validation
- [x] **API-35** `Medium` — Cleanup/wipe triggers can overlap with the hourly scheduler
- [x] **API-36** `Low` — A1 analysis keys do not match the detector state
- [x] **API-37** `Low` — Timeseries cutoff uses a naive datetime
- [x] **API-38** `Low` — Logout returns 500 on Redis errors and on tokens without `exp` (already fixed: logout degrades gracefully, auth_router.py:253-272,556-583)
- [x] **API-39** `Low` — JWT decode does not require `exp` or `sub` (already fixed: decode requires exp/sub/role, auth_router.py:359-364)
- [x] **API-40** `Low` — Counter increments are non-atomic
- [x] **API-41** `Low` — HyperLogLog unique-ATM tracking is dead; `unique_atms` ignores it
- [x] **API-42** `Low` — Large commented-out blocks and stale design notes in analysis
- [x] **API-43** `Low` — Repeated row-dict construction in `build_detailed_table`
- [x] **API-44** `Low` — Inconsistent severity ordering (HIGH vs MAJOR)
- [x] **API-45** `Low` — CORS/ALLOWED_HOSTS env parsing has no trim or wildcard guard
- [x] **API-46** `Low` — `release_conn` can leak a broken connection
- [x] **API-47** `Low` — `clear_ingestion_errors` deletes the whole table in one statement
- [x] **API-48** `Low` — Cleanup docstring claims VACUUM but the code skips it
- [x] **API-49** `Low` — Retention-seed test asserts only the INSERT text
- [x] **API-50** `Low` — No test that production seeding does not create default credentials
- [x] **API-51** `Low` — Resolve endpoint is tested in only one direction
- [x] **API-52** `Low` — All-time analytics is only tested on an empty database
- [x] **API-53** `Low` — Summary filter behavior is untested (already covered: test_filters_threaded_into_all_summary_queries)
- [x] **API-54** `Low` — Rate-limit tests never exercise proxy/forwarded IP mapping
- [x] **API-55** `Nit` — Redis singleton race is untested

### RAG — RAG / MCP / LLM

- [x] **RAG-01** `Critical` — Anomaly-type keyword map uses a different taxonomy than the platform
- [x] **RAG-02** `Critical` — MCP server exposes unauthenticated DB/vector tools with no tenant scoping
- [x] **RAG-03** `Critical` — Agent/hybrid evidence drops vector distance, so retrieval confidence is always ~1.0
- [x] **RAG-04** `Critical` — Answers that cite nothing get `grounding_score = 1.0` and skip the D13 retry
- [x] **RAG-05** `High` — Prompt sanitization only affects retrieval/cache; raw query and unsanitized retrieved text reach the LLM
- [x] **RAG-06** `High` — `/agent` endpoint blocks the event loop on Redis and Postgres
- [x] **RAG-07** `High` — Invalid `REDIS_CACHE_TTL` crashes config import
- [x] **RAG-08** `High` — OpenRouter-only deployments cannot run the agentic path
- [x] **RAG-09** `High` — `/agent` cache key omits `top_k`/`include_trace`; a trace-less result poisons the entry
- [x] **RAG-10** `High` — `classify_query_type` matches the substring `"sum"`, so “summary” becomes a stats query
- [x] **RAG-11** `High` — Golden `query_type`/`expected_tools` disagree with the real planner for 22/50 items
- [x] **RAG-12** `High` — Decision calibration/benchmark uses positive reference answers as a proxy, so ECE/accuracy and the SWAP-1 choice are biased
- [x] **RAG-13** `High` — Hybrid planner calls `get_machine_history` with `atm_id=None`, which fails validation
- [x] **RAG-14** `High` — `_render_row` whitelist drops the most important fields of structured evidence
- [x] **RAG-15** `High` — Post-loop evidence is truncated in insertion order when the cross-encoder is not loaded
- [x] **RAG-16** `High` — No end-to-end or per-call deadline; LLM uses a new connection per call
- [x] **RAG-17** `High` — Agent post-loop generation never passes `query_type`, so every answer uses the diagnostic prompt
- [x] **RAG-18** `High` — Telemetry silently drops token, cost and provider accounting
- [x] **RAG-19** `High` — `/agent` response never returns `query_id`, so clients cannot submit feedback
- [x] **RAG-20** `Medium` — Cross-encoder logits are mapped to distance as `1 - score`, collapsing confidence to 0/1
- [x] **RAG-21** `Medium` — Temporal boost is overwritten by cross-encoder reranking
- [x] **RAG-22** `Medium` — Error payloads without `chunks`/`rows` become empty evidence rows
- [x] **RAG-23** `Medium` — Citation grounding uses substring matching, so unrelated ids ground a claim
- [x] **RAG-24** `Medium` — Self-consistency uses the first completed sample, not a majority vote
- [x] **RAG-25** `Medium` — Jev throttle sleeps while holding the client-wide lock
- [x] **RAG-26** `Medium` — A new `httpx.Client` is created per `get_decision_provider()` call and never closed
- [x] **RAG-27** `Medium` — Retriever caches and singleton are not thread-safe
- [x] **RAG-28** `Medium` — `error_only` filter includes NORMAL/UNKNOWN anomaly tags, making it effectively a no-op
- [x] **RAG-29** `Medium` — MCP adapter singleton is racy and bound to the first event loop
- [x] **RAG-30** `Medium` — Agent/hybrid graph singletons are not lock-protected
- [x] **RAG-31** `Medium` — RAGAS shard merge weights each metric by total rows, not by its non-NaN count
- [x] **RAG-32** `Medium` — RAGAS cache signature ignores the golden set, code and system mix
- [x] **RAG-33** `Medium` — No-key mode makes the RAGAS gate exit 0, silently disabling CI regression checks
- [x] **RAG-34** `Medium` — Report's per-category RAGAS table reads a `score` key that is never populated
- [x] **RAG-35** `Medium` — Benchmark cost accounting and cascade simulation disagree on missing Jev data
- [x] **RAG-36** `Medium` — Jev decision cost is mislabelled as provider “jev” even when the LLM path paid
- [x] **RAG-37** `Medium` — Sync DB calls remain in async feedback/history/stats endpoints
- [x] **RAG-38** `Medium` — Redis rate-limit failure is unhandled and returns 500
- [x] **RAG-39** `Medium` — One bad numeric env var resets every numeric setting
- [x] **RAG-40** `Medium` — Rerank failures are swallowed with `pass`
- [x] **RAG-41** `Medium` — Generation/retrieval are not covered by tracing spans
- [x] **RAG-42** `Medium` — Tool arguments (including user queries and correlation ids) are persisted in telemetry
- [x] **RAG-43** `Medium` — A fallback-template answer is still critiqued, regenerated and confidence-scored
- [x] **RAG-44** `Medium` — `finish_reason` is ignored, so truncated generations are treated as complete
- [x] **RAG-45** `Medium` — Any Chroma `get_collection` error is treated as “collection missing” and a new empty collection is created
- [x] **RAG-46** `Medium` — Config confidence thresholds are dead; uncertainty hardcodes 0.8/0.5
- [x] **RAG-47** `Medium` — Jev intent routing thresholds on `.confidence`, not `.probability` (semantics unverified)
- [x] **RAG-48** `Medium` — Evidence fusion is unbounded across tool rounds
- [x] **RAG-49** `Medium` — `_CapMiddleware` may not stop the tool calls it counts; cap vs recursion limit ambiguous
- [x] **RAG-50** `Medium` — Guardrail/offload tests provide false confidence
- [x] **RAG-51** `Low` — Decision span attributes are overwritten per question
- [x] **RAG-52** `Low` — Decision answer probabilities are not range-validated
- [x] **RAG-53** `Low` — Response cache is not user/tenant scoped and reuses another user's `query_id`
- [x] **RAG-54** `Low` — `rag_pipeline` returns raw exception text
- [x] **RAG-55** `Low` — `get_error_context` matches the key against both columns and is not ATM-scoped; messages are untruncated
- [x] **RAG-56** `Low` — `_get_query_by_id` falls back to a global lookup for anonymous users
- [x] **RAG-57** `Low` — `sanitize_query` uses a fragile denylist (including a non-ASCII literal) and is inconsistently applied
- [x] **RAG-58** `Low` — `RAG_SAMPLES=0/negative` crashes the self-consistency executor

### KAF — Kafka / Ingestion / Generator

- [x] **KAF-01** `Critical` — Consumer commits offsets after a failed batch flush
- [x] **KAF-02** `Critical` — One non-conforming row poisons the entire poll batch
- [x] **KAF-03** `Critical` — Non-object JSON crashes the consumer
- [x] **KAF-04** `Critical` — Numeric/date timestamp raises `AttributeError` and kills the consumer
- [x] **KAF-05** `Critical` — Null/non-string `entity_id` crashes the metric handler
- [x] **KAF-06** `High` — Partial Chroma windows are never flushed until process shutdown
- [x] **KAF-07** `High` — `_flush_atm` pops events before the upsert; failures silently discard them
- [x] **KAF-08** `High` — AnomalySyncer marks rows synced before the Chroma flush succeeds
- [x] **KAF-09** `High` — `AnomalySyncer` only ever queries the latest 100 rows, starving older unsynced anomalies
- [x] **KAF-10** `High` — Producer discards the send Future; asynchronous failures are dropped
- [x] **KAF-11** `High` — A3/A6 injectors emit 90/120 minutes of backdated metrics on every live call
- [x] **KAF-12** `High` — Dead Letter Queue is never used; failed messages are committed and dropped
- [x] **KAF-13** `High` — `backoff` is unbound on the first failed tick, crashing the generator
- [x] **KAF-14** `High` — Chroma embedding/upsert runs inline in the poll loop with no timeout
- [x] **KAF-15** `High` — Producer sends without a message key, so per-ATM ordering is not preserved
- [x] **KAF-16** `Medium` — Dedup check and mark are separate, non-atomic Redis operations
- [x] **KAF-17** `Medium` — A crash between flush and commit duplicates the batch; the sink has no idempotency key
- [x] **KAF-18** `Medium` — Dedup key namespace, type coercion, TTL and fallback weaknesses
- [x] **KAF-19** `Medium` — Detection lock TTL equals the trigger interval and can expire mid-sweep
- [x] **KAF-20** `Medium` — `consumer.commit()` is unguarded; a rebalance raises and terminates the consumer
- [x] **KAF-21** `Medium` — Producer singleton creation is not thread-safe
- [x] **KAF-22** `Medium` — Live-loop shutdown never flushes/closes the producer
- [x] **KAF-23** `Medium` — `GENERATOR_SEED` does not seed the emitters/injectors
- [x] **KAF-24** `Medium` — The "exponential" backoff never grows
- [x] **KAF-25** `Medium` — A1 always uses the same hard-coded correlation id
- [x] **KAF-26** `Medium` — `transaction_success_rate` uses inconsistent units
- [x] **KAF-27** `Medium` — Prometheus parser turns a thousands separator into a decimal
- [x] **KAF-28** `Medium` — CSV parsers silently shift columns on unquoted commas
- [x] **KAF-29** `Medium` — NaN/inf accepted as metric values
- [x] **KAF-30** `Medium` — `ingestion_errors.raw_input` is unbounded
- [x] **KAF-31** `Medium` — Unbounded payload text is embedded into Chroma/RAG context
- [x] **KAF-32** `Medium` — Anomaly sync state does N+1 Redis calls and grows without bound
- [x] **KAF-33** `Medium` — Health endpoint reports healthy regardless of pipeline state
- [x] **KAF-34** `Medium` — Lenient/ambiguous dateutil timestamp parsing in the parsers
- [x] **KAF-35** `Medium` — `sync_once` reports buffered anomalies as synced
- [x] **KAF-36** `Medium` — A non-string severity drops the whole Chroma window
- [ ] **KAF-37** `Medium` — The offline parsers are not wired into any production path
- [x] **KAF-38** `Medium` — `EventDataParser`/`MetricDataParser` flush is all-or-nothing and clears on failure
- [x] **KAF-39** `Medium` — `write_helper` classifies transients by substring matching
- [x] **KAF-40** `Low` — Module-level `signal.signal` in the generator
- [x] **KAF-41** `Low` — Dead `_in_backfill` flag and `BACKFILL_MODE` config
- [x] **KAF-42** `Low` — Dead progressive-anomaly state in the injectors
- [x] **KAF-43** `Low` — `config.py` crashes at import on malformed numeric env vars
- [x] **KAF-44** `Low` — `training_dataset` writes non-atomically and uses duplicated/inconsistent constants
- [x] **KAF-45** `Nit` — Stale/misleading docstrings and docs
- [ ] **KAF-46** `Nit` — Test fixture globally replaces the `kafka` module with a MagicMock
- [x] **KAF-47** `Nit` — A test encodes the generator `backoff` crash as expected behaviour
- [ ] **KAF-48** `Nit` — "Stress"/concurrency tests use mocked producers and in-memory dedup only
- [x] **KAF-49** `Nit` — Chroma/parser tests lock in lossy behaviour and count-only assertions

### ML — ML / Observability / Alerts

- [x] **ML-01** `Critical` — Training windows are 60s but production inference windows are 600s (3600s fallback)
- [x] **ML-02** `Critical` — Corrupt model artifact raises out of the constructor and disables every detector, including the heuristic fallback
- [x] **ML-03** `Critical` — A null/non-numeric Kafka `transaction_success_rate` aborts the entire detection cycle
- [x] **ML-04** `High` — `predict`/`predict_proba` errors are outside the per-entity try/except and abort the whole cycle
- [x] **ML-05** `High` — Stale-artifact guard validates only the scaler; stale artifacts are never re-downloaded
- [x] **ML-06** `High` — Z-score layer runs on raw, unscaled features with an absolute std floor, so a single large-scale metric dominates
- [x] **ML-07** `High` — Legacy `AnomalyDetector.save_anomalies` suppresses every future anomaly of the same type/ATM forever
- [x] **ML-08** `High` — The ON CONFLICT dedupe constraint can never fire because `detected_at` is `now()`; dedupe is a TOCTOU SELECT
- [x] **ML-09** `High` — Redis Pub/Sub reports success with zero subscribers, has no retry, and publishes duplicates
- [x] **ML-10** `High` — SageMaker upload script hardcodes a single MLflow run id, verifies nothing, and overwrites silently
- [x] **ML-11** `High` — Isolation Forest contamination is grid-searched with a metric that ignores it; the `predict()` gate is therefore arbitrary
- [x] **ML-12** `High` — Cross-validation uses shuffled folds over 50%-overlapping windows, inflating reported metrics
- [x] **ML-13** `High` — `if_precision` is actually accuracy computed on data the IF was fitted on
- [x] **ML-14** `High` — No finite-value validation at the inference boundary; `"inf"`/overflow poisons the vector
- [x] **ML-15** `High` — A7 out-of-order detection is silently disabled for datetime timestamps (the production type)
- [x] **ML-16** `High` — SageMaker cross-check sends the wrong feature semantics, blocks the poll loop, and its prediction is discarded
- [x] **ML-17** `Medium` — `_ingestion_errors_in_window` swallows all DB errors with no log
- [x] **ML-18** `Medium` — S3 model download writes directly to final paths; a partial failure leaves a mixed artifact set
- [x] **ML-19** `Medium` — OTEL collector has no `batch` processor, `memory_limiter`, or health extension
- [x] **ML-20** `Medium` — Class-balanced sample weights plus a fixed 0.70 confidence threshold produce uncalibrated decisions
- [x] **ML-21** `Medium` — Every successful training run is promoted to `champion` with no quality gate
- [x] **ML-22** `Medium` — IF feature selection and grid search leak holdout information
- [x] **ML-23** `Medium` — `_query_window` has no upper time bound or `LIMIT`; fallback re-queries and discards the first result
- [x] **ML-24** `Medium` — `detected_at` is persistence time, not the incident/window time
- [x] **ML-25** `Medium` — `eval_external` crashes on an unseen label and does not validate feature compatibility
- [x] **ML-26** `Medium` — `getattr(scaler, "n_features_in_", n_expected)` lets a scaler without the attribute bypass validation
- [x] **ML-27** `Medium` — Inference metrics are logged outside the run/into an implicit run
- [x] **ML-28** `Medium` — Per-cycle INFO logs from the SageMaker path; no inference latency/score metrics
- [x] **ML-29** `Medium` — Tracing bootstrap marks itself configured before it succeeds and never flushes
- [x] **ML-30** `Medium` — Auto-instrumentors capture full request URLs with no attribute scrubbing (needs verification)
- [x] **ML-31** `Medium` — Pub/Sub helper can fail on non-JSON-serialisable payloads and is not atomic
- [x] **ML-32** `Medium` — `a5_detection` treats a genuine 0.0 success rate as missing
- [x] **ML-33** `Medium` — `a3_detection` treats any FATAL-defined event as an OOM event
- [x] **ML-34** `Medium` — A2 requires only one `CASSETTE_EMPTY` while the docstring says two; the test enforces the mismatch
- [x] **ML-35** `Medium` — `_temporal_split` yields an empty train mask when timestamps are tied/too close, then `clf.fit` gets an empty set
- [x] **ML-36** `Medium` — Upload script has no error handling, timeouts, or deterministic packaging
- [x] **ML-37** `Medium` — Model artifacts live in the source tree and are loaded from a possibly read-only package directory
- [x] **ML-38** `Low` — Dead code: `_attribution_for` and `RollingBaseline.compute_baseline_features` are unused in production
- [x] **ML-39** `Low` — `assert FEATURE_COUNT == len(FEATURE_NAMES)` is tautological
- [x] **ML-40** `Low` — Double `_iso` call per entity (`predict` + `score_samples`)
- [x] **ML-41** `Low` — `_query_window` fallback doubles DB work even when the primary window already returned usable rows
- [x] **ML-42** `Low` — `window_end` is computed and returned but never used as a filter
- [x] **ML-43** `Low` — Duplicate `timedelta` import inside a method; redundant `_loaded` assignment
- [x] **ML-44** `Nit` — `RollingBaseline` tests use 47-wide vectors while `FEATURE_COUNT` is 48
- [x] **ML-45** `Nit` — Test suite locks in the permanent-dedupe and zero-subscriber behaviours as correct

### FE — Frontend

- [x] **FE-01** `Critical` — Anomaly detail can silently display a different anomaly's analysis
- [x] **FE-02** `Critical` — Anomaly list is silently truncated at 200 rows while the UI presents a complete count and pagination
- [x] **FE-03** `High` — JWT persisted in `localStorage` (XSS credential theft)
- [x] **FE-04** `High` — Expired/invalid sessions are never handled globally; 401s only surface as strings
- [x] **FE-05** `High` — Failed logout leaves a valid HttpOnly cookie; the user is silently logged back in
- [x] **FE-06** `High` — AdminSettings bypasses the API helper and sends `Authorization: Bearer null`
- [x] **FE-07** `High` — Anomaly detail cannot resolve completed anomalies (fetches with `is_active=1`)
- [x] **FE-08** `High` — Mobile layout is unusable: fixed 240px sidebar plus `ml-60` on a 390px viewport
- [x] **FE-09** `High` — No error boundary; corrupt sidebar preference crashes the whole app
- [x] **FE-10** `High` — Public Signup page is non-functional in the default deployment
- [x] **FE-11** `High` — nginx's 60s proxy timeout is shorter than the 90s RAG client timeout
- [x] **FE-12** `High` — Analytics polling has no per-request timeout; one hung request freezes polling forever
- [x] **FE-13** `High` — `/auth/me` has no timeout; a hung auth check leaves a blank app
- [x] **FE-14** `Medium` — RAG history pagination counter is not reset when the tab re-fetches page 1
- [x] **FE-15** `Medium` — Chat history is persisted globally in localStorage and survives logout (cross-user leak)
- [x] **FE-16** `Medium` — Analytics poll runs 4 requests every 5s (including static metric list) and has a stale-closure dependency
- [x] **FE-17** `Medium` — Changing sort/entity/type/severity/detector does not reset pagination
- [x] **FE-18** `Medium` — Severity filter cannot select `LOW`
- [x] **FE-19** `Medium` — Analytics filter/remove controls are non-semantic clickable `<div>`s
- [x] **FE-20** `Medium` — Collapsed sidebar nav buttons have no accessible name
- [x] **FE-21** `Medium` — Global search input has no programmatic label
- [x] **FE-22** `Medium` — Diagnostic chat input is unlabelled and example prompts do not send
- [x] **FE-23** `Medium` — Two competing theme systems; stored theme is ignored and `lib/theme.ts` is dead code
- [x] **FE-24** `Medium` — API errors lose HTTP status; all 404s are reported with a RAG-specific message
- [x] **FE-25** `Medium` — RAG query cannot be cancelled; state updates after navigation
- [x] **FE-26** `Medium` — Anomaly detail couples the two fetches with `Promise.all` and never cancels on unmount
- [x] **FE-27** `Medium` — AdminSettings loads and mutations have no cancellation/timeout; hung requests disable the UI
- [x] **FE-28** `Medium` — Login reports every failure as "invalid credentials" and does not redirect signed-in users away
- [x] **FE-29** `Medium` — Docker build context has no `.dockerignore`; host `node_modules` overwrite the container install
- [ ] **FE-30** `Medium` — nginx serves the SPA with no security headers
- [ ] **FE-31** `Medium` — ESLint skips TypeScript-ish files and hides unused uppercase imports
- [ ] **FE-32** `Medium` — Coverage has no thresholds, so the suite can regress silently
- [ ] **FE-33** `Low` — RAG localStorage shape is trusted; a valid-JSON non-array crashes the Diagnostic page
- [ ] **FE-34** `Low` — `fetchEntities` contract test asserts the wrong response shape
- [ ] **FE-35** `Low` — "Redirects root to /dashboard" test renders Dashboard directly, not the router
- [ ] **FE-36** `Low` — Auth routing test only asserts a fetch call, not the redirect
- [ ] **FE-37** `Low` — Missing tests for the highest-risk paths
- [ ] **FE-38** `Low` — Dead API exports and a dead date helper
- [ ] **FE-39** `Low` — `console.error` left in production paths
- [ ] **FE-40** `Low` — Google Fonts loaded at runtime from a third-party origin
- [ ] **FE-41** `Low` — `navigate(-1)` can exit the app or loop on deep links
- [ ] **FE-42** `Low` — ProtectedRoute/AdminRoute render `null` while loading and drop the intended destination
- [ ] **FE-43** `Low` — Query params are double-encoded
- [ ] **FE-44** `Low` — Deselecting all event sources sends an empty `sources=` and shows all data
- [ ] **FE-45** `Low` — RAGProvider cannot abort an in-flight query and writes after unmount
- [ ] **FE-46** `Low` — Sidebar never marks `/data/:type` or `/admin/settings` consistently
- [ ] **FE-47** `Low` — AdminSettings form labels are not associated with inputs
- [ ] **FE-48** `Low` — RAG/diagnostic history uses array index as a fallback key
- [ ] **FE-49** `Nit` — Password minimum length differs between Signup and backend
- [ ] **FE-50** `Nit` — Many installed Radix/UI dependencies are never imported
- [ ] **FE-51** `Nit` — `selectedMetricSources` is state with no setter

### INF — Security / Infra / CI / Config

- [x] **INF-01** `Critical` — Backend image copies Python 3.14 site-packages into a Python 3.15 image
- [x] **INF-02** `Critical` — "Read-only" CI IAM role grants secret exfiltration and privilege escalation
- [x] **INF-03** `Critical` — Terraform auto-applies on merge even when a plan step failed
- [x] **INF-04** `High` — RDS master secret is written by two modules with conflicting DB identity
- [x] **INF-05** `High` — All CloudWatch alarms publish to an SNS topic with no subscribers
- [ ] **INF-06** `High` — Kafka runs PLAINTEXT on a public subnet with a public IP
- [ ] **INF-07** `High` — ALB is public HTTP-only with no access logs, WAF, or deletion protection
- [x] **INF-08** `High` — ChromaDB is persisted on ephemeral Fargate storage
- [x] **INF-09** `High` — Makefile test targets swallow failures with `-` prefixes
- [x] **INF-10** `High` — Production CORS is hardcoded to localhost
- [x] **INF-11** `High` — CI deletes the Terraform state lock unconditionally before plan/apply
- [x] **INF-12** `High` — Compose ships insecure defaults and exposes every datastore on all interfaces
- [x] **INF-13** `High` — Redis has no authentication and is published to the host
- [ ] **INF-14** `High` — GitHub Actions are pinned to mutable tags, not commit SHAs
- [ ] **INF-15** `High` — Backend dependencies are unpinned (`>=`) with no lockfile
- [ ] **INF-16** `High` — RAG eval workflow executes PR code with live LLM secrets
- [ ] **INF-17** `High` — ECS runs one task per service with no autoscaling or rollback
- [x] **INF-18** `Medium` — Terraform plan/apply jobs override `permissions` and lose `contents: read`
- [ ] **INF-19** `Medium` — Checkov is soft-fail everywhere while comments claim it is enforced
- [ ] **INF-20** `Medium` — Environment defaults to "production" but prod controls are suppressed as "dev"
- [ ] **INF-21** `Medium` — RDS has one-day backups, single-AZ and no performance/monitoring
- [ ] **INF-22** `Medium` — Kafka is a single broker with replication factor 1
- [ ] **INF-23** `Medium` — ECS images use mutable `:latest` tags
- [ ] **INF-24** `Medium` — Secrets module commits PLACEHOLDER values and a hardcoded RDS endpoint
- [ ] **INF-25** `Medium` — No per-service `.dockerignore`; 778 MB backend build context
- [ ] **INF-26** `Medium` — Frontend/MLflow images are unpinned, run as root, and lack HEALTHCHECK
- [ ] **INF-27** `Medium` — nginx has no security headers, proxy timeouts, or gzip
- [ ] **INF-28** `Medium` — Backend/MCP services depend on DB only, racing Redis/Chroma/Kafka
- [ ] **INF-29** `Medium` — MCP server is published on the host with no authentication
- [x] **INF-30** `Medium` — Production deploy has no environment approval gate
- [x] **INF-31** `Medium` — Terraform `required_version` allows versions that do not support `use_lockfile`
- [ ] **INF-32** `Medium` — `postgres_test` has no healthcheck and the test runner sleeps a fixed 3 s
- [ ] **INF-33** `Medium` — No coverage threshold and no strict pytest markers
- [ ] **INF-34** `Medium` — CloudFront has no logging or WAF
- [ ] **INF-35** `Medium` — CI installs audit/scanner tooling unpinned
- [ ] **INF-36** `Low` — `.env.example` contains AWS's canonical example access keys
- [ ] **INF-37** `Low` — A Terraform plan binary sits in the repo working tree
- [ ] **INF-38** `Low` — `.gitignore` has gaps for env variants, plans, keys and mlruns
- [ ] **INF-39** `Low` — `MLFLOW_TRACKING_URI` points at the profile-gated `mlflow` service
- [ ] **INF-40** `Low` — Root `package.json` is dead configuration
- [ ] **INF-41** `Low` — Compose has a single implicit network — no service segmentation
- [ ] **INF-42** `Low` — `ALLOWED_HOSTS`/CORS trust wildcards spanning all AWS hosts
- [x] **INF-43** `Low` — No `timeout-minutes` on most CI jobs
- [ ] **INF-44** `Nit` — Dependabot does not cover `terraform/bootstrap` or the root npm manifest
- [ ] **INF-45** `Nit` — Terraform provider versions drift across directories
- [ ] **INF-46** `Nit` — Pre-commit checkov rev is stale and its comment contradicts CI
- [ ] **INF-47** `Nit` — No `.dockerignore` entry for `.env` / secrets and no secret scanning pre-commit hook
- [ ] **INF-48** `Nit` — Compose bind-mounts mask the built image code

---

## Appendix — source reports

- [Backend API & Data Layer](./01-backend-api-data.md)
- [RAG / MCP / LLM](./02-rag-mcp-llm.md)
- [Kafka / Ingestion / Generator](./03-kafka-ingestion-generator.md)
- [ML / Observability / Alerts](./04-ml-observability-alerts.md)
- [Frontend](./05-frontend.md)
- [Security / Infra / CI / Config](./06-security-infra-ci.md)
