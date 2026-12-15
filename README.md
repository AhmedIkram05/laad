# LAAD (ATM Log Aggregation, Anomaly Detection & Diagnostics Platform)

> I built LAAD to take ATM fleet events through Kafka KRaft, classify known anomaly types and drift with a three layer detector, and answer diagnostic questions over the same stored data with a hybrid retrieval assistant. In a prior run from September 2025, the classifier reached **99.0% accuracy** on a purged time-series holdout. I logged that run per run to MLflow and left the artefacts out of this repo. I recounted **2,540 tests** on 2026-12-15 across the backend, frontend and Playwright suites. Terraform runs are listed separately below.

<p align="center">
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&labelColor=000000&logo=python"></a>
<a href="https://kafka.apache.org/"><img src="https://img.shields.io/badge/Kafka-231F20?style=for-the-badge&labelColor=000000&logo=apachekafka"></a>
<a href="https://www.postgresql.org/"><img src="https://img.shields.io/badge/PostgreSQL-003B57?style=for-the-badge&labelColor=000000&logo=postgresql"></a>
<a href="https://redis.io/"><img src="https://img.shields.io/badge/Redis-DC382D?style=for-the-badge&labelColor=000000&logo=redis"></a>
<a href="https://xgboost.ai/"><img src="https://img.shields.io/badge/XGBoost-0052CC?style=for-the-badge&labelColor=000000"></a>
<a href="https://scikit-learn.org/"><img src="https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&labelColor=000000&logo=scikitlearn"></a>
<a href="https://pandas.pydata.org/"><img src="https://img.shields.io/badge/Pandas-150458?style=for-the-badge&labelColor=000000&logo=pandas"></a>
<a href="https://www.langchain.com/"><img src="https://img.shields.io/badge/LangChain-1C3C3C?style=for-the-badge&labelColor=000000&logo=langchain"></a>
<a href="https://www.langchain.com/langgraph"><img src="https://img.shields.io/badge/LangGraph-7C3AED?style=for-the-badge&labelColor=000000"></a>
<a href="https://modelcontextprotocol.io/"><img src="https://img.shields.io/badge/MCP-7C3AED?style=for-the-badge&labelColor=000000&logo=modelcontextprotocol"></a>
<a href="https://docs.ragas.io/"><img src="https://img.shields.io/badge/RAGAS-0078D4?style=for-the-badge&labelColor=000000"></a>
<a href="https://www.chromadb.com/"><img src="https://img.shields.io/badge/ChromaDB-5F3DC8?style=for-the-badge&labelColor=000000"></a>
<a href="https://ollama.ai/"><img src="https://img.shields.io/badge/Ollama-000000?style=for-the-badge&labelColor=000000&logo=ollama"></a>
<a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&labelColor=000000&logo=fastapi"></a>
<a href="https://mlflow.org/"><img src="https://img.shields.io/badge/MLflow-0194E2?style=for-the-badge&labelColor=000000&logo=mlflow"></a>
<a href="https://aws.amazon.com/sagemaker/"><img src="https://img.shields.io/badge/SageMaker-232F3E?style=for-the-badge&labelColor=000000&logo=amazonwebservices"></a>
<a href="https://opentelemetry.io/"><img src="https://img.shields.io/badge/OpenTelemetry-425CC7?style=for-the-badge&labelColor=000000&logo=opentelemetry"></a>
<a href="https://react.dev/"><img src="https://img.shields.io/badge/React-61DAFB?style=for-the-badge&labelColor=000000&logo=react"></a>
<a href="https://vite.dev/"><img src="https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&labelColor=000000&logo=vite"></a>
<a href="https://tailwindcss.com/"><img src="https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&labelColor=000000&logo=tailwindcss"></a>
<a href="https://www.chartjs.org/"><img src="https://img.shields.io/badge/Chart.js-FF6384?style=for-the-badge&labelColor=000000&logo=chartdotjs"></a>
<a href="https://nginx.org/"><img src="https://img.shields.io/badge/Nginx-009639?style=for-the-badge&labelColor=000000&logo=nginx"></a>
<a href="https://www.docker.com/"><img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&labelColor=000000&logo=docker"></a>
<a href="https://www.terraform.io/"><img src="https://img.shields.io/badge/Terraform-7B42BC?style=for-the-badge&labelColor=000000&logo=terraform"></a>
<a href="https://aws.amazon.com/"><img src="https://img.shields.io/badge/AWS-232F3E?style=for-the-badge&labelColor=000000&logo=amazonwebservices"></a>
<a href="https://github.com/features/actions"><img src="https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&labelColor=000000&logo=githubactions"></a>
<a href="https://docs.pytest.org/"><img src="https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&labelColor=000000&logo=pytest"></a>
</p>

