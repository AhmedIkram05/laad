# Configuration Reference

Defaults below are code defaults; `docker-compose.yml` overrides some for the compose stack — check compose for effective compose values. Where they differ, both are stated.

## Log Generator (`continuous_generator.py`)

| Parameter | Default | Description |
|---|---|---|
| `TICK_SECONDS` | 1 | Interval between emission cycles |
| `ANOMALY_PROB` | 0.002 (code default, `generator/config.py`) | Live anomaly injection probability |
| `BACKFILL_ANOMALY_PROB` | 0.01 (1%) | Backfill anomaly probability (hard-coded in the generator, not an env var) |
| `BACKFILL_MINUTES` | 60 (code default) | Historical backfill duration on startup |
| `ATMS` | 10 | `ATM-GB-0001` through `ATM-GB-0010` |
| `SERVERS` | 3 | `ATM-SERVER-001` through `ATM-SERVER-003` |
| `ALL_ENTITIES` | 13 | Combined list of ATMs + Servers |
| `ATM_LOCATIONS` | 10 | `LOC-001` through `LOC-010` |
| `POD_NAME` | `terminal-handler-pod-0` | Kubernetes pod identifier |
| `OS_VERSION` | `Windows-Server-2019` | Simulated OS version |

## Kafka Broker

| Parameter | Value |
|---|---|
| Image | `confluentinc/cp-kafka:7.5.0` |
| Mode | KRaft (no ZooKeeper) |
| Log retention | 168 hours (7 days) |
| Port | `localhost:9092` (external), `9092` (internal) |

### Topics

| Topic | Partitions | Replication | Message Types |
|---|---|---|---|
| `atm-events` | 3 | 1 | Events (ATM_APP, HARDWARE, TERMINAL_HANDLER, KAFKA) |
| `atm-metrics` | 3 | 1 | Metrics (PROMETHEUS, OS, CLOUD, KAFKA) |

### Producer (`producer.py`)

| Parameter | Value | Rationale |
|---|---|---|
| `acks` | `all` | Waits for acknowledgement from all in-sync replicas; with replication factor 1 (see topics above) that is the sole broker copy, so it does not protect against loss of that broker or topic |
| `retries` | 5 | Transient broker error resilience |
| `retry_backoff_ms` | 200 | Backoff between retries |
| `compression_type` | `gzip` | ~60% compression ratio |
| `linger_ms` | 10 | Batch messages for throughput |
| `batch_size` | 16384 (16KB) | Default |

### Consumer (`consumer.py`)

| Parameter | Value | Rationale |
|---|---|---|
| `group_id` | `atm-platform-consumer` | Single consumer group |
| `auto_offset_reset` | `earliest` (code default; compose override `latest` in `docker-compose.yml`) | Code starts from the earliest offset; the compose consumer skips historical messages on restart |
| `enable_auto_commit` | `false` | Manual commit after batch |
| `max_poll_records` | 500 | Balance throughput vs memory |
| `session_timeout_ms` | 30,000 | 30s dead consumer detection |
| `heartbeat_interval_ms` | 10,000 | Heartbeat every 10s |
| `poll_timeout_ms` | 1,000 | Responsive shutdown |
| `CHROMA_FLUSH_INTERVAL_S` | 60 | Flush partial Chroma windows even without a full batch |
| `CHROMA_FLUSH_RETRY_SECONDS` | 5 | Per-ATM retry cooldown after a failed Chroma flush |
| `CHROMA_MAX_BUFFERED_EVENTS` | 10,000 | Bound unflushed Chroma events in memory |
| `ANOMALY_SYNC_BATCH_SIZE` | 100 | Anomalies fetched per sync cycle (id-ordered) |
| `ANOMALY_SYNC_MAX_ATTEMPTS` | 30 | Failed anomaly syncs before dead-lettering |

## Redis

| Variable | Default | Description |
|---|---|---|
| `REDIS_HOST` | `localhost` | Server hostname |
| `REDIS_PORT` | `6379` | Server port |
| `REDIS_DB` | `0` | Database number |
| `REDIS_PASSWORD` | (none in code) | Auth password; **required in compose** — `${REDIS_PASSWORD:?}` hard-fails without a value (`docker-compose.yml`), matching `redis-server --requirepass` |
| `REDIS_CACHE_TTL` | `300` | Default TTL (seconds) |
| `REDIS_RETRY_COOLDOWN_S` | `5` | Fail-fast seconds after a failed connect/ping before retrying Redis |

