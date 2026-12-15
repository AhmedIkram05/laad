# ATM Log Aggregation, Anomaly Detection & Diagnostics Platform (LAAD)

> An ATM log aggregation, multi-layer anomaly detection, and AI-assisted diagnostics platform - from Kafka ingestion through 3-layer ML/statistical/heuristic detection to a React dashboard and Agentic Hybrid RAG assistant - deployed on AWS ECS Fargate with SageMaker inference (Jun to Sep 2026 commissioning deployment, since torn down).

> **Status:** This system is no longer live: the owner-confirmed AWS deployment was torn down. It was deployed for commissioning Jun to Sep 2026; every screenshot and metric in this document is a dated receipt from that deployment, and the code and Terraform in this repository are the current record of the system.

<p align="center">
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&labelColor=000000&logo=python"></a>
<a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&labelColor=000000&logo=fastapi"></a>
<a href="https://www.langchain.com/"><img src="https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&labelColor=000000&logo=langchain"></a>
<a href="https://www.langchain.com/langgraph"><img src="https://img.shields.io/badge/LangGraph-7C3AED?style=for-the-badge&labelColor=000000"></a>
<a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-7C3AED?style=for-the-badge&labelColor=000000&logo=modelcontextprotocol"></a>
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
<a href="https://opentelemetry.io/"><img src="https://img.shields.io/badge/OpenTelemetry-425CC7?style=for-the-badge&labelColor=000000&logo=opentelemetry"></a>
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
- [Related Projects](#related-projects)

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
    DED["Deduplicator<br/>per-message keys + 10K LRU"]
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
    PG[("PostgreSQL 16<br/>11 tables + 3 views<br/>21 named indexes, JSONB")]
    CDB[("ChromaDB<br/>atm_logs collection<br/>cosine similarity")]
  end

  subgraph Redis ["Redis 7 - Coordination"]
    R1["Rate Limiting<br/>Sorted Set"]
    R2["Message Dedup<br/>per-message SET EX 3600"]
    R3["JWT Blacklist<br/>String + TTL"]
    R4["Distributed Lock<br/>SET NX EX max(4x interval, 20s)"]
    R5["Pub/Sub Streaming<br/>+ Sorted Set"]
    R6["Response Cache<br/>String + TTL"]
    R7["Dead Letter Queue<br/>Stream"]
    R8["Analytics Counters<br/>INCR + ZINCRBY"]
  end

  subgraph Detection ["3-Layer Detection Engine"]
    CLS["ML_ENSEMBLE<br/>XGBoost + Isolation Forest<br/>48 features / dynamic subset for IF"]
    ZSC["ZSCORE<br/>Rolling 20-window Z-score<br/>>3 sigma threshold"]
    SCC["HEURISTIC<br/>7 deterministic detectors<br/>cross-referencing all sources"]
  end

  subgraph Serving ["Serving Layer"]
    API["FastAPI REST API<br/>31 endpoints, 6 routers"]
    UI["React 19 + Vite 8<br/>9 pages, shadcn/ui, Chart.js"]
    RAG["Agentic Hybrid RAG<br/>MCP tools + Reflexion<br/>4-signal confidence fusion"]
  end

  subgraph MLOps ["MLOps - AWS"]
    MLF["MLflow v3.18.0<br/>local SQLite (default, via MLFLOW_TRACKING_URI)"]
    AWS["AWS Infrastructure<br/>S3 artifact bucket (Jun 2026 capture)"]
    ARC["Artifact Registry<br/>10 artefacts + champion alias"]
  end

  subgraph SageMaker ["AWS SageMaker Inference"]
    SM["SageMaker Endpoint (Jun 2026 capture)<br/>laad-xgb-champion<br/>XGBoost 1.7-1, ml.t2.medium"]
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

**Pipeline flow:** 7 log sources → continuous Kafka producer (gzip, acks=all) → 2 topics (3 partitions each) → consumer deduplicates by message_id (checks without marking; marks deferred until after the batch flush, with a 10K in-memory LRU fallback when Redis is unavailable; DB writes are idempotent via `ON CONFLICT (message_id)`), routes events/metrics through live handlers and validation to PostgreSQL + ChromaDB. It pushes failures to a Redis Stream DLQ before committing offsets; replay is a library-level `replay_dlq` entrypoint (`python -m backend.kafka.dlq`) that re-injects a bounded batch and deletes entries only after broker ack -- it is not run automatically by the consumer loop. A 3-layer detection engine runs inline in the consumer poll loop at intervals of 30s or more, under a Redis lock that fails open (the sweep proceeds without the lock when Redis is unavailable), against time-windowed data. FastAPI serves [31 endpoints](api-reference.md) consumed by the React dashboard and Agentic Hybrid RAG assistant. An XGBoost model was deployed on AWS SageMaker for cross-check inference during the Jun 2026 commissioning capture.

---

## Engineering Highlights

| Area | Decision | Why |
| --- | --- | --- |
| **Anomaly Detection** | 3-layer ensemble: XGBoost + Isolation Forest + Z-Score + Heuristic + SageMaker cross-check (Jun 2026 capture) | ML classifies 7 anomaly classes plus the NORMAL classifier class (8 classifier classes) with purged time-series CV and a temporal-holdout macro-F1, ZSCORE flags drift against the rolling median/MAD baseline, HEURISTIC runs 7 deterministic detectors on every cycle, and the SageMaker cross-check was logged alongside (never overriding) the local prediction during commissioning |
| **Messaging** | Apache Kafka (KRaft) with gzip, acks=all, 7-day retention | At-least-once delivery: offsets commit manually only after the batch flush, so a crash before commit redelivers; the 7-day retention window allows offset replay for backfill within retention |
| **RAG Pipeline** | LangChain + ChromaDB + cross-encoder reranking + 4-signal confidence fusion | Self-hosted vector store keeps data private; 4-signal fusion renormalises when a signal is missing, so the missing signal drops out instead of being imputed |
| **MLOps** | MLflow v3.18.0 (local SQLite tracking store by default, via `MLFLOW_TRACKING_URI`) with champion aliases | Experiment lineage: 10 logged artefact files + 2 registered model entries per training run |
| **Deployment** | Terraform (10 modules, 149 static resource blocks excluding bootstrap, 155 including it (static recount, Dec 2026) + ECS Fargate + SageMaker + CI/CD | Terraform IaC with automated pipelines (deployed Jun 2026, since torn down; recreatable from Terraform), 27 Terraform test runs / 101 asserts in CI (30 runs / 113 asserts across the full tree) |
| **Data Storage** | PostgreSQL 16 with JSONB + unified events/metrics tables | Adding a log source needs a new live handler and validation rules; no migration of the events/metrics tables is required |
| **Distributed Coordination** | Redis coordination patterns (dedup, DLQ stream, detection lock, cache, blacklists, limiters, Pub/Sub, analytics counters) from shared pools (count depends on grouping) | Each mechanism falls back as named in the Redis section: in-memory counters/LRU, PostgreSQL reads, or proceeding without the lock or blacklist check (fail-open) |
| **Container Strategy** | Multi-stage Docker; several services define healthchecks that gate their dependents | 19 services in Compose (14 default-profile services plus 5 profiled services: `mlflow` under `ml`, and `postgres_test`, `pytest`, `frontend-test`, `playwright` under `test`), 7 named volumes, profile-based separation, frontend in an unprivileged nginx image (port 8080) |
| **Testing** | pytest (10 tiers) + vitest + Playwright + Terraform test + checkov | Backend 2,040 collected in CI scope (unit 1,714 / integration 322 / eval 4, recounted 2026-12-15; collected ≠ passed locally), vitest 490 passed across 54 files (run 2026-12-15), Playwright 10 across 5 specs, Terraform 27 runs / 101 asserts in CI (30 / 113 full tree); tests run in path-filtered CI jobs (backend/frontend/terraform jobs run only when those paths change; terraform workflow triggers on `terraform/**` changes) |

---

## Key Metrics at a Glance

| Category | Metric | Value |
| --- | --- | --- |
| **Scale** | Log sources | 7 simultaneous |
| | ATMs monitored | 10 ATMs + 3 Servers |
| | Messages processed | 2.5M events at about 100 msgs/sec on the commissioning deployment, Jun to Sep 2026 (no committed benchmark artefact; committed demo seed = 56.9K events - see [Metrics provenance](../README.md#key-metrics-at-a-glance)) |
| | Tables / Views / Indexes | 11 + 3 + 21 (+3 migration uniques) |
| | Docker services | 19 total (14 default-profile + 5 profiled: 1 `ml`, 4 `test`) |
| | Terraform resources | 149 static resource blocks excl. bootstrap (155 incl.; static recount Dec 2026) across 10 modules |
| **ML & Detection** | Anomaly types | 7 known (A1-A7) + UNKNOWN |
| | Detection layers | 3 (ML_ENSEMBLE + ZSCORE + HEURISTIC) + SageMaker cross-check |
| | ML features | 48 features, 6 groups; IF uses a dynamic subset (46 indices in the Sep 2025 local artefact) |
| | XGBoost CV accuracy | Purged time-series CV; temporal-holdout macro-F1 logged per run |
| | Isolation Forest precision | Held-out precision/recall/F1 at the calibrated gate, logged per run |
| | External-config evaluation | macro-F1 0.93 on an unseen generator configuration (seed 43, shifted mix): `eval_external.py` exists; no committed results artefact |
| | RAG confidence fusion | 4 signals, uncertainty-weighted average (static calibrated weights) |
| **Infrastructure** | API endpoints | 30 across 6 routers |
| | Frontend pages | 9 (React 19 + Vite 8 + Tailwind v4) |
| | Redis coordination | Dedup, DLQ stream, detection lock, anomaly-sync state, Pub/Sub, ATM-rank sorted set, analytics INCR/ZINCRBY, anomaly-list cache (15s), JWT blacklist, login limiter, RAG response cache, RAG limiter (grouping-dependent) |
| | LLM providers | W&B Serverless default, OpenRouter fallback when configured |
| **Testing** | Backend (pytest, CI scope) | 2,040 collected (unit 1,714 / integration 322 / eval 4; recounted 2026-12-15, collected ≠ passed locally) |
| | Frontend (vitest) | 490 passed across 54 files (run 2026-12-15) |
| | E2E (Playwright) | 10 across 5 specs (see Testing section) |
| | Terraform runs | 27 runs / 101 asserts in CI (30 runs / 113 asserts across the full tree) |
| **Deployment** | CI/CD pipelines | 5 workflow files (ci, cd, terraform, eval-gate, codeql; see Testing section) |
| | Cloud services | ECS, RDS (PostgreSQL 16 app DB), S3, SageMaker (Jun 2026 capture), Secrets Manager, EC2 (Kafka) |
| | AWS infrastructure modules | 10 Terraform modules |

---

## Demos

### AWS Infrastructure - VPC, ECS, SageMaker, CI/CD

Multi-AZ VPC with ECS Fargate, Kafka on EC2, RDS PostgreSQL (app DB), SageMaker inference endpoint, and automated CI/CD with Terraform. These captures date from Jun 2026. They show the commissioning deployment, since torn down.

| | |
| --- | --- |
| <img src="demos/vpc.png" width="760" alt="VPC with public/private subnets across 2 AZs"/> | **VPC topology (Jun 2026 capture)** - 10.0.0.0/16, 2 AZs, public + private subnets, NAT Gateway, Internet Gateway. All application traffic isolated in private subnets. |
| <img src="demos/ecs-cluster.png" width="760" alt="ECS Fargate cluster"/> | **ECS Fargate cluster (Jun 2026 capture)** - frame shows 5 services × 1/1 running tasks in ACTIVE state. Rolling updates, health check grace period, CloudWatch logs. |
| <img src="demos/ec2-alb.png" width="760" alt="Application Load Balancer"/> | **Application Load Balancer (Jun 2026 capture)** - routes traffic to ECS Fargate tasks in private subnets across both AZs for high availability. |
| <img src="demos/ec2-kafka.png" width="760" alt="Kafka broker on EC2"/> | **Kafka broker on EC2 (Jun 2026 capture)** - Kafka-only EC2 instance in a private subnet; Redis and ChromaDB ran as ECS tasks. |
| <img src="demos/cloudfront.png" width="760" alt="CloudFront distribution"/> | **CloudFront distribution (Jun 2026 capture)** - serves the React frontend from S3 with edge caching and HTTPS. |
| <img src="demos/sagemaker.png" width="760" alt="SageMaker endpoint InService"/> | **SageMaker endpoint (Jun 2026 capture)** - `laad-xgb-champion`, InService on ml.t2.medium, XGBoost 1.7-1 container, 8 classifier classes (7 anomaly classes + NORMAL) softmax probabilities. |
| <img src="demos/iam-roles.png" width="760" alt="Least-privilege IAM roles"/> | **IAM roles (Jun 2026 capture)** - 4 least-privilege roles: GitHub Actions OIDC, ECS execution, ECS task, SageMaker execution. |
| <img src="demos/secrets-manager.png" width="760" alt="Secrets Manager"/> | **Secrets Manager (Jun 2026 capture)** - 7 secrets listed in this capture; Terraform now defines 8 secret resources, injected into ECS containers via task definition. No hardcoded credentials. |
| <img src="demos/s3-buckets.png" width="760" alt="S3 bucket inventory"/> | **S3 buckets (Jun 2026 capture)** - 3 buckets: frontend hosting, MLflow artifacts, Terraform state (versioned). |
| <img src="demos/s3-terraform-state-versioning.png" width="760" alt="Terraform state versioning"/> | **Terraform state (Jun 2026 capture)** - locked via DynamoDB, versioned via S3. Full point-in-time recovery for all 10 modules. |

### CI/CD Pipeline

<img src="demos/ci.png" width="760" alt="CI pipeline"/> | <img src="demos/cd.png" width="760" alt="CD pipeline"/>
---|---
CI (Jun 2026 capture) - Python lint, checkov, pytest, vitest, Playwright E2E (current recounts in Testing section) | CD - Terraform plan → apply → ECS rolling update on merge to main

<img src="demos/cd-should-deploy.png" width="760" alt="CD-SHOULD-DEPLOY gate"/> | <img src="demos/terraform.png" width="760" alt="Terraform apply"/>
---|---
CD-SHOULD-DEPLOY - path-based filter skips infra when only docs change | Terraform plan/apply - automated via GitHub Actions OIDC, 10 modules, 149 static resource blocks excl. bootstrap (155 incl., static recount Dec 2026)

### Platform Walkthrough

<video width="760" src="https://github.com/user-attachments/assets/6d4f310c-e771-402c-956c-e5348305595f" title="Architecture overview animation showing end-to-end system flow from 7 log sources through Kafka to the React dashboard" controls></video>

> **Architecture Overview** - 8 log emitters (ATM events, hardware sensors, GCP Cloud Metrics, etc.) emitting into Kafka (KRaft) topics, the kafka-consumer service ingesting into PostgreSQL and ChromaDB, the detection engine scoring anomalies and publishing to Redis Pub/Sub, and the React dashboard displaying real-time analytics with auto-refresh.

### 3-Layer Anomaly Detection

<video width="760" src="https://github.com/user-attachments/assets/e3a59f59-8d6f-419b-87da-e520be77ccf6" title="3-layer anomaly detection engine animation showing ML ensemble, z-score, and heuristic filtering in the anomaly list" controls></video>

> **3-Layer Detection Engine** - ML_ENSEMBLE → ZSCORE → HEURISTIC pipeline: scored anomalies appear in the UI with type label (A1-A7 or UNKNOWN), severity (CRITICAL/HIGH/MAJOR), detector origin, model confidence score, and structured explanation.

### Agentic Hybrid RAG Diagnostic Assistant

<video width="760" src="https://github.com/user-attachments/assets/aad8a189-0d2e-4de0-9a8f-ff04e8dc6ba3" title="Agentic Hybrid RAG diagnostic assistant animation showing a conversation with confidence breakdown and citation grounding" controls></video>

> **Agentic Hybrid RAG** - End-to-end diagnostic conversation: ChromaDB retrieval → cross-encoder reranking → LLM response with verbalized confidence → reflexion (self-critique) → final answer with source citations.

### Real-Time Analytics Dashboard

<video width="760" src="https://github.com/user-attachments/assets/19d7ede8-d000-4e01-bfec-714f206448a7" title="Real-time analytics dashboard animation showing Chart.js visualizations with KPI cards and metric filters" controls></video>

> **Analytics Dashboard** - 4 KPI cards polling every 5 seconds, Bar/Line/Doughnut Chart.js visualizations, 5 time range options with adaptive bucket resolution.

### Kafka Ingestion Pipeline

<video width="760" src="https://github.com/user-attachments/assets/faf59298-5710-4a79-84d8-fbdafdcf789d" title="Kafka pipeline animation showing message flow through deduplication, processing, and dead letter queue" controls></video>

> **Kafka Pipeline** - gzip-compressed messages on `atm-events`/`atm-metrics` topics → deduplicator (Redis SET NX EX 3600 primary, 10K LRU fallback when Redis is unavailable) → batch processing (max.poll.records=500) → failed messages pushed to a Redis Stream DLQ before commit, with a library-level `replay_dlq` entrypoint for bounded operator-run replay (not auto-run in the consumer loop).

### MLflow on AWS

<video width="760" src="https://github.com/user-attachments/assets/1807441a-6208-43cf-984d-8a8452212df7" title="AWS MLflow integration animation demonstrating experiment tracking on RDS and model registry with champion aliases" controls></video>

> **AWS MLflow (Jun 2026 capture)** - Experiments tracked via MLflow v3.18.0 (local SQLite tracking store by default, via `MLFLOW_TRACKING_URI`) with model artefacts in S3. Shows experiment runs, logged metrics, and the model registry with `champion` alias promotion.

---

## Component Deep Dives

### Kafka Message Bus

Apache Kafka (KRaft mode, no ZooKeeper) serves as the central message bus, decoupling log generation from ingestion. The system uses **confluentinc/cp-kafka:7.5.0** with KRaft (no ZooKeeper dependency), 3 partitions per topic, 7-day retention, and gzip compression.

**Why Kafka over Redis PubSub?** Kafka persists to disk with configurable retention (7 days) and offset replay for backfill. Redis PubSub loses messages with no active subscriber. 3 partitions/topic enable parallel consumption with ordering. At-least-once delivery via manual offset commits after the flush + hybrid dedup: a crash before commit redelivers the batch, and dedup marks are deferred until the flush succeeds so a redelivered batch is not filtered as already seen.

**Producer Configuration:**

| Parameter | Setting | Rationale |
| --- | --- | --- |
| `acks` | `all` | Every message confirmed by all in-sync replicas before the produce call returns. With replication factor 1 there is one replica, so `acks=all` waits for that sole broker copy; it does not protect against loss of that broker. |
| `compression.type` | `gzip` | gzip compresses ATM log JSON before it reaches the broker (no measured ratio is recorded in this repo). The consumer decompresses transparently on read. |
| `retries` | `5` | Automatic retry on transient broker errors (leader election, network glitches). The producer does not enable idempotent production, so a retry after an ambiguous failure can duplicate a record; consumer dedup by `message_id` filters the redelivery. |
| `retry_backoff_ms` | `200` | Producer retry backoff added in code (`retry_backoff_ms=200`). |
| `batch.size` | `16384` (16 KB) | Producer batch cap. Messages of about 1 to 3 KB accumulate against this cap before gzip compression. |
| `linger.ms` | `10` | Waits up to 10ms to fill a batch before sending. Balances throughput (gzip compresses more rows per batch) against per-message latency. |
| `max.in.flight.requests.per.connection` | not set in code | `producer.py` sets only acks, retries, retry backoff, linger and compression, so in-flight requests use the kafka-python default. Ordering within a partition is therefore not pinned by a setting in this codebase. |
| `message.max.bytes` | `1048588` | Accommodates outlier ATM log entries without rejecting oversized messages. |

**Consumer Configuration:**

| Parameter | Setting | Rationale |
| --- | --- | --- |
| `enable.auto.commit` | `False` | Manual offset commits after handler success - no data loss on consumer restart |
| `max.poll.records` | `500` | Bounds per-iteration processing time. At ~3 KB/record, 500 records = ~1.5 MB batch, well within the 2 MB fetch.max.bytes default. |
| `max.poll.interval.ms` | `300000` (5 min) | Consumer must call poll() within this interval or be considered dead. 500 records with handlers fit comfortably under this. |
| `heartbeat.interval.ms` | `10000` (code default in `consumer.py`) | If the consumer crashes, the group rebalances after the session timeout without heartbeats. |
| `session.timeout.ms` | `30000` (30s) | Coordinator marks consumer dead after 30s without heartbeats. Matches the 3× heartbeat interval convention. |
| `auto.offset.reset` | `earliest` (code default; Compose overrides to `latest`) | On first join or offset commit failure, consumer starts from the oldest available message in code default - safe for backfill and recovery; Compose sets `latest` for the local stack. |
| `group.id` | `atm-platform-consumer` (code default via `KAFKA_CONSUMER_GROUP`) | Shared group ID enables consumer group rebalancing across multiple consumer instances (though currently a single instance). |

**2 Topics, 3 Partitions Each:**

| Topic | Partitions | Purpose | Retention |
| --- | --- | --- | --- |
| `atm-events` | 3 | Structured event messages (card insertions, transactions, errors, etc.) with JSONB payloads | 7 days log retention (`KAFKA_LOG_RETENTION_HOURS=168`, 168h) |
| `atm-metrics` | 3 | Numeric time-series metric readings (temperature, response time, memory, etc.) | 7 days log retention (168h, same as events) |

**Message Flow at the Consumer:**

1. **Poll** - `consumer.poll(timeout_ms=1000)` fetches up to 500 records from assigned partitions
2. **Deserialize** - Each record is parsed from UTF-8 JSON. Malformed messages route immediately to the Dead Letter Queue
3. **Hybrid Deduplication** - Each `message_id` (UUID4) is checked against its per-message Redis key (`SET EX 3600`, marked only after a successful flush). The in-memory 10K LRU is a fallback only when Redis is unavailable. Marks are deferred until after the batch flush succeeds.
4. **Topic Routing** - `atm-events` → `event_handler.py` (live path: handlers + validation, writes to PostgreSQL `events` table + ChromaDB buffer; parser classes exist for tests, see [Data Dictionary](Data Dictionary/) for schema definitions). `atm-metrics` → `metric_handler.py` (writes to PostgreSQL `metrics` table)
5. **Batched flush, then commit** - Handler rows are buffered per topic and flushed once per poll batch. Dedup marks and the deferred Chroma/analytics side effects run only after that topic's flush succeeds (`flush_ok`); a failed flush leaves the batch unmarked and uncommitted. The DB writes are idempotent via `ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING` against the migration-003 partial-unique indexes, so redelivery after a crash between flush and commit cannot double-insert. Offsets commit only when every non-empty buffer flushed and every failed message reached the DLQ (`flush_ok && dlq_ok`); otherwise nothing commits and the batch is redelivered
6. **Dead Letter Queue** - Failed messages are pushed to a Redis Stream (`retry_count` 0) before offsets commit. Replay is library-level only: `replay_dlq` in `backend/kafka/dlq.py` (also `python -m backend.kafka.dlq`) re-injects a bounded batch onto the original topic and XDELs each entry only after broker ack; it is not auto-run by the consumer loop and there is no in-process retry budget. The 5-retry 0.1s→2.0s exponential backoff belongs to the database `write_batch` path, not to the DLQ. If the DLQ push itself fails (Redis down), that poll's offset commit is suppressed so the message is redelivered rather than committed away with no durable copy.

**Error Handling Flow:**

```mermaid
flowchart TD
    POLL["consumer.poll()<br/>Up to 500 records, 1s timeout"] --> DESER["JSON deserialize<br/>UTF-8 decode"]

    DESER --> VALID{"Valid JSON?"}
    VALID -->|"No"| DLQ["XADD fails_to_dlq<br/>base64 raw bytes<br/>before commit"]
    VALID -->|"Yes"| DEDUP{"Dedup check<br/>per-message key exists?"}

    DEDUP -->|"Duplicate"| SKIP["Skip handler<br/>already processed"]
    DEDUP -->|"New message"| HANDLER["Route to handler<br/>event_handler / metric_handler<br/>rows buffered per topic"]

    DLQ --> GATE{"flush_ok AND<br/>dlq_ok?"}
    SKIP --> GATE
    HANDLER --> FLUSH["Batch flush per topic<br/>ON CONFLICT (message_id) DO NOTHING"]
    FLUSH --> FLUSHOK{"Flush<br/>succeeded?"}
    FLUSHOK -->|"Yes"| EFFECTS["Dedup marks + deferred<br/>Chroma/analytics effects"]
    FLUSHOK -->|"No"| NOcommit["No commit, no marks<br/>redelivered next poll"]
    EFFECTS --> GATE
    GATE -->|"Yes"| COMMIT["commit()<br/>Save offset"]
    GATE -->|"No: DLQ push failed"| NOcommit2["No commit<br/>redelivered next poll"]
    COMMIT --> DONE["✓ Batch processed"]

    classDef poll fill:#1e293b,stroke:#34d399,color:#ffffff;
    classDef process fill:#1e293b,stroke:#60a5fa,color:#ffffff;
    classDef error fill:#1e293b,stroke:#ef4444,color:#ffffff;
    classDef done fill:#1e293b,stroke:#fbbf24,color:#ffffff;

    class POLL poll;
    class DESER,DEDUP,HANDLER,FLUSH,EFFECTS process;
    class DLQ,NOcommit,NOcommit2 error;
    class DONE done;
```

**ChromaDB Buffer:** Per-ATM sliding window of 10 events. When the buffer fills, events are semantically chunked (LangChain `SemanticChunker`, which uses Ollama `nomic-embed-text` for splitting). The chunker then sends them to ChromaDB's `atm_logs` collection. The code does not set a collection `embedding_function`, so no 768-dim embedding claim is made for this upsert path. Batching delays the upsert until a per-ATM window fills or the flush interval elapses.

**Throughput characteristics:** ~100 messages/sec sustained on a single consumer (commissioning-instance figure; no committed benchmark artefact; the stress test is mocked). gzip reduces ~250 KB/s raw JSON to ~85 KB/s on the wire. Broker stores ~3.5 GB/day uncompressed, ~1.2 GB/day on disk with gzip.

---

### Database Design

PostgreSQL 16 (Alpine) with a lean data lake design - unified `events` and `metrics` tables with JSONB payloads, plus dedicated tables for anomalies and RAG data. The schema follows a **schema-on-read** philosophy. A new log source needs a new live handler and validation rules. It requires no migration of the events/metrics tables. `backend/src/database/schema.sql` is the source of truth (11 tables, 3 views, 21 named `CREATE INDEX` statements). Numbered migrations (001–005) are applied on top at startup by `init_db` under a session advisory lock, tracked in a `schema_migrations` table (API-22/23), so a live database has a 12th table and converges without manual DDL on existing databases.

**Core Tables:**

| Table | Purpose | Key Columns | Row Count |
| --- | --- | --- | --- |
| `atms` | ATM device registry | `atm_id` (PK), `os_version`, `location_code` | Per-ATM |
| `events` | Structured ATM event messages | `id` (PK, BIGSERIAL), `timestamp`, `atm_id` (FK), `event_type`, `severity`, `payload` (JSONB) | Per Request |
| `metrics` | Numeric time-series readings | `id` (PK, BIGSERIAL), `timestamp`, `entity_id`, `metric_name`, `metric_value`, `payload` (JSONB) | Per Request |
| `anomalies` | Detection engine results | `id` (PK), `detected_at`, `anomaly_type`, `atm_id` (FK), `model_confidence_score`, `severity`, `sources_involved` (JSONB), `is_active`, `is_starred` | By detection |
| `ingestion_errors` | Failed message log | `id` (PK), `timestamp`, `source`, `error_detail`, `raw_input` | Trace-level |
| `rag_queries` / `rag_feedback` | RAG history + user feedback | Full query + response + user rating | Per conversation |
| `anomaly_feedback` | User feedback on detected anomalies | Feedback rows linked to anomalies | Per feedback event |
| `users` / `retention_config` | Auth + retention policy | Hashed passwords, single-row retention window | Per user / global |

**Indexing Strategy (21 named B-tree indexes in `schema.sql`, plus 2 partial-unique `message_id` indexes and 1 `NULLS NOT DISTINCT` unique index added by migrations 003/004):**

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
| `idx_events_timestamp` | `timestamp` | API-24 timestamp range analytics | Range |
| `idx_events_source_time` | `source`, `timestamp` | Source-scoped time ranges | Composite range |
| `idx_metrics_timestamp` | `timestamp` | API-24 timestamp range analytics | Range |
| `idx_metrics_source_time` | `source`, `timestamp` | Source-scoped time ranges | Composite range |
| `idx_anomalies_detected_at` | `detected_at` | Detection-time ranges | Range |
| `idx_anomalies_active_detected_severity` | `is_active`, `detected_at`, `severity` | Active-anomaly severity windows | Composite range |

**Unified Analysis View:**

The `v_unified_analysis` view is a `UNION ALL` over the flattened event and metric views (`v_events_flat` / `v_metrics_flat`, `schema.sql:181-247`), with `COALESCE` normalization for fields that live in each row's JSON payload, providing a single query target for the ML detection engine (condensed):

```sql
CREATE VIEW v_unified_analysis AS
SELECT event_id_internal, timestamp,
    COALESCE(source, raw_payload->>'source', 'EVENT') AS source,
    COALESCE(atm_id, raw_payload->>'atm_id', raw_payload->>'entity_id') AS atm_id,
    correlation_id, transaction_id, event_type,
    COALESCE(severity, raw_payload->>'log_level', 'UNKNOWN') AS severity,
    message, atm_status, component,
    NULL::TEXT AS metric_name, NULL::DOUBLE PRECISION AS metric_value,
    response_time_ms, error_code, exception_class, error_detail, raw_payload
FROM v_events_flat
UNION ALL
SELECT event_id_internal, timestamp,
    COALESCE(source, raw_payload->>'source', 'METRIC') AS source,
    COALESCE(atm_id, raw_payload->>'atm_id', raw_payload->>'entity_id') AS atm_id,
    correlation_id, transaction_id, event_type,
    COALESCE(severity, raw_payload->>'log_level', 'UNKNOWN') AS severity,
    message, atm_status, component,
    metric_name, metric_value,
    response_time_ms, error_code, exception_class, error_detail, raw_payload
FROM v_metrics_flat;
```

**Connection Pool Management:**

| Parameter | Value | Purpose |
| --- | --- | --- |
| `DB_POOL_MIN` | 2 | Keep 2 connections warm for low-latency API responses |
| `DB_POOL_MAX` | 10 | Per-process upper bound; 4 workers + consumer + generator + MCP = 70 worst case |
| `retry_backoff` | 3 retries, exponential | Covers transient RDS failover, load spikes |
| `PoolClass` | `ThreadedConnectionPool` | Thread-safe - shared by API (4 uvicorn workers) and consumer (single process) via import |
| `health_check` | `pg_isready` in Docker Compose | Container-level dependency resolution before service starts |
| `connect_timeout` | 5s (+ keepalives) | Bounds connection setup so a dead network fails fast into the retry loop (API-26) |
| `release_conn` | discards broken connections | Closed/rollback-failed connections are closed, not returned to the pool (API-46) |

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

Unresolved anomalies (`is_active = 1`) are preserved regardless of age - the detection engine may need historical context for cross-referencing. Anomalies are deleted only when `is_active = 0` and past the retention window.

**Why not TimescaleDB?** PostgreSQL with proper indexing handled about 100 msg/sec on the commissioning deployment (see [Metrics provenance](../README.md#key-metrics-at-a-glance); no committed load-test artefact supports a higher figure). The unified view pattern provides the time-window semantics TimescaleDB hypertables would enforce, without adding an extension dependency. If throughput grows 10×, adding `PARTITION BY RANGE (timestamp)` is a single DDL statement away.

**Entity-Relationship Diagram:**

```mermaid
erDiagram
    atms ||--o{ events : "atm_id (FK, nullable)"
    atms ||--o{ metrics : "entity_id maps to atm_id"
    atms ||--o{ anomalies : "atm_id (FK, nullable)"
    users ||--o{ rag_queries : "user_id (FK)"
    rag_queries ||--o{ rag_feedback : "query_id (FK)"
    rag_queries ||--o{ rag_agent_traces : "query_id (FK)"
    anomalies ||--o{ anomaly_feedback : "anomaly_id (FK)"

    atms {
        text atm_id PK
        text os_version
        text location_code
    }

    events {
        bigint id PK
        timestamptz timestamp
        text source
        text atm_id FK
        text correlation_id
        text transaction_id
        text event_type
        text severity
        text message
        jsonb payload
        text message_id UK "partial unique (migration 003)"
    }

    metrics {
        bigint id PK
        timestamptz timestamp
        text source
        text entity_id
        text metric_name
        double metric_value
        jsonb payload
        text message_id UK "partial unique (migration 003)"
    }

    anomalies {
        bigint id PK
        timestamptz detected_at
        text anomaly_type
        text atm_id FK
        text correlation_id
        text transaction_id
        double model_confidence_score
        text severity
        text title
        text explanation
        text recommended_action
        jsonb sources_involved
        text feedback_rating
        int false_positive_count
        int is_active
        int is_starred
    }

    users {
        bigint id PK
        text username UK
        text password_hash
        text role "admin | user"
        timestamptz created_at
    }

    rag_queries {
        bigint id PK
        bigint user_id FK
        text query_text
        text answer_text
        double uncertainty_score
        timestamptz created_at
    }

    rag_feedback {
        bigint id PK
        int query_id FK
        text feedback_rating "helpful | not_helpful | uncertain"
        timestamptz created_at
    }

    rag_agent_traces {
        bigint id PK
        bigint query_id FK
        text mode
        int rounds
        int model_calls
        jsonb tool_calls
        jsonb latencies
        jsonb selected_tools
        int retries
        bigint tokens_in
        bigint tokens_out
        text provider
        double cost_usd
    }

    anomaly_feedback {
        bigint id PK
        bigint anomaly_id FK
        bigint user_id FK
        text feedback_rating
        timestamptz created_at
    }

    ingestion_errors {
        bigint id PK
        timestamptz timestamp
        text source
        text error_detail
        text raw_input
    }

    retention_config {
        int id PK "singleton row (id = 1)"
        int retention_days
        timestamptz updated_at
    }
```

---

### 3-Layer Anomaly Detection Engine

The core detection system combines ML, statistical analysis, and deterministic rules to identify all 7 known anomaly types (A1-A7) plus novel UNKNOWN patterns. Runs inline in the consumer poll loop at intervals of 30 seconds or more, under the Redis detection lock (fail-open when Redis is unavailable), against configurable time-windowed data (default 600s).

```mermaid
flowchart TD
  subgraph Window ["Data Window (600s configurable via ML_WINDOW_SECONDS)"]
    Q["v_unified_analysis query<br/>>=5 rows required"]
    FE["Feature extraction<br/>48 features in 6 groups"]
    BU["RollingBaseline update<br/>20-vector history"]
  end

  subgraph Layer1 ["Layer 1: ML_ENSEMBLE (Primary)"]
    IF["Isolation Forest<br/>score_samples(dynamic subset)"]
    IF_ANOM{"IF score <= calibrated<br/>threshold?"}
    XGB["XGBoost<br/>predict_proba(features_48dim)"]
    HIGH{"confidence >= calibrated<br/>threshold && class != NORMAL?"}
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

**Why 3 layers?** Each layer fails independently. ML_ENSEMBLE catches known/novel patterns with purged time-series CV and temporal holdout (prior Sep 2025 run, artefacts gitignored and not in this repo: 99.0% CV accuracy, 0.94 temporal-holdout macro-F1, 0.93 on an unseen generator configuration; see ML Training provenance), and is skipped when artefacts cannot load. ZSCORE and HEURISTIC still run in that case: ZSCORE flags deviation from the rolling median/MAD baseline, and HEURISTIC runs 7 deterministic detectors using multi-source correlation.

**Feature Engineering - 48 Features in 6 Groups** (from `FEATURE_NAMES` in `feature_engineering.py`):

| Group | Features | Description |
| --- | --- | --- |
| **Metric statistics** | 16 | Mean/max/rate/slope/min aggregates for JVM memory/GC, CPU, OS memory, network errors, Kafka response time and success rate, container restarts |
| **Percentile features** | 9 | p75/p90/p95/p99 percentiles for JVM/OS memory, Kafka response time, and CPU usage |
| **Temporal/slope features** | 5 | Linear slopes over the window for JVM memory, OS memory, Kafka response time/success rate, and CPU usage |
| **Event counts** | 10 | Per-source event counts (ATM app errors, terminal-handler fatal/startup/OOM, hardware cassette empty/low, Kafka offline/null-status, timeouts, network disconnects) |
| **Severity-weighted** | 2 | FATAL/CRITICAL weighted sum and total error-event count |
| **Cross-source / anomaly flags** | 6 | Sources with errors, has-OOM/network-disconnect/timeout flags, Kafka out-of-order flag, unique ATM count |

Isolation Forest uses a **dynamic subset**: `K = min(max(20, nonzero-importance features), 48)`, selected by XGBoost feature importance at training time. The Sep 2025 local artefact recorded indices 0..45 (46 features); the subset size is not a fixed constant.

**Layer 1 - ML_ENSEMBLE (Primary):** Two feature paths (XGBoost: 48-dim, IF: dynamic subset, `K = min(max(20, nonzero-importance), 48)`). Decision flow:

- IF score ≤ calibrated threshold (artifact `if_unknown_threshold.json`, e.g. -0.4990) → XGBoost predict_proba
  - Known anomaly if `class != NORMAL` and `confidence >=` the calibrated threshold persisted in `training_metadata.json` (`confidence_threshold`, ML-20; falls back to 0.70 for older artefacts or an invalid value) → save as detected type (A1-A7)
  - Novel pattern if `class == NORMAL` but `IF score <=` the artifact threshold in `if_unknown_threshold.json` (-0.4990 in the Sep 2025 run) → save as UNKNOWN
- IF score above the calibrated threshold → propagate to Layer 2 (may still be caught by ZSCORE)

**Layer 2 - ZSCORE:** Rolling 20-vector per-feature baseline. When a scaler is loaded, history and query are scaler-transformed first; the per-feature median and MAD are then computed on the transformed values, giving the robust scale `1.4826 × MAD_i`. Without a scaler the same median/MAD computation runs on raw features. The scale is floored to avoid division by zero, and features constant across the baseline (MAD = 0) are excluded so they cannot flag. `z_i = (x_i - median_i) / (1.4826 × MAD_i)`. Features with `|z| > 3.0` are flagged as UNKNOWN, with confidence `min(|z|/5.0, 1.0)`.

**Layer 3 - HEURISTIC (Fallback):** 7 deterministic detectors, always active, zero model dependency:

| Detector | Triggers For | Pattern |
| --- | --- | --- |
| Network Timeout | A1 | ≥3 occurrences of NETWORK_DISCONNECT + Kafka Offline + TIMEOUT within window |
| Cash Cassette | A2 | ≥2 CASSETTE_EMPTY events + (Kafka OutOfService OR CASH_DISPENSE_ERROR with TPS=0) |
| JVM Memory | A3 | Rising heap (≥50% increase) + OOM events, server-type entity |
| Container Restart | A4 | Restart counter > 0 + ≥2 STARTUP/FATAL events, server-type entity |
| Response Time | A5 | ≥2 metrics with response_time > 3000ms + success_rate < 90% |
| OS Memory | A6 | memory_usage >= 90% OR >30% increase + ThreadAbortException, server-type entity |
| Out-of-Order | A7 | Offset gaps in Kafka + null event fields + malformed values |

Cross-layer dedup via `(anomaly_type, atm_id)` pairs ensures the same anomaly isn't saved twice across layers. A 10-min dedup window prevents repeated saves across 30s detection cycles.

**SageMaker Cross-Check:** After the ML ensemble, one cross-check call sends the last entity's per-entity scaled feature vector (the same vector the local model scored) to the endpoint when `SAGEMAKER_ENDPOINT_NAME` is configured; the parsed response is compared with the local label and a mismatch is logged as a warning. It never overrides the local decision, and explicit 5s connect / 10s read timeouts keep it well inside the detection-lock TTL (ML-16).

### 7 anomaly types

A1 (CRITICAL) - Network Timeout Cascade: ≥3 of NETWORK_DISCONNECT + Kafka Offline + TIMEOUT.
A2 (CRITICAL) - Cash Cassette Empty: ≥2 CASSETTE_EMPTY + Kafka OutOfService (or cash-dispense error with 0 TPS).
A3 (MAJOR) - JVM Memory Leak: rising heap ≥50% + OOM, 40% server.
A4 (MAJOR) - Container Restart Loop: restart>0 + ≥2 STARTUP/FATAL, 40% server.
A5 (MAJOR) - Response Time Spike: ≥2 Kafka RT > 3000ms + success < 90%.
A6 (MAJOR) - OS Memory Pressure: memory ≥ 90% OR >30% increase + ThreadAbortException, 40% server.
A7 (HIGH) - Out-of-Order Kafka: offset gaps + null fields + malformed values.
UNKNOWN (HIGH): IF score ≤ the calibrated artifact threshold, or |z| > 3.0 on the 1.4826×MAD scale.

> For detailed signal-level specifications, correlation IDs, and cross-channel correlation opportunities, see the [Anomaly Detection Guide](anomaly_detection_guide.md).

---

### ML Training & MLOps

```mermaid
flowchart TD
  subgraph Data ["Data Preparation"]
    SYNTH["Synthetic Training Data<br/>training_data.json<br/>2.6M rows, 6h, all 8 classifier classes"]
    WIN["Sliding Windows<br/>600s window, 300s step<br/>Min 5 rows per window"]
    FE["Feature Extraction<br/>48 features per window"]
  end

  subgraph Training ["Model Training"]
    XGB_TRAIN["XGBoost Classifier<br/>100 estimators, max_depth=6<br/>lr=0.1, subsample=0.8"]
    CV["Purged time-series CV<br/>Up to 5 folds<br/>metrics logged per run"]
    BAL["Class Balancing<br/>sample_weight = normal_count / class_count"]
    IF_TRAIN["Isolation Forest<br/>Grid search 9 fits<br/>n_estimators=200"]
    FS["Feature Selection<br/>XGBoost importance -> dynamic subset<br/>for IF"]
    TC["Threshold Calibration<br/>F1-maximizing sweep<br/>200 thresholds -> -0.4990"]
  end

  subgraph Registry ["Model Registry (MLflow)"]
    SAVE["10 artefacts + 2 model entries<br/>xgb, if, scaler, encoder,<br/>feature names, indices, threshold"]
    REG["Register Models<br/>atm-xgb-classifier<br/>atm-isolation-forest"]
    ALIAS["champion Alias<br/>MLflow 3.x API"]
    AWS["Storage<br/>local SQLite tracking store (default)<br/>S3 Artifact Bucket"]
  end

  SYNTH --> WIN --> FE
  FE --> XGB_TRAIN --> BAL --> CV
  FE --> IF_TRAIN --> FS --> TC
  TC & CV --> SAVE --> REG --> ALIAS --> AWS
```

> **Provenance (read before the tables below):** The figures in this section come from a prior **Sep 2025 local training run** whose artefacts (`training_data.json` and the model artefacts) are **gitignored and not committed to this repository**, so they are not reproducible from the repo alone. The local matrices from that run are n=5,750 windows (CV) / 1,442 windows (temporal) and their supports differ from the tables below; the tables reproduce that run's logged MLflow figures as recorded at the time.

**Training Data:**

The synthetic training dataset (`training_data.json`, Sep 2025 untracked local artefact; 2,593,085 rows in the gitignored file, not committed or reproducible from this repo). The file covers 6 hours of simulated ATM operations with injected anomalies. I tuned the injection periods so every rare class has ≥50 training windows:

| Attribute | Value |
| --- | --- |
| Total rows | 2,593,085 |
| Time span | 6 hours |
| Window size | 600 seconds (code default `ML_WINDOW_SECONDS=600`) |
| Window step | 300 seconds (code default `ML_STEP_SECONDS = ML_WINDOW_SECONDS // 2`) |
| Total windows (≥5 rows) | 7,192 |
| Classes | 8 (NORMAL + A1-A7) |
| Features per window | 48 (full), dynamic subset for IF (46 indices in the Sep 2025 local artefact) |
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

Windows from the final ~72 minutes never overlap the training window in time, which is the closest thing to "evaluating next week's data":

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

To guard against training-data circularity, the champion from the rebalanced dataset (seed 42, config A) was evaluated on an independent dataset. That dataset used a different seed and a shifted injection mix (seed 43, config B; rare classes made more frequent, common classes less). (`eval_external.py` exists; there is no committed results artefact for this evaluation.) Results on 7,193 unseen windows: **XGBoost macro-F1 0.93** (balanced accuracy 0.91, accuracy 0.99), Isolation Forest precision **96.0%** (AUC-ROC 0.76, PR-AUC 0.47). A7 remains the hardest class (F1 0.66; recall 0.5-0.56 across all three evaluations; its out-of-order signature overlaps normal Kafka jitter), and is additionally covered by the deterministic heuristic layer.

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

**10 logged artefact files + 2 registered model entries** (`log_artifact` calls in `train.py`, plus `log_model` for XGBoost and Isolation Forest):

| Artifact | Type | Purpose |
| --- | --- | --- |
| `xgb_temporal_confusion_matrix.json` | JSON | Temporal-holdout 8×8 confusion matrix (final 20% of wall-clock) |
| `xgb_confusion_matrix.json` | JSON | Written from the same temporal matrix in the current code (known quirk: identical to `xgb_temporal_confusion_matrix.json`) |
| `if_feature_indices.json` | JSON | Indices of the dynamic IF feature subset (46 indices in the Sep 2025 local artefact) |
| `if_unknown_threshold.json` | JSON | F1-maximizing optimal threshold (-0.4990) |
| `xgb_classifier.joblib` | Pickle | Trained XGBoost model (48 features, 8 classifier classes) |
| `label_encoder.joblib` | Pickle | Encodes anomaly type strings ↔ integers |
| `isolation_forest.joblib` | Pickle | Trained Isolation Forest model (dynamic IF subset) |
| `scaler.joblib` | Pickle | StandardScaler fitted on training data (48 dims) |
| `feature_names.json` | JSON | List of all 48 feature names in order |
| `training_metadata.json` | JSON | Training run metadata |

Plus 2 `log_model` entries registered in MLflow (`xgb_classifier`, `isolation_forest`).

**MLflow MLOps Workflow:**

1. **Training** → MLflow experiment tracks params, metrics, and artefacts to the local SQLite tracking store (default, via `MLFLOW_TRACKING_URI`)
2. **Registration** → Models registered as `atm-xgb-classifier` and `atm-isolation-forest` in MLflow Model Registry
3. **Champion Alias** → Best-performing run gets `champion` alias (MLflow 3.x API - replaces deprecated stage-based promotion), gated since ML-21: a new run takes the alias only when it is at least as good as the incumbent on the comparable metric; the first champion always promotes
4. **Artifact Storage** → Model binaries are written to the local artifact directory (`MODEL_ARTIFACT_DIR`, default `artifacts/` beside the module, ML-37) and logged to MLflow; where the MLflow server stores them is server configuration, not a hard-coded bucket
5. **Loading** → Serving loads joblib artifacts from `MODEL_ARTIFACT_DIR` and downloads them from S3 (`S3_MODEL_ARTIFACTS_PATH`) only when they are missing locally
6. **Auto-Retrain** → The startup check is skipped in production; models reload on a 300s poll and retraining is a manual admin action
7. **Git Integration** → Every training run is tagged with the Git commit SHA for full reproducibility

---

### Agentic Hybrid RAG Diagnostic Assistant

An agentic hybrid RAG system: a LangGraph agent over 12 MCP tools routes between true-hybrid retrieval (`search_knowledge`: dense `nomic-embed-text` + BM25 sparse → RRF k=60 → cross-encoder `ms-marco-MiniLM-L-2-v2` → temporal boost), structured metric/anomaly queries, and the knowledge base. The generator applies 4-stage reasoning (self-consistency, reflexion, citation grounding, verbalized confidence) with multi-signal confidence fusion. Exposed via `POST /api/rag/agent` in two modes. `hybrid` uses deterministic tool selection. `agentic` uses free-form agent routing with grounding-gated re-retrieval. It uses a single env-driven OpenAI-compatible LLM provider. W&B Serverless Inference is the default (`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`). It serves all LLM calls (agent, generator, self-consistency, reflexion, RAGAS judge). Evaluation deltas are therefore retrieval-only. Designed for diagnostic conversations around ATM anomalies - users ask about specific anomaly IDs, entities, time ranges, or symptoms.

> **Terminology:** *Hybrid retrieval* = dense + BM25 → RRF fusion inside `search_knowledge` (both modes). *Hybrid mode* = deterministic planner (`search_knowledge` + ≤1 structured tool, 0 planning LLM calls, never retries) · *Agentic mode* = free-form tool loop with grounding-gated retry (<0.6).

**Why ChromaDB over Pinecone?** Self-hosted in Docker: no per-vector API costs, and log data stays on the local network. `SemanticChunker` uses Ollama `nomic-embed-text` for splitting; the collection code does not set an `embedding_function`, so no collection-embedding claim is made.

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
    FILTER["RRF Fuse + Metadata Filter<br/>RRF k=60, anomaly type, atm_id, severity"]
    CE["Cross-Encoder Reranking<br/>ms-marco-MiniLM-L-2-v2<br/>joint query+chunk scoring, then temporal boost (6h decay)"]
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

The ChromaDB ingestion pipeline processes each ATM event through LangChain's `SemanticChunker` (threshold-based). It splits log sequences into semantically coherent segments. It uses Ollama `nomic-embed-text` for splitting. The code does not set a collection `embedding_function`, so chunks are not claimed to be embedded as 768-dim vectors on this path; no data leaves the local network. The `atm_logs` collection stores metadata alongside each chunk:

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
4. **Retrieval** (`retrieve(..., enable_hybrid=True)` by default) - dense ChromaDB query (`top_k*3`) + BM25 sparse pool (Okapi k1=1.5, b=0.75, `top_k*3`) fused via RRF (k=60), with metadata filter from extracted query entities; then cross-encoder rerank (`ms-marco-MiniLM-L-2-v2`), then the temporal boost (6h half-life decay) applied **after** reranking so recency survives into the final ranking (RAG-21), truncate to `[:top_k]`. Hybrid disables above a 5000-doc collection gate; the sparse pool uses a 5-entry cache.
5. **Cross-Encoder Reranking** - `ms-marco-MiniLM-L-2-v2` jointly scores each (query, chunk) pair. Top-3 chunks proceed to the LLM.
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

Embeddings remain local: `chroma_buffer` / `kafka-consumer` embed via Ollama `nomic-embed-text` (`OLLAMA_BASE_URL`), so log data never leaves the network. When the LLM call in `_generate_single` raises, `_generate_fallback` returns template summaries built from the top retrieved chunks (model `fallback-template`) instead of an error.

**Agentic API (`POST /api/rag/agent`):**

The request is `AgentQueryRequest { query, mode (hybrid|agentic), atm_id? }`. The response is `AgentQueryResponse { answer, sources, confidence, citations, trace_id, ... }`. Request guards, in order: rate limit (per `RAG_RATE_LIMIT`) → sanitization (unsafe tokens replaced with `[FILTERED]`, never a 400) → Redis cache (`rag:agent:{mode}:{atm_id|none}:{top_k|default}:{0|1 include_trace}:{sanitized_query}`, 300s TTL). Every run persists a trace (`rag_agent_traces` table) recording tool calls, rounds, model calls, latency, selected tools, and token usage (`tokens_in`/`tokens_out`, populated since RAG-18) for observability and eval. The legacy `POST /api/rag/query` remains as the non-agent baseline. ATM scoping is agent-side only: the wrapper clamps tool arguments to the session ATM, blocks fleet-wide tools in scoped sessions, and post-filters results — direct MCP clients are not scoped (they must present the bearer token; production fails closed without one).

**Evaluation & CI:**

RAGAS 0.4.x evaluation over a 50-query golden set (5 categories × 10: semantic, structured, hybrid, multi-step, adversarial; 82% human-reviewed) across three systems. `baseline` uses fixed retrieval and no agent. `hybrid` uses an agent with deterministic tools. `agentic` adds reflexion, self-consistency and grounding, plus D13 re-retrieval. The scores cover `context_recall`, `faithfulness`, `llm_context_precision_with_reference`, `answer_relevancy`. `make eval-ragas` runs the harness (`FLAGS` passthrough: `--fast`, `--limit N`, `--refresh-baseline`, `--baseline`). The report command `python -m backend.tests.eval.report` renders global/per-category tables, agent metrics (tool-selection accuracy, retrieval efficiency, retry rate, est. cost/query), the adversarial pass/fail matrix, and cost-vs-quality. A guardrail suite (G1-G17) covers rate limit, sanitization, cache-key scoping, truncation backstop, and no-answer paths. The CI gate (`.github/workflows/eval-gate.yml`) runs the eval on PRs and `main`. It compares against the committed `docs/eval/baseline.json` (fails on faithfulness < 0.5, context_recall < 0.3, or any drop > 0.05). It uploads `eval_results/`. It is neutral (green) without a `WANDB_API_KEY` secret.

**Results (committed baseline, `docs/eval/baseline.json` - 20 queries per system):**

| System | context_recall | faithfulness | context_precision (w/ reference) | answer_relevancy |
| --- | --- | --- | --- | --- |
| `baseline` (fixed retrieval, no agent) | 0.533 | 0.982 | 0.711 | 0.650 |
| `hybrid` (agent, deterministic tools) | 0.350 | 0.908 | 0.645 | 0.602 |
| `agentic` (free routing + D13 re-retrieval) | **0.708** | 0.940 | **0.874** | **0.801** |

All three systems share one LLM (`LLM_MODEL`), so the deltas are retrieval-only. The agentic system's adaptive tool routing plus grounding-gated re-retrieval roughly **doubles context_recall over the deterministic hybrid** (0.708 vs 0.350) and achieves the best context precision (0.874); faithfulness stays ≥ 0.908 across all systems.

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

Self-consistency runs via `ThreadPoolExecutor` with samples in parallel, and the first sample is reused as the primary response text to avoid a further generation call. The response is returned only after self-consistency, reflexion, verbalized confidence and citation grounding have run, so those stages add to the latency above. Latency figures are pre-retrofit measurements; the RAGAS quality scores above come from the committed eval baseline. For re-measured agent latency from persisted traces, run `python -m backend.tests.eval.report`.

---

### Redis Infrastructure (8 Patterns)

Redis 7 (Alpine) provides distributed coordination from a single shared client with connection pooling (max 20, 2s timeout). The mechanisms in code are: message deduplication, the DLQ stream, the detection lock, anomaly-sync state, Pub/Sub streaming, the ATM-rank sorted set, analytics counters (`INCR`/`ZINCRBY`; the former HyperLogLog unique-ATM tracking was dead code and was removed in API-41 — `unique_atms` is now the `atms` row count), the anomaly-list cache (15s), the JWT blacklist, the login limiter, the RAG response cache, and the RAG limiter. The count depends on how they are grouped, so no single "pattern count" is asserted. Fall-backs differ by mechanism: dedup and the login limiter fall back to per-process in-memory state, cache misses read PostgreSQL, and the detection lock and JWT blacklist fail open when Redis is unavailable (the sweep proceeds without the lock; a revoked token stays valid until Redis returns or the token expires).

**Data Flow - How Redis Serves Each Service Layer:**

```mermaid
flowchart TD
    subgraph Redis7 ["Redis 7 (Alpine) - Single Instance"]
        POOL["Connection Pool<br/>max_connections=20<br/>socket_timeout=2s<br/>retry_on_timeout=True"]

        R1["Rate Limiting<br/>ZADD + ZREMRANGEBYSCORE + ZCARD<br/>10 req/min sliding window"]
        R2["Message Dedup<br/>per-message SET EX 3600<br/>marks deferred to flush"]
        R3["JWT Blacklist<br/>SETEX<br/>TTL = token expiry"]
        R4["Distributed Lock<br/>SET NX EX max(4x interval, 20s)<br/>atomic lock/unlock via Lua"]
        R5["Pub/Sub Streaming<br/>PUBLISH + SUBSCRIBE<br/>anomaly alerts channel"]
        R6["Response Cache<br/>GET + SETEX<br/>RAG: 300s / Anomalies: 15s"]
        R7["Dead Letter Queue<br/>XADD + XREAD + XDEL<br/>Stream-backed"]
        R8["Analytics Counters<br/>INCR + ZINCRBY"]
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

**Coordination mechanisms - Implementation & Degradation Details:**

| # | Pattern | Data Structure | Operations | Degradation |
| --- | --- | --- | --- | --- |
| 1 | **Rate Limiting** | Sorted Set | `ZADD timestamp:req`, `ZREMRANGEBYSCORE -inf (now-60s)`, `ZCARD` | Falls back to in-memory counters per worker. Rate limit becomes per-worker (less accurate) but the API stays up. |
| 2 | **Message Deduplication** | Per-message key, `SET NX EX 3600` | `SET kafka:dedup:id:{message_id} 1 NX EX 3600`; the consumer checks without marking and marks are deferred until after the batch flush | 10K-entry LRU `OrderedDict` in process memory. On Redis failure, dedup degrades to process-scoped (no cross-restart dedup, but in-flight dedup survives). |
| 3 | **JWT Blacklist** | String + TTL | `SET blacklist:{sha256(token)} 1 EX {remaining_ttl}` | No in-memory fallback: the check fails open on Redis outage, so a revoked token authenticates until Redis returns or the token expires. Blacklist writes fail open at logout too (cookie cleared, token not revoked in Redis). |
| 4 | **Distributed Lock** | String | `SET lock:detection {token} 1 NX EX max(4x ANOMALY_INTERVAL_S, 20)` (120s at the 30s default), ownership-checked Lua release | Lock failure → proceed without lock. Risk of concurrent detection cycles (both consumers run simultaneously) - duplicate anomaly writes are deduped downstream. |
| 5 | **Pub/Sub Streaming** | Pub/Sub + Sorted Set | `PUBLISH channel msg` + `SUBSCRIBE` | Zero subscribers: the publish returns `False` and logs a warning (the ATM-rank `ZINCRBY` is pipelined atomically before the receiver check). The anomaly is already persisted in PostgreSQL — Pub/Sub is notification only, not delivery. |
| 6 | **Response Caching** | String | `GET cache:{key}` + `SETEX` | Cache miss → query PostgreSQL directly. API still responds at DB speed (typically <100ms). |
| 7 | **Dead Letter Queue** | Stream | `XADD ingestion:dlq * {payload}` (maxlen 10000, `retry_count` 0; library-level `replay_dlq` entrypoint, not auto-run) | On Redis failure the push fails and the failure is logged; replay deletes an entry only after broker ack. |
| 8 | **Analytics Counters** | `INCR` + `ZINCRBY` | Per-source event counts and sorted-by-hour time-series; `unique_atms` is the `atms` table count (the former HyperLogLog tracking was dead code and was removed, API-41) | Falls back to returning zeros - analytics charts show no data until Redis recovers. No data loss since raw events persist in PostgreSQL. |
| - | **Additional mechanisms** | Various | Anomaly-sync state, ATM-rank sorted set, anomaly-list cache (15s), login limiter, RAG response cache, RAG limiter | Each degrades to its PostgreSQL / in-memory fallback. |

**Why Redis over alternatives?** At about 100 msg/s on the commissioning deployment, one Redis instance carried these mechanisms, with in-memory data structures instead of PostgreSQL tables for rate limiting and real-time counters. A single Redis is a single point of failure for coordination correctness: when it is unavailable, dedup narrows to per-process memory, the detection lock is skipped, blacklist checks pass, and analytics counters return zeros (see table above). Raw events remain in PostgreSQL, so those fall-backs lose coordination guarantees, not stored records.

---

### Frontend Architecture

A React 19 SPA with Vite 8, Tailwind CSS v4 (beta), Chart.js, and 17 shadcn/ui components. Multi-stage Docker serves it (Node.js builder → digest-pinned unprivileged nginx listening on 8080, with CSP and security headers in `frontend/nginx.conf`).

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
| **Auth** | JWT + bcrypt | Token stored in localStorage, sent as Bearer header. `require_admin` guard on admin routes + API. Redis token blacklist for logout (fails open when Redis is unavailable, so a revoked token may still authenticate until Redis returns or it expires). Role-aware UI (nav items, admin panel visibility). |
| **Theme** | Tailwind dark mode | CSS class toggle on `<html>`. Persistent via localStorage. All shadcn/ui components support both themes. |
| **Skeleton loading** | Per-card shimmer | Each page defines skeleton variants matching its card layout, shown while its query is in flight. |
| **Build** | Multi-stage Docker | `node:26-alpine` builder → digest-pinned `nginxinc/nginx-unprivileged:alpine` serve (uid 101, port 8080; host 5173 in Compose). All assets minified + content-hashed filenames. Nginx sets CSP/security headers and reverse-proxies `/api/*` to the FastAPI backend. |

---

## AWS Deployment & Infrastructure

The platform was deployed on AWS for commissioning in Jun 2026 (since torn down; recreatable from Terraform) using **Terraform infrastructure-as-code** across 10 modules, 149 static resource blocks excluding bootstrap (155 including it; static recount Dec 2026) - with automated CI/CD (GitHub Actions), managed secrets, and container orchestration via ECS Fargate. Current Terraform differs from the Jun 2026 captures below: the ALB has deletion protection and access logging, its HTTPS:443 listener and HTTP→HTTPS redirect exist only when `alb_certificate_arn` is set, every ECS service has a deployment circuit breaker with autoscaling on api/consumer, and a production apply fails its preconditions without both a certificate ARN and exact `allowed_hosts` (INF-07/17/42).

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
                API_TASK["API Service<br/>desired 2 + autoscaling (cpu 1024, mem 3072)<br/>FastAPI + Uvicorn<br/>Port 8000"]
                CON_TASK["Consumer Service<br/>1 task desired + autoscaling<br/>Kafka Consumer +<br/>Detection Engine"]
                REDIS["Redis 7 Alpine<br/>Coordination mechanisms<br/>Connection pool: 20"]
                CHROMA["ChromaDB<br/>atm_logs collection<br/>nomic-embed-text"]
            end

            subgraph EC2_Services ["EC2 Instance (t3.medium)"]
                KAFKA["Kafka (KRaft)<br/>confluentinc/cp-kafka:7.5.0<br/>3 partitions/topic"]
            end

            subgraph RDS ["RDS PostgreSQL (app DB)"]
                MLFLOW_DB["App DB<br/>PostgreSQL 16.14, t4g.micro<br/>single instance"]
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
            SM_SECRETS["8 secret resources in Terraform<br/>(7 listed in Jun 2026 capture)<br/>DB/Kafka/JWT/SageMaker<br/>Injected via ECS task def"]
        end

        subgraph IAM_Roles ["IAM roles (GitHub plan vs deploy split, ECS, SageMaker, Kafka, RDS monitoring)"]
            IAM_OIDC["GitHub Actions OIDC<br/>ECR/ECS/S3/CloudFront/TF-state"]
            IAM_ECS_EXEC["ECS Execution Role<br/>ECR pull + Secrets read"]
            IAM_ECS_TASK["ECS Task Role<br/>S3 + SageMaker invoke + logs"]
            IAM_SAGEMAKER["SageMaker Execution<br/>S3 + CW logs"]
        end
    end

    subgraph CI_CD ["GitHub Actions"]
        CI_PIPE["ci.yml<br/>pytest + vitest + TF + checkov<br/>(see Testing recount)"]
        CD_PIPE["cd.yml<br/>Terraform plan/apply<br/>ECS rolling update"]
        CD_GATE["cd-should-deploy.yml<br/>Path-based gate<br/>Skip on docs only"]
    end

    USR -->|"HTTPS"| ALB
    ALB -->|"SG: only ALB:443"| API_TASK
    API_TASK -->|"SG: only ECS:5432"| MLFLOW_DB
    API_TASK -->|"redis.laad.internal"| REDIS
    CON_TASK --> KAFKA
    CON_TASK --> REDIS
    CON_TASK --> CHROMA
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
    class KAFKA ec2;
    class API_TASK,CON_TASK,REDIS,CHROMA ecs;
    class MLFLOW_DB rds;
    class FRONTEND_B,ARTIFACTS_B,TFSTATE_B s3;
    class SM_ENDPOINT sm;
    class SM_SECRETS secrets;
    class IAM_ECS_EXEC,IAM_ECS_TASK,IAM_SAGEMAKER,IAM_OIDC iam;
    class CI_PIPE,CD_PIPE,CD_GATE cicd;
```

Ollama has no ECS service in Terraform and is not shown in the diagram above; it runs only under local Docker Compose.

### Layer-by-Layer Architecture

| Layer | Provisioned Resources | Details |
| --- | --- | --- |
| **Networking** | VPC (10.0.0.0/16), 2 public subnets, 2 private subnets, Internet Gateway, NAT Gateway, 2 AZs | All application traffic isolated in private subnets, outbound via NAT Gateway. Public subnets only for ALB and NAT Gateway. |
| **Container Orchestration** | ECS Fargate cluster (5 services, desired count 1 each in the Jun 2026 capture; API cpu 1024 / mem 3072) | Rolling update deployments, health check grace period, CloudWatch log groups per task. Redis and ChromaDB ran as ECS tasks; Kafka ran on EC2. There is no Ollama, MCP, or MLflow ECS service in Terraform. |
| **Kafka + Supporting** | EC2 instance in private subnet hosting Kafka only (Kafka-only EC2); Redis and ChromaDB ran as ECS tasks | Kafka persists events with 7-day retention; Redis provides the coordination mechanisms listed above; ChromaDB stores vectors for RAG. |
| **Databases** | RDS PostgreSQL 16.14, `t4g.micro`, single instance (app DB) | The app database (11 tables + 3 views + 15 indexes). MLflow has no RDS database in Terraform; its tracking store is local SQLite by default (via `MLFLOW_TRACKING_URI`). |
| **Storage** | S3 buckets: frontend hosting, ALB access logs, CloudFront logs (Terraform-created), Terraform state (bootstrap), plus the configured MLflow artifacts bucket | Frontend bucket serves the React app via CloudFront (with access logging to its own bucket). ALB access logs land in a dedicated bucket (90-day lifecycle). Terraform state bucket is versioned with S3-native locking. |
| **ML Inference** | SageMaker endpoint `laad-xgb-champion` on ml.t2.medium (Jun 2026 capture, historical) | XGBoost 1.7-1 container, 48-feature model, 8 classifier classes (7 anomaly classes + NORMAL) softmax probabilities (`multi:softprob`), ~100ms inference. Endpoint configuration is absent by default in the current code path. |
| **CDN** | CloudFront distribution backed by S3 origin | S3 origin via origin access control; API path patterns (`/auth/*`, `/api/*`, `/health*`) forward to the ALB with caching disabled. |
| **CI/CD** | GitHub Actions - 5 workflow files (ci, cd, terraform, eval-gate, codeql) | OIDC-based AWS authentication (no static keys). CI runs pytest/vitest/Terraform tests + checkov (see Testing recount). CD applies Terraform and triggers ECS rolling updates. |
| **Security** | 4 IAM roles (least-privilege), Secrets Manager (Terraform defines 8 secret resources; the Jun 2026 capture lists 7), no hardcoded credentials | GitHub Actions OIDC role, ECS execution role, ECS task role, SageMaker execution role. |

### Complete Infrastructure Inventory

| Service | Technology | Purpose |
| --- | --- | --- |
| PostgreSQL (App) | 16 Alpine | Primary application database, health-checked with `pg_isready`, `ThreadedConnectionPool` (min=2, max=10 by code default, via `DB_POOL_MIN`/`DB_POOL_MAX`) |
| PostgreSQL (app DB, RDS) | PostgreSQL 16.14 on `t4g.micro` (single instance) | Application database; MLflow tracking is local SQLite by default (`MLFLOW_TRACKING_URI`), with no MLflow RDS database in Terraform |
| Apache Kafka | confluentinc/cp-kafka:7.5.0 (KRaft) | Central message bus, 3 partitions/topic, 7-day retention, gzip compression, acks=all |
| Kafka Consumer | Python + kafka-python (manual offset commits) | Deduplicator (Redis SET NX EX 3600 primary, 10K LRU fallback only when Redis is unavailable), live handlers + validation, dual-writes to PostgreSQL + ChromaDB |
| ChromaDB | chromadb/chroma | Vector database: `atm_logs` collection, cosine similarity; `SemanticChunker` uses Ollama `nomic-embed-text` for splitting (no collection `embedding_function` set in code) |
| Ollama | ollama/ollama | Local embedding generation for semantic chunking (compose service; no external embedding API) |
| Backend API | FastAPI + Uvicorn (4 workers) | 30 REST endpoints across 6 routers: auth, anomalies, entities, analysis, admin, RAG |
| Log Generator | Python + kafka-python | Pure Kafka producer (gzip, acks=all) - no direct DB writes as per architecture rule |
| MLflow | Custom Docker image (`mlflow:v3.18.0`, `ml` Compose profile) | Experiment tracking + model registry with `champion` alias, Git SHA tagging; not an ECS service |
| SageMaker | `sagemaker-xgboost:1.7-1` on ml.t2.medium | `laad-xgb-champion` endpoint, JSON-format XGBoost model, 8-class softmax, cross-check inference |
| Redis | 7 Alpine | Coordination mechanisms from a shared connection pool: dedup, DLQ stream, detection lock, anomaly-sync state, Pub/Sub, ATM-rank sorted set, analytics counters, anomaly-list cache, JWT blacklist, login limiter, RAG response cache, RAG limiter |
| Frontend | unprivileged nginx (port 8080) | Multi-stage build (Node.js → digest-pinned unprivileged nginx), all assets minified + content-hashed, CSP/security headers, reverse proxies `/api/*` to FastAPI |

### Key Infrastructure Decisions

- **All 19 Compose services** (14 default-profile + 5 profiled: `mlflow` under `ml`; `postgres_test`, `pytest`, `frontend-test`, `playwright` under `test`) with health check cascading: backend API depends on PostgreSQL + Redis, consumer depends on Kafka + Redis + ChromaDB, frontend depends on API.
- **7 named Docker volumes** for persistent data: PostgreSQL app data, PostgreSQL test data, ChromaDB index files, Ollama model cache, Kafka data, ZooKeeper-equivalent KRaft metadata, MLflow artifacts.
- **Profile-based Compose separation** via `profiles: ["ml", "test"]` - app services start with `make all`, ML services with `make ml`, test services via `make test`.
- **Kafka (KRaft)** runs without ZooKeeper - eliminates an entire cluster dependency, simplifies deployment, reduces resource usage. 7-day retention with gzip compression.
- **Secrets injection** via AWS Secrets Manager → ECS task definition `secrets` block - Terraform defines 8 secret resources (7 listed in the Jun 2026 capture) mapped as environment variables at container start. No `.env` files in ECS.
- **CI/CD auth** via GitHub Actions OIDC (`AssumeRoleWithWebIdentity`) - no long-lived AWS credentials in CI. Terraform state locked via DynamoDB, versioned via S3.
- **SageMaker cross-check (historical, Jun 2026 capture)** validated with `InvokeEndpoint` returning 8 classifier classes (7 anomaly classes + NORMAL); the endpoint configuration is absent by default in the current code path. Model saved in JSON format (not UBJSON) to maintain compatibility with SageMaker XGBoost 1.7-1 container.
- **Model reload/retrain** - the startup check is skipped in production; models reload on a 300s poll and retraining is a manual admin action.
- **Hourly batched retention cleanup** (5K rows/batch) preserves unresolved anomalies (`is_active = 1`) regardless of age.

---

## Design Decisions

Key architectural decisions that shaped the platform, beyond what the Engineering Highlights table covers.

| Decision | Alternative Considered | Why This Won |
| --- | --- | --- |
| **Kafka (KRaft) over Redis PubSub** | Redis Pub/Sub + Redis Streams for message bus | Kafka persists to disk with configurable retention (7 days) and offset replay for backfill. Redis PubSub loses messages with no active subscriber. At about 100 msg/s on the commissioning deployment, gzip compression reduced broker network traffic relative to uncompressed JSON (no committed benchmark artefact). |
| **3 detection layers (not just ML)** | ML-only, pure heuristic-only | Each layer has independent failure modes. ML_ENSEMBLE classifies 7 anomaly classes + NORMAL (8 classifier classes) with purged time-series CV (prior Sep 2025 run, artefacts gitignored: 99.0% CV, 0.94 temporal-holdout macro-F1, 0.93 on a held-out second generator configuration) but misses novel drift. ZSCORE and HEURISTIC still run when ML artefacts fail to load, so a missing model does not stop drift detection or the 7 heuristic patterns. |
| **XGBoost + Isolation Forest (two-model ensemble)** | Single XGBoost classifier, deep learning (LSTM) | XGBoost provides interpretable classification over 7 anomaly classes + NORMAL (8 classifier classes) with soft probabilities. Isolation Forest adds unsupervised anomaly detection for novel patterns not in the training classes. When Isolation Forest fires but XGBoost predicts NORMAL, the cycle saves UNKNOWN rather than forcing an A1-A7 label. LSTM would require sequence-order sensitivity that adds complexity without improving detection at this scale. |
| **ChromaDB over Pinecone / Weaviate** | Pinecone (managed), Weaviate (self-hosted) | Self-hosted ChromaDB in Docker: no per-vector API costs, and log data stays on the local network. `SemanticChunker` uses Ollama `nomic-embed-text` for splitting locally (no collection `embedding_function` is set in code, so no 768-dim collection claim is made). |
| **4-signal confidence fusion over single confidence** | LLM-only confidence, retrieval-only score | No single signal covers every failure mode. Retrieval can miss relevant chunks. LLM verbalized confidence is systematically overconfident. Self-consistency is expensive. Grounding is sparse. Fusing all 4 as a weighted average (static calibrated weights, renormalised when a signal is missing) produces one score; when a signal is missing its weight is removed from the denominator and the remaining signals are re-averaged, rather than the missing signal being counted as zero. |
| **SageMaker cross-check (not primary inference)** | SageMaker as primary, local model only | Local model inference measured about 30ms in-process (joblib load) during commissioning. The SageMaker cross-check added about 100ms plus network latency and endpoint cost ($0.046/hr for ml.t2.medium; commissioning figures). Using SageMaker as a cross-check gives independent cloud-side validation of each prediction without making the system dependent on cloud availability. |
| **PostgreSQL unified events/metrics (not separate databases)** | TimescaleDB for metrics, separate event store | PostgreSQL with proper indexing handled about 100 msg/sec on the commissioning deployment (no committed load-test artefact). The unified `v_unified_analysis` view provides the time-window semantics TimescaleDB hypertables enforce, without adding an extension dependency. If throughput grows 10×, adding `PARTITION BY RANGE` is a single DDL statement away. |
| **Manual offset commits (not auto-commit)** | `enable.auto.commit=True` | Auto-commit can commit offsets before handler writes succeed → message loss on crash. Manual commits after handler success give at-least-once delivery (a crash before commit redelivers the record); an in-memory 10k-LRU idempotency filter keyed by `message_id` approximates effectively-once within its window. Exactly-once would require Kafka transactions. |
| **No ZooKeeper (pure KRaft)** | ZooKeeper-based Kafka | Eliminates an entire cluster dependency - fewer containers, less memory, simpler deployment, faster startup. KRaft metadata quorum handles controller election and metadata management without a separate system. |
| **Static-weight fusion over runtime recalibration** | Fixed thresholds, online Platt/ECE recalibration | LLM confidence is systematically miscalibrated, so four signals (retrieval 0.30, self-consistency 0.25, verbalized 0.25, grounding 0.20) are fused as a weighted average with weights fixed at deploy time. Missing signals are renormalised away rather than imputed. There is no online recalibration loop. When a signal drops out its weight is removed and the rest are re-averaged. |
| **W&B primary with OpenRouter fallback** | Ollama Cloud primary + OpenRouter fallback | One resolver feeds every LLM call - the agent, generator, self-consistency, reflexion, and the RAGAS judge - so RAGAS deltas are retrieval-only. W&B (`LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL`) is preferred; OpenRouter (`OPENROUTER_API_KEY`/`TYPESAFE_API_KEY`, `OPENROUTER_MODEL`) is the chat fallback and the only provider when no W&B key exists. A provider change is a `.env` edit, never a code change. When the LLM call in `_generate_single` raises, `_generate_fallback` returns template summaries from the top retrieved chunks instead of an error. |

---

## Testing & Quality

Recount (2026-12-15): backend **2,040 collected** in CI scope (unit 1,714 / integration 322 / eval 4; collected ≠ passed locally), vitest **490 passed across 54 files** (run 2026-12-15), Playwright **10 across 5 specs**, Terraform **27 runs / 101 asserts in CI** (30 runs / 113 asserts across the full tree; root-level tests are not in CI). Tests run in path-filtered CI jobs (backend/frontend/terraform jobs run only when those paths change; terraform workflow triggers on `terraform/**` changes).

**CI/CD Pipeline Flow:**

```mermaid
flowchart TD
    PR["Pull Request / Push to main"] --> CHANGES{"Path detection<br/>dorny/paths-filter"}

    subgraph LINT_AND_SEC ["CI checks"]
        LINT["lint job<br/>ruff, pip-audit, Trivy<br/>checkov (`soft_fail: false`)"]
        CHECKOV["CodeQL + eval-gate<br/>separate workflows"]
    end

    subgraph BACKEND_TESTS ["Backend (pytest)"]
        UNIT["Unit tests<br/>pytest-cov<br/>mock Redis + Kafka"]
        INTEG["Integration tests<br/>Real PostgreSQL<br/>Real Kafka fixtures"]
        SECURITY["Security tests<br/>SQL injection<br/>JWT tampering<br/>Auth bypass"]
        ML_RAG["ML + RAG tests<br/>Model loading<br/>Feature extraction<br/>RAG pipeline"]
        STRESS["Stress tests<br/>100x concurrent<br/>Excluded from CI"]
    end

    subgraph FRONTEND_TESTS ["Frontend (vitest)"]
        VITEST["vitest: 490 passed<br/>54 files (run 2026-12-15)<br/>jsdom environment<br/>mocked localStorage"]
    end

    subgraph E2E ["End-to-End (Playwright)"]
        PW["Playwright: 10 tests<br/>5 specs<br/>Full stack in Docker"]
    end

    subgraph TF_TESTS ["Infrastructure (terraform)"]
        TF_TEST["terraform test: 27 runs / 101 asserts in CI<br/>(30/113 full tree)<br/>No cloud credentials needed"]
    end

    subgraph CD_PIPELINE ["CD (merge to main - OIDC)"]
        TF_PLAN["terraform plan<br/>Part A + Part B<br/>Read-only"]
        APPROVE{"Approved?"}
        TF_APPLY["terraform apply<br/>ECS rolling update"]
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
| Backend unit + integration | 2,040 collected (CI scope: unit 1,714 / integration 322 / eval 4; recounted 2026-12-15) | pytest (10 tiers), pytest-cov, mock Redis/Kafka | ✅ Required |
| Frontend component | 490 passed / 54 files (run 2026-12-15) | vitest 5, @testing-library/react | ✅ Required |
| Playwright E2E | 10 across 5 specs | Playwright Chromium | ✅ Required |
| Terraform IaC | 27 runs / 101 asserts in CI (30 / 113 full tree) | terraform test | ✅ On terraform/ changes |
| Security | (within backend count) | pytest (SQL injection, auth bypass, JWT tampering) | ✅ Required |
| Load / stress | 8 (static count) | pytest + httpx + Kafka throughput benchmarks (excluded from CI; mocked) | ⏰ Nightly |
| IaC compliance | - | checkov (`soft_fail: false` in the lint job) + Trivy + pip-audit | ✅ In CI lint job |

```bash
make test              # Full test suite (see recount above)
make test-backend      # Backend: 2,040 collected in CI scope (recounted 2026-12-15)
make test-frontend     # Frontend: 490 passed / 54 files (vitest 5, run 2026-12-15)
make test-e2e          # Playwright E2E (10 tests across 5 specs)
make test-terraform    # Terraform test (27 runs / 101 asserts in CI; 30/113 full tree)
```

| Metric | Value |
| --- | --- |
| Test DB | Isolated (`atm_platform_test`, port 5433) |
| Backend test tiers | 10 (unit, integration, stress, security, ML, RAG, Redis, Kafka, generators, parsers) |
| Frontend test files | 54 files (490 passed, run 2026-12-15) |
| Terraform modules tested | 27 runs / 101 asserts in CI (30 / 113 full tree) |

### Backend Test Suite — Sep 2026 capture (superseded)

<img src="demos/pytest-output.png" width="760" alt="Backend test suite output (Sep 2026 capture)"/>

> **Backend Tests (Sep 2026 capture)** - This Sep 2026 screenshot shows 1,288 passed at the time (superseded by the Dec 2026 recount above: 2,040 collected in CI scope). 0 warnings. Isolated PostgreSQL test database on port 5433.

<img src="demos/stress-tests.png" width="760" alt="Stress test results showing all 8 concurrent and throughput tests passing"/>

> **Stress tests (Sep 2026 capture, Python 3.10)** - 8 passed: concurrent health checks, login, anomalies listing, Kafka producer/consumer throughput (100 & 500 messages), write helper locking collision. Runs against the real `backend` service (not TestClient) after non-stress tests complete.

### Frontend Test Suite — Sep 2026 capture (superseded)

<img src="demos/vitest-output.png" width="760" alt="Frontend test suite output (479 passed, run 2026-12-10)"/>

> **Frontend tests** - 479 vitest tests passed across 54 files (run 2026-12-10) covering all 9 pages, auth flows, API client, RAG chat, theme switching, admin settings, and 10 shadcn/ui components. jsdom environment, mocked localStorage.

### End-to-End Tests - 10 Playwright tests

<img src="demos/e2e-output.png" width="760" alt="E2E test suite output showing 10 Playwright tests passing with no deprecation warnings"/>

> **E2E tests** - 10 Playwright tests across 5 spec files (authentication, anomaly detection, admin settings, diagnostic assistant, mobile responsiveness). Tests the full stack: Playwright browser → Vite proxy → FastAPI backend → PostgreSQL. 2 parallel workers, Chromium only.

---

## Getting Started

### Prerequisites

- Python 3.14 (runtime only, all services run in Docker)
- Docker + Docker Compose
- Node.js (frontend builder image is `node:26-alpine` in `frontend/Dockerfile`) and npm (for frontend dev)

### Quick Start

```bash
git clone https://github.com/AhmedIkram05/laad.git
cd laad
cp .env.example .env
make all                           # Start ALL services (frontend + backend)
```

There is no default admin password. Set `ADMIN_BOOTSTRAP_PASSWORD` (12 to 72
bytes) and optionally `ADMIN_BOOTSTRAP_USERNAME` in `.env` before the first
start. The account is seeded only when it does not already exist; production
startup fails closed if the variable is missing on a fresh database. Before the first start you must also fill `POSTGRES_PASSWORD`, `REDIS_PASSWORD` and `MCP_AUTH_TOKEN` (e.g. `openssl rand -hex 32`) in `.env` — Compose interpolation hard-fails (`${VAR:?}`) if any of them is empty. Locally the API's `ALLOWED_HOSTS` default (`localhost,127.0.0.1,testserver`) is fine; pointing it at a real hostname requires setting `ALLOWED_HOSTS` to the exact host(s), no wildcards.

> For a full reference of all configuration parameters (generator, Kafka, Redis, ML, RAG, Docker), see the [Configuration Reference](configuration.md).

**Frontend deployment:** Multi-stage Docker build (Node.js builder → digest-pinned unprivileged nginx on port 8080, no Node.js at runtime), all assets minified + hashed filenames, nginx CSP/security headers, nginx reverse proxy replicates Vite's `/api/*` rewrite logic.

Services run on:

- Frontend UI: `http://localhost:5173` (nginx)
- Backend API: `http://localhost:8000` (docs at `/docs`; ASGI app `backend.src.api.server:app`, e.g. `uvicorn backend.src.api.server:app`)
- MLflow UI: `http://localhost:5001` (Compose service in the `ml` profile, start with `make ml`)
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

Built for **NCR Atleos** as part of CS32002 Industrial Team Project, University of Dundee. See the [Project Report](Project-Report.pdf) for the complete academic submission.

> **Contribution note:** The original submitted version included only rule-based detection and a basic single-script generator that wrote directly to the database. The Kafka message bus (producer/consumer pipeline with deduplication), 3-layer ML detection engine (XGBoost + Isolation Forest + Z-score + Signal Correlator), MLOps integration (MLflow experiment tracking, model registry with champion alias), the RAG diagnostic assistant with 4-signal confidence fusion, the test suite (as originally deployed; current recount Dec 2026: backend 2,040 collected in CI scope, vitest 490 passed, Playwright 10, Terraform 27 runs/101 asserts in CI), the full API surface (31 endpoints, 6 routers), and the entire AWS infrastructure (Terraform IaC, ECS Fargate, SageMaker endpoint, CI/CD pipelines, IAM, Secrets Manager, CloudFront) were designed, implemented, and deployed by **Ahmed Ikram** as an independent post-submission extension.

---

## Related Projects

- [DevSync](https://github.com/AhmedIkram05/DevSync) - full-stack project tracker with real-time collaboration and GitHub OAuth integration
- [W3C Web Logs ETL Pipeline](https://github.com/AhmedIkram05/W3C-ETL-Pipeline) - parallel Airflow ETL with Power BI analytics (Python + Airflow + PostgreSQL + Power BI)
- [StockLens FinTech App](https://github.com/AhmedIkram05/StockLens) - full-stack mobile app with OCR pipeline and ML forecasting (React Native + Python + MongoDB + MLflow)
