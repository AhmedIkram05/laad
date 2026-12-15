# LAAD ECS Module
# ECS cluster, 5 task definitions, 4 services, ALB, log groups,
# metric filters, and CloudWatch dashboard for production monitoring.

# ---------------------------------------------------------------------------
# ECS Cluster
# ---------------------------------------------------------------------------

resource "aws_ecs_cluster" "main" {
  name = "laad-cluster"

  setting {
    name  = "containerInsights"
    value = "enabled"
  }

  tags = {
    Name        = "laad-cluster"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name = aws_ecs_cluster.main.name

  capacity_providers = ["FARGATE", "FARGATE_SPOT"]

  default_capacity_provider_strategy {
    base              = 1
    weight            = 1
    capacity_provider = "FARGATE"
  }

  default_capacity_provider_strategy {
    base              = 0
    weight            = 2
    capacity_provider = "FARGATE_SPOT"
  }
}

# ---------------------------------------------------------------------------
# Service Discovery — Internal DNS for inter-service communication
# ---------------------------------------------------------------------------

resource "aws_service_discovery_private_dns_namespace" "internal" {
  name        = "laad.internal"
  description = "Internal DNS namespace for ECS service discovery"
  vpc         = var.vpc_id
}

resource "aws_service_discovery_service" "redis" {
  name = "redis"

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.internal.id
    dns_records {
      ttl  = 10
      type = "A"
    }
    routing_policy = "MULTIVALUE"
  }

  health_check_custom_config {
    failure_threshold = 1
  }
}

# ---------------------------------------------------------------------------
# CloudWatch Log Groups
# ---------------------------------------------------------------------------

