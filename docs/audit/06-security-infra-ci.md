> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 06 — Security / Infrastructure / CI / Config

Reviewed: `terraform/` (root, modules, bootstrap, tests, lockfiles, checkov config), `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `mlflow/Dockerfile`, `frontend/nginx.conf`, `.github/` (ci, cd, terraform, codeql, eval-gate, dependabot), `.env.example`, `.gitignore`, `.dockerignore`, `.pre-commit-config.yaml`, `Makefile`, `pytest.ini`, `.coveragerc`, `conftest.py`, `package.json`, `backend/requirements.txt`.

Method: every file read in full; `git ls-files`, `git log --all -- .env terraform/tfplan`, `git check-ignore`, targeted greps for secrets and infra primitives. All findings verified against source unless marked "needs verification".

Secret-material check (verified):

- `.env` exists on disk but is **not tracked** and is gitignored (`.gitignore:17`). No history.
- `terraform/tfplan` exists on disk (binary, 91 KB) but is **not tracked** and is gitignored (`.gitignore:36`). No history.
- No `*.tfstate`, `*.tfstate.backup`, `*.pem`, `*.key`, `id_rsa`, `.p12/.pfx` files are tracked.
- `.DS_Store` and `mlruns/` are untracked.
- The only key-looking strings in tracked files are AWS's published *example* keys in `.env.example` (see F-36) and test-fixture passwords.

## Summary

| Severity | Count |
| --- | --- |
| Critical | 3 |
| High | 14 |
| Medium | 18 |
| Low | 8 |
| Nit | 5 |
| **Total** | **48** |

## Findings

### [CRITICAL] F-01 — Backend image copies Python 3.14 site-packages into a Python 3.15 image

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

### [CRITICAL] F-02 — "Read-only" CI IAM role grants secret exfiltration and privilege escalation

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

### [CRITICAL] F-03 — Terraform auto-applies on merge even when a plan step failed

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

### [HIGH] F-04 — RDS master secret is written by two modules with conflicting DB identity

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

### [HIGH] F-05 — All CloudWatch alarms publish to an SNS topic with no subscribers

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

### [HIGH] F-06 — Kafka runs PLAINTEXT on a public subnet with a public IP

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

### [HIGH] F-07 — ALB is public HTTP-only with no access logs, WAF, or deletion protection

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

### [HIGH] F-08 — ChromaDB is persisted on ephemeral Fargate storage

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

### [HIGH] F-09 — Makefile test targets swallow failures with `-` prefixes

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

### [HIGH] F-10 — Production CORS is hardcoded to localhost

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

### [HIGH] F-11 — CI deletes the Terraform state lock unconditionally before plan/apply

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

### [HIGH] F-12 — Compose ships insecure defaults and exposes every datastore on all interfaces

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

### [HIGH] F-13 — Redis has no authentication and is published to the host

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

### [HIGH] F-14 — GitHub Actions are pinned to mutable tags, not commit SHAs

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

### [HIGH] F-15 — Backend dependencies are unpinned (`>=`) with no lockfile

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

### [HIGH] F-16 — RAG eval workflow executes PR code with live LLM secrets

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

### [HIGH] F-17 — ECS runs one task per service with no autoscaling or rollback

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

### [MEDIUM] F-18 — Terraform plan/apply jobs override `permissions` and lose `contents: read`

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

### [MEDIUM] F-19 — Checkov is soft-fail everywhere while comments claim it is enforced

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

### [MEDIUM] F-20 — Environment defaults to "production" but prod controls are suppressed as "dev"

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

### [MEDIUM] F-21 — RDS has one-day backups, single-AZ and no performance/monitoring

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

### [MEDIUM] F-22 — Kafka is a single broker with replication factor 1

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

### [MEDIUM] F-23 — ECS images use mutable `:latest` tags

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

### [MEDIUM] F-24 — Secrets module commits PLACEHOLDER values and a hardcoded RDS endpoint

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

### [MEDIUM] F-25 — No per-service `.dockerignore`; 778 MB backend build context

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

### [MEDIUM] F-26 — Frontend/MLflow images are unpinned, run as root, and lack HEALTHCHECK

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

### [MEDIUM] F-27 — nginx has no security headers, proxy timeouts, or gzip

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

### [MEDIUM] F-28 — Backend/MCP services depend on DB only, racing Redis/Chroma/Kafka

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

### [MEDIUM] F-29 — MCP server is published on the host with no authentication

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

### [MEDIUM] F-30 — Production deploy has no environment approval gate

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

### [MEDIUM] F-31 — Terraform `required_version` allows versions that do not support `use_lockfile`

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

### [MEDIUM] F-32 — `postgres_test` has no healthcheck and the test runner sleeps a fixed 3 s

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

### [MEDIUM] F-33 — No coverage threshold and no strict pytest markers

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

### [MEDIUM] F-34 — CloudFront has no logging or WAF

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

### [MEDIUM] F-35 — CI installs audit/scanner tooling unpinned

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

### [LOW] F-36 — `.env.example` contains AWS's canonical example access keys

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

### [LOW] F-37 — A Terraform plan binary sits in the repo working tree

- **Location:** `terraform/tfplan` (91 KB, untracked, ignored by `.gitignore:36`)
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```text
  -rw-r--r-- 91,765 terraform/tfplan   # git ls-files: not tracked
  ```

- **Impact:** Plan files embed full resource attributes (including secret references and sometimes values). It is correctly untracked, but its presence risks an accidental `git add -f`/archive leak.
- **Fix:** Delete it locally and add a pre-commit `check-added-large-files`/path guard for `terraform/tfplan*`; consider `*.tfplan` in `.gitignore`.

### [LOW] F-38 — `.gitignore` has gaps for env variants, plans, keys and mlruns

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

### [LOW] F-39 — `MLFLOW_TRACKING_URI` points at the profile-gated `mlflow` service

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

### [LOW] F-40 — Root `package.json` is dead configuration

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

### [LOW] F-41 — Compose has a single implicit network — no service segmentation

- **Location:** `docker-compose.yml` (no `networks:` key; verified)
- **Category:** container
- **Severity:** Low
- **Evidence:**

  ```yaml
  # no top-level networks block -> all services share the default bridge
  ```

- **Impact:** The `frontend`, `otel-collector`, `mcp-server` and `backend` share a network with Postgres/Kafka/Redis/Chroma, so any compromised public-facing container can reach every datastore directly.
- **Fix:** Define `frontend`, `app` and `data` networks; attach only the services that need each, with `internal: true` on the data network.

### [LOW] F-42 — `ALLOWED_HOSTS`/CORS trust wildcards spanning all AWS hosts

- **Location:** `terraform/modules/ecs/variables.tf:134`, `:141-145`
- **Category:** config
- **Severity:** Low
- **Evidence:**

  ```hcl
  default = "*.cloudfront.net,*.elb.amazonaws.com,localhost,127.0.0.1"
  ```

- **Impact:** TrustedHost accepts any `*.elb.amazonaws.com`/`*.cloudfront.net`, which are shared AWS domains. Combined with the public ALB this widens host-header attack surface (mitigated by auth, but unnecessary).
- **Fix:** Use the exact distribution domain and ALB DNS name (pass them as inputs after the dependency inversion), not wildcards.

### [LOW] F-43 — No `timeout-minutes` on most CI jobs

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

### [NIT] F-44 — Dependabot does not cover `terraform/bootstrap` or the root npm manifest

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

### [NIT] F-45 — Terraform provider versions drift across directories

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

### [NIT] F-46 — Pre-commit checkov rev is stale and its comment contradicts CI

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

### [NIT] F-47 — No `.dockerignore` entry for `.env` / secrets and no secret scanning pre-commit hook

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

### [NIT] F-48 — Compose bind-mounts mask the built image code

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