## ChromaDB Buffer

| Parameter | Value | Description |
|---|---|---|
| Window size | 10 events per ATM | Flushes when buffer reaches 10 |
| Embedding model | `nomic-embed-text` (Ollama container) | Used by `SemanticChunker` splitting in `backend/kafka/chroma_buffer.py`; do not infer collection vector dimensions from the model name alone — this page makes no claim about collection dimensions |
| Chunker | LangChain `SemanticChunker` | Semantic boundary-based chunking |
| Collection | `atm_logs` | Single collection |
| Vector space | Cosine similarity (HNSW) | Default HNSW index |

## Database Connection Pool

| Parameter | Value | Description |
|---|---|---|
| Pool type | `ThreadedConnectionPool` | Thread-safe lazy pool |
| `DB_POOL_MIN` | 2 | Minimum PostgreSQL connections per process |
| `DB_POOL_MAX` | 10 | Maximum connections per process (4 workers + 3 services = 70 worst case) |
| Retry attempts | 3 | Pool-exhaustion retries |
| Backoff | Exponential (100ms → 200ms) | Retry delay |
| Cursor type | `RealDictCursor` | Dict-shaped rows |

## ML Inference

| Parameter | Default | Description |
|---|---|---|
| `ML_WINDOW_SECONDS` | 600 | Data window used by both training and inference (kept identical to avoid train/serve skew) |
| `ML_STEP_SECONDS` | 300 | Step between training windows (50% overlap) |
| `ML_FALLBACK_WINDOW_SECONDS` | 3600 | Wider window used only when the primary window has fewer than 5 rows; ML ensemble and z-score layers are skipped for that cycle |
| `ML_MODEL_RELOAD_INTERVAL_SECONDS` | 300 | How often a detector that failed to load artifacts retries, so a completed retrain is picked up without a restart |
| `ML_UNKNOWN_THRESHOLD` | -0.75 | IF score threshold gating typed ML classification and UNKNOWN; overridden by trained artifact `if_unknown_threshold.json` |
| `ML_WARMUP_CYCLES` | 20 (code default) | Number of initial detection cycles to skip UNKNOWN savings (prevents cold-start flood; typed A1-A7 still save) |

## ML Training

| Parameter | Value |
|---|---|
| Window size | `ML_WINDOW_SECONDS` (default 600 seconds) |
| Step size | `ML_STEP_SECONDS` (default 300 seconds) |
| Query window (LIVE) | 360 minutes (6 hours) |
| Min rows per window | 5 |
| Artifact contract | `training_metadata.json` records window/step/feature count; inference rejects artifacts that do not match |
| CV folds | up to 5 (purged time-series) |
| Class balancing | `sample_weight = normal_count / class_count` |
| Confidence threshold | Calibrated on the temporal holdout (F1-maximising sweep, ties → lowest), stored as `confidence_threshold` in training metadata; inference falls back to 0.70 only when metadata is absent/invalid (ML-20) |
| Champion alias | Gated: the `champion` alias moves only when the new model is at least as good as the incumbent on the comparable metric (first champion always promotes) (ML-21) |
| IF features | Selected from the train-split model's feature importances only, before the all-windows champion refit (ML-22) |

### XGBoost

| Hyperparameter | Value |
|---|---|
| `n_estimators` | 100 |
| `max_depth` | 6 |
| `learning_rate` | 0.1 |
| `subsample` | 0.8 |
| `colsample_bytree` | 0.8 |
| `eval_metric` | `mlogloss` |

### Isolation Forest

| Hyperparameter | Value |
|---|---|
| `n_estimators` | 200 |
| `contamination` | `'auto'` (not tuned; inference uses calibrated score threshold) |
| `max_features` | `1.0` |
| `max_samples` | `0.7` |
| `bootstrap` | `True` |

## RAG

