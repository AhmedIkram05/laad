# ATM Log Aggregation, Anomaly Detection & Diagnostics Platform (LAAD)

> An ATM log aggregation, multi-layer anomaly detection, and AI-assisted diagnostics platform - from Kafka ingestion through 3-layer ML/statistical/heuristic detection to a React dashboard and Agentic Hybrid RAG assistant - deployed on AWS ECS Fargate with SageMaker inference.

<p align="center">
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&labelColor=000000&logo=python"></a>
<a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&labelColor=000000&logo=fastapi"></a>
<a href="https://www.langchain.com/"><img src="https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&labelColor=000000&logo=langchain"></a>
<a href="https://www.postgresql.org/"><img src="https://img.shields.io/badge/PostgreSQL-003B57?style=for-the-badge&labelColor=000000&logo=postgresql"></a>
<a href="https://kafka.apache.org/"><img src="https://img.shields.io/badge/Kafka-231F20?style=for-the-badge&labelColor=000000&logo=apachekafka"></a>
<a href="https://redis.io/"><img src="https://img.shields.io/badge/Redis-DC382D?style=for-the-badge&labelColor=000000&logo=redis"></a>
<a href="https://www.chromadb.com/"><img src="https://img.shields.io/badge/ChromaDB-000000?style=for-the-badge&labelColor=5F3DC8"></a>
<a href="https://docs.ragas.io/"><img src="https://img.shields.io/badge/RAGAS-0078D4?style=for-the-badge&labelColor=000000"></a>
<a href="https://nginx.org/"><img src="https://img.shields.io/badge/Nginx-009639?style=for-the-badge&labelColor=000000&logo=nginx"></a>
<a href="https://xgboost.ai/"><img src="https://img.shields.io/badge/XGBoost-0052CC?style=for-the-badge&labelColor=000000"></a>
<a href="https://scikit-learn.org/"><img src="https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&labelColor=000000&logo=scikitlearn"></a>
<a href="https://pandas.pydata.org/"><img src="https://img.shields.io/badge/Pandas-150458?style=for-the-badge&labelColor=000000&logo=pandas"></a>
<a href="https://ollama.ai/"><img src="https://img.shields.io/badge/Ollama-000000?style=for-the-badge&labelColor=000000&logo=ollama"></a>
<a href="https://aws.amazon.com/sagemaker/"><img src="https://img.shields.io/badge/SageMaker-232F3E?style=for-the-badge&labelColor=000000&logo=amazonwebservices"></a>
<a href="https://mlflow.org/"><img src="https://img.shields.io/badge/MLflow-0194E2?style=for-the-badge&labelColor=000000&logo=mlflow"></a>
<a href="https://react.dev/"><img src="https://img.shields.io/badge/React-61DAFB?style=for-the-badge&labelColor=000000&logo=react"></a>
<a href="https://vite.dev/"><img src="https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&labelColor=000000&logo=vite"></a>
<a href="https://tailwindcss.com/"><img src="https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&labelColor=000000&logo=tailwindcss"></a>
<a href="https://www.chartjs.org/"><img src="https://img.shields.io/badge/Chart.js-FF6384?style=for-the-badge&labelColor=000000&logo=chartdotjs"></a>
<a href="https://www.docker.com/"><img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&labelColor=000000&logo=docker"></a>
<a href="https://www.terraform.io/"><img src="https://img.shields.io/badge/Terraform-7B42BC?style=for-the-badge&labelColor=000000&logo=terraform"></a>
<a href="https://github.com/features/actions"><img src="https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&labelColor=000000&logo=githubactions"></a>
<a href="https://aws.amazon.com/"><img src="https://img.shields.io/badge/AWS-232F3E?style=for-the-badge&labelColor=000000&logo=amazonwebservices"></a>
</p>

<p align="center">
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/ci.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/cd.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/cd.yml/badge.svg" alt="CD"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/terraform.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/terraform.yml/badge.svg" alt="Terraform"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/eval-gate.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/eval-gate.yml/badge.svg" alt="RAG Eval"></a>
<a href="https://codecov.io/gh/AhmedIkram05/laad"><img src="https://codecov.io/gh/AhmedIkram05/laad/branch/main/graph/badge.svg" alt="Codecov"></a>
</p>

---

<details>
<summary><b>Table of Contents</b> (click to expand)</summary>

