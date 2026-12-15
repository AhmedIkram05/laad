# ECS Module Variables

variable "project_name" {
  description = "Project name used for resource naming"
  type        = string
  default     = "laad"
}

variable "environment" {
  description = "Deployment environment (production, staging)"
  type        = string
  default     = "production"
}

variable "vpc_id" {
  description = "VPC ID for the ALB target group and network configuration"
  type        = string
}

variable "public_subnet_ids" {
  description = "Public subnet IDs for the ALB"
  type        = list(string)
}

variable "private_subnet_ids" {
  description = "Private subnet IDs for ECS Fargate tasks"
  type        = list(string)
}

variable "alb_sg_id" {
  description = "Security group ID for the ALB"
  type        = string
}

variable "ecs_api_sg_id" {
  description = "Security group ID for the ECS API service"
  type        = string
}

variable "ecs_consumer_sg_id" {
  description = "Security group ID for the ECS consumer service"
  type        = string
}

variable "ecs_generator_sg_id" {
  description = "Security group ID for the ECS log generator service"
  type        = string
}

variable "redis_sg_id" {
  description = "Security group ID for the Redis service"
  type        = string
}

variable "chromadb_sg_id" {
  description = "Security group ID for the ChromaDB service"
  type        = string
}

variable "ecs_execution_role_arn" {
  description = "ARN of the ECS task execution role"
  type        = string
}

variable "ecs_task_role_arn" {
  description = "ARN of the ECS task role"
  type        = string
}

variable "ecr_repository_url" {
  description = "ECR repository URL for api, consumer, and generator images"
  type        = string
}

variable "kafka_bootstrap_servers" {
  description = "Kafka bootstrap servers (host:port)"
  type        = string
}

variable "rds_endpoint" {
  description = "RDS instance endpoint hostname"
  type        = string
}

variable "rds_port" {
  description = "RDS instance port"
  type        = number
}

variable "rds_db_name" {
  description = "RDS database name"
  type        = string
}

variable "db_master_secret_arn" {
  description = "ARN of the RDS master password secret"
  type        = string
}

variable "jwt_secret_arn" {
  description = "ARN of the JWT signing key secret"
  type        = string
}

variable "sagemaker_secret_arn" {
  description = "ARN of the SageMaker endpoint secret"
  type        = string
}

variable "mlflow_tracking_secret_arn" {
  description = "ARN of the MLflow tracking URI and config secret"
  type        = string
}

variable "rag_ollama_secret_arn" {
  description = "ARN of the RAG/Ollama API key secret"
  type        = string
}

variable "redis_password_secret_arn" {
  description = "ARN of the Redis password secret"
  type        = string
}

variable "aws_region" {
  description = "AWS region for log groups and dashboard"
  type        = string
  default     = "eu-west-2"
}

variable "cors_origins" {
  description = "Comma-separated CORS allowed origins"
  type        = string
  default     = "http://localhost:5173,https://d123.cloudfront.net"
}

variable "allow_open_registration" {
  description = "Public self-service signup (FE-10): true = POST /auth/register is open (matches the frontend /signup route); false = admin-session required."
  type        = bool
  default     = true
}

variable "alb_certificate_arn" {
  description = "ARN of an ACM certificate for the ALB HTTPS:443 listener. When empty, no HTTPS listener is created (ALB remains HTTP-only)."
  type        = string
  default     = ""
}

# Wildcards because the CloudFront distribution domain is created in the
# frontend module, which already depends on this module's ALB; passing the
# exact domain would create a Terraform dependency cycle. Starlette supports
# the leading-* suffix wildcard.
variable "allowed_hosts" {
  description = "Comma-separated Host header allowlist for the API (INF-42). Empty = backend code default (localhost,127.0.0.1,testserver). For production set the EXACT ALB DNS name and CloudFront domain in tfvars (e.g. 'laad-alb-xxxx.eu-west-2.elb.amazonaws.com,d123.cloudfront.net') — never '*.elb.amazonaws.com'/'*.cloudfront.net' wildcards, which trust every AWS customer on those shared domains."
  type        = string
  default     = ""
}

variable "api_image_tag" {
  description = "Immutable image tag for the api/consumer/generator ECR images (INF-23): the git SHA pushed by CD (or an ECR digest tag). Required — no ':latest' default; set in tfvars at deploy time. All three services share one ECR repo/image, so the same SHA tag is used for each."
  type        = string
}
variable "consumer_image_tag" {
  description = "Immutable image tag for the consumer service (INF-23, normally the same git SHA as api_image_tag)"
  type        = string
}
variable "generator_image_tag" {
  description = "Immutable image tag for the generator service (INF-23, normally the same git SHA as api_image_tag)"
  type        = string
}
variable "chromadb_image_tag" {
  description = "Pinned ChromaDB server image tag (INF-23): version tag, never 'latest'"
  type        = string
  default     = "1.5.9"
}
variable "redis_image_tag" {
  description = "Pinned Redis image tag (INF-23): version tag, never 'latest'"
  type        = string
  default     = "7-alpine"
}

variable "kafka_security_protocol" {
  description = "Kafka client security protocol wired into the api/consumer/generator tasks (INF-06): PLAINTEXT (local/private default) or SASL_SSL when the broker's kafka_sasl_ssl_enabled is on. Must match the broker."
  type        = string
  default     = "PLAINTEXT"
}
variable "kafka_sasl_secret_arn" {
  description = "ARN of the Kafka TLS secret whose sasl_username/sasl_password keys are injected as KAFKA_SASL_USERNAME/KAFKA_SASL_PASSWORD (INF-06). Empty = no SASL client secrets injected."
  type        = string
  default     = ""
}
variable "kafka_ssl_cafile" {
  description = "Path inside the task to the Kafka CA/truststore file clients should trust (INF-06), e.g. a cert distributed via secret/file mount. Empty = unset."
  type        = string
  default     = ""
}

variable "alb_access_log_bucket" {
  description = "Existing S3 bucket for ALB access logs (INF-07). Empty = the module creates a dedicated log bucket with a 90-day lifecycle."
  type        = string
  default     = ""
}
variable "alb_waf_web_acl_arn" {
  description = "ARN of an existing WAFv2 (REGIONAL) web ACL to associate with the ALB (INF-07). Empty (default) = no WAF association; WAF is a cost decision (~$5/mo + requests) made by setting this in tfvars."
  type        = string
  default     = ""
}

variable "api_desired_count" {
  description = "Desired count for the stateless api service (INF-17); autoscaling min. Debe >=2 in production."
  type        = number
  default     = 2
}
variable "api_autoscaling_min_capacity" {
  description = "Min capacity for the api ECS autoscaling target (INF-17)"
  type        = number
  default     = 2
}
variable "api_autoscaling_max_capacity" {
  description = "Max capacity for the api ECS autoscaling target (INF-17)"
  type        = number
  default     = 4
}
variable "consumer_desired_count" {
  description = "Desired count for the consumer service (INF-17)"
  type        = number
  default     = 1
}
variable "consumer_autoscaling_min_capacity" {
  description = "Min capacity for the consumer autoscaling target (INF-17)"
  type        = number
  default     = 1
}
variable "consumer_autoscaling_max_capacity" {
  description = "Max capacity for the consumer autoscaling target (INF-17)"
  type        = number
  default     = 3
}
variable "ecs_cpu_target_value" {
  description = "Target ECSServiceAverageCPUUtilization (%) for autoscaling policies (INF-17)"
  type        = number
  default     = 70
}
variable "alb_requests_per_target" {
  description = "Target ALBRequestCountPerTarget for the api scaling policy (INF-17)"
  type        = number
  default     = 1000
}