| Parameter | Default | Description |
|---|---|---|
| `LLM_API_KEY` | (required unless OpenRouter) | W&B Serverless Inference API key (or `WANDB_API_KEY`) |
| `LLM_BASE_URL` | https://api.inference.wandb.ai/v1 | W&B Serverless Inference endpoint |
| `LLM_MODEL` | google/gemma-4-31B-it | Model for W&B RAG LLM calls |
| `LLM_REQUEST_BUDGET_S` | 120 | Wall-clock budget for one `LLMClient.generate()` call, including retries |
| `OPENROUTER_API_KEY` | (optional) | OpenRouter chat fallback and Jev decisions (legacy alias: `TYPESAFE_API_KEY`) |
| `OPENROUTER_MODEL` | `LLM_MODEL` if set, else google/gemma-4-31b-it | Model sent to OpenRouter |
| `RAG_JUDGE_MODEL` | provider model | Eval-only judge model (RAGAS scoring) |
| `RAG_RATE_LIMIT` | 20 | Client-side LLM rate limit per minute (0 = off) |
| `RAG_TOP_K` | 10 (code default) | Retrieved chunks. Compose override is 3 (`${RAG_TOP_K:-3}` in `docker-compose.yml`); the frontend's `RAGProvider` passes `top_k=10` explicitly as the third positional argument to `queryRAG` (`frontend/src/providers/RAGProvider.jsx:86`), overriding the `top_k = 3` default in `frontend/src/api/api.js:161`, and the evaluation harness (`backend/tests/eval/systems.py:51`) uses `TOP_K=5` for a fair cross-system comparison, hence three different effective values depending on entry point |
| `RAG_CHUNK_TRUNCATE` | 800 | Chars per chunk |
| `RAG_ERROR_ONLY` | true | Filter ERROR/FATAL |
| `RAG_SAMPLES` | 3 (code default) | Self-consistency samples |
| `CONF_HIGH` / `CONF_MEDIUM` | 0.8 / 0.5 | Confidence thresholds |
| `RAG_REFLEXION` | true | Enable self-critique |
| `RAG_CITATION_GROUNDING` | true | Citation verification |
| `RAG_SELF_CONSISTENCY` | true | Scoring enable |
| `RAG_CROSS_ENCODER` | true | Reranking enable |
| `RAG_CROSS_ENCODER_MODEL` | cross-encoder/ms-marco-MiniLM-L-2-v2 | Model name |
| `RAG_DECISION_PROVIDER` | heuristic | Decision provider: `heuristic` (default, shipped), `jev` (opt-in System One) or `llm` |
| `RAG_JEV_MODEL` | typesafe/jev-1.13 | Jev decision model (only used when the provider is `jev`) |
| `RAG_JEV_ESCALATION_THRESHOLD` | 0.7 | Escalate to the LLM path below this Jev confidence |
| `RAG_JEV_TIMEOUT_SECONDS` | 15 | Jev decision call timeout (seconds) |
| `RAG_JEV_GROUNDING_CHECK` | false | Optional Jev secondary citation verifier (default off) |
| `RAG_ANOMALY_TYPES` | A1,A2,A3,A4,A5,A6,A7,UNKNOWN,NORMAL | Anomaly types treated as errors by the retriever filter |
| `RAG_MOST_RECENT_FIRST` | true | Sort retrieved chunks most-recent-first |

## Application, Auth and HTTP

| Variable | Purpose | Default |
|---|---|---|
| `LAAD_ENV` | Environment name; `production` tightens cookie, MCP-auth, warmup and seeding behaviour | `development` (unset elsewhere) |
| `COOKIE_SECURE` | `Secure` flag on the auth cookie; explicit value wins, otherwise true only in production | unset (derived from `LAAD_ENV`) |
| `ALLOW_OPEN_REGISTRATION` | Allow open `POST /auth/register`; otherwise registration requires an admin session | `false` (code default); compose override `true` (`${ALLOW_OPEN_REGISTRATION:-true}` in `docker-compose.yml`, FE-10) |
| `ALLOWED_HOSTS` | TrustedHost middleware allow-list (comma-separated) | `localhost,127.0.0.1,testserver`; an explicitly empty value falls back to this default (`server.py`). In Terraform production it must be the exact ALB + CloudFront hosts — the ecs module precondition fails the plan when `environment = "production"` and `allowed_hosts` is empty (INF-42) |
| `CORS_ORIGINS` | CORS allow-list (comma-separated) | `http://localhost:5173` |
| `MAX_REQUEST_BODY_BYTES` | Maximum accepted request body size (bytes) | 1048576 (1 MiB) |
| `ADMIN_BOOTSTRAP_USERNAME` | Username of the seeded initial administrator | `admin` |
| `ADMIN_BOOTSTRAP_PASSWORD` | Password for the seeded initial administrator; must be 12–72 bytes, no hard-coded default | unset (no admin seeded without it) |
| `GIT_COMMIT_SHA` | Git SHA recorded in ML model metadata (first 8 chars used) | unset |