- [System Architecture](#system-architecture)
- [Engineering Highlights](#engineering-highlights)
- [Key Metrics at a Glance](#key-metrics-at-a-glance)
- [Demos](#demos)
- [Component Deep Dives](#component-deep-dives)
  - [Kafka Message Bus](#kafka-message-bus)
  - [Database Design](#database-design)
  - [3-Layer Anomaly Detection Engine](#3-layer-anomaly-detection-engine)
  - [ML Training & MLOps](#ml-training--mlops)
  - [Agentic Hybrid RAG Diagnostic Assistant](#agentic-hybrid-rag-diagnostic-assistant)
  - [Redis Infrastructure](#redis-infrastructure-8-patterns)
  - [Frontend Architecture](#frontend-architecture)
- [AWS Deployment & Infrastructure](#aws-deployment--infrastructure)
- [Testing & Quality](#testing--quality)
- [Getting Started](#getting-started)
- [Team](#team)
- [Related Projects](#related)

</details>

---

## System Architecture

```mermaid
flowchart TD
  subgraph Sources ["7 Log Sources"]
    S1["ATM Application Logs"]
    S2["Hardware Sensor Metrics"]
    S3["Terminal Handler Logs"]
    S4["Kafka Metrics Stream"]
    S5["Prometheus Metrics"]
    S6["Windows OS Metrics"]
    S7["GCP Cloud Metrics"]
  end

  subgraph Generator ["Log Generator (Kafka Producer)"]
    G["continuous_generator.py"]
    AI["7 Anomaly Injectors A1-A7"]
    EM["8 Baseline Emitters"]
    G --> AI
    G --> EM
  end

  subgraph Kafka ["Apache Kafka (KRaft Mode)"]
    KT["atm-events / 3 partitions"]
    KM["atm-metrics / 3 partitions"]
  end

  subgraph Consumer ["Kafka Consumer"]
    C["consumer.py"]
    DED["Deduplicator<br/>Redis SET + 10K LRU"]
    EH["event_handler.py"]
    MH["metric_handler.py"]
    CB["ChromaDB Buffer<br/>10 events/ATM"]
    DLQ["Dead Letter Queue<br/>Redis Streams"]
    C --> DED
    C --> DLQ
    DED --> EH
    DED --> MH
    EH --> CB
  end

  subgraph Storage ["Data Storage"]
    PG[("PostgreSQL 16<br/>10 tables + 3 views<br/>15 indexes, JSONB")]
    CDB[("ChromaDB<br/>atm_logs collection<br/>cosine similarity")]
  end

  subgraph Redis ["Redis 7 - 8 Patterns"]
    R1["Rate Limiting<br/>Sorted Set"]
    R2["Deduplication<br/>Set + 1h TTL"]
    R3["JWT Blacklist<br/>String + TTL"]
    R4["Distributed Lock<br/>SET NX EX 25s"]
    R5["Pub/Sub Streaming<br/>+ Sorted Set"]
    R6["Response Cache<br/>String + TTL"]
    R7["Dead Letter Queue<br/>Stream"]
    R8["Analytics Counters<br/>INCR + HLL + ZINCRBY"]
  end

  subgraph Detection ["3-Layer Detection Engine"]
    CLS["ML_ENSEMBLE<br/>XGBoost + Isolation Forest<br/>48 features / 43 for IF"]
    ZSC["ZSCORE<br/>Rolling 20-window Z-score<br/>>3 sigma threshold"]
    SCC["HEURISTIC<br/>7 deterministic detectors<br/>cross-referencing all sources"]
  end

  subgraph Serving ["Serving Layer"]
    API["FastAPI REST API<br/>30 endpoints, 6 routers"]
    UI["React 19 + Vite 8<br/>9 pages, shadcn/ui, Chart.js"]
    RAG["Agentic Hybrid RAG<br/>MCP tools + Reflexion<br/>4-signal confidence fusion"]
  end

  subgraph MLOps ["MLOps - AWS"]
    MLF["MLflow v3.1.1<br/>RDS PostgreSQL + S3"]
    AWS["AWS Infrastructure<br/>RDS 18.4 + S3 bucket"]
    ARC["Artifact Registry<br/>7 artifacts + champion alias"]
  end

  subgraph SageMaker ["AWS SageMaker Inference"]
    SM["SageMaker Endpoint<br/>laad-xgb-champion<br/>XGBoost 1.7-1, ml.t2.medium"]
    CC["Cross-Check Call<br/>from ML Ensemble Layer"]
  end

  S1 & S2 & S3 & S4 & S5 & S6 & S7 --> G
  G -->|"gzip, acks=all"| Kafka
  Kafka --> KT
  Kafka --> KM
  KT --> C
  KM --> C
  EH --> PG
  MH --> PG
  CB --> CDB
  EH -->|"increment"| Redis
  MH -->|"increment"| Redis
  PG --> CLS
  PG --> ZSC
  PG --> SCC
  CLS --> API
  CLS --> CC
  CC --> SM
  ZSC --> API
  SCC --> API
  API --> UI
  CDB --> RAG
  UI --> RAG
  CLS -.->|"logged to"| MLF
  ZSC -.->|"logged to"| MLF
  SCC -.->|"logged to"| MLF
  MLF --> AWS
  AWS --> ARC

  classDef source fill:#1e3a5f,stroke:#60a5fa,color:#ffffff;
  classDef gen fill:#1a1a2e,stroke:#a78bfa,color:#ffffff;
  classDef kafka fill:#231f20,stroke:#f97316,color:#ffffff;
  classDef consumer fill:#1e293b,stroke:#34d399,color:#ffffff;
  classDef storage fill:#0f766e,stroke:#14b8a6,color:#ffffff;
  classDef redis fill:#7c2d12,stroke:#f59e0b,color:#ffffff;
  classDef detect fill:#581c87,stroke:#a78bfa,color:#ffffff;
  classDef serve fill:#1f2937,stroke:#6b7280,color:#ffffff;
  classDef mlops fill:#7c2d12,stroke:#f59e0b,color:#ffffff;
  classDef sagemaker fill:#1e3a5f,stroke:#ff9900,color:#ffffff;

  class S1,S2,S3,S4,S5,S6,S7 source;
  class G,AI,EM gen;
  class KT,KM kafka;
  class C,DED,EH,MH,CB,DLQ consumer;
  class PG,CDB storage;
  class R1,R2,R3,R4,R5,R6,R7,R8 redis;
  class CLS,ZSC,SCC detect;
  class API,UI,RAG serve;
  class MLF,AWS,ARC mlops;
  class SM,CC sagemaker;
```

**Pipeline flow:** 7 log sources → continuous Kafka producer (gzip, acks=all) → 2 topics (3 partitions each) → consumer deduplicates (Redis SET + 10K LRU), parses via 7 source-specific parsers, dual-writes to PostgreSQL + ChromaDB, routes failures to Redis Stream DLQ with exponential backoff. A 3-layer detection engine runs every 30s against time-windowed data. FastAPI serves [30 endpoints](docs/api-reference.md) consumed by the React dashboard and Agentic Hybrid RAG assistant. An XGBoost model deployed on AWS SageMaker provides live cross-check inference.

---

## Engineering Highlights

| Area | Decision | Why |
| --- | --- | --- |
| **Anomaly Detection** | 3-layer ensemble: XGBoost + Isolation Forest + Z-Score + Heuristic + SageMaker cross-check | Defense in depth - ML catches 8-class patterns with purged time-series CV and a temporal-holdout macro-F1, Z-Score detects drift without models, Heuristic is the always-on safety net, SageMaker validates predictions live |
| **Messaging** | Apache Kafka (KRaft) with gzip, acks=all, 7-day retention | Decouples ingestion from processing - zero data loss on restart, offset replay for backfill |
| **RAG Pipeline** | LangChain + ChromaDB + cross-encoder reranking + 4-signal confidence fusion | Self-hosted vector store keeps data private; 4-signal fusion prevents hallucinated responses |
| **MLOps** | MLflow v3 on AWS (RDS + S3) with champion aliases | Full experiment lineage, auto-retrain on corruption, 7 artifacts tracked per MLflow 3.x API |
| **Deployment** | Terraform (10 modules, 114 resources + 6 bootstrap) + ECS Fargate + SageMaker + CI/CD | Full IaC with automated pipelines, zero-downtime deployments, 30 Terraform test runs (104 asserts) |
| **Data Storage** | PostgreSQL 16 with JSONB + unified events/metrics tables | Adding a log source = new parser - no schema changes, no detector modifications |
| **Distributed Coordination** | 8 Redis patterns from a single connection pool | Rate limiting, dedup, locking, Pub/Sub, caching, DLQ, analytics - all gracefully degrade |
| **Container Strategy** | Multi-stage Docker + health check cascading | 17 services (13 app, 4 test), 7 named volumes, profile-based separation, frontend in ~25MB nginx image |
| **Testing** | pytest (10 tiers) + vitest + Playwright + Terraform test + checkov | 1,846 tests across all layers, CI-gated at every PR |

---

## Key Metrics at a Glance

| Category | Metric | Value |
| --- | --- | --- |
| **Scale** | Log sources | 7 simultaneous |
| | ATMs monitored | 10 ATMs + 3 Servers |
| | Messages processed | 2.5M events, 100+ msgs/sec (live pipeline; committed demo seed = 56.9K events - see [Metrics provenance](../README.md#key-metrics)) |
| | Tables / Views / Indexes | 10 + 3 + 15 |
| | Docker services | 13 app + 4 test |
| | Terraform resources | 114 across 10 modules (+6 bootstrap) |
| **ML & Detection** | Anomaly types | 7 known (A1-A7) + UNKNOWN |
| | Detection layers | 3 (ML_ENSEMBLE + ZSCORE + HEURISTIC) + SageMaker cross-check |
| | ML features | 48 engineered (46 for IF) |
| | XGBoost CV accuracy | Purged time-series CV; temporal-holdout macro-F1 logged per run |
| | Isolation Forest precision | Held-out precision/recall/F1 at the calibrated gate, logged per run |
| | External-config evaluation | macro-F1 0.93 on an unseen generator configuration (seed 43, shifted mix) |
| | RAG confidence fusion | 4 signals, uncertainty-weighted average (static calibrated weights) |
| **Infrastructure** | API endpoints | 30 across 6 routers |
| | Frontend pages | 9 (React 19 + Vite 8 + Tailwind v4) |
| | Redis patterns | 8 distinct |
| | LLM providers | 1 (W&B Serverless Inference) |
| **Testing** | Total tests | 1,846 (base 1,802) |
| | Backend (pytest) | 1,311 expanded across 10 tiers (1,267 base + 44 param) |
| | Frontend (vitest) | 495 across 55 suites |
| | E2E (Playwright) | 10 across 5 specs |
| | Terraform runs | 30 runs (104 asserts) across 12 files |
| **Deployment** | CI/CD pipelines | 3 (CI, CD, CD-SHOULD-DEPLOY) |
| | Cloud services | 5 (ECS, RDS, S3, SageMaker, Secrets Manager) |
| | AWS infrastructure modules | 10 Terraform modules |

---

## Demos

### AWS Infrastructure - VPC, ECS, SageMaker, CI/CD

Multi-AZ VPC with ECS Fargate, Kafka on EC2, RDS PostgreSQL for MLflow, SageMaker inference endpoint, and automated CI/CD with Terraform.

| | |
| --- | --- |
| ![VPC with public/private subnets across 2 AZs](docs/demos/vpc.png) | **VPC topology** - 10.0.0.0/16, 2 AZs, public + private subnets, NAT Gateway, Internet Gateway. All application traffic isolated in private subnets. |
| ![ECS Fargate cluster](docs/demos/ecs-cluster.png) | **ECS Fargate cluster** - API and Consumer services in ACTIVE state, each with 2 desired tasks across AZs. Rolling updates, health check grace period, CloudWatch logs. |
| ![Application Load Balancer](docs/demos/ec2-alb.png) | **Application Load Balancer** - routes traffic to ECS Fargate tasks in private subnets across both AZs for high availability. |
| ![Kafka broker on EC2](docs/demos/ec2-kafka.png) | **Kafka broker on EC2** - deployed alongside Redis and ChromaDB on EC2 instances in private subnets. |
| ![CloudFront distribution](docs/demos/cloudfront.png) | **CloudFront distribution** - serves the React frontend from S3 with edge caching and HTTPS. |
| ![SageMaker endpoint InService](docs/demos/sagemaker.png) | **SageMaker endpoint** - `laad-xgb-champion`, InService on ml.t2.medium, XGBoost 1.7-1 container, 8-class softmax probabilities. |
| ![Least-privilege IAM roles](docs/demos/iam-roles.png) | **IAM roles** - 4 least-privilege roles: GitHub Actions OIDC, ECS execution, ECS task, SageMaker execution. |
| ![Secrets Manager](docs/demos/secrets-manager.png) | **Secrets Manager** - 8 secrets injected into ECS containers via task definition. No hardcoded credentials. |
| ![S3 bucket inventory](docs/demos/s3-buckets.png) | **S3 buckets** - 3 buckets: frontend hosting, MLflow artifacts, Terraform state (versioned). |
| ![Terraform state versioning](docs/demos/s3-terraform-state-versioning.png) | **Terraform state** - locked via DynamoDB, versioned via S3. Full point-in-time recovery for all 10 modules. |

### CI/CD Pipeline

![CI pipeline](docs/demos/ci.png) | ![CD pipeline](docs/demos/cd.png)
---|---
CI - Python lint, checkov, pytest (1,311 expanded [1,267 base + 44 param]), vitest (495), Playwright E2E (10) | CD - Terraform plan → apply → ECS rolling update on merge to main

![CD-SHOULD-DEPLOY gate](docs/demos/cd-should-deploy.png) | ![Terraform apply](docs/demos/terraform.png)
---|---
CD-SHOULD-DEPLOY - path-based filter skips infra when only docs change | Terraform plan/apply - automated via GitHub Actions OIDC, 10 modules, 114 resources (+6 bootstrap)

### Platform Walkthrough

<video src="https://github.com/user-attachments/assets/6d4f310c-e771-402c-956c-e5348305595f" title="Architecture overview animation showing end-to-end system flow from 7 log sources through Kafka to the React dashboard" controls></video>

> **Architecture Overview** - 8 log emitters (ATM events, hardware sensors, GCP Cloud Metrics, etc.) emitting into Kafka (KRaft) topics, the kafka-consumer service ingesting into PostgreSQL and ChromaDB, the detection engine scoring anomalies and publishing to Redis Pub/Sub, and the React dashboard displaying real-time analytics with auto-refresh.

### 3-Layer Anomaly Detection

<video src="https://github.com/user-attachments/assets/e3a59f59-8d6f-419b-87da-e520be77ccf6" title="3-layer anomaly detection engine animation showing ML ensemble, z-score, and heuristic filtering in the anomaly list" controls></video>

> **3-Layer Detection Engine** - ML_ENSEMBLE → ZSCORE → HEURISTIC pipeline: scored anomalies appear in the UI with type label (A1-A7 or UNKNOWN), severity (CRITICAL/HIGH/MAJOR), detector origin, model confidence score, and structured explanation.

### Agentic Hybrid RAG Diagnostic Assistant

<video src="https://github.com/user-attachments/assets/aad8a189-0d2e-4de0-9a8f-ff04e8dc6ba3" title="Agentic Hybrid RAG diagnostic assistant animation showing a conversation with confidence breakdown and citation grounding" controls></video>

> **Agentic Hybrid RAG** - End-to-end diagnostic conversation: ChromaDB retrieval → cross-encoder reranking → LLM response with verbalized confidence → reflexion (self-critique) → final answer with source citations.

### Real-Time Analytics Dashboard

<video src="https://github.com/user-attachments/assets/19d7ede8-d000-4e01-bfec-714f206448a7" title="Real-time analytics dashboard animation showing Chart.js visualizations with KPI cards and metric filters" controls></video>

> **Analytics Dashboard** - 4 KPI cards polling every 5 seconds, Bar/Line/Doughnut Chart.js visualizations, 5 time range options with adaptive bucket resolution.

### Kafka Ingestion Pipeline

<video src="https://github.com/user-attachments/assets/faf59298-5710-4a79-84d8-fbdafdcf789d" title="Kafka pipeline animation showing message flow through deduplication, processing, and dead letter queue" controls></video>

> **Kafka Pipeline** - gzip-compressed messages on `atm-events`/`atm-metrics` topics → hybrid deduplicator (Redis SET + 10K LRU, 1h TTL) → batch processing (max.poll.records=500) → failed messages retry 3× before Redis Stream DLQ.

### MLflow on AWS

<video src="https://github.com/user-attachments/assets/1807441a-6208-43cf-984d-8a8452212df7" title="AWS MLflow integration animation demonstrating experiment tracking on RDS and model registry with champion aliases" controls></video>

> **AWS MLflow** - Experiments tracked against RDS PostgreSQL 18.4 with model artifacts stored in S3. Shows experiment runs, logged metrics, and the model registry with `champion` alias promotion.

---

## Component Deep Dives

### Kafka Message Bus

Apache Kafka (KRaft mode, no ZooKeeper) serves as the central message bus, decoupling log generation from ingestion. The system uses **confluentinc/cp-kafka:7.5.0** with KRaft (no ZooKeeper dependency), 3 partitions per topic, 7-day retention, and gzip compression.

**Why Kafka over Redis PubSub?** Kafka persists to disk with configurable retention (7 days) and offset replay for backfill. Redis PubSub loses messages with no active subscriber. 3 partitions/topic enable parallel consumption with ordering. At-least-once delivery via manual offset commits + hybrid dedup = zero data loss on restart.

**Producer Configuration:**

| Parameter | Setting | Rationale |
| --- | --- | --- |
| `acks` | `all` | Every message confirmed by all in-sync replicas before the produce call returns. Zero data loss even if the leader crashes mid-write. |
| `compression.type` | `gzip` | ~65% compression ratio on ATM log JSON - reduces broker network I/O and storage. Consumer decompresses transparently. |
| `retries` | `5` | Automatic retry on transient broker errors (leader election, network glitches). Idempotent producer prevents duplicates. |
| `batch.size` | `16384` (16 KB) | Small batches suit the ~1–3 KB average ATM log message - accumulates enough for gzip efficiency without adding meaningful latency. |
| `linger.ms` | `10` | Waits up to 10ms to fill a batch before sending. Balances throughput (gzip compresses more rows per batch) against per-message latency. |
| `max.in.flight.requests.per.connection` | `1` | Guarantees strict ordering - a message cannot overtake another in the same partition even on retry. |
| `message.max.bytes` | `1048588` | Accommodates outlier ATM log entries without rejecting oversized messages. |

**Consumer Configuration:**

| Parameter | Setting | Rationale |
| --- | --- | --- |
| `enable.auto.commit` | `False` | Manual offset commits after handler success - no data loss on consumer restart |
| `max.poll.records` | `500` | Bounds per-iteration processing time. At ~3 KB/record, 500 records = ~1.5 MB batch, well within the 2 MB fetch.max.bytes default. |
| `max.poll.interval.ms` | `300000` (5 min) | Consumer must call poll() within this interval or be considered dead. 500 records with handlers fit comfortably under this. |
| `heartbeat.interval.ms` | `3000` | Fast failure detection. If the consumer crashes, the group rebalances within 3 heartbeats (~9s). |
| `session.timeout.ms` | `30000` (30s) | Coordinator marks consumer dead after 30s without heartbeats. Matches the 3× heartbeat interval convention. |
| `auto.offset.reset` | `earliest` | On first join or offset commit failure, consumer starts from the oldest available message - safe for backfill and recovery. |
| `group.id` | `group-laad-consumer` | Shared group ID enables consumer group rebalancing across multiple consumer instances (though currently a single instance). |

**2 Topics, 3 Partitions Each:**

| Topic | Partitions | Purpose | Retention |
| --- | --- | --- | --- |
| `atm-events` | 3 | Structured event messages (card insertions, transactions, errors, etc.) with JSONB payloads | 7 days (log compaction via `delete.retention.ms=604800000`) |
| `atm-metrics` | 3 | Numeric time-series metric readings (temperature, response time, memory, etc.) | 7 days (same retention as events) |

**Message Flow at the Consumer:**

1. **Poll** - `consumer.poll(timeout_ms=1000)` fetches up to 500 records from assigned partitions
2. **Deserialize** - Each record is parsed from UTF-8 JSON. Malformed messages route immediately to the Dead Letter Queue
3. **Hybrid Deduplication** - Each `message_id` (UUID4) is checked against Redis SET (1h TTL) and an in-memory 10K LRU OrderedDict. If found in either → skip. If new → add to both and proceed
4. **Topic Routing** - `atm-events` → `event_handler.py` (parses 7 event types - see [Data Dictionary](docs/Data Dictionary/) for schema definitions, writes to PostgreSQL `events` table + ChromaDB buffer). `atm-metrics` → `metric_handler.py` (writes to PostgreSQL `metrics` table)
5. **Manual Commit** - Only after both handler writes succeed. If the handler fails, the consumer does NOT commit, and the message is reprocessed on next poll
6. **Dead Letter Queue** - Failed messages (max 3 retries, 5s→10s→20s exponential backoff) are stored in a Redis Stream for manual inspection and replay

**Error Handling Flow:**

```mermaid
flowchart TD
    POLL["consumer.poll()<br/>Up to 500 records, 1s timeout"] --> DESER["JSON deserialize<br/>UTF-8 decode"]

    DESER --> VALID{"Valid JSON?"}
    VALID -->|"No"| DLQ["XADD fails_to_dlq<br/>Stream-based dead<br/>letter queue"]
    DLQ --> COMMIT_DLQ["commit()<br/>Skip poison pill"]

    VALID -->|"Yes"| DEDUP{"Dedup check<br/>Redis SET + 10K LRU"}

    DEDUP -->|"Duplicate"| SKIP["Mark seen, skip<br/>Already processed"]
    SKIP --> COMMIT_SKIP["commit()<br/>Move past dup"]

    DEDUP -->|"New message"| HANDLER["Route to handler<br/>event_handler / metric_handler"]

    HANDLER --> SUCCESS{"Handler<br/>success?"}

    SUCCESS -->|"Yes"| COMMIT_OK["commit()<br/>Save offset"]
    SUCCESS -->|"No"| RETRY{"Retry<br/>counter &lt; 3?"}

    RETRY -->|"Yes"| REQUEUE["Re-queue to<br/>next poll()<br/>Exponential backoff<br/>5s → 10s → 20s"]
    RETRY -->|"No"| DLQ_RETRY["XADD to dlq stream<br/>Max retries exceeded"]
    DLQ_RETRY --> COMMIT_DLQ2["commit()<br/>Don't block on<br/>poison messages"]

    COMMIT_OK --> FAIL_COMMIT{"Commit<br/>succeeded?"}
    FAIL_COMMIT -->|"No"| ABORT["abort, retry<br/>on next poll"]
    FAIL_COMMIT -->|"Yes"| DONE["✓ Message processed"]

    classDef poll fill:#1e293b,stroke:#34d399,color:#ffffff;
    classDef process fill:#1e293b,stroke:#60a5fa,color:#ffffff;
    classDef error fill:#1e293b,stroke:#ef4444,color:#ffffff;
    classDef done fill:#1e293b,stroke:#fbbf24,color:#ffffff;

    class POLL poll;
    class DESER,DEDUP,HANDLER process;
    class DLQ,DLQ_RETRY,ABORT error;
    class DONE done;
```

**ChromaDB Buffer:** Per-ATM sliding window of 10 events. When the buffer fills, events are semantically chunked (LangChain SemanticChunker) and embedded (Ollama `nomic-embed-text`, 768-dim) before upserting to ChromaDB's `atm_logs` collection. This batch-vectorisation keeps embedding API calls efficient and ensures the RAG system has recent ATM context.

**Throughput characteristics:** ~100 messages/sec sustained on a single consumer. gzip reduces ~250 KB/s raw JSON to ~85 KB/s on the wire. Broker stores ~3.5 GB/day uncompressed, ~1.2 GB/day on disk with gzip.

---

### Database Design

PostgreSQL 16 (Alpine) with a lean data lake design - unified `events` and `metrics` tables with JSONB payloads, plus dedicated tables for anomalies and RAG data. The schema follows a **schema-on-read** philosophy: new log sources require only a new parser - no schema migrations, no detector modifications.

**Core Tables:**

| Table | Purpose | Key Columns | Row Count |
| --- | --- | --- | --- |
| `atms` | ATM device registry | `atm_id` (PK), `os_version`, `location_code` | Per-ATM |
| `events` | Structured ATM event messages | `id` (PK, BIGSERIAL), `timestamp`, `atm_id` (FK), `event_type`, `severity`, `payload` (JSONB) | Per Request |
| `metrics` | Numeric time-series readings | `id` (PK, BIGSERIAL), `timestamp`, `entity_id`, `metric_name`, `metric_value`, `payload` (JSONB) | Per Request |
| `anomalies` | Detection engine results | `id` (PK), `detected_at`, `anomaly_type`, `atm_id` (FK), `model_confidence_score`, `severity`, `sources_involved` (JSONB), `is_active`, `is_starred` | By detection |
| `ingestion_errors` | Failed message log | `id` (PK), `timestamp`, `source`, `error_detail`, `raw_input` | Trace-level |
| `rag_queries` / `rag_feedback` | RAG history + user feedback | Full query + response + user rating | Per conversation |
| `users` / `retention_config` | Auth + retention policy | Hashed passwords, single-row retention window | Per user / global |

**Indexing Strategy (15 B-tree indexes, 6 composite):**

| Index | Columns | Purpose | Pattern |
| --- | --- | --- | --- |
| `idx_users_username` | `username` | Login lookup | Equality |
| `idx_events_correlation` | `correlation_id` | Correlate event chains | Equality |
| `idx_events_atm_time` | `atm_id`, `timestamp` | ATM-scoped time-window analysis | Composite range |
| `idx_events_transaction` | `transaction_id` | Transaction joins | Equality |
| `idx_events_source` | `source` | Filter events by log source | Equality |
| `idx_metrics_entity_time` | `entity_id`, `timestamp` | Entity-scoped metric ranges | Composite range |
| `idx_metrics_name_time` | `metric_name`, `timestamp` | Metric-scoped time ranges | Composite range |
| `idx_metrics_source` | `source` | Filter metrics by source | Equality |
| `idx_anomalies_atm` | `atm_id` | Filter anomalies by ATM | Equality |
| `idx_anomalies_active_time` | `is_active`, `detected_at` | Active-anomaly recent window | Composite range |
| `idx_anomalies_correlation` | `correlation_id` | Anomaly-event correlation | Equality |
| `idx_anomalies_type_time` | `anomaly_type`, `detected_at` | Type-scoped recency | Composite range |
| `idx_rag_queries_user` | `user_id`, `created_at` | Per-user RAG history | Composite range |
| `idx_rag_agent_traces_query` | `query_id` | Trace lookup per query | Equality |
| `idx_rag_feedback_query` | `query_id` | Feedback per query | Equality |

**Unified Analysis View:**

The `v_unified_analysis` view merges events and metrics via `COALESCE` field normalization, providing a single query target for the ML detection engine:

```sql
CREATE VIEW v_unified_analysis AS
SELECT
    COALESCE(e.timestamp, m.timestamp) AS timestamp,
    COALESCE(e.atm_id, m.entity_id) AS entity_id,
    e.event_type,
    e.severity,
    m.metric_name,
    m.metric_value
FROM events e
FULL OUTER JOIN metrics m ON e.atm_id = m.entity_id
    AND e.timestamp = m.timestamp;
```

**Connection Pool Management:**

| Parameter | Value | Purpose |
| --- | --- | --- |
| `DB_POOL_MIN` | 2 | Keep 2 connections warm for low-latency API responses |
| `DB_POOL_MAX` | 10 | Per-process upper bound; 4 workers + consumer + generator + MCP = 70 worst case |
| `retry_backoff` | 3 retries, exponential | Covers transient RDS failover, load spikes |
| `PoolClass` | `ThreadedConnectionPool` | Thread-safe - shared by API (4 uvicorn workers) and consumer (single process) via import |
| `health_check` | `pg_isready` in Docker Compose | Container-level dependency resolution before service starts |

**Retention Cleanup:**

Events and metrics older than the configured retention window (default 7 days) are deleted hourly in **batches of 5,000 rows** to avoid long-running row locks:

```sql
DELETE FROM events
WHERE id IN (
    SELECT id FROM events
    WHERE timestamp < NOW() - INTERVAL '7 days'
    LIMIT 5000
);
```

Unresolved anomalies (`is_active = 1`) are preserved regardless of age - the detection engine may need historical context for cross-referencing.

**Why not TimescaleDB?** PostgreSQL with proper indexing handles 100+ msg/sec with sub-100ms queries (live-instance figures from the commissioning deployment - see [Metrics provenance](../README.md#key-metrics); no committed load-test artifact). The unified view pattern provides the time-window semantics TimescaleDB hypertables would enforce, without adding an extension dependency. If throughput grows 10×, adding `PARTITION BY RANGE (timestamp)` is a single DDL statement away.

**Entity-Relationship Diagram:**

```mermaid
erDiagram
    atms ||--o{ events : "atm_id (FK)"
    atms ||--o{ anomalies : "atm_id (FK)"
    atms ||--o{ metrics : "entity_id maps to atm_id"

    atms {
        int atm_id PK
        varchar os_version
        varchar location_code
    }

    events {
        bigint id PK
        timestamp timestamp FK "idx_events_timestamp"
        int atm_id FK "idx_events_atm_id"
        varchar event_type
        varchar severity
        jsonb payload
    }

    metrics {
        bigint id PK
        timestamp timestamp FK "idx_metrics_timestamp"
        varchar entity_id
        varchar metric_name
        float metric_value
        jsonb payload
    }

    anomalies {
        int id PK
        timestamp detected_at "idx_anomalies_detected_at"
        varchar anomaly_type "idx_anomalies_type"
        int atm_id FK "idx_anomalies_atm_id"
        float model_confidence_score
        int severity
        jsonb sources_involved
        boolean is_active "idx_anomalies_active"
        boolean is_starred
    }

    users ||--o{ rag_queries : "user_id (FK)"
    users ||--o{ rag_feedback : "user_id (FK)"

    users {
        int id PK
        varchar username
        varchar hashed_password
        boolean is_admin
    }

    rag_queries {
        int id PK
        int user_id FK
        text query_text
        text response_text
        timestamp created_at "idx_rag_timestamp"
    }

    rag_feedback {
        int id PK
        int user_id FK
        int query_id
        int rating
        text comment
    }
```

---

### 3-Layer Anomaly Detection Engine

The core detection system combines ML, statistical analysis, and deterministic rules to identify all 7 known anomaly types (A1-A7) plus novel UNKNOWN patterns. Runs every 30 seconds against configurable time-windowed data (default 600s).

```mermaid
flowchart TD
  subgraph Window ["Data Window (600s configurable via ML_WINDOW_SECONDS)"]
    Q["v_unified_analysis query<br/>>=5 rows required"]
    FE["Feature extraction<br/>48 features in 7 groups"]
    BU["RollingBaseline update<br/>20-vector history"]
  end

  subgraph Layer1 ["Layer 1: ML_ENSEMBLE (Primary)"]
    IF["Isolation Forest<br/>score_samples(features_46dim)"]
    IF_ANOM{"IF score <= calibrated<br/>threshold?"}
    XGB["XGBoost<br/>predict_proba(features_48dim)"]
    HIGH{"confidence >= 0.70<br/>&& class != NORMAL?"}
    UNKNOWN{"XGB class == NORMAL?"}
    SAVE1["Save anomaly (ML_ENSEMBLE)"]
  end

  subgraph Layer2 ["Layer 2: ZSCORE (Proactive)"]
    ZR["Compute Z-scores<br/>vs rolling 20-window median"]
    MAXZ{"max|z| > 3.0?"}
    SAVE2["Save UNKNOWN (ZSCORE)"]
  end

  subgraph Layer3 ["Layer 3: HEURISTIC (Fallback)"]
    DET["detect_anomalies_from_window()<br/>7 deterministic detectors"]
    DEDUP{"_is_active() check<br/>10-min dedup window"}
    SAVE3["Save anomaly (HEURISTIC)"]
  end

  Q --> FE --> BU
  FE --> IF
  IF --> IF_ANOM
  IF_ANOM -->|"yes"| XGB
  IF_ANOM -->|"no"| ZR
  XGB --> HIGH
  HIGH -->|"yes"| SAVE1
  HIGH -->|"no"| UNKNOWN
  UNKNOWN -->|"yes"| SAVE1
  UNKNOWN -->|"no"| ZR
  BU --> ZR
  ZR --> MAXZ
  MAXZ -->|"yes"| SAVE2
  MAXZ -->|"no"| DET
  SAVE1 & SAVE2 --> DET
  DET --> DEDUP
  DEDUP -->|"new"| SAVE3
  DEDUP -->|"active"| END["Cycle complete"]
```

**Why 3 layers?** Defense in depth - each layer has independent failure modes. ML_ENSEMBLE catches known/novel patterns with purged time-series CV and temporal holdout (prior run: 99.0% CV accuracy, 0.94 temporal-holdout macro-F1, 0.93 on an unseen generator configuration). ZSCORE detects statistical distribution shifts without any model dependency. HEURISTIC is the always-active safety net using deterministic multi-source correlation.

**Feature Engineering - 48 Features in 7 Groups:**

| Group | Features | Description |
| --- | --- | --- |
| **Metric Statistics** | 16 | Per-metric min/max/mean/std for each metric_name in the window (`time_taken_mean`, `memory_usage_std`, `cpu_load_max`, etc.) |
| **Percentile Metrics** | 9 | P50/P75/P90/P95/P99 for latency metrics + rolling window percentiles |
| **Temporal Features** | 5 | Hour of day, day of week, time since last event, event frequency, window position |
| **Event Counts** | 10 | Per-event-type counts (`CARD_INSERT_count`, `CASSETTE_EMPTY_count`, `ERROR_count`, etc.) |
| **Severity Scores** | 2 | Weighted severity sum, max severity in window |
| **Cross-Source Flags** | 4 | Kafka status flag, multi-source correlation count, network status, hardware alert count |
| **Anomaly History** | 3 | Recent anomaly count (last 30/60/300s), per-type recency |

Isolation Forest uses a **46-feature subset** (selected by XGBoost feature importance - drops 3 low-importance metric features) to reduce noise in the unsupervised path.

**Layer 1 - ML_ENSEMBLE (Primary):** Two independent feature paths (XGBoost: 48-dim, IF: 43-dim). Decision flow:

- IF score ≤ calibrated threshold (artifact `if_unknown_threshold.json`, e.g. -0.4990) → XGBoost predict_proba
  - Known anomaly if `class != NORMAL` and `confidence >= 0.70` → save as detected type (A1-A7)
  - Novel pattern if `class == NORMAL` but `IF score <= -0.4990` (F1-maximizing threshold) → save as UNKNOWN
- IF score above the calibrated threshold → propagate to Layer 2 (may still be caught by ZSCORE)

**Layer 2 - ZSCORE (Proactive):** Rolling 20-vector per-feature median/std baseline, completely independent of ML models. `z_i = (x_i - median_i) / std_i`. Features with `|z| > 3.0` are flagged. Confidence = `min(|z|/5.0, 1.0)`. This layer catches distribution shifts the models weren't trained on - concept drift, new hardware behaviours, environmental changes.

**Layer 3 - HEURISTIC (Fallback):** 7 deterministic detectors, always active, zero model dependency:

| Detector | Triggers For | Pattern |
| --- | --- | --- |
| Network Timeout | A1 | ≥3 occurrencees of NETWORK_DISCONNECT + Kafka Offline + TIMEOUT within window |
| Cash Cassette | A2 | CASSETTE_EMPTY event + Kafka OutOfService metric + TPS=0 |
| JVM Memory | A3 | Rising heap (≥50% increase) + OOM events, server-type entity |
| Container Restart | A4 | Restart counter > 0 + ≥2 STARTUP/FATAL events, server-type entity |
| Response Time | A5 | ≥2 metrics with response_time > 3000ms + success_rate < 90% |
| OS Memory | A6 | memory_usage >= 90% OR >30% increase + ThreadAbortException, server-type entity |
| Out-of-Order | A7 | Offset gaps in Kafka + null event fields + malformed values |

Cross-layer dedup via `(anomaly_type, atm_id)` pairs ensures the same anomaly isn't saved twice across layers. A 10-min dedup window prevents repeated saves across 30s detection cycles.

**SageMaker Cross-Check:** After ML ensemble detection, a call to the SageMaker endpoint validates the prediction - an identical XGBoost model (48 features, 8 classes) on ml.t2.medium providing independent cloud-side verification. The cross-check is logged alongside the local prediction for audit and model drift monitoring but does NOT override the primary detection decision.

### 7 anomaly types

A1 (CRITICAL) - Network Timeout Cascade: ≥3 of NETWORK_DISCONNECT + Kafka Offline + TIMEOUT.
A2 (CRITICAL) - Cash Cassette Empty: CASSETTE_EMPTY + Kafka OutOfService + 0 TPS.
A3 (MAJOR) - JVM Memory Leak: rising heap ≥50% + OOM, 40% server.
A4 (MAJOR) - Container Restart Loop: restart>0 + ≥2 STARTUP/FATAL, 40% server.
A5 (MAJOR) - Response Time Spike: ≥2 Kafka RT > 3000ms + success < 90%.
A6 (MAJOR) - OS Memory Pressure: memory ≥ 90% OR >30% increase + ThreadAbortException, 40% server.
A7 (HIGH) - Out-of-Order Kafka: offset gaps + null fields + malformed values.
UNKNOWN (HIGH): IF score ≤ -0.4990 OR Z > 3 sigma.

> For detailed signal-level specifications, correlation IDs, and cross-channel correlation opportunities, see the [Anomaly Detection Guide](docs/anomaly_detection_guide.md).

---

### ML Training & MLOps

```mermaid
flowchart TD
  subgraph Data ["Data Preparation"]
    SYNTH["Synthetic Training Data<br/>training_data.json<br/>2.6M rows, 6h, all 8 classes"]
    WIN["Sliding Windows<br/>60s window, 30s step<br/>Min 5 rows per window"]
    FE["Feature Extraction<br/>48 features per window"]
  end

  subgraph Training ["Model Training"]
    XGB_TRAIN["XGBoost Classifier<br/>100 estimators, max_depth=6<br/>lr=0.1, subsample=0.8"]
    CV["Purged time-series CV<br/>Up to 5 folds<br/>metrics logged per run"]
    BAL["Class Balancing<br/>sample_weight = normal_count / class_count"]
    IF_TRAIN["Isolation Forest<br/>Grid search 9 fits<br/>n_estimators=200"]
    FS["Feature Selection<br/>XGBoost importance -> 46/48<br/>for IF subset"]
    TC["Threshold Calibration<br/>F1-maximizing sweep<br/>200 thresholds -> -0.4990"]
  end

  subgraph Registry ["Model Registry (MLflow)"]
    SAVE["7 Artifacts<br/>xgb, if, scaler, encoder,<br/>feature names, indices, threshold"]
    REG["Register Models<br/>atm-xgb-classifier<br/>atm-isolation-forest"]
    ALIAS["champion Alias<br/>MLflow 3.x API"]
    AWS["AWS Storage<br/>RDS PostgreSQL<br/>S3 Artifact Bucket"]
  end

  SYNTH --> WIN --> FE
  FE --> XGB_TRAIN --> BAL --> CV
  FE --> IF_TRAIN --> FS --> TC
  TC & CV --> SAVE --> REG --> ALIAS --> AWS
```

**Training Data:**

The synthetic training dataset (`training_data.json`) covers 6 hours of simulated ATM operations with injected anomalies (injection periods tuned so every rare class has ≥50 training windows):

| Attribute | Value |
| --- | --- |
| Total rows | 2,593,085 |
| Time span | 6 hours |
| Window size | 60 seconds |
| Window step | 30 seconds |
| Total windows (≥5 rows) | 7,192 |
| Classes | 8 (NORMAL + A1-A7) |
| Features per window | 48 (full), 46 (IF subset) |
| Class balancing | `sample_weight = normal_count / class_count` |

**Historical Cross-Validation Results (earlier StratifiedKFold run; current pipeline logs purged time-series CV and temporal holdout per run):**

| Class | Precision | Recall | F1-Score | Support |
| --- | --- | --- | --- | --- |
| NORMAL | 0.990 | 0.999 | 0.995 | 6,480 |
| A1 (Network Timeout) | 0.967 | 0.983 | 0.975 | 74 |
| A2 (Cash Cassette) | 1.0 | 0.990 | 0.995 | 131 |
| A3 (JVM Memory Leak) | 0.991 | 0.975 | 0.983 | 179 |
| A4 (Container Restart) | 0.867 | 0.722 | 0.788 | 27 |
| A5 (Response Time Spike) | 0.981 | 0.944 | 0.962 | 69 |
| A6 (OS Memory Pressure) | 1.0 | 0.933 | 0.966 | 144 |
| A7 (Out-of-Order Kafka) | 0.972 | 0.500 | 0.660 | 88 |
| **Macro avg** | **0.971** | **0.881** | **0.916** | **7,192** |
| **Weighted avg** | **0.990** | **0.990** | **0.989** | **7,192** |
| **CV accuracy (historical)** | | | **99.0% ± 0.2%** | |

**Temporal Holdout (last 20% of wall-clock, 1,442 windows):**

Windows from the final ~72 minutes never overlap the training window in time — the closest thing to "evaluating next week's data":

| Class | Precision | Recall | F1-Score | Support |
| --- | --- | --- | --- | --- |
| NORMAL | 0.989 | 0.999 | 0.994 | 1,272 |
| A1 (Network Timeout) | 1.0 | 1.0 | 1.0 | 14 |
| A2 (Cash Cassette) | 1.0 | 1.0 | 1.0 | 30 |
| A3 (JVM Memory Leak) | 1.0 | 0.983 | 0.992 | 60 |
| A4 (Container Restart) | 0.889 | 0.889 | 0.889 | 9 |
| A5 (Response Time Spike) | 1.0 | 1.0 | 1.0 | 15 |
| A6 (OS Memory Pressure) | 1.0 | 0.833 | 0.909 | 24 |
| A7 (Out-of-Order Kafka) | 1.0 | 0.556 | 0.714 | 18 |
| **Macro avg** | **0.985** | **0.908** | **0.937** | **1,442** |
| **Balanced accuracy** | | | **0.908** | |

The shipped champion is refit on all 7,192 windows after evaluation.

**Isolation Forest (unsupervised; metrics below are from the earlier fit-data evaluation run and are now logged on the held-out calibrated gate):**

| Metric | Value |
| --- | --- |
| AUC-ROC (grid-search validation) | 0.7809 |
| PR-AUC | 0.5969 |
| Precision | 94.0% |
| Optimal threshold (F1-maximizing) | -0.4990 |
| Thresholds evaluated | 200 (grid sweep) |
| Max F1 at threshold | 0.6057 |

**External-Configuration Evaluation (generator-config holdout):**

To guard against training-data circularity, the champion trained on the rebalanced dataset (seed 42, config A) was evaluated on an independent dataset generated with a different seed and shifted injection mix (seed 43, config B — rare classes made more frequent, common classes less). Results on 7,193 unseen windows: **XGBoost macro-F1 0.93** (balanced accuracy 0.91, accuracy 0.99), Isolation Forest precision **96.0%** (AUC-ROC 0.76, PR-AUC 0.47). The supervised layer generalizes across generator configurations — performance does not collapse when the injection schedule changes. A7 remains the hardest class (F1 0.66; recall 0.5-0.56 across all three evaluations — its out-of-order signature overlaps normal Kafka jitter), and is additionally covered by the deterministic heuristic layer.

**Hyperparameter Details:**

| Model | Parameter | Value | Tuning |
| --- | --- | --- | --- |
| XGBoost | `n_estimators` | 100 | Manual |
| | `max_depth` | 6 | Manual |
| | `learning_rate` | 0.1 | Manual |
| | `subsample` | 0.8 | Manual |
| | `colsample_bytree` | 0.8 | Manual |
| | `objective` | `multi:softprob` | Required for 8-class |
| | `eval_metric` | `mlogloss` | Standard |
| Isolation Forest | `n_estimators` | 200 | Grid search (9 fits) |
| | `max_samples` | `0.7` | Grid search |
| | `max_features` | `0.1` | Grid search |
| | `contamination` | `'auto'` | Not tuned; inference uses the calibrated score threshold |
| | `bootstrap` | `True` | Grid search |

**9 MLflow Artifacts:**

| Artifact | Type | Purpose |
| --- | --- | --- |
| `xgb_classifier.joblib` | Pickle | Trained XGBoost model (48 features, 8 classes) |
| `isolation_forest.joblib` | Pickle | Trained Isolation Forest model (46 features) |
| `label_encoder.joblib` | Pickle | Encodes anomaly type strings ↔ integers |
| `scaler.joblib` | Pickle | StandardScaler fitted on training data (48 dims) |
| `feature_names.json` | JSON | List of all 48 feature names in order |
| `if_feature_indices.json` | JSON | Indices of the 46 features used by IF |
| `if_unknown_threshold.json` | JSON | F1-maximizing optimal threshold (-0.4990) |
| `xgb_confusion_matrix.json` | JSON | Temporal-holdout 8×8 confusion matrix (same holdout as the temporal artifact) |
| `xgb_temporal_confusion_matrix.json` | JSON | Temporal-holdout 8×8 confusion matrix (final 20% of wall-clock) |

**MLflow MLOps Workflow:**

1. **Training** → MLflow experiment tracks params, metrics, and artifacts to RDS PostgreSQL (18.4)
2. **Registration** → Models registered as `atm-xgb-classifier` and `atm-isolation-forest` in MLflow Model Registry
3. **Champion Alias** → Best-performing run gets `champion` alias (MLflow 3.x API - replaces deprecated stage-based promotion)
4. **Artifact Storage** → Model binaries stored in S3 bucket (`laad-mlflow-artifacts`), versioned automatically
5. **Loading** → Model serving loads via `mlflow.pyfunc.load_model()` or direct `joblib` download from S3
6. **Auto-Retrain** → On startup, if artifacts are missing or corrupted, the system auto-launches retraining with the same pipeline
7. **Git Integration** → Every training run is tagged with the Git commit SHA for full reproducibility

---

### Agentic Hybrid RAG Diagnostic Assistant

An agentic hybrid RAG system: a LangGraph agent over 12 MCP tools routes between true-hybrid retrieval (`search_knowledge`: dense `nomic-embed-text` + BM25 sparse → RRF k=60 → temporal boost → cross-encoder `ms-marco-MiniLM-L-2-v2`), structured metric/anomaly queries, and the knowledge base, then the generator applies 4-stage reasoning (self-consistency, reflexion, citation grounding, verbalized confidence) with multi-signal confidence fusion. Exposed via `POST /api/rag/agent` in two modes - `hybrid` (deterministic tool selection) and `agentic` (free-form agent routing with grounding-gated re-retrieval). Uses a single env-driven OpenAI-compatible LLM provider - W&B Serverless Inference by default (`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`) - for all LLM calls (agent, generator, self-consistency, reflexion, RAGAS judge), so evaluation deltas are retrieval-only. Designed for diagnostic conversations around ATM anomalies - users ask about specific anomaly IDs, entities, time ranges, or symptoms.

> **Terminology:** *Hybrid retrieval* = dense + BM25 → RRF fusion inside `search_knowledge` (both modes). *Hybrid mode* = deterministic planner (`search_knowledge` + ≤1 structured tool, 0 planning LLM calls, never retries) · *Agentic mode* = free-form tool loop with grounding-gated retry (<0.6).

**Why ChromaDB over Pinecone?** Self-hosted in Docker - no per-vector API costs, 50K+ docs fit in RAM, log data never leaves the network. Local Ollama embedding (`nomic-embed-text`, 768-dim) eliminates network round-trip.

```mermaid
flowchart TD
  subgraph API ["RAG API"]
    Q["User Query"]
    AGENT["POST /api/rag/agent<br/>AgentMode: hybrid | agentic<br/>guard: rate limit → sanitize → cache"]
  end

  subgraph Graph ["LangGraph StateGraph (backend/src/rag/agent.py)"]
    SEL["Tool Selection<br/>parallel-first: search_knowledge always<br/>+ at most one structured tool"]
    EXEC["Execute MCP Tools<br/>max 2 rounds<br/>backstop SystemMessage"]
    GEN["Generator<br/>LLM_MODEL over fused evidence"]
  end

  subgraph Tools ["MCP Tools (12)"]
    KNOW["Vector<br/>search_knowledge<br/>Knowledge<br/>get_anomaly_class_info<br/>get_rag_collection_stats"]
    STRUC["Structured<br/>query_anomalies · get_anomaly<br/>get_machine_history · get_atm_metrics<br/>get_statistics · search_events<br/>get_error_context · get_atm_info<br/>compare_atms"]
  end

  subgraph Retrieval ["Retrieval Pipeline"]
    CDB[("ChromaDB + BM25 sparse pool<br/>dense top_k*3 + BM25 (k1=1.5, b=0.75) top_k*3<br/>5000-doc gate, 5-entry cache")]
    FILTER["RRF Fuse + Metadata Filter<br/>RRF k=60, anomaly type, atm_id, severity<br/>temporal boost (6h decay)"]
    CE["Cross-Encoder Reranking<br/>ms-marco-MiniLM-L-2-v2<br/>joint query+chunk scoring to top_k"]
  end

  subgraph Reasoning ["4-Stage Reasoning"]
    SC["Self-Consistency<br/>3 parallel samples @ temp=0.7<br/>3-gram Jaccard pairwise similarity"]
    VC["Verbalized Confidence<br/>LLM self-rating 0-1"]
    REFLEX["Reflexion (Self-Critique)<br/>Critique @ temp=0.2<br/>Regenerate @ temp=0.3"]
    CG["Citation Grounding<br/>Regex entity extraction<br/>verified against source chunks"]
  end

  subgraph Fusion ["Multi-Signal Confidence Fusion"]
    FUSE["Fused: 0.30*ret + 0.25*cons + 0.25*verb + 0.20*gnd"]
    LEVEL["HIGH >= 0.8<br/>MEDIUM >= 0.5<br/>LOW < 0.5"]
  end

  subgraph LLM ["LLM Provider (W&B Serverless Inference)"]
    WANDB["LLM_BASE_URL=https://api.inference.wandb.ai/v1<br/>LLM_MODEL=google/gemma-4-31B-it<br/>single model for all calls"]
    DEGRADE["Context-aware Degradation<br/>structured log extraction"]
  end

  Q --> AGENT --> SEL --> EXEC --> Tools
  EXEC --> CDB --> FILTER --> CE --> GEN
  GEN --> SC --> VC --> REFLEX --> CG --> FUSE --> LEVEL
  WANDB --> DEGRADE
  WANDB -.-> GEN
  CG -. "agentic: grounding < 0.6, retries left" .-> SEL
```

**Chunking & Embedding Strategy:**

The ChromaDB ingestion pipeline processes each ATM event through LangChain's `SemanticChunker` (threshold-based, not fixed-size) which splits log sequences into semantically coherent segments. Each chunk is embedded via Ollama's `nomic-embed-text` model (768-dimension vectors) using a local API call - no data leaves the local network. The `atm_logs` collection stores metadata alongside each embedding:

| Metadata Field | Source | Purpose in Filtering |
| --- | --- | --- |
| `atm_id` | Event source | Filter diagnostics to a specific ATM |
| `anomaly_type` | Detection engine | Scope by anomaly class |
| `severity` | Detection engine | Filter by CRITICAL/MAJOR/HIGH |
| `event_type` | Parser output | Match query topic |
| `timestamp` | Event timestamp | Temporal boost (6h half-life decay) |

**Query Processing Pipeline:**

1. **Agentic routing** - `POST /api/rag/agent` selects `AgentMode` (`hybrid` = deterministic tool choice, `agentic` = free-form). The LangGraph agent plans tool calls in parallel-first fashion: call `search_knowledge` always, plus at most one structured tool in the same response. (The legacy `classify_query_type()` keyword router and its PostgreSQL short-circuit were removed by the retrofit.)
2. **Tool execution** - Up to 2 rounds via the 12-tool MCP toolset (`search_knowledge`, 9 structured tools, 2 knowledge tools). Structured results are rendered into row-chunks (`row:{tool}:{index}`) in the evidence pool; a backstop `SystemMessage` stops iteration after the round cap. Agent LLM calls are capped (`agent_max_llm_calls`), after which the best-so-far answer is returned with `model_calls_truncated=true` - never an error.
3. **Grounding-gated re-retrieval** (agentic only, D13) - if the post-generation grounding score is < 0.6 and retries remain, the agent re-enters the graph with the reflexion critique, skipping tools that already returned evidence.
4. **Retrieval** (`retrieve(..., enable_hybrid=True)` by default) - dense ChromaDB query (`top_k*3`) + BM25 sparse pool (Okapi k1=1.5, b=0.75, `top_k*3`) fused via RRF (k=60), with metadata filter from extracted query entities; then temporal boost (6h half-life decay), cross-encoder rerank (`ms-marco-MiniLM-L-2-v2`), truncate to `[:top_k]`. Hybrid disables above a 5000-doc collection gate; the sparse pool uses a 5-entry cache.
5. **Cross-Encoder Reranking** - `ms-marco-MiniLM-L-2-v2` jointly scores each (query, chunk) pair, producing relevance scores +5-15% more accurate than cosine similarity alone. Top-3 chunks proceed to the LLM.
6. **LLM Generation** - The response is generated by the configured LLM provider (`LLM_MODEL`) over the fused evidence (vector chunks + rendered structured rows).
7. **4-Stage Reasoning** - Runs on the generated response:
   - **Self-Consistency**: 3 parallel LLM samples at temp=0.7, compared via 3-gram Jaccard pairwise similarity. High agreement = higher confidence.
   - **Verbalized Confidence**: LLM self-rates its confidence (0-1 scale) with explicit reasoning for the rating.
   - **Reflexion (Self-Critique)**: A critique pass at temp=0.2 evaluates the response for factual support. If unsupported claims are found, a regeneration pass at temp=0.3 produces a corrected version.
   - **Citation Grounding**: Regex entity extraction (anomaly IDs, ATM IDs, metric names) → cross-checked against source chunks. Ungrounded entities reduce the grounding signal.
8. **Multi-Signal Confidence Fusion** - Combines 4 independent signals into a single score:

| Signal | Weight | Source | Computation |
| --- | --- | --- | --- |
| Retrieval | 30% | ChromaDB | Normalised cosine similarity (0-1) |
| Self-Consistency | 25% | 3 samples | Mean 3-gram Jaccard similarity |
| Verbalized | 25% | LLM | Self-rated confidence (0-1) |
| Grounding | 20% | Entity check | (grounded entities / total entities) |

Fused score = `0.30 × ret + 0.25 × cons + 0.25 × verb + 0.20 × gnd`. Missing signals (e.g., no entities to ground) are renormalised by removing their weight from the denominator. Final level: **HIGH (≥0.8)**, **MEDIUM (≥0.5)**, **LOW (<0.5)**.

**Calibration:**

The fusion weights are static calibrated values fixed at deploy time - there is no online recalibration step. `POST /api/rag/feedback` accepts user ratings (logged for offline analysis); the fused score never changes after deployment.

**LLM Provider:**

W&B Serverless Inference is primary via `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`. When no W&B key is set, OpenRouter (`OPENROUTER_API_KEY` or the legacy `TYPESAFE_API_KEY`) serves chat with `OPENROUTER_MODEL`. Ollama Cloud is not a chat provider; the local Ollama container is embeddings-only. Provider configuration is a `.env` edit, never a code change.

| Parameter | Default | Description |
| --- | --- | --- |
| `LLM_API_KEY` | (required) | W&B Serverless Inference API key (or `WANDB_API_KEY`) |
| `LLM_BASE_URL` | <https://api.inference.wandb.ai/v1> | W&B Serverless Inference endpoint |
| `LLM_MODEL` | google/gemma-4-31B-it | Model for all RAG LLM calls |
| `RAG_JUDGE_MODEL` | Qwen/Qwen3-30B-A3B-Instruct-2507 | Eval-only judge model (RAGAS scoring) |

Embeddings remain local: `chroma_buffer` / `kafka-consumer` embed via Ollama `nomic-embed-text` (`OLLAMA_BASE_URL`), so log data never leaves the network. On total LLM outage the system degrades to structured log extraction (no LLM) rather than returning a generic error.

**Agentic API (`POST /api/rag/agent`):**

Request `AgentQueryRequest { query, mode (hybrid|agentic), atm_id? }`, response `AgentQueryResponse { answer, sources, confidence, citations, trace_id, ... }`. Request guards, in order: rate limit (per `RAG_RATE_LIMIT`) → sanitization (unsafe tokens replaced with `[FILTERED]`, never a 400) → Redis cache (`rag:agent:{mode}:{atm_id|none}:{top_k|default}:{0|1 include_trace}:{sanitized_query}`, 300s TTL). Every run persists a trace (`rag_agent_traces` table) recording tool calls, rounds, model calls, latency, and selected tools for observability and eval. The legacy `POST /api/rag/query` remains as the non-agent baseline.

**Evaluation & CI:**

RAGAS 0.4.x evaluation over a 50-query golden set (5 categories × 10: semantic, structured, hybrid, multi-step, adversarial; 82% human-reviewed) across three systems - `baseline` (fixed retrieval, no agent), `hybrid` (agent, deterministic tools), `agentic` (agent + reflexion/self-consistency/grounding + D13 re-retrieval) - scored on `context_recall`, `faithfulness`, `llm_context_precision_with_reference`, `answer_relevancy`. `make eval-ragas` runs the harness (`FLAGS` passthrough: `--fast`, `--limit N`, `--refresh-baseline`, `--baseline`); `python -m backend.tests.eval.report` renders global/per-category tables, agent metrics (tool-selection accuracy, retrieval efficiency, retry rate, est. cost/query), the adversarial pass/fail matrix, and cost-vs-quality. A guardrail suite (G1-G17) covers rate limit, sanitization, cache-key scoping, truncation backstop, and no-answer paths. The CI gate (`.github/workflows/eval-gate.yml`) runs the eval on PRs and `main`, compares against the committed `docs/eval/baseline.json` (fails on faithfulness < 0.5, context_recall < 0.3, or any drop > 0.05), and uploads `eval_results/`; it is neutral (green) without a `WANDB_API_KEY` secret.

**Results (committed baseline, `docs/eval/baseline.json` - 20 queries per system):**

| System | context_recall | faithfulness | context_precision (w/ reference) | answer_relevancy |
| --- | --- | --- | --- | --- |
| `baseline` (fixed retrieval, no agent) | 0.533 | 0.982 | 0.711 | 0.650 |
| `hybrid` (agent, deterministic tools) | 0.350 | 0.908 | 0.645 | 0.602 |
| `agentic` (free routing + D13 re-retrieval) | **0.708** | 0.940 | **0.874** | **0.801** |

All three systems share one LLM (`LLM_MODEL`), so the deltas are retrieval-only. The agentic system's adaptive tool routing plus grounding-gated re-retrieval roughly **doubles context_recall over the deterministic hybrid** (0.708 vs 0.350) and achieves the best context precision (0.874); faithfulness stays ≥ 0.908 across all systems, confirming answers remain evidence-grounded.

**Latency Breakdown:**

| Stage | Uncached | Cached (300s TTL) |
| --- | --- | --- |
| Agent tool selection + execution (1-2 rounds) | +2-8s | - |
| ChromaDB retrieval | ~200ms | ~200ms |
| Cross-encoder reranking | ~150ms | - |
| LLM generation (first sample) | 5-8s | - |
| Self-consistency (2 additional) | 2-5s (parallel) | - |
| Reflexion | 2-4s | - |
| Citation grounding | <100ms | - |
| **Total** | **11-23s (baseline), +2-8s agentic** | **<100ms** |

Self-consistency runs via `ThreadPoolExecutor` - 2 additional samples in parallel with the primary response. The first sample is reused as the primary response, so the user sees the initial answer immediately while confidence fusion completes in the background. Latency figures are pre-retrofit measurements; the RAGAS quality scores above come from the committed eval baseline. For re-measured agent latency from persisted traces, run `python -m backend.tests.eval.report`.

---

### Redis Infrastructure (8 Patterns)

Redis 7 (Alpine) provides 8 distributed coordination patterns from a single shared client with connection pooling (max 20, 2s timeout). Every operation has a graceful degradation fallback - no single Redis failure can take down a core service.

**Data Flow - How Redis Serves Each Service Layer:**

```mermaid
flowchart TD
    subgraph Redis7 ["Redis 7 (Alpine) - Single Instance"]
        POOL["Connection Pool<br/>max_connections=20<br/>socket_timeout=2s<br/>retry_on_timeout=True"]

        R1["Rate Limiting<br/>ZADD + ZREMRANGEBYSCORE + ZCARD<br/>10 req/min sliding window"]
        R2["Message Dedup<br/>SADD + SISMEMBER<br/>1h TTL auto-expiry"]
        R3["JWT Blacklist<br/>SETEX<br/>TTL = token expiry"]
        R4["Distributed Lock<br/>SET NX EX 25s<br/>atomic lock/unlock via Lua"]
        R5["Pub/Sub Streaming<br/>PUBLISH + SUBSCRIBE<br/>anomaly alerts channel"]
        R6["Response Cache<br/>GET + SETEX<br/>RAG: 300s / Anomalies: 15s"]
        R7["Dead Letter Queue<br/>XADD + XREAD + XDEL<br/>Stream-backed"]
        R8["Analytics Counters<br/>INCR + PFADD + ZINCRBY<br/>HyperLogLog for uniques"]
    end

    subgraph Services ["Service Consumers"]
        API["FastAPI (4 uvicorn workers)"]
        CON["Kafka Consumer (single process)"]
        DET["Detection Engine (30s cycle)"]
        RAG["RAG Assistant"]
    end

    API -->|"check"| R3
    API -->|"check"| R1
    API -->|"miss→SQL"| R6
    API -->|"subscribe"| R5

    CON -->|"check new/dup"| R2
    CON -->|"on failure"| R7
    CON -->|"counter"| R8

    DET -->|"lock = proceed"| R4
    DET -->|"publish"| R5

    RAG -->|"miss→generate"| R6

    classDef redis fill:#7c2d12,stroke:#f59e0b,color:#ffffff;
    classDef svc fill:#1e293b,stroke:#34d399,color:#ffffff;
    class POOL,R1,R2,R3,R4,R5,R6,R7,R8 redis;
    class API,CON,DET,RAG svc;
```

**Connection Pool Configuration:**

| Parameter | Value | Rationale |
| --- | --- | --- |
| `max_connections` | 20 | Shared across API (4 workers) + consumer + detection engine + RAG. At peak load, each worker may hold 1-2 connections. |
| `socket_timeout` | 2s | Fast failure - no operation should wait more than 2s for Redis. Degradation kicks in immediately after timeout. |
| `socket_connect_timeout` | 2s | If Redis is down, fail fast rather than hanging the service startup. |
| `retry_on_timeout` | True | Network blips should not silently drop operations - but retry only once to avoid compounding. |
| `health_check_interval` | 30s | Periodic PING to detect stale connections before they cause operation failures. |

**8 Patterns - Implementation & Degradation Details:**

| # | Pattern | Data Structure | Operations | Degradation |
| --- | --- | --- | --- | --- |
| 1 | **Rate Limiting** | Sorted Set | `ZADD timestamp:req`, `ZREMRANGEBYSCORE -inf (now-60s)`, `ZCARD` | Falls back to in-memory counters per worker. Rate limit becomes per-worker (less accurate) but the API stays up. |
| 2 | **Message Deduplication** | Set + 1h TTL | `SADD message_id` + `SISMEMBER` check | 10K-entry LRU `OrderedDict` in process memory. On Redis failure, dedup degrades to process-scoped (no cross-restart dedup, but in-flight dedup survives). |
| 3 | **JWT Blacklist** | String + TTL | `SETEX token_blacklist:{jti} 1 {exp}` | Falls back to an in-memory set. Tokens are only blacklisted until the next process restart. TTL-driven expiry becomes process-lifetime. |
| 4 | **Distributed Lock** | String | `SET lock:detection 1 NX EX 25` | Lock failure → proceed without lock. Risk of concurrent detection cycles (both consumers run simultaneously) - duplicate anomaly writes are deduped downstream. |
| 5 | **Pub/Sub Streaming** | Pub/Sub + Sorted Set | `PUBLISH channel msg` + `SUBSCRIBE` | No subscriber → message silently dropped. The anomaly is already persisted in PostgreSQL - Pub/Sub is real-time notification only, not data delivery. |
| 6 | **Response Caching** | String | `GET cache:{key}` + `SETEX` | Cache miss → query PostgreSQL directly. API still responds at DB speed (typically <100ms). |
| 7 | **Dead Letter Queue** | Stream | `XADD fails:{topic} * {payload}`, `XREAD`, `XDEL` | DLQ messages remain in consumer memory (process-scoped). On Redis failure, failed messages stay in the consumer's retry buffer until Redis recovers. |
| 8 | **Analytics Counters** | `INCR` + `PFADD` + `ZINCRBY` | Per-source event counts, HyperLogLog for unique ATMs, sorted-by-hour for time-series | Falls back to returning zeros - analytics charts show no data until Redis recovers. No data loss since raw events persist in PostgreSQL. |

**Why Redis over alternatives?** At this scale (~100 msg/s), a single Redis instance handles all 8 patterns with <1ms per operation. The in-memory performance (vs PostgreSQL for rate-limiting and real-time counters) avoids schema overhead and connection contention. The degradation chain means zero single-point-of-failure despite using a single Redis instance.

---

### Frontend Architecture

A React 19 SPA with Vite 8, Tailwind CSS v4 (beta), Chart.js, and 17 shadcn/ui components - served via multi-stage Docker (Node.js builder → nginx alpine, ~25MB final image).

**Page & Component Hierarchy:**

```mermaid
flowchart TD
    subgraph AppShell ["App Shell (layout.tsx)"]
        NAV["Navbar<br/>Role-aware menu<br/>User avatar + logout"]
        SIDE["Sidebar<br/>Page links<br/>Admin: extra links"]
        BREAD["Breadcrumb<br/>Dynamic path resolution"]
    end

    subgraph Pages ["9 Pages"]
        LOGIN["Login Page<br/>JWT auth form<br/>JWT → localStorage"]
        ANA["Analytics Page<br/>Chart.js dashboard<br/>Auto-refresh 5s"]
        ANO["Anomalies Page<br/>Filterable list (6 filters)<br/>Auto-refresh 30s"]
        RAG["RAG Chat Page<br/>Diagnostic assistant<br/>History sidebar"]
        DET["Anomaly Detail<br/>Detection metadata<br/>Timeline view"]
        ADM_DASH["Admin Dashboard<br/>System stats<br/>User management"]
        ADM_SETTINGS["Admin Settings<br/>Retention controls"]
        ADMIN_LOG["Audit Log<br/>Security events<br/>Filter by action"]
        ADM_USERS["User Management<br/>CRUD + roles<br/>Search + paginate"]
    end

    subgraph Shared ["Shared Components"]
        KPI_CARDS["KPI Cards<br/>Metric display<br/>Polling indicator"]
        ANOMALY_CARD["Anomaly Card<br/>Type badge + severity<br/>Confidence bar"]
        METRIC_CHART["Chart.js components<br/>Line / Bar / Doughnut<br/>5 time ranges"]
        FILTER_BAR["Filter Bar<br/>Entity / Type / Severity<br/>Source / Text search"]
        LOADING["Skeleton Loading<br/>Per-card shimmer<br/>Route-level spinner"]
        PAGINATION["Pagination<br/>20 per page<br/>Page jump"]
    end

    subgraph State ["State Architecture"]
        CTX["React Context<br/>Auth + Theme + Filters"]
        LS["localStorage<br/>Theme preference<br/>RAG history (max 50)"]
        API_CACHE["API Cache<br/>RAG queries: 300s<br/>Anomaly list: 15s"]
    end

    AppShell --> LOGIN
    AppShell --> ANA
    AppShell --> ANO
    AppShell --> RAG
    AppShell --> DET
    AppShell --> ADM_DASH
    AppShell --> ADM_SETTINGS
    AppShell --> ADMIN_LOG
    AppShell --> ADM_USERS
    ANA --> KPI_CARDS
    ANA --> METRIC_CHART
    ANO --> ANOMALY_CARD
    ANO --> FILTER_BAR
    ANO --> PAGINATION
    ANO --> LOADING
    DET --> ANOMALY_CARD

    classDef pages fill:#1e293b,stroke:#60a5fa,color:#ffffff;
    classDef shared fill:#1e293b,stroke:#34d399,color:#ffffff;
    classDef state fill:#1e293b,stroke:#f59e0b,color:#ffffff;
    class LOGIN,ANA,ANO,RAG,DET,ADM_DASH,ADM_SETTINGS,ADMIN_LOG,ADM_USERS pages;
    class KPI_CARDS,ANOMALY_CARD,METRIC_CHART,FILTER_BAR,LOADING,PAGINATION shared;
    class CTX,LS,API_CACHE state;
```

**Key Features:**

| Feature | Implementation | Details |
| --- | --- | --- |
| **Auto-refresh** | `setInterval` + route awareness | Analytics: 5s polling. Anomalies: 30s polling. Paused on RAG/Detail pages to save bandwidth. Loading indicator shows "live" status. |
| **6-filter anomaly list** | Multi-select + text search | Sort by criticality (weighted score), recency, severity. Filter by entity, type, severity, source, free text. 20 results per page with page jump. |
| **Chart.js dashboards** | 3 visualization types | Bar (anomaly counts per type), Line (metric trends over time), Doughnut (severity distribution). 5 time range presets (1h/6h/24h/7d/30d) with adaptive bucket resolution. |
| **3-layer persistence** | Context → localStorage → API | React context for session state (auth token, theme). localStorage for RAG history (capped at 50 entries, LRU eviction). API calls to PostgreSQL for full history retrieval. |
| **Auth** | JWT + bcrypt | Token stored in localStorage, sent as Bearer header. `require_admin` guard on admin routes + API. Redis token blacklist for secure logout. Role-aware UI (nav items, admin panel visibility). |
| **Theme** | Tailwind dark mode | CSS class toggle on `<html>`. Persistent via localStorage. All shadcn/ui components support both themes. |
| **Skeleton loading** | Per-card shimmer | Each page defines skeleton variants matching its card layout. Loads → data fills in without layout shift. |
| **Build** | Multi-stage Docker | `node:20-alpine` build → nginx alpine serve. All assets minified + content-hashed filenames. ~25MB final image. Nginx reverse-proxies `/api/*` to FastAPI backend. |

---

## AWS Deployment & Infrastructure

The entire platform is deployed on AWS using **Terraform infrastructure-as-code** - 10 modules across 114 resources (plus 6 in a separate bootstrap state) - with automated CI/CD (GitHub Actions), managed secrets, and container orchestration via ECS Fargate.

### VPC & Network Topology

```mermaid
flowchart TD
    subgraph Internet ["Internet"]
        USR["User / Browser"]
        GH["GitHub Actions<br/>OIDC Provider"]
    end

    subgraph AWS_Cloud ["AWS Region (eu-west-2)"]
        subgraph Public_Subnets ["2 Public Subnets (10.0.1.0/24, 10.0.2.0/24)"]
            IGW["Internet Gateway"]
            ALB["Application Load Balancer<br/>HTTPS :443<br/>ACM TLS cert"]
            NAT["NAT Gateway<br/>Elastic IP"]
        end

        subgraph Private_Subnets ["2 Private Subnets (10.0.10.0/24, 10.0.20.0/24)"]
            subgraph ECS_Services ["ECS Fargate Cluster"]
                API_TASK["API Service<br/>2 tasks (2 vCPU, 4 GB)<br/>FastAPI + Uvicorn<br/>Port 8000"]
                CON_TASK["Consumer Service<br/>2 tasks (1 vCPU, 2 GB)<br/>Kafka Consumer +<br/>Detection Engine"]
            end

            subgraph EC2_Services ["EC2 Instance (t3.medium)"]
                KAFKA["Kafka (KRaft)<br/>confluentinc/cp-kafka:7.5.0<br/>3 partitions/topic"]
                REDIS["Redis 7 Alpine<br/>8 patterns<br/>Connection pool: 20"]
                CHROMA["ChromaDB<br/>atm_logs collection<br/>nomic-embed-text"]
                OLLAMA["Ollama<br/>Local LLM + embedding<br/>No network egress"]
            end

            subgraph RDS ["RDS PostgreSQL"]
                MLFLOW_DB["MLflow Tracking DB<br/>PostgreSQL 18.4<br/>Serverless GP_S_Gen5"]
            end
        end

        subgraph S3 ["S3 Buckets"]
            FRONTEND_B["Frontend Hosting<br/>React SPA static assets"]
            ARTIFACTS_B["MLflow Artifacts<br/>Model binaries + metadata"]
            TFSTATE_B["Terraform State<br/>Versioned + DynamoDB lock"]
        end

        subgraph SageMaker_["AWS SageMaker"]
            SM_ENDPOINT["laad-xgb-champion<br/>ml.t2.medium<br/>XGBoost 1.7-1<br/>48 features, 8 classes"]
        end

        subgraph Secrets_["Secrets Manager"]
            SM_SECRETS["8 Secrets<br/>DB/Kafka/JWT/SageMaker<br/>Injected via ECS task def"]
        end

        subgraph IAM_Roles ["IAM (4 least-privilege roles)"]
            IAM_OIDC["GitHub Actions OIDC<br/>ECR/ECS/S3/CloudFront/TF-state"]
            IAM_ECS_EXEC["ECS Execution Role<br/>ECR pull + Secrets read"]
            IAM_ECS_TASK["ECS Task Role<br/>S3 + SageMaker invoke + logs"]
            IAM_SAGEMAKER["SageMaker Execution<br/>S3 + CW logs"]
        end
    end

    subgraph CI_CD ["GitHub Actions"]
        CI_PIPE["ci.yml<br/>1,846 tests + checkov<br/>pytest + vitest + TF"]
        CD_PIPE["cd.yml<br/>Terraform plan/apply<br/>ECS rolling update"]
        CD_GATE["cd-should-deploy.yml<br/>Path-based gate<br/>Skip on docs only"]
    end

    USR -->|"HTTPS"| ALB
    ALB -->|"SG: only ALB:443"| API_TASK
    API_TASK -->|"SG: only ECS:5432"| MLFLOW_DB
    API_TASK -->|"local"| REDIS
    CON_TASK --> KAFKA
    CON_TASK --> REDIS
    CON_TASK --> CHROMA
    CON_TASK --> OLLAMA
    CON_TASK -->|"SageMaker:InvokeEndpoint"| SM_ENDPOINT
    API_TASK -->|"S3:GetObject"| FRONTEND_B
    CON_TASK -->|"S3:GetObject"| ARTIFACTS_B
    SM_ENDPOINT -->|"S3:GetObject"| ARTIFACTS_B
    API_TASK -->|"secrets:GetSecretValue"| SM_SECRETS
    CON_TASK -->|"secrets:GetSecretValue"| SM_SECRETS
    ECS_Services -->|"outbound"| NAT -->|"egress"| IGW
    GH -->|"OIDC AssumeRole"| IAM_OIDC
    CI_PIPE & CD_PIPE --> IAM_OIDC

    classDef internet fill:#1e3a5f,stroke:#60a5fa,color:#ffffff;
    classDef public fill:#1e3a5f,stroke:#60a5fa,color:#ffffff;
    classDef private fill:#1a1a2e,stroke:#a78bfa,color:#ffffff;
    classDef ecs fill:#1e293b,stroke:#34d399,color:#ffffff;
    classDef ec2 fill:#1e293b,stroke:#f97316,color:#ffffff;
    classDef rds fill:#0f766e,stroke:#14b8a6,color:#ffffff;
    classDef s3 fill:#0f766e,stroke:#14b8a6,color:#ffffff;
    classDef sm fill:#1e3a5f,stroke:#ff9900,color:#ffffff;
    classDef secrets fill:#7c2d12,stroke:#f59e0b,color:#ffffff;
    classDef iam fill:#581c87,stroke:#a78bfa,color:#ffffff;
    classDef cicd fill:#1f2937,stroke:#6b7280,color:#ffffff;

    class USR,GH internet;
    class IGW,ALB,NAT public;
    class KAFKA,REDIS,CHROMA,OLLAMA ec2;
    class API_TASK,CON_TASK ecs;
    class MLFLOW_DB rds;
    class FRONTEND_B,ARTIFACTS_B,TFSTATE_B s3;
    class SM_ENDPOINT sm;
    class SM_SECRETS secrets;
    class IAM_ECS_EXEC,IAM_ECS_TASK,IAM_SAGEMAKER,IAM_OIDC iam;
    class CI_PIPE,CD_PIPE,CD_GATE cicd;
```

### Layer-by-Layer Architecture

| Layer | Provisioned Resources | Details |
| --- | --- | --- |
| **Networking** | VPC (10.0.0.0/16), 2 public subnets, 2 private subnets, Internet Gateway, NAT Gateway, 2 AZs | All application traffic isolated in private subnets, outbound via NAT Gateway. Public subnets only for ALB and NAT Gateway. |
| **Container Orchestration** | ECS Fargate cluster (2 services: API + Consumer), each with 2 desired tasks across AZs | Rolling update deployments, health check grace period, CloudWatch log groups per task. No EC2 nodes to manage. |
| **Kafka + Supporting** | EC2 instance in private subnet hosting Kafka (KRaft), Redis 7, ChromaDB, Ollama | Single EC2 hosts 4 services. Kafka persists events with 7-day retention; Redis provides 8 distributed patterns; ChromaDB stores vector embeddings for RAG. |
| **Databases** | RDS PostgreSQL 18.4 (MLflow tracking backend) + PostgreSQL 16 Docker (app database) | App DB on EC2 for cost optimisation, MLflow on RDS for reliability with automated backups. 10 tables + 3 views + 15 indexes. |
| **Storage** | 3 S3 buckets: frontend hosting (static assets), MLflow artifacts (model binaries), Terraform state (infrastructure state) | Frontend bucket serves React app via CloudFront. MLflow artifacts bucket stores model files (XGBoost, Isolation Forest, scalers, encoders). Terraform state bucket is versioned with DynamoDB locking. |
| **ML Inference** | SageMaker endpoint `laad-xgb-champion` on ml.t2.medium | XGBoost 1.7-1 container, 48-feature model, 8-class softmax probabilities (`multi:softprob`), ~100ms inference. CloudWatch logs enabled, model deployed from MLflow artifact store via automated upload script. |
| **CDN** | CloudFront distribution backed by S3 origin | Edge caching for React frontend, HTTPS enforcement, custom error pages. Argo-powered CDN with origin shield. |
| **CI/CD** | GitHub Actions - 3 pipelines (CI, CD, CD-SHOULD-DEPLOY) | OIDC-based AWS authentication (no static keys). CI runs 1,846 tests + checkov. CD applies Terraform and triggers ECS rolling updates. CD-SHOULD-DEPLOY gates deployment to path changes. |
| **Security** | 4 IAM roles (least-privilege), Secrets Manager (8 secrets), no hardcoded credentials | GitHub Actions OIDC role, ECS execution role, ECS task role, SageMaker execution role. Secrets: DB credentials, Kafka config, JWT secret, API keys, SageMaker config, MLflow URIs, admin credentials, Redis password. |

### Complete Infrastructure Inventory

| Service | Technology | Purpose |
| --- | --- | --- |
| PostgreSQL (App) | 16 Alpine | Primary application database, health-checked with `pg_isready`, `ThreadedConnectionPool` (min=5, max=50) |
| PostgreSQL (MLflow) | RDS 18.4 | MLflow tracking backend - experiment params, metrics, tags, runs registered against AWS RDS |
| Apache Kafka | confluentinc/cp-kafka:7.5.0 (KRaft) | Central message bus, 3 partitions/topic, 7-day retention, gzip compression, acks=all |
| Kafka Consumer | Python + kafka-python (manual offset commits) | Hybrid deduplicator (Redis SET + 10K LRU), 7 source-specific parsers, dual-writes to PostgreSQL + ChromaDB |
| ChromaDB | chromadb/chroma | Vector database: `atm_logs` collection, cosine similarity, Ollama `nomic-embed-text` (768-dim) embeddings |
| Ollama | ollama/ollama | Local embedding generation for semantic chunking - eliminates network round-trip |
| Backend API | FastAPI + Uvicorn (4 workers) | 30 REST endpoints across 6 routers: auth, anomalies, entities, analysis, admin, RAG |
| Log Generator | Python + kafka-python | Pure Kafka producer (gzip, acks=all) - no direct DB writes as per architecture rule |
| MLflow | Custom Docker image (MLflow 3.1.1) | Experiment tracking + model registry with `champion` alias, Git SHA tagging |
| SageMaker | `sagemaker-xgboost:1.7-1` on ml.t2.medium | `laad-xgb-champion` endpoint, JSON-format XGBoost model, 8-class softmax, cross-check inference |
| Redis | 7 Alpine | 8 distributed patterns from shared connection pool: rate limiting, dedup, locking, Pub/Sub, caching, DLQ, analytics counters |
| Frontend | nginx alpine (~25MB final image) | Multi-stage build (Node.js → nginx), all assets minified + content-hashed, reverse proxies `/api/*` to FastAPI |

### Key Infrastructure Decisions

- **All 13 app services + 4 test services** with health check cascading: backend API depends on PostgreSQL + Redis, consumer depends on Kafka + Redis + ChromaDB, frontend depends on API.
- **7 named Docker volumes** for persistent data: PostgreSQL app data, PostgreSQL test data, ChromaDB index files, Ollama model cache, Kafka data, ZooKeeper-equivalent KRaft metadata, MLflow artifacts.
- **Profile-based Compose separation** via `profiles: ["ml", "test"]` - app services start with `make all`, ML services with `make ml`, test services via `make test`.
- **Kafka (KRaft)** runs without ZooKeeper - eliminates an entire cluster dependency, simplifies deployment, reduces resource usage. 7-day retention with gzip compression for cost-effective storage.
- **Secrets injection** via AWS Secrets Manager → ECS task definition `secrets` block - 8 secrets mapped as environment variables at container start. No `.env` files in ECS.
- **CI/CD auth** via GitHub Actions OIDC (`AssumeRoleWithWebIdentity`) - no long-lived AWS credentials in CI. Terraform state locked via DynamoDB, versioned via S3.
- **SageMaker cross-check** validated with `InvokeEndpoint` returning 8-class softmax probabilities. Model saved in JSON format (not UBJSON) to maintain compatibility with SageMaker XGBoost 1.7-1 container.
- **Auto-retrain on startup** when model artifacts are missing or corrupted - MLflow champion alias always points to latest valid model.
- **Hourly batched retention cleanup** (5K rows/batch) preserves unresolved anomalies; VACUUM left to DBA.

---

## Design Decisions

Key architectural decisions that shaped the platform, beyond what the Engineering Highlights table covers.

| Decision | Alternative Considered | Why This Won |
| --- | --- | --- |
| **Kafka (KRaft) over Redis PubSub** | Redis Pub/Sub + Redis Streams for message bus | Kafka persists to disk with configurable retention (7 days) and offset replay for backfill. Redis PubSub loses messages with no active subscriber. At 100+ msg/s, Kafka's batching and compression (gzip, 65% ratio) significantly reduce network I/O. |
| **3 detection layers (not just ML)** | ML-only, pure heuristic-only | Each layer has independent failure modes. ML_ENSEMBLE catches 8-class patterns with purged time-series CV (prior run: 99.0% CV, 0.94 temporal-holdout macro-F1, 0.93 on a held-out second generator configuration) but misses novel drift. ZSCORE catches drift without models. HEURISTIC is the always-on safety net. Defense in depth - no single failure mode goes undetected. |
| **XGBoost + Isolation Forest (two-model ensemble)** | Single XGBoost classifier, deep learning (LSTM) | XGBoost provides interpretable 8-class classification with soft probabilities. Isolation Forest adds unsupervised anomaly detection for novel patterns not in the 8 training classes. The two-model ensemble distinguishes "known anomaly type" from "something is wrong but I don't know what" - a critical operational distinction. LSTM would require sequence-order sensitivity that adds complexity without improving detection at this scale. |
| **ChromaDB over Pinecone / Weaviate** | Pinecone (managed), Weaviate (self-hosted) | Self-hosted ChromaDB in Docker - no per-vector API costs, 50K+ docs fit in RAM, log data never leaves the local network. Ollama `nomic-embed-text` (768-dim) for local embeddings eliminates network round-trip and per-token API costs. |
| **4-signal confidence fusion over single confidence** | LLM-only confidence, retrieval-only score | No single signal is reliable enough to trust alone. Retrieval can miss relevant chunks. LLM verbalized confidence is systematically overconfident. Self-consistency is expensive. Grounding is sparse. Fusing all 4 via uncertainty-weighted averaging (static calibrated weights, renormalised when a signal is missing) produces a robust confidence estimate that degrades gracefully when any signal is missing. |
| **SageMaker cross-check (not primary inference)** | SageMaker as primary, local model only | Local model inference is ~30ms (in-process joblib load). SageMaker adds ~100ms + network latency + cost ($0.046/hr for ml.t2.medium). Using SageMaker as a cross-check gives independent cloud-side validation of each prediction without making the system dependent on cloud availability. |
| **PostgreSQL unified events/metrics (not separate databases)** | TimescaleDB for metrics, separate event store | PostgreSQL with proper indexing handles 100+ msg/sec with sub-100ms queries. The unified `v_unified_analysis` view provides the time-window semantics TimescaleDB hypertables enforce, without adding an extension dependency. If throughput grows 10×, adding `PARTITION BY RANGE` is a single DDL statement away. |
| **Manual offset commits (not auto-commit)** | `enable.auto.commit=True` | Auto-commit can commit offsets before handler writes succeed → message loss on crash. Manual commits after handler success guarantee at-least-once delivery; an in-memory 10k-LRU idempotency filter keyed by `message_id` approximates effectively-once within its window. Exactly-once would require Kafka transactions. |
| **No ZooKeeper (pure KRaft)** | ZooKeeper-based Kafka | Eliminates an entire cluster dependency - fewer containers, less memory, simpler deployment, faster startup. KRaft metadata quorum handles controller election and metadata management without a separate system. |
| **Static-weight fusion over runtime recalibration** | Fixed thresholds, online Platt/ECE recalibration | LLM confidence is systematically miscalibrated, so four signals (retrieval 0.30, self-consistency 0.25, verbalized 0.25, grounding 0.20) are fused as a weighted average with weights fixed at deploy time. Missing signals are renormalised away rather than imputed. There is no online recalibration loop to operate or drift - the estimate is stable and explainable, and degrades gracefully as signals drop out. |
| **W&B primary with OpenRouter fallback** | Ollama Cloud primary + OpenRouter fallback | One resolver feeds every LLM call - the agent, generator, self-consistency, reflexion, and the RAGAS judge - so RAGAS deltas are retrieval-only. W&B (`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`) is preferred; OpenRouter (`OPENROUTER_API_KEY`/`TYPESAFE_API_KEY`, `OPENROUTER_MODEL`) is the chat fallback and the only provider when no W&B key exists. A provider change is a `.env` edit, never a code change. On total outage the system degrades to structured log extraction (no LLM). |

---

## Testing & Quality

**1,846 tests** (1,311 pytest expanded · 495 vitest · 10 Playwright · 30 Terraform) across all layers - backend, frontend, E2E, and infrastructure - gated at every PR by GitHub Actions CI.

**CI/CD Pipeline Flow:**

```mermaid
flowchart TD
    PR["Pull Request / Push to main"] --> CHANGES{"Path detection<br/>dorny/paths-filter"}

    subgraph LINT_AND_SEC ["Always-on Checks"]
        LINT["lint<br/>ruff + mypy + bandit"]
        CHECKOV["checkov<br/>IaC compliance<br/>5 rules, baseline clean"]
    end

    subgraph BACKEND_TESTS ["Backend (pytest)"]
        UNIT["Unit: 600+ tests<br/>pytest-cov<br/>mock Redis + Kafka"]
        INTEG["Integration: 40+ tests<br/>Real PostgreSQL<br/>Real Kafka fixtures"]
        SECURITY["Security: 26 tests<br/>SQL injection<br/>JWT tampering<br/>Auth bypass"]
        ML_RAG["ML + RAG: 170+ tests<br/>Model loading<br/>Feature extraction<br/>RAG pipeline"]
        STRESS["Stress: 8 tests<br/>100x concurrent<br/>Excluded from CI"]
    end

    subgraph FRONTEND_TESTS ["Frontend (vitest)"]
        VITEST["vitest: 495 tests<br/>55 suite files<br/>jsdom environment<br/>mocked localStorage"]
    end

    subgraph E2E ["End-to-End (Playwright)"]
        PW["Playwright: 10 tests<br/>5 specs<br/>Full stack in Docker"]
    end

    subgraph TF_TESTS ["Infrastructure (terraform)"]
        TF_TEST["terraform test: 30 runs (104 asserts)<br/>12 files<br/>No cloud credentials needed"]
    end

    subgraph CD_PIPELINE ["CD (merge to main - OIDC)"]
        TF_PLAN["terraform plan<br/>Part A + Part B<br/>Read-only"]
        APPROVE{"Approved?"}
        TF_APPLY["terraform apply<br/>ECS rolling update<br/>Zero-downtime"]
    end

    PR --> CHANGES
    CHANGES --> LINT_AND_SEC
    CHANGES -->|"backend/**"| BACKEND_TESTS
    CHANGES -->|"frontend/**"| FRONTEND_TESTS
    CHANGES -->|"terraform/**"| TF_TESTS
    CHANGES -->|"frontend/** or backend/**"| E2E

    LINT_AND_SEC & BACKEND_TESTS & FRONTEND_TESTS & E2E & TF_TESTS --> GATE{"All checks<br/>passed?"}
    GATE -->|"Yes"| TF_PLAN
    GATE -->|"No"| BLOCK["❌ PR blocked"]
    TF_PLAN --> APPROVE
    APPROVE -->|"Yes"| TF_APPLY

    classDef lint fill:#1e293b,stroke:#34d399,color:#ffffff;
    classDef test fill:#1e293b,stroke:#60a5fa,color:#ffffff;
    classDef deploy fill:#1e293b,stroke:#f59e0b,color:#ffffff;
    class classDef block fill:#7f1d1d,stroke:#ef4444,color:#ffffff;

    class LINT,CHECKOV lint;
    class UNIT,INTEG,SECURITY,ML_RAG,STRESS,VITEST,PW,TF_TEST test;
    class TF_PLAN,TF_APPLY deploy;
    class BLOCK block;
```

**Test Suite Breakdown:**

| Suite | Tests | Tools | CI Gate |
| --- | --- | --- | --- |
| Backend unit + integration | 1,267 base (1,311 expanded) | pytest (10 tiers), pytest-cov, mock Redis/Kafka | ✅ Required |
| Frontend component | 495 | vitest 4, @testing-library/react 16 | ✅ Required |
| Playwright E2E | 10 | Playwright Chromium | ✅ Required |
| Terraform IaC | 30 runs (104 asserts) | terraform test (12 files) | ✅ On terraform/ changes |
| Security | 26 | pytest (SQL injection, auth bypass, JWT tampering) | ✅ Required |
| Load / stress | 8 | pytest + httpx + Kafka throughput benchmarks (excluded from CI) | ⏰ Nightly |
| IaC compliance | 5 | checkov (inline skips, baseline clean) | ✅ In CI lint job |

```bash
make test              # Full test suite (1,846 tests, base 1,802)
make test-backend      # Backend: 1,311 expanded (pytest: 1,267 base + 44 param)
make test-frontend     # Frontend: 495 (vitest 4)
make test-e2e          # Playwright E2E (10 tests)
make test-terraform    # Terraform test (30 runs, 104 asserts)
```

| Metric | Value |
| --- | --- |
| Test DB | Isolated (`atm_platform_test`, port 5433) |
| Backend test tiers | 10 (unit, integration, stress, security, ML, RAG, Redis, Kafka, generators, parsers) |
| Frontend test files | 55 suite files |
| Terraform modules tested | 12 files (30 runs, 104 asserts) |

### Backend Test Suite - 1,311 tests expanded across 10 tiers (1,267 base + 44 param)

![Backend test suite output showing 1,311 expanded tests passing with 95% coverage](docs/demos/pytest-output.png)

> **Backend Tests** - 1,311 expanded (1,267 base + 44 param), 0 warnings. 95% code coverage across 5,949 statements. 174 files total (102 pytest + 55 vitest + 5 e2e + 12 tf) across 10 tiers. Isolated PostgreSQL test database on port 5433.

![Stress test results showing all 8 concurrent and throughput tests passing](docs/demos/stress-tests.png)

> **Stress tests** - 8 passed: concurrent health checks, login, anomalies listing, Kafka producer/consumer throughput (100 & 500 messages), write helper locking collision. Runs against the real `backend` service (not TestClient) after non-stress tests complete.

### Frontend Test Suite - 495 tests across 55 suites

![Frontend test suite output showing 495 vitest tests passing across 55 suite files](docs/demos/vitest-output.png)

> **Frontend tests** - 495 vitest tests across 55 suite files covering all 9 pages, auth flows, API client, RAG chat, theme switching, admin settings, and 10 shadcn/ui components. jsdom environment, mocked localStorage. **No flakiness.**

### End-to-End Tests - 10 Playwright tests

![E2E test suite output showing 10 Playwright tests passing with no deprecation warnings](docs/demos/e2e-output.png)

> **E2E tests** - 10 Playwright tests across 5 spec files (authentication, anomaly detection, admin settings, diagnostic assistant, mobile responsiveness). Tests the full stack: Playwright browser → Vite proxy → FastAPI backend → PostgreSQL. 2 parallel workers, Chromium only.

---

## Getting Started

### Prerequisites

- Python 3.14 (runtime only, all services run in Docker)
- Docker + Docker Compose
- Node.js v16+ and npm (for frontend dev)

### Quick Start

```bash
git clone https://github.com/AhmedIkram05/laad.git
cd laad
cp .env.example .env
make all                           # Start ALL services (frontend + backend)
```

There is no default admin password. Set `ADMIN_BOOTSTRAP_PASSWORD` (12–72
bytes) and optionally `ADMIN_BOOTSTRAP_USERNAME` in `.env` before the first
start. The account is seeded only when it does not already exist; production
startup fails closed if the variable is missing on a fresh database.

> For a full reference of all configuration parameters (generator, Kafka, Redis, ML, RAG, Docker), see the [Configuration Reference](docs/configuration.md).

**Frontend deployment:** Multi-stage Docker build (Node.js builder → nginx alpine, no Node.js at runtime), all assets minified + hashed filenames, nginx reverse proxy replicates Vite's `/api/*` rewrite logic.

Services run on:

- Frontend UI: `http://localhost:5173` (nginx)
- Backend API: `http://localhost:8000` (docs at `/docs`)
- MLflow UI: `http://localhost:5001`
- PostgreSQL: `localhost:5434`

---

## Team

| Role | Member |
| --- | --- |
| Backend & Data Engineering Lead - DB, Ingestion Pipeline, Auth, API, Testing, Continuous Log Generator eventually extending with ML Detector, Kafka Integration, MLOps, RAG Diagnostic Assistant, AWS Infrastructure (Terraform, ECS, SageMaker, CI/CD) | **Ahmed Ikram** |
| Heuristic Anomaly Detection Logic | Martin Kelly |
| Ranking Algorithm & Analysis Router | Emmanuel Dairo, Addie Tweed |
| Frontend UI | Sarah Kelly (lead), Sam Watts, Ahmed Ikram |
| Scrum Master | Sam Watts |

Built for **NCR Atleos** as part of CS32002 Industrial Team Project, University of Dundee. See the [Project Report](docs/Project-Report.pdf) for the complete academic submission.

> **Contribution note:** The original submitted version included only rule-based detection and a basic single-script generator that wrote directly to the database. The Kafka message bus (producer/consumer pipeline with deduplication), 3-layer ML detection engine (XGBoost + Isolation Forest + Z-score + Signal Correlator), MLOps integration (MLflow experiment tracking, model registry with champion alias), the RAG diagnostic assistant with 4-signal confidence fusion, the comprehensive test suite (1,311 backend expanded + 495 frontend + 10 E2E + 30 Terraform = 1,846 tests, base 1,802), the full API surface (30 endpoints, 6 routers), and the entire AWS infrastructure (Terraform IaC, ECS Fargate, SageMaker endpoint, CI/CD pipelines, IAM, Secrets Manager, CloudFront) were designed, implemented, and deployed by **Ahmed Ikram** as an independent post-submission extension.

---

## Related Projects

- [DevSync](https://github.com/AhmedIkram05/DevSync) - full-stack project tracker with real-time collaboration and GitHub OAuth integration
- [W3C Web Logs ETL Pipeline](https://github.com/AhmedIkram05/W3C-ETL-Pipeline) - parallel Airflow ETL with Power BI analytics (Python + Airflow + PostgreSQL + Power BI)
- [StockLens FinTech App](https://github.com/AhmedIkram05/StockLens) - full-stack mobile app with OCR pipeline and ML forecasting (React Native + Python + MongoDB + MLflow)