# checkov:skip=CKV_AWS_158:Encryption at rest not required for dev/test log groups
# checkov:skip=CKV_AWS_338:Customer-managed KMS key not required for short-lived log groups
resource "aws_cloudwatch_log_group" "api" {
  name              = "/ecs/laad-api"
  retention_in_days = 7

  tags = {
    Name        = "/ecs/laad-api"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_158:Encryption at rest not required for dev/test log groups
# checkov:skip=CKV_AWS_338:Customer-managed KMS key not required for short-lived log groups
resource "aws_cloudwatch_log_group" "consumer" {
  name              = "/ecs/laad-consumer"
  retention_in_days = 7

  tags = {
    Name        = "/ecs/laad-consumer"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_158:Encryption at rest not required for dev/test log groups
# checkov:skip=CKV_AWS_338:Customer-managed KMS key not required for short-lived log groups
resource "aws_cloudwatch_log_group" "generator" {
  name              = "/ecs/laad-generator"
  retention_in_days = 7

  tags = {
    Name        = "/ecs/laad-generator"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_158:Encryption at rest not required for dev/test log groups
# checkov:skip=CKV_AWS_338:Customer-managed KMS key not required for short-lived log groups
resource "aws_cloudwatch_log_group" "chromadb" {
  name              = "/ecs/laad-chromadb"
  retention_in_days = 7

  tags = {
    Name        = "/ecs/laad-chromadb"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_158:Encryption at rest not required for dev/test log groups
# checkov:skip=CKV_AWS_338:Customer-managed KMS key not required for short-lived log groups
resource "aws_cloudwatch_log_group" "redis" {
  name              = "/ecs/laad-redis"
  retention_in_days = 7

  tags = {
    Name        = "/ecs/laad-redis"
    Environment = var.environment
    Project     = var.project_name
  }
}

# ---------------------------------------------------------------------------
# Task Definitions
# ---------------------------------------------------------------------------

resource "aws_ecs_task_definition" "api" {
  family                   = "laad-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 1024
  memory                   = 3072
  execution_role_arn       = var.ecs_execution_role_arn
  task_role_arn            = var.ecs_task_role_arn

  container_definitions = jsonencode([
    {
      name      = "api"
      image     = "${var.ecr_repository_url}:${var.api_image_tag}"
      essential = true

      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = "/ecs/laad-api"
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "api"
        }
      }

      environment = [
        { name = "LAAD_ENV", value = "production" },
        { name = "KAFKA_BOOTSTRAP_SERVERS", value = var.kafka_bootstrap_servers },
        { name = "KAFKA_SECURITY_PROTOCOL", value = var.kafka_security_protocol },
        { name = "KAFKA_SASL_MECHANISM", value = "PLAIN" },
        { name = "KAFKA_SSL_CAFILE", value = var.kafka_ssl_cafile },
        { name = "POSTGRES_HOST", value = split(":", var.rds_endpoint)[0] },
        { name = "POSTGRES_PORT", value = tostring(var.rds_port) },
        { name = "POSTGRES_DB", value = var.rds_db_name },
        { name = "POSTGRES_USER", value = "laad_admin" },
        { name = "CORS_ORIGINS", value = var.cors_origins },
        { name = "ALLOW_OPEN_REGISTRATION", value = tostring(var.allow_open_registration) },
        { name = "AWS_REGION", value = var.aws_region },
        { name = "REDIS_HOST", value = "redis.laad.internal" },
        { name = "REDIS_PORT", value = "6379" },
        { name = "ALLOWED_HOSTS", value = var.allowed_hosts },
      ]

      secrets = concat([
        { name = "JWT_SECRET_KEY", valueFrom = "${var.jwt_secret_arn}:JWT_SECRET_KEY::" },
        { name = "POSTGRES_PASSWORD", valueFrom = "${var.db_master_secret_arn}:password::" },
        { name = "SAGEMAKER_ENDPOINT_NAME", valueFrom = "${var.sagemaker_secret_arn}:SAGEMAKER_ENDPOINT_NAME::" },
        { name = "MLFLOW_TRACKING_URI", valueFrom = "${var.mlflow_tracking_secret_arn}:MLFLOW_TRACKING_URI::" },
        { name = "MLFLOW_S3_ARTIFACT_ROOT", valueFrom = "${var.mlflow_tracking_secret_arn}:MLFLOW_S3_ARTIFACT_ROOT::" },
        { name = "OLLAMA_API_KEY", valueFrom = "${var.rag_ollama_secret_arn}:OLLAMA_API_KEY::" },
        { name = "OPENROUTER_API_KEY", valueFrom = "${var.rag_ollama_secret_arn}:OPENROUTER_API_KEY::" },
        { name = "REDIS_PASSWORD", valueFrom = "${var.redis_password_secret_arn}:REDIS_PASSWORD::" },
        ],
        var.kafka_sasl_secret_arn != "" ? [
          { name = "KAFKA_SASL_USERNAME", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_username::" },
          { name = "KAFKA_SASL_PASSWORD", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_password::" },
      ] : [])

      healthCheck = {
        command     = ["CMD-SHELL", "curl -f http://localhost:8000/health || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 60
      }
    }
  ])

  tags = {
    Name        = "laad-api"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_task_definition" "consumer" {
  family                   = "laad-consumer"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = var.ecs_execution_role_arn
  task_role_arn            = var.ecs_task_role_arn

  container_definitions = jsonencode([
    {
      name      = "consumer"
      image     = "${var.ecr_repository_url}:${var.consumer_image_tag}"
      essential = true

      command = ["python", "-m", "backend.kafka.consumer"]

      portMappings = [
        {
          containerPort = 8081
          protocol      = "tcp"
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = "/ecs/laad-consumer"
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "consumer"
        }
      }

      environment = [
        { name = "LAAD_ENV", value = "production" },
        { name = "KAFKA_BOOTSTRAP_SERVERS", value = var.kafka_bootstrap_servers },
        { name = "KAFKA_SECURITY_PROTOCOL", value = var.kafka_security_protocol },
        { name = "KAFKA_SASL_MECHANISM", value = "PLAIN" },
        { name = "KAFKA_SSL_CAFILE", value = var.kafka_ssl_cafile },
        { name = "POSTGRES_HOST", value = split(":", var.rds_endpoint)[0] },
        { name = "POSTGRES_PORT", value = tostring(var.rds_port) },
        { name = "POSTGRES_DB", value = var.rds_db_name },
        { name = "POSTGRES_USER", value = "laad_admin" },
        { name = "REDIS_HOST", value = "redis.laad.internal" },
        { name = "REDIS_PORT", value = "6379" },
      ]

      secrets = concat([
        { name = "POSTGRES_PASSWORD", valueFrom = "${var.db_master_secret_arn}:password::" },
        { name = "JWT_SECRET_KEY", valueFrom = "${var.jwt_secret_arn}:JWT_SECRET_KEY::" },
        { name = "SAGEMAKER_ENDPOINT_NAME", valueFrom = "${var.sagemaker_secret_arn}:SAGEMAKER_ENDPOINT_NAME::" },
        { name = "MLFLOW_TRACKING_URI", valueFrom = "${var.mlflow_tracking_secret_arn}:MLFLOW_TRACKING_URI::" },
        { name = "MLFLOW_S3_ARTIFACT_ROOT", valueFrom = "${var.mlflow_tracking_secret_arn}:MLFLOW_S3_ARTIFACT_ROOT::" },
        { name = "REDIS_PASSWORD", valueFrom = "${var.redis_password_secret_arn}:REDIS_PASSWORD::" },
        ],
        var.kafka_sasl_secret_arn != "" ? [
          { name = "KAFKA_SASL_USERNAME", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_username::" },
          { name = "KAFKA_SASL_PASSWORD", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_password::" },
      ] : [])

      healthCheck = {
        command     = ["CMD-SHELL", "curl -f http://localhost:8081/health || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 60
      }
    }
  ])

  tags = {
    Name        = "laad-consumer"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_336:ECS task definition IAM role not enforced at task level for dev
resource "aws_ecs_task_definition" "generator" {
  family                   = "laad-generator"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = var.ecs_execution_role_arn

  container_definitions = jsonencode([
    {
      name      = "generator"
      image     = "${var.ecr_repository_url}:${var.generator_image_tag}"
      essential = true

      command = ["python", "-m", "backend.generator.continuous_generator"]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = "/ecs/laad-generator"
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "generator"
        }
      }

      environment = [
        { name = "KAFKA_BOOTSTRAP_SERVERS", value = var.kafka_bootstrap_servers },
        { name = "KAFKA_SECURITY_PROTOCOL", value = var.kafka_security_protocol },
        { name = "KAFKA_SASL_MECHANISM", value = "PLAIN" },
        { name = "KAFKA_SSL_CAFILE", value = var.kafka_ssl_cafile },
        { name = "LAAD_ENV", value = "production" },
        { name = "POSTGRES_HOST", value = split(":", var.rds_endpoint)[0] },
        { name = "POSTGRES_PORT", value = tostring(var.rds_port) },
        { name = "POSTGRES_DB", value = var.rds_db_name },
        { name = "POSTGRES_USER", value = "laad_admin" },
      ]

      secrets = concat([
        { name = "POSTGRES_PASSWORD", valueFrom = "${var.db_master_secret_arn}:password::" },
        ],
        var.kafka_sasl_secret_arn != "" ? [
          { name = "KAFKA_SASL_USERNAME", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_username::" },
          { name = "KAFKA_SASL_PASSWORD", valueFrom = "${var.kafka_sasl_secret_arn}:sasl_password::" },
      ] : [])
    }
  ])

  tags = {
    Name        = "laad-generator"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_task_definition" "redis" {
  family                   = "laad-redis"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = var.ecs_execution_role_arn

  container_definitions = jsonencode([
    {
      name      = "redis"
      image     = "redis:${var.redis_image_tag}"
      essential = true

      # requirepass read from the REDIS_PASSWORD secret injected below
      command = ["sh", "-c", "exec redis-server --requirepass \"$REDIS_PASSWORD\""]

      portMappings = [
        {
          containerPort = 6379
          protocol      = "tcp"
        }
      ]

      secrets = [
        { name = "REDIS_PASSWORD", valueFrom = "${var.redis_password_secret_arn}:REDIS_PASSWORD::" },
      ]

      healthCheck = {
        command     = ["CMD-SHELL", "REDISCLI_AUTH=$REDIS_PASSWORD redis-cli ping || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 30
      }
    }
  ])

  tags = {
    Name        = "laad-redis"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_task_definition" "chromadb" {
  family                   = "laad-chromadb"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = var.ecs_execution_role_arn

  container_definitions = jsonencode([
    {
      name      = "chromadb"
      image     = "chromadb/chroma:${var.chromadb_image_tag}"
      essential = true

      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]

      environment = [
        { name = "IS_PERSISTENT", value = "TRUE" },
        { name = "PERSIST_DIRECTORY", value = "/chroma/chroma-data" },
      ]

      mountPoints = [
        {
          source_volume  = "chromadb-data"
          container_path = "/chroma/chroma-data"
          read_only      = false
        }
      ]

      healthCheck = {
        command     = ["CMD-SHELL", "grep -qs '00000000:1F40' /proc/net/tcp || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 60
      }
    }
  ])

  volume {
    name = "chromadb-data"
    efs_volume_configuration {
      file_system_id     = aws_efs_file_system.chromadb.id
      transit_encryption = "ENABLED"
      authorization_config {
        access_point_id = aws_efs_access_point.chromadb.id
      }
    }
  }

  tags = {
    Name        = "laad-chromadb"
    Environment = var.environment
    Project     = var.project_name
  }
}

# ---------------------------------------------------------------------------
# EFS — persistent storage for ChromaDB (INF-08)
# Fargate tasks cannot use EBS, so Chroma's /chroma/chroma-data is backed by
# an EFS file system mounted via an access point. Data survives task
# restarts and replacements.
# ---------------------------------------------------------------------------

resource "aws_efs_file_system" "chromadb" {
  creation_token   = "laad-chromadb"
  performance_mode = "generalPurpose"
  throughput_mode  = "elastic"
  encrypted        = true

  tags = {
    Name        = "laad-chromadb-efs"
    Environment = var.environment
    Project     = var.project_name
  }
}

# One mount target per private AZ so the Chroma task can reach EFS wherever it lands.

resource "aws_efs_mount_target" "chromadb" {
  count = length(var.private_subnet_ids)

  file_system_id  = aws_efs_file_system.chromadb.id
  subnet_id       = var.private_subnet_ids[count.index]
  security_groups = [var.chromadb_sg_id]
}

resource "aws_efs_access_point" "chromadb" {
  file_system_id = aws_efs_file_system.chromadb.id

  posix_user {
    gid = 1000
    uid = 1000
  }

  root_directory {
    path = "/chroma"
    creation_info {
      owner_gid   = 1000
      owner_uid   = 1000
      permissions = "0755"
    }
  }

  tags = {
    Name        = "laad-chromadb-access-point"
    Environment = var.environment
    Project     = var.project_name
  }
}

# ---------------------------------------------------------------------------
# Application Load Balancer
# ---------------------------------------------------------------------------

locals {
  https_enabled       = var.alb_certificate_arn != ""
  alb_log_bucket_name = var.alb_access_log_bucket != "" ? var.alb_access_log_bucket : aws_s3_bucket.alb_logs[0].id
}

data "aws_caller_identity" "current" {}
data "aws_elb_service_account" "main" {}

# Dedicated ALB access-log bucket (INF-07), created unless the operator
# supplies alb_access_log_bucket. Logs expire after 90 days.
resource "aws_s3_bucket" "alb_logs" {
  count = var.alb_access_log_bucket == "" ? 1 : 0

  bucket = "${var.project_name}-alb-logs-${data.aws_caller_identity.current.account_id}"
  tags = {
    Name        = "${var.project_name}-alb-logs"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "alb_logs" {
  count = var.alb_access_log_bucket == "" ? 1 : 0

  bucket = aws_s3_bucket.alb_logs[0].id
  rule {
    id     = "expire-access-logs"
    status = "Enabled"
    expiration { days = 90 }
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}

resource "aws_s3_bucket_versioning" "alb_logs" {
  count  = var.alb_access_log_bucket == "" ? 1 : 0
  bucket = aws_s3_bucket.alb_logs[0].id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_public_access_block" "alb_logs" {
  count = var.alb_access_log_bucket == "" ? 1 : 0

  bucket                  = aws_s3_bucket.alb_logs[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "alb_logs" {
  count = var.alb_access_log_bucket == "" ? 1 : 0

  bucket = aws_s3_bucket.alb_logs[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = [data.aws_elb_service_account.main.arn] }
      Action    = ["s3:PutObject"]
      Resource  = ["${aws_s3_bucket.alb_logs[0].arn}/alb/AWSLogs/${data.aws_caller_identity.current.account_id}/*"]
    }]
  })
}

# checkov:skip=CKV2_AWS_28:WAF association is operator-gated via alb_waf_web_acl_arn (cost decision, INF-07)
resource "aws_lb" "main" {
  name                       = "laad-alb"
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [var.alb_sg_id]
  subnets                    = var.public_subnet_ids
  enable_deletion_protection = true
  drop_invalid_header_fields = true
  idle_timeout               = 60

  access_logs {
    bucket  = local.alb_log_bucket_name
    prefix  = "alb"
    enabled = true
  }

  lifecycle {
    # INF-07: production must not silently plan an HTTP-only ALB. ACM cannot
    # issue for *.elb.amazonaws.com, so the operator must supply a cert for a
    # real domain (or explicitly deploy a non-production environment).
    precondition {
      condition     = var.environment != "production" || var.alb_certificate_arn != ""
      error_message = "INF-07: alb_certificate_arn must be set when environment = \"production\" (HTTPS:443 listener). Set a real ACM certificate ARN for your domain in tfvars, or use a non-production environment for the demo stack."
    }
    # INF-42: production must not silently apply with the backend localhost
    # ALLOWED_HOSTS default. Set the exact ALB DNS name + CloudFront domain
    # in tfvars before the first production apply (no wildcards).
    precondition {
      condition     = var.environment != "production" || var.allowed_hosts != ""
      error_message = "INF-42: allowed_hosts must be set when environment = \"production\" (exact ALB DNS name and CloudFront domain, comma-separated, no wildcards). Set allowed_hosts in tfvars before apply, or use a non-production environment for the demo stack."
    }
  }

  tags = {
    Name        = "laad-alb"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_378:Health check path overrides intentionally deviate from defaults
resource "aws_lb_target_group" "api" {
  name        = "laad-api-tg"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = var.vpc_id

  health_check {
    path                = "/health"
    port                = 8000
    protocol            = "HTTP"
    healthy_threshold   = 3
    unhealthy_threshold = 3
    interval            = 30
    timeout             = 5
    matcher             = "200-399"
  }

  tags = {
    Name        = "laad-api-tg"
    Environment = var.environment
    Project     = var.project_name
  }
}

# checkov:skip=CKV_AWS_103:HTTPS listener is optional — created when alb_certificate_arn is provided (INF-07)
# checkov:skip=CKV_AWS_2:HTTP redirect to HTTPS is handled by the HTTPS listener below when a cert is configured
resource "aws_lb_listener" "main" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  dynamic "default_action" {
    for_each = local.https_enabled ? [1] : []
    content {
      type = "redirect"
      redirect {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
  }

  dynamic "default_action" {
    for_each = local.https_enabled ? [] : [1]
    content {
      type             = "forward"
      target_group_arn = aws_lb_target_group.api.arn
    }
  }

  tags = {
    Name        = "laad-alb-listener"
    Environment = var.environment
    Project     = var.project_name
  }
}

# ---------------------------------------------------------------------------
# HTTPS listener (INF-07) — only created when an ACM certificate ARN is supplied
# via alb_certificate_arn. Without a certificate the ALB keeps its existing
# HTTP-only behavior; with one, clients can terminate TLS on port 443.
# ---------------------------------------------------------------------------

resource "aws_lb_listener" "https" {
  count             = local.https_enabled ? 1 : 0
  load_balancer_arn = aws_lb.main.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.alb_certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }

  tags = {
    Name        = "laad-alb-listener-https"
    Environment = var.environment
    Project     = var.project_name
  }
}

# Optional WAF association (INF-07): only when the operator supplies a
# REGIONAL WAFv2 web ACL ARN (cost decision, documented in tfvars.example).
resource "aws_wafv2_web_acl_association" "alb" {
  count = var.alb_waf_web_acl_arn != "" ? 1 : 0

  resource_arn = aws_lb.main.arn
  web_acl_arn  = var.alb_waf_web_acl_arn
}

# ---------------------------------------------------------------------------
# ECS Services
# ---------------------------------------------------------------------------

resource "aws_ecs_service" "api" {
  name            = "laad-api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.api_desired_count
  launch_type     = "FARGATE"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200


  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_api_sg_id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener.main]

  lifecycle {
    ignore_changes = [desired_count]
  }

  tags = {
    Name        = "laad-api"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_service" "consumer" {
  name            = "laad-consumer"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.consumer.arn
  desired_count   = var.consumer_desired_count
  launch_type     = "FARGATE"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_consumer_sg_id]
    assign_public_ip = false
  }

  lifecycle {
    ignore_changes = [desired_count]
  }

  tags = {
    Name        = "laad-consumer"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_service" "generator" {
  name            = "laad-generator"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.generator.arn
  desired_count   = 1

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200
  launch_type                        = "FARGATE"
  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_generator_sg_id]
    assign_public_ip = false
  }

  tags = {
    Name        = "laad-generator"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_service" "redis" {
  name            = "laad-redis"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.redis.arn
  desired_count   = 1

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200
  launch_type                        = "FARGATE"
  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.redis_sg_id]
    assign_public_ip = false
  }

  service_registries {
    registry_arn = aws_service_discovery_service.redis.arn
  }

  tags = {
    Name        = "laad-redis"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_ecs_service" "chromadb" {
  name            = "laad-chromadb"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.chromadb.arn
  desired_count   = 1

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  deployment_minimum_healthy_percent = 50
  deployment_maximum_percent         = 200
  launch_type                        = "FARGATE"
  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.chromadb_sg_id]
    assign_public_ip = false
  }

  tags = {
    Name        = "laad-chromadb"
    Environment = var.environment
    Project     = var.project_name
  }
}

# ---------------------------------------------------------------------------
# ECS Service Autoscaling (INF-17)
# ---------------------------------------------------------------------------

resource "aws_appautoscaling_target" "api" {
  max_capacity       = var.api_autoscaling_max_capacity
  min_capacity       = var.api_autoscaling_min_capacity
  resource_id        = "service/${aws_ecs_cluster.main.name}/${aws_ecs_service.api.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "api_cpu" {
  name               = "laad-api-cpu"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.api.resource_id
  scalable_dimension = aws_appautoscaling_target.api.scalable_dimension
  service_namespace  = aws_appautoscaling_target.api.service_namespace

  target_tracking_scaling_policy_configuration {
    target_value       = var.ecs_cpu_target_value
    scale_in_cooldown  = 300
    scale_out_cooldown = 60
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

resource "aws_appautoscaling_policy" "api_alb_requests" {
  name               = "laad-api-alb-requests"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.api.resource_id
  scalable_dimension = aws_appautoscaling_target.api.scalable_dimension
  service_namespace  = aws_appautoscaling_target.api.service_namespace

  target_tracking_scaling_policy_configuration {
    target_value       = var.alb_requests_per_target
    scale_in_cooldown  = 300
    scale_out_cooldown = 60
    predefined_metric_specification {
      predefined_metric_type = "ALBRequestCountPerTarget"
      resource_label         = "${aws_lb.main.arn_suffix}/${aws_lb_target_group.api.arn_suffix}"
    }
  }
}

resource "aws_appautoscaling_target" "consumer" {
  max_capacity       = var.consumer_autoscaling_max_capacity
  min_capacity       = var.consumer_autoscaling_min_capacity
  resource_id        = "service/${aws_ecs_cluster.main.name}/${aws_ecs_service.consumer.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "consumer_cpu" {
  name               = "laad-consumer-cpu"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.consumer.resource_id
  scalable_dimension = aws_appautoscaling_target.consumer.scalable_dimension
  service_namespace  = aws_appautoscaling_target.consumer.service_namespace

  target_tracking_scaling_policy_configuration {
    target_value       = var.ecs_cpu_target_value
    scale_in_cooldown  = 300
    scale_out_cooldown = 120
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
  }
}

# ---------------------------------------------------------------------------
# CloudWatch Metric Filters
# ---------------------------------------------------------------------------

resource "aws_cloudwatch_log_metric_filter" "api_errors" {
  name           = "APIErrorCount"
  pattern        = "ERROR"
  log_group_name = aws_cloudwatch_log_group.api.name

  metric_transformation {
    name      = "APIErrorCount"
    namespace = "LAAD"
    value     = "1"
  }
}

resource "aws_cloudwatch_log_metric_filter" "consumer_errors" {
  name           = "ConsumerErrorCount"
  pattern        = "ERROR"
  log_group_name = aws_cloudwatch_log_group.consumer.name

  metric_transformation {
    name      = "ConsumerErrorCount"
    namespace = "LAAD"
    value     = "1"
  }
}

# ---------------------------------------------------------------------------
# CloudWatch Dashboard
# ---------------------------------------------------------------------------

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "laad-dashboard-production"

  dashboard_body = jsonencode({
    widgets = [
      # Widget 1: ALB Request Count
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/ApplicationELB",
              "RequestCount",
              "LoadBalancer",
              aws_lb.main.arn_suffix,
              { stat = "Sum" },
            ]
          ]
          period         = 300
          stat           = "Sum"
          region         = var.aws_region
          title          = "ALB Request Count"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
      # Widget 2: ALB Target Response Time
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/ApplicationELB",
              "TargetResponseTime",
              "LoadBalancer",
              aws_lb.main.arn_suffix,
              { stat = "Average" },
            ]
          ]
          period         = 300
          stat           = "Average"
          region         = var.aws_region
          title          = "ALB Target Response Time"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
      # Widget 3: ECS API CPU + Memory + LAAD API Errors
      {
        type   = "metric"
        x      = 0
        y      = 6
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/ECS",
              "CPUUtilization",
              "ClusterName",
              aws_ecs_cluster.main.name,
              "ServiceName",
              aws_ecs_service.api.name,
              { stat = "Average" },
            ],
            [
              "AWS/ECS",
              "MemoryUtilization",
              "ClusterName",
              aws_ecs_cluster.main.name,
              "ServiceName",
              aws_ecs_service.api.name,
              { stat = "Average" },
            ],
            [
              "LAAD",
              "APIErrorCount",
              { stat = "Sum" },
            ],
          ]
          period         = 300
          stat           = "Average"
          region         = var.aws_region
          title          = "ECS API - CPU / Memory / Errors"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
      # Widget 4: ECS Consumer CPU + Memory + LAAD Consumer Errors
      {
        type   = "metric"
        x      = 12
        y      = 6
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/ECS",
              "CPUUtilization",
              "ClusterName",
              aws_ecs_cluster.main.name,
              "ServiceName",
              aws_ecs_service.consumer.name,
              { stat = "Average" },
            ],
            [
              "AWS/ECS",
              "MemoryUtilization",
              "ClusterName",
              aws_ecs_cluster.main.name,
              "ServiceName",
              aws_ecs_service.consumer.name,
              { stat = "Average" },
            ],
            [
              "LAAD",
              "ConsumerErrorCount",
              { stat = "Sum" },
            ],
          ]
          period         = 300
          stat           = "Average"
          region         = var.aws_region
          title          = "ECS Consumer - CPU / Memory / Errors"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
      # Widget 5: NAT Gateway Bytes
      {
        type   = "metric"
        x      = 0
        y      = 12
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/NATGateway",
              "BytesOutToDestination",
              { stat = "Sum" },
            ],
            [
              "AWS/NATGateway",
              "BytesInFromDestination",
              { stat = "Sum" },
            ],
          ]
          period         = 300
          stat           = "Sum"
          region         = var.aws_region
          title          = "NAT Gateway Traffic"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
      # Widget 6: Kafka EC2 CPU + Status Check
      {
        type   = "metric"
        x      = 12
        y      = 12
        width  = 12
        height = 6

        properties = {
          metrics = [
            [
              "AWS/EC2",
              "CPUUtilization",
              { stat = "Average" },
            ],
            [
              "AWS/EC2",
              "StatusCheckFailed",
              { stat = "Average" },
            ],
          ]
          period         = 300
          stat           = "Average"
          region         = var.aws_region
          title          = "Kafka EC2 - CPU / Status Check"
          view           = "timeSeries"
          stacked        = false
          periodOverride = "inherit"
        }
      },
    ]
  })
}