## MCP, ChromaDB, Ollama, Kafka, SageMaker and OpenTelemetry

| Variable | Purpose | Default |
|---|---|---|
| `MCP_SERVER_URL` | MCP server URL for the agent's tool adapter; unset = in-process tools | unset; compose override `http://mcp-server:8001/mcp` |
| `MCP_AUTH_TOKEN` | Shared bearer token for the MCP HTTP transport; required in production | unset in code (unauthenticated, with a warning); **required by the compose `mcp-server` service** — `${MCP_AUTH_TOKEN:?}` hard-fails without a value (`docker-compose.yml`, INF-29) |
| `CHROMA_HOST` | ChromaDB host | `localhost`; compose override `chromadb` |
| `CHROMA_PORT` | ChromaDB port | 8001 (RAG config); compose override 8000 |
| `CHROMA_COLLECTION` | ChromaDB collection name | `atm_logs` |
| `OLLAMA_BASE_URL` | Ollama base URL for embeddings | `http://localhost:11434`; compose override `http://ollama:11434` |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka bootstrap servers | `localhost:9092`; compose override `kafka:9092` |
| `KAFKA_CONSUMER_GROUP` | Kafka consumer group id | `atm-platform-consumer` |
| `KAFKA_AUTO_OFFSET_RESET` | Consumer `auto.offset.reset` | `earliest` (code); compose override `latest` |
| `POSTGRES_PASSWORD` | Database password | unset in code; **required in compose** — `${POSTGRES_PASSWORD:?}` hard-fails without a value (`docker-compose.yml`, INF-12) |
| `MODEL_ARTIFACT_DIR` | ML artifact directory override | unset (defaults to `artifacts/` beside `ml_detector.py`/`train.py`, ML-37) |
| `SAGEMAKER_ENDPOINT_NAME` | SageMaker endpoint for optional ML inference offload | unset (disabled) |
| `SAGEMAKER_CONNECT_TIMEOUT_S` / `SAGEMAKER_READ_TIMEOUT_S` | SageMaker cross-check client timeouts (boto3 retries disabled, single attempt) | `5` / `10` (ML-16 fix; keep connect+read well under the detection-lock TTL) |
| `EXPENSIVE_RATE_LIMIT` | Per-user sliding-window limit (per minute) on expensive authenticated endpoints (analysis, analytics timelines); `0` disables | `120` (API-33) |
| `LOGIN_RATE_LIMIT` | Per-key login attempts per minute; `0` disables | `10` |
| `KAFKA_HEALTH_POLL_STALE_S` | Consumer health endpoint reports stale when no poll within this many seconds | `120` (KAF-33) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/gRPC exporter endpoint; unset = no OTLP span exporter | unset; compose override `http://otel-collector:4317` |
| `OTEL_SERVICE_NAME` | OpenTelemetry `service.name`; per-service fallback when unset | unset (service-specific fallback); compose sets it per service |

## Agentic RAG Limits

| Variable | Purpose | Default |
|---|---|---|
| `AGENT_MAX_ROUNDS` | Maximum agent/tool rounds per query | 2 |
| `AGENT_MAX_RETRIES` | Maximum agent retries | 1 |
| `AGENT_MAX_LLM_CALLS` | Maximum LLM calls per agent query | 24 |

## Docker Services

| Service | External Port | Internal Port |
|---|---|---|
| PostgreSQL | 5434 | 5432 |
| Test PostgreSQL | 5433 | 5432 |
| Kafka | 9092 | 9092 |
| ChromaDB | 8001 | 8000 |
| Ollama | 11435 | 11434 |
| MCP Server | 8002 | 8001 |
| Backend API | 8000 | 8000 |
| MLflow | 5001 | 5000 |

## Docker Volumes

| Volume | Service | Purpose |
|---|---|---|
| `postgres_data` | postgres | Persistent database data |
| `kafka_data` | kafka | Kafka log segments |
| `chroma_data` | chromadb | ChromaDB collection data |
| `ollama_data` | ollama | Ollama model storage (nomic-embed-text, ~274MB) |
| `mlflow_artifacts` | mlflow | MLflow model artifacts |
| `postgres_test_data` | postgres_test | Test database data |