<p align="center">
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/ci.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/cd.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/cd.yml/badge.svg" alt="CD"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/terraform.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/terraform.yml/badge.svg" alt="Terraform"></a>
<a href="https://github.com/AhmedIkram05/laad/actions/workflows/eval-gate.yml"><img src="https://github.com/AhmedIkram05/laad/actions/workflows/eval-gate.yml/badge.svg" alt="RAG Eval"></a>
<a href="https://codecov.io/gh/AhmedIkram05/laad"><img src="https://codecov.io/gh/AhmedIkram05/laad/branch/main/graph/badge.svg" alt="Codecov"></a>
</p>

<p align="center">
<video src="https://github.com/user-attachments/assets/e3a59f59-8d6f-419b-87da-e520be77ccf6" title="Detected anomalies across ATM and server systems, prioritised by criticality score" width="760" controls></video>
<br/><em>This capture shows the detection views, with anomalies ordered by criticality score. The deployed estate in these captures was torn down after September 2026.</em>
</p>

> Status: I deployed LAAD for commissioning from June to September 2026, then tore the estate down. Nothing described here is live now. Screenshots and numbers in this file are dated receipts from that deployment and from local runs. The code, tests and Terraform in this repo are the current record.

<details>
<summary>Contents</summary>

- [Architecture Overview](#architecture-overview)
- [Engineering Highlights](#engineering-highlights)
- [Key Metrics at a Glance](#key-metrics-at-a-glance)
- [Proof and Demos](#proof-and-demos)
  - [Agentic RAG assistant](#agentic-rag-assistant)
  - [MLflow tracking](#mlflow-tracking)
  - [Kafka ingestion](#kafka-ingestion)
  - [AWS estate tour](#aws-estate-tour)
  - [Jaeger trace walkthrough](#jaeger-trace-walkthrough)
  - [Quality gates](#quality-gates)
  - [Analytics dashboard](#analytics-dashboard)
- [Component Deep Dives](#component-deep-dives)
- [Design Decisions](#design-decisions)
- [Testing](#testing)
- [Infrastructure](#infrastructure)
- [CI/CD Pipeline](#cicd-pipeline)
- [Security Model](#security-model)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Quick Start](#quick-start)
  - [Configuration](#configuration)
  - [Local development without Docker](#local-development-without-docker)
  - [Troubleshooting](#troubleshooting)
- [Project Structure](#project-structure)
- [Documentation](#documentation)
- [Related Projects](#related-projects)
- [About This Project](#about-this-project)

</details>

## Architecture Overview

```mermaid
flowchart LR
  subgraph SRC["Sources"]
    S["Generator: 8 baseline emitters<br/>grouped as 7 source types"]
  end
  subgraph STREAM["Streaming and state"]
    K["Kafka KRaft<br/>atm-events, atm-metrics"]
    C["Single Kafka consumer<br/>dedup, validation, handlers"]
    R[("Redis<br/>dedup and DLQ stream")]
  end
  subgraph STORE["Storage"]
    P[("PostgreSQL 16")]
    V[("ChromaDB atm_logs")]
  end
  subgraph DETECT["Detection"]
    D["3 layer detection<br/>every 30s or more often"]
    SM["SageMaker cross-check<br/>logs only, never overrides"]
  end
  subgraph SERVE["Serving"]
    A["FastAPI<br/>31 router endpoints plus 2 health routes"]
    F["React dashboard"]
    G["Agentic RAG assistant"]
  end
  S -->|"injectors A1 to A7"| K
  K --> C
  C -->|"dual-write"| P
  C -->|"dual-write"| V
  C -->|"failures"| R
  C --> D
  SM -.-> D
  P --> A
  V --> A
  D --> A
  A --> F
  A --> G
```

The generator has 8 baseline emitters, grouped as 7 source types, and 7 anomaly injectors labelled A1 to A7. Events go to Kafka in KRaft mode (cp-kafka 7.5.0) with gzip compression and `acks=all`. One consumer reads both topics. It deduplicates records, validates them and sends them through handlers on the live path. It then writes each accepted record to PostgreSQL and ChromaDB. The seven parser classes are not on the live consumer path, which routes through the Kafka handlers. I wired them into an offline CLI (`python -m backend.src.ingestion.parsers --parser terminal-handler --file lines.jsonl`) that parses a file to JSON lines on stdout and never writes to the database. Failures go to a Redis stream dead letter queue for inspection. Nothing replays them automatically; an operator replays a bounded batch by hand with `python -m backend.kafka.dlq --batch-size 100` after fixing the cause. Detection runs inside the poll loop under a Redis lock (fail-open when Redis is unavailable), and FastAPI serves the dashboard and the RAG assistant from the stored data. The full topology is in [System Architecture](docs/README-full.md#system-architecture).

## Engineering Highlights

| Area | Decision | Why |
| --- | --- | --- |
| Detection ensemble | ML_ENSEMBLE, ZSCORE and HEURISTIC layers, with a calibrated XGBoost confidence threshold (falls back to 0.70 for older artefacts) | ML_ENSEMBLE pairs an XGBoost classifier with an Isolation Forest. XGBoost covers 8 classes (NORMAL plus A1 to A7) on 48 features in 6 groups. Isolation Forest sees a dynamic feature subset, 46 indices in the September 2025 local artefact, at a calibrated threshold. ZSCORE uses a rolling window of 20 with median and MAD scaling on scaler-transformed features when a scaler is loaded; without a scaler the same median and MAD computation runs on raw features. HEURISTIC runs 7 deterministic detectors for A1 to A7 on every pass |
| Kafka offsets | Manual commits only after a successful flush | Delivery stays at-least-once. A crash before the flush leaves the offset uncommitted, so the record is redelivered |
| Deduplication | Redis SET NX EX 3600 as the primary check, with a 10,000 entry in-memory LRU used only when Redis is unavailable | Redelivery is filtered by message_id — checks run without marking, marks are deferred until after the Postgres flush succeeds, the write is additionally idempotent via a partial unique index on `message_id` and `ON CONFLICT DO NOTHING`, and Chroma/counter side effects are deferred until after the flush too (KAF-16/17). No Kafka transactions are needed for any of this |
| PostgreSQL schema | JSONB columns with schema-on-read, 11 tables, 3 views, 21 named indexes in schema.sql plus three unique indexes added by migrations 003/004 | A new source type needs a handler and validation rules, and no table change. Query code reads the shape it needs from JSONB |
| Hybrid retrieval | Dense embeddings plus BM25, fused with RRF k=60, then a cross-encoder rerank using ms-marco-MiniLM-L-2-v2, then a temporal boost applied last so recency survives into the final ranking | Keyword hits and vector hits fail in different places. The reranker is the last step before the answer is written |
| Confidence fusion | Four signals weighted 0.30, 0.25, 0.25 and 0.20, renormalised when a signal is missing | A missing signal drops out of the average instead of dragging the score down or forcing a fake value |
| Vector store | Self-hosted ChromaDB collection atm_logs with cosine distance, a SemanticChunker splitting text using Ollama nomic-embed-text and a per-ATM buffer that flushes every 10 events or 60 seconds | Log text stays on infrastructure I control, so there is no per-vector bill. The code never sets an embedding_function for the collection. I make no claim about a pinned dimension |
| Terraform estate | 10 modules covering VPC, ECS, RDS, Kafka on EC2, SageMaker, secrets and IAM, with 149 static resource blocks outside the bootstrap folder | You can read the June to September 2026 estate module by module. One apply rebuilds it, with state locked and versioned |
| Tracing | OpenTelemetry on the RAG query path and the event pipeline path, with W3C trace context carried through Kafka headers | One query and one event can each be followed across services in Jaeger during local development |
| Jev experiment | TypeSafe Jev decisions behind a provider setting that defaults to the heuristic path | A committed benchmark on 41 all-positive items recorded 82.9% agreement. At about $22 per 1M calls, it cost about 18 times less than a contextless LLM arm. I keep it off by default until more evidence exists. See the ADR and deep dive below |

## Key Metrics at a Glance

Recounted on 2026-12-15 unless a row says otherwise. Each row names its method and date because several numbers come from local runs, prior training runs or the commissioning deployment, and those are different kinds of evidence.

| Metric | Value | Method and date |
| --- | --- | --- |
| Anomaly classifier, prior run | 99.0% accuracy, macro-F1 0.94 on a temporal holdout, from purged time-series cross-validation | Prior run, September 2025. Results were logged per run to MLflow. The matrices were local and untracked, the artefacts are not in this repo, and their class supports do not match older tables in old docs |
| Weakest anomaly type | A7 recall 0.50 in cross-validation and 0.56 on the temporal holdout | Same September 2025 run. A7 is the class the detector misses most often, and I would fix its features before claiming more |
| Second generator configuration | Macro-F1 0.93 claimed in earlier notes | The evaluation script exists in the repo and no results artefact for that number is committed, so I treat 0.93 as unverified |
| RAG quality, agentic mode | Faithfulness 0.940, precision 0.874, relevancy 0.801 | RAGAS on 20 items, recorded in [docs/eval/baseline.json](docs/eval/baseline.json) |
| Backend tests | 2,040 collected in CI scope, split as 1,714 unit, 322 integration and 4 eval | Collection on 2026-12-15, excluding stress tests, confirms the tests exist and import cleanly in CI scope. It does not show a full local pass |
| Frontend tests | 490 passed across 54 files | Vitest run on 2026-12-15 |
| End to end tests | 10 tests across 5 specs | Static count. CI runs them against a live stack |
| Terraform tests | 27 runs with 101 asserts in the CI gated set, 30 runs with 113 asserts across the full tree | CI gated, counted from the test files in this repo |
| Headline test total | 2,540 tests, from 2,040 backend plus 490 frontend plus 10 Playwright | Recounted on 2026-12-15. Terraform runs are listed separately above |
| API surface | 31 router endpoints across 6 routers, plus 2 health routes, giving 33 routes | Counted from the routers in the FastAPI app |
| Throughput and volume | About 100 messages per second and 2.5M events on the commissioning deployment | Live-pipeline figures from that deployment, June to September 2026. The committed demo seed differs and no benchmark artefact is committed, because the committed stress test is mocked |
| Inference, local and SageMaker | Local inference around 30 ms and the SageMaker cross-check around 100 ms in the commissioning deployment | Recorded during commissioning. The SageMaker endpoint compared only the last entity, logged disagreements and never overrode the local detector |

The throughput row needs its caveat repeated. I have no committed benchmark artefact for sustained throughput. The committed stress test mocks its broker. The 100 messages per second and 2.5M event figures therefore describe the commissioning deployment. You cannot reproduce them from this repo alone. The ML figures carry the same kind of limit. I never committed the September 2025 matrices and model files.

## Proof and Demos

These captures are receipts from the commissioning deployment and local runs in 2026. They show screens as they were at capture time, and the estate behind the cloud captures no longer exists.

### Agentic RAG assistant

The assistant answers questions over stored ATM events and metrics. It has two modes. Hybrid mode is deterministic. A planner calls retrieval and at most one structured tool. It makes no planning LLM calls and never retries. Agentic mode uses a LangGraph loop. It chooses tools freely and retries when grounding scores fall below 0.6. Twelve MCP tools sit behind both modes. The hybrid path fuses dense retrieval and BM25, then cross-encoder reranking and a final temporal boost, as described above. The language model defaults to W&B Serverless with google/gemma-4-31B-it. When no W&B key is set, OpenRouter serves chat instead (`OPENROUTER_API_KEY`). Jev decisions stay off unless I switch the provider on purpose.

<p align="center">
<video src="https://github.com/user-attachments/assets/aad8a189-0d2e-4de0-9a8f-ff04e8dc6ba3" title="Diagnostic assistant chat interface with example queries" width="760" controls></video>
<br/><em>The chat shows example queries typed into the diagnostic assistant.</em>
</p>

### MLflow tracking

Each training run logs its parameters and scores to MLflow. Locally, MLflow uses a sqlite store by default. The ml compose profile is opt-in. The model artefacts from the September 2025 run were logged per run at the time. I have not committed them to this repo. That is why the metrics table dates those numbers. You cannot reproduce them from a checkout.

<p align="center">
<video src="https://github.com/user-attachments/assets/1807441a-6208-43cf-984d-8a8452212df7" title="MLflow experiment tracking for atm-anomaly-detection" width="760" controls></video>
<br/><em>MLflow's tracking view for the atm-anomaly-detection experiment fills this frame.</em>
</p>

### Kafka ingestion

The consumer group reads atm-events and atm-metrics. Each topic has 3 partitions at replication factor 1. Accepted records go to PostgreSQL and ChromaDB. The capture shows the consumer side of that flow, with successful upserts returning. Deduplication runs before the write. Offsets commit only after the flush. Failed records go to the Redis stream at ingestion:dlq. That stream has a maximum length of 10,000 and stores `retry_count` as zero. I use it to store records for inspection. Nothing replays them automatically, but an operator-run replay (`python -m backend.kafka.dlq`) re-injects a bounded batch and deletes each stream entry only after the broker acknowledges it.

<p align="center">
<video src="https://github.com/user-attachments/assets/faf59298-5710-4a79-84d8-fbdafdcf789d" title="Kafka consumer streaming events into ChromaDB (200 OK upserts)" width="760" controls></video>
<br/><em>Successful upserts from the Kafka consumer appear in ChromaDB on screen.</em>
</p>

### AWS estate tour

The June 2026 commissioning captures cycle through the AWS console at about 3 seconds per slide. The estate then held a VPC across 2 availability zones. It ran ECS Fargate services, one RDS PostgreSQL 16.14 instance on db.t4g.micro, a Kafka-only EC2 node, and a SageMaker endpoint on ml.t2.medium. That endpoint served an XGBoost 1.7-1 module. I used it as a historical cross-check during commissioning. None of it is running now.

<p align="center">
<video src="https://github.com/user-attachments/assets/8c955dba-585d-4569-b336-6d21160df0b1" title="AWS estate tour: VPC, ECS Fargate, ALB, Kafka EC2, CloudFront, IAM, Secrets Manager, SageMaker, S3 versioning - cycles every 3s" width="760" controls></video>
<br/><em>Jun 2026 commissioning captures, carousel at about 3 seconds per slide. No longer live.</em>
</p>

### Jaeger trace walkthrough

OpenTelemetry instrumentation covers the RAG query path and the event pipeline path. Trace context propagates through Kafka message headers. You can follow one event from generator to consumer to detection. You can also follow one RAG query from FastAPI through MCP tools to the model call and back. The walkthrough pauses on the confidence gate decision inside a query trace. Full notes live in [docs/observability.md](docs/observability.md).

<p align="center">
<video src="https://github.com/user-attachments/assets/58ac557f-bc5f-460f-8393-e6e81dfaab79" title="Jaeger trace walkthrough - RAG golden path, gate decision close-up, event pipeline" width="760" controls></video>
<br/><em>In September 2026, this walkthrough pauses on the confidence gate decision inside a Jaeger trace.</em>
</p>

### Quality gates

CI runs the backend collection, the frontend suite, Playwright against a running stack, and the Terraform test set. Path filtering lets unrelated changes skip unrelated jobs. The tour below is a September 2026 capture. Its on-screen pytest count of 1,288 is from that capture. The recount on 2026-12-15 in the Testing section supersedes it.

<p align="center">
<video src="https://github.com/user-attachments/assets/4664af25-f549-45d1-9333-0391a051f27d" title="Quality gates tour: CI matrix, CD, Terraform plan/apply, pytest 1288 passed, vitest 495/55 suites, E2E 10, stress 8" width="760" controls></video>
<br/><em>Sep 2026 capture of the quality gates tour. The on-screen pytest 1,288 figures belong to that capture and are superseded by the 2026-12-15 recount in Testing below.</em>
</p>

### Analytics dashboard

The React dashboard polls its KPI cards every 5 seconds. It renders Chart.js views over the same PostgreSQL data the API serves. The capture shows the analytics screens at a point when the seeded data held about 56.9K events and 41 anomalies. Those figures are displayed on screen in that capture. They describe that seeded capture only.

<p align="center">
<video src="https://github.com/user-attachments/assets/19d7ede8-d000-4e01-bfec-714f206448a7" title="Analytics dashboard: 56.9K events, 41 anomalies, 8 types detected" width="760" controls></video>
<br/><em>On screen, the dashboard reads 56.9K events and 41 anomalies in this capture.</em>
</p>

## Component Deep Dives

The long-form accounts live in [docs/README-full.md](docs/README-full.md). These links point at the sections that go depth first.

| Area | Deep dive |
| --- | --- |
| Kafka topics, consumer loop, dedup and the DLQ stream | [Kafka Message Bus](docs/README-full.md#kafka-message-bus) |
| PostgreSQL tables, views, indexes and JSONB payloads | [Database Design](docs/README-full.md#database-design) |
| The three detection layers, the feature groups and the A1 to A7 types | [3-Layer Anomaly Detection Engine](docs/README-full.md#3-layer-anomaly-detection-engine) |
| Training, MLflow logging and the SageMaker module | [ML Training and MLOps](docs/README-full.md#ml-training--mlops) |
| Retrieval, hybrid and agentic modes, fusion weights and the 12 MCP tools | [Agentic Hybrid RAG Diagnostic Assistant](docs/README-full.md#agentic-hybrid-rag-diagnostic-assistant-1) |
| Redis patterns for locking, caching, rate limiting and the DLQ | [Redis Infrastructure](docs/README-full.md#redis-infrastructure-8-patterns) |
| The 9 page files, 11 routes and polling behaviour | [Frontend Architecture](docs/README-full.md#frontend-architecture) |
| VPC, ECS services, RDS, the Kafka EC2 node and the resource inventory | [AWS Deployment and Infrastructure](docs/README-full.md#aws-deployment--infrastructure) |

## Design Decisions

Four architecture decision records sit in [docs/adr/](docs/adr/). The short version:

| Decision | Alternative considered | Why |
| --- | --- | --- |
| [0001 Vendor-neutral tracing through an OpenTelemetry collector](docs/adr/0001-vendor-neutral-otel-collector.md) | A provider SDK per service, or direct exporters from every container | One instrumentation path. Jaeger serves local development, and the backend changes in collector configuration rather than in application code |
| [0002 Hand-written spans only on two golden paths](docs/adr/0002-golden-paths-only.md) | Rich manual spans on every endpoint, or tracing only the RAG path | Auto-instrumentation gives shallow spans everywhere for free. Manual spans stay on the RAG query path and the event pipeline, where they aid debugging and keep trace volume readable |
| [0003 AgentTrace promoted to spans, and kept](docs/adr/0003-agenttrace-promoted-not-replaced.md) | Replacing AgentTrace with spans alone, or keeping both with separate capture points | AgentTrace records still feed the API response and tests. Spans are generated from the same recording points, so the two views describe one capture instead of drifting apart |
| [0004 Jev System One decision layer, opt-in experiment](docs/adr/0004-jev-system-one-decision-layer.md) | Asking the LLM to rate itself in prose, or heuristics for every judgement | Jev returns typed decisions at about $22 per 1M calls. The committed benchmark has 41 all-positive items and 82.9% agreement. That evidence is too thin and too one-sided to promote. The default provider stays heuristic. Every Jev failure falls back to the existing path |

## Testing

I recount the suites rather than quoting a single total, because each suite measures collection, a local pass, or a static count on a different day.

| Suite | Count | Method and date |
| --- | --- | --- |
| Backend pytest, CI scope | 2,040 collected, split as 1,714 unit, 322 integration and 4 eval | Collection on 2026-12-15, excluding stress tests. It confirms the tests exist and import cleanly in CI scope. I collected on that date and did not run the full suite locally |
| Frontend vitest | 490 passed across 54 files | Run on 2026-12-15 |
| Playwright end to end | 10 tests across 5 specs | Static count from the spec files. CI runs them against the live stack |
| Terraform | 27 runs with 101 asserts in the CI gated set, 30 runs with 113 asserts in the full tree | Counted from the Terraform test files, gated in CI |
| Headline total | 2,540 tests | 2,040 plus 490 plus 10, recounted on 2026-12-15, with Terraform listed separately |

A bare local pytest collection can report module errors when the optional extras are missing. Some backend modules import packages such as chromadb and kafka-python at import time. Install the full requirements before you treat a local collection failure as a code failure. CI installs those extras. That is why the quoted count comes from CI collection.

## Infrastructure

Locally, the compose file defines 19 services across 7 volumes. The mlflow and test profiles are opt-in, so a plain start skips MLflow, the test database and the test runners. The services that run by default cover PostgreSQL, Kafka, ChromaDB, Redis, the OpenTelemetry collector and Jaeger, Ollama for embeddings, the API, the generator, the consumer, the MCP server and the frontend. Services sit on segmented compose networks (`frontend`, `app`, and an internal-only `data` network).

The Terraform tree holds 10 modules under terraform/modules: ecr, ecs, frontend, iam, kafka, monitoring, rds, sagemaker, secrets and vpc. I counted 149 blocks outside the bootstrap folder and 155 including it. I recounted in December 2026. I counted blocks in the files, so I do not present the total as a plan count from a particular apply.

The commissioning estate from June to September 2026 ran 5 ECS services at a desired count of 1 each. They were the API at 1024 CPU and 3072 MB, the consumer, the generator, Redis and ChromaDB. That estate had no MLflow, MCP or Ollama ECS service. RDS held one PostgreSQL 16.14 instance on db.t4g.micro for the application. Kafka ran on EC2 as a Kafka-only node. SageMaker served the XGBoost 1.7-1 module on ml.t2.medium as a historical cross-check. I tore that endpoint down with the rest of the estate. Local MLflow stores run metadata in sqlite by default. I never ran MLflow on RDS. The estate is torn down. The Terraform in this repo records how I built it.

## CI/CD Pipeline

Five workflows live in [.github/workflows/](.github/workflows/): ci, cd, terraform, eval-gate and codeql. The ci workflow runs the test suites with path filtering. A frontend-only change does not pay for backend collection. A backend-only change does not pay for frontend collection. The terraform workflow runs the gated Terraform test set. The eval-gate workflow checks the RAG evaluation recorded in docs/eval. On same-repo events it fails closed when no provider secret (`WANDB_API_KEY`/`OPENROUTER_API_KEY`) is configured, rather than passing without evaluating; fork PRs skip loudly via a separate job. CodeQL scans the codebase on its own schedule and triggers.

Deploy jobs exist in the cd workflow and are gated. They are skipped by default. They run only when the deployment conditions for a release are met. The estate is torn down, so the deploy path stays dormant until someone commissions a new one.

## Security Model

Authentication uses JWTs issued by the API, with a blacklist held in Redis. When Redis is unreachable, the blacklist check fails open. A revoked token can still authenticate until Redis returns or the token expires. That bounds what the blacklist promises during an outage.

Login attempts pass through a rate limiter that prefers Redis and falls back to an in-memory counter when Redis is down. The fallback keeps some throttling in place during a Redis outage. It loses the shared count across processes. Limits therefore soften when the shared store is gone.

Registration is open by default in compose and Terraform (`ALLOW_OPEN_REGISTRATION=true`, FE-10); set it to `false` if only admins should create accounts. Every authenticated request also verifies the token's user still exists — a deleted account gets 401, and if that lookup itself fails the request fails closed with 503 (API-19). Heavy authenticated endpoints (analysis queries, analytics timelines) carry their own per-user rate limit returning 429 (API-33).

The MCP tool server speaks HTTP for the local stack. In compose, `mcp-server` requires `MCP_AUTH_TOKEN` outright and will not start without it. The server code also fails closed in production if no token is set; when a token is set, calls must carry it as a bearer token. Treat an untokenised MCP endpoint (code-only runs) as trusted-network only.

Secrets enter through the .env file locally and through the secrets module in Terraform for the cloud estate. JWT signing needs a secret of at least 32 bytes, and the bootstrap admin password needs at least 12 characters on first start. There is no default admin password in this repo. Compose hard-fails when POSTGRES_PASSWORD or REDIS_PASSWORD is unset or empty — there is no fallback password in the main stack. See Getting Started.

## Getting Started

### Prerequisites

- Docker with Docker Compose, for the full local stack
- GNU Make, for the make all target described below
- Python 3.14, only for running the API natively outside Docker
- Node.js and npm, only for running the frontend dev server outside Docker

### Quick Start

1. Clone the repo and copy the example environment file.

   ```bash
   git clone https://github.com/AhmedIkram05/laad.git
   cd laad
   cp .env.example .env
   ```

2. Set the required secrets in .env. Generate the JWT secret with a command that prints 32 random bytes as hex, then paste the output in as JWT_SECRET_KEY.

   ```bash
   python3 -c "import secrets; print(secrets.token_hex(32))"
   ```

   Set ADMIN_BOOTSTRAP_PASSWORD to a password of at least 12 characters. The bootstrap username defaults to admin through ADMIN_BOOTSTRAP_USERNAME. The account is created only when no user with that name exists. Set POSTGRES_PASSWORD and REDIS_PASSWORD — compose hard-fails without either. Set MCP_AUTH_TOKEN too (for example `openssl rand -hex 32`); the compose `mcp-server` service will not start without it. Set TEST_POSTGRES_PASSWORD to the same value if you plan to run the backend tests against the test database.

3. Start the stack.

   ```bash
   make all
   ```

   The target brings up the default compose services and the ml profile, then prints the service URLs.

4. Open the app. The frontend serves on port 5173. The API docs serve at /docs on port 8000. MLflow serves on port 5001 when its profile is enabled. PostgreSQL listens on host port 5434. Log in with the bootstrap username and the password you set in step 2.

> Security warning: change every example value in .env before running anything you care about. In particular, compose will not start at all until POSTGRES_PASSWORD and REDIS_PASSWORD are set — it hard-fails on interpolation rather than falling back to a known password (the test profile is the only remaining place with a default). Never deploy with the example JWT secret or an empty bootstrap password.

### Configuration

The table below lists the variables you need for a first run. The full reference of about 94 variables, grouped by generator, Kafka, Redis, ML and RAG settings, lives in [docs/configuration.md](docs/configuration.md).

| Variable | Default in .env.example or compose | Notes |
| --- | --- | --- |
| JWT_SECRET_KEY | None, required | At least 32 bytes. Generate it with the command in step 2 above. Known example values are rejected and the service will not start without it |
| ADMIN_BOOTSTRAP_PASSWORD | None, required on first start | At least 12 characters. Used only when the bootstrap user does not exist yet |
| ADMIN_BOOTSTRAP_USERNAME | admin | Username for the seeded bootstrap account |
| POSTGRES_HOST | localhost | Compose sets the postgres service name inside the stack |
| POSTGRES_PORT | 5434 | Host port for the local database |
| POSTGRES_DB | atm_platform | Application database name |
| POSTGRES_USER | atm_user | Application database user |
| POSTGRES_PASSWORD | None, required | Compose hard-fails (`${POSTGRES_PASSWORD:?}`) when unset or empty |
| REDIS_PASSWORD | None, required in compose | Compose hard-fails without it; `redis-server --requirepass` must match |
| MCP_AUTH_TOKEN | None in code | Required by the compose `mcp-server` service (`${MCP_AUTH_TOKEN:?}`); production server startup also fails closed without it |
| KAFKA_BOOTSTRAP_SERVERS | kafka:9092 in compose | Broker address for services inside the compose network |
| REDIS_HOST | redis | Compose service name for Redis. Code defaults to localhost outside compose |
| REDIS_PORT | 6379 | Redis port |
| LLM_BASE_URL | https://api.inference.wandb.ai/v1 | W&B Serverless inference endpoint by default |
| LLM_API_KEY | Empty | Falls back to WANDB_API_KEY when empty |
| LLM_MODEL | google/gemma-4-31B-it | Code and compose default. The OpenRouter fallback uses the same id when no W&B key is configured |
| RAG_DECISION_PROVIDER | heuristic | One of heuristic, llm or jev. The Jev path is the opt-in experiment from ADR 0004 |
| MLFLOW_TRACKING_URI | Empty in compose (= MLflow disabled in backend/consumer) | `.env.example` sets `http://localhost:5001` for host-side tools; inside compose use `http://mlflow:5000` with the `ml` profile running. The MLflow server's own store is sqlite by default |
| CHROMA_HOST | chromadb in compose | Vector store host inside the compose network |
| CHROMA_PORT | 8000 in compose | Vector store port inside the compose network |
| OTEL_EXPORTER_OTLP_ENDPOINT | http://otel-collector:4317 in compose | When unset, the tracing code exports nowhere and the app still runs |

### Local development without Docker

Run the API natively from the repo root when you want to edit and restart the API without rebuilding its container, with the infrastructure services either in Docker or already running nearby.

```bash
.venv/bin/python -m uvicorn backend.src.api.server:app --port 8000
```

Point the .env values at your Postgres, Redis, Kafka and ChromaDB instances first, or the API will try the compose service names and fail to resolve them. For the frontend, run npm install and then npm run dev inside frontend/, which serves Vite on port 5173. The full local setup notes are in [docs/README-full.md](docs/README-full.md#getting-started).

### Troubleshooting

- Port already in use on 5434, 8000 or 5173: stop the process holding the port, or change the mapped port in docker-compose.yml and re-run make all.
- Database connection refused: check docker compose ps for a healthy postgres service, then confirm POSTGRES_HOST and POSTGRES_PORT match your setup. Docker services use the postgres service name on 5432 inside the network, while host tools use localhost on 5434.
- Frontend builds but login fails: confirm the API answers at /docs on port 8000, then check that JWT_SECRET_KEY and ADMIN_BOOTSTRAP_PASSWORD are set in .env. See the Configuration table above.
- MLflow not reachable on 5001: the ml compose profile is opt-in. Start it explicitly, or enable the profile that make all uses, before expecting the tracking UI.

## Documentation

| Doc | What it covers | Status |
| --- | --- | --- |
| [docs/README-full.md](docs/README-full.md) | The complete system account: architecture, component deep dives, AWS estate, testing history | Current, with historical sections marked where dates apply. Check the banner at the top of the file |
| [docs/configuration.md](docs/configuration.md) | Every environment variable, grouped by area | Current |
| [docs/api-reference.md](docs/api-reference.md) | HTTP endpoints and request shapes | Current |
| [docs/anomaly_detection_guide.md](docs/anomaly_detection_guide.md) | How the three detection layers are built and tuned | Current |
| [docs/observability.md](docs/observability.md) | Golden paths, span names and tracing defaults | Current |
| [docs/eval/baseline.json](docs/eval/baseline.json) | Recorded RAGAS scores for the agentic system, 20 items | Historical record of that eval run |
| [docs/adr/](docs/adr/) | Decision records 0001 to 0004 | Current. Record 0004 describes an experiment that is off by default |
| [docs/Project-Report.pdf](docs/Project-Report.pdf) | The CS32002 team project report | Historical. It describes the team foundation, before the extension work in this repo |
| [docs/Data Dictionary/](docs/Data%20Dictionary/) | Per-source JSON dictionaries and the correlation guide | Current |

Some documents carry banners that mark older deployment claims as historical. Where a banner and a dated caption disagree with present tense wording in an older section, the banner and the date win.

## Related Projects

- [DevSync](https://github.com/AhmedIkram05/DevSync): full-stack project tracker with real-time collaboration and GitHub OAuth integration
- [W3C-ETL-Pipeline](https://github.com/AhmedIkram05/W3C-ETL-Pipeline): serverless Azure ETL, W3C web logs through Databricks DLT to dbt to Power BI
- [StockLens](https://github.com/AhmedIkram05/StockLens): FinTech mobile app with OCR receipt scanning, portfolio analytics, LSTM forecasting and a self-built MCP server
- [WikiStream](https://github.com/AhmedIkram05/WikiStream): Wikimedia edit stream from a public SSE feed into ClickHouse, then hourly exports to BigQuery with parity and data quality gates
- [SWE-Qwen](https://github.com/AhmedIkram05/SWE-Qwen): QLoRA fine-tuned Qwen3-14B measured on SWE-bench Docker images, with a model registry and Terraform on Google Cloud

## About This Project

LAAD started as the CS32002 Industrial Team Project at the University of Dundee, built for NCR Atleos. The team foundation gave the repo its starting point: a rule-based detection idea and a single-script generator.

The rest came afterwards. I added the Kafka KRaft ingestion spine, with manual commits and Redis deduplication, then the dual writes to PostgreSQL and ChromaDB. Next came the three layer detector with MLflow logging, the FastAPI surface and React dashboard, and the agentic hybrid RAG assistant with its MCP tools. I also wrote the test suites counted above and built the Terraform estate that ran the commissioning deployment from June to September 2026.

The [team breakdown](docs/README-full.md#team) in the full document records who owned what in the original project.

The limits shape what I would do next. The ML artefacts and training matrices from September 2025 are gitignored and absent. You cannot regenerate the headline classifier numbers from a fresh clone. The dead letter queue stores failed records in a Redis stream capped at 10,000 entries. An operator can replay a bounded batch back onto its topic; there is no automatic replay worker and no dry-run mode. One consumer carries ingestion, validation, both writes and the periodic detection loop. That keeps the local stack simple. It also couples every failure into a single process. The Jev benchmark rests on 41 all-positive items. Its agreement figure therefore says little about false positives. A7 remains the weakest anomaly type in my own logged runs.

If I rebuilt it, I would commit a small reproducible training slice with its metrics. I would add a dry-run mode to the DLQ replay command. I would split detection scheduling out of the consumer poll loop. Ingestion could then keep flowing while a detection pass ran long. The current code records a commissioning system torn down on schedule. Its receipts carry dates.

<p align="center"><b>LAAD</b>: ATM log aggregation, anomaly detection and diagnostics, built by Ahmed Ikram.<br/>MIT © Ahmed Ikram</p>
