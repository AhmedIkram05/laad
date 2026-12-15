# LAAD Terraform Variables

variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "eu-west-2"
}

variable "environment" {
  # INF-20: the demo/dev stack is the default. Production-shaped controls in
  # .checkov.yml are suppressed as dev-only, so a real production deploy MUST
  # set environment = "production" explicitly in tfvars (and then supply
  # alb_certificate_arn — the ALB module fails the plan without one).
  description = "Deployment environment (dev, staging, production). Default dev — set production explicitly for a real deploy."
  type        = string
  default     = "dev"
}

variable "project_name" {
  description = "Project name used for resource naming"
  type        = string
  default     = "laad"
}

variable "vpc_cidr" {
  description = "CIDR block for LAAD VPC"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones for subnets"
  type        = list(string)
  default     = ["eu-west-2a", "eu-west-2b"]
}

variable "sagemaker_enabled" {
  description = "Enable SageMaker endpoint creation (gated — requires model upload first)"
  type        = bool
  default     = false
}

variable "sagemaker_model_data_url" {
  description = "S3 path to the SageMaker model artifact (set after model upload run-task)"
  type        = string
  default     = ""
}

variable "alb_certificate_arn" {
  description = "ARN of an ACM certificate for the ALB HTTPS:443 listener (INF-07). When empty, no HTTPS listener is created."
  type        = string
  default     = ""
}

variable "mlflow_db_host" {
  description = "MLflow RDS endpoint — set to the MLflow RDS endpoint if you provision one outside this stack; empty = unset and must be filled post-deploy like the other PLACEHOLDER secrets"
  type        = string
  default     = ""
}

variable "mlflow_tracking_uri" {
  description = "MLflow tracking URI — set to the MLflow tracking URI if you provision one outside this stack; empty = unset and must be filled post-deploy like the other PLACEHOLDER secrets"
  type        = string
  default     = ""
}

variable "alert_email" {
  description = "Email subscribed to the budget-alerts SNS topic (INF-05). Empty = no subscription, alarms cannot deliver. Set in terraform.tfvars to enable alert delivery."
  type        = string
  default     = ""
}

variable "cors_origins" {
  description = "Comma-separated CORS_ORIGINS for the backend (INF-10). Empty = backend default (localhost dev origin). Set to the real frontend origin(s) (e.g. https://<dist-id>.cloudfront.net) in terraform.tfvars; the CloudFront domain is known only post-apply, so this is a two-phase fill like mlflow_*."
  type        = string
  default     = ""
}

variable "api_image_tag" {
  description = "Immutable ECR image tag for api/consumer/generator (INF-23): the git SHA CD pushes. Must be set in tfvars to the deployed commit SHA; the placeholder default fails closed (no such image)."
  type        = string
  default     = "REPLACE-WITH-GIT-SHA"
}

variable "allowed_hosts" {
  description = "Exact ALLOWED_HOSTS for the API (INF-42): ALB DNS name + CloudFront domain, comma-separated, no wildcards. Empty = backend localhost default. Set in tfvars after first apply."
  type        = string
  default     = ""
}

variable "rds_multi_az" {
  description = "RDS Multi-AZ (INF-21 cost decision). Default false (single-AZ); set true for production availability at roughly 2x instance cost."
  type        = bool
  default     = false
}

variable "rds_backup_retention_period" {
  description = "RDS backup retention days (INF-21)"
  type        = number
  default     = 7
}

variable "create_cloudfront_waf" {
  description = "Create the CloudFront WAF (INF-34). Default false (cost ~$5/mo + requests when enabled)."
  type        = bool
  default     = false
}

variable "alb_waf_web_acl_arn" {
  description = "Existing REGIONAL WAFv2 web ACL ARN to attach to the ALB (INF-07). Empty = no ALB WAF."
  type        = string
  default     = ""
}

variable "kafka_sasl_ssl_enabled" {
  description = "Enable SASL_SSL on the Kafka broker (INF-06). Default false; see kafka_tls_secret_arn. Enabling requires provisioning the TLS secret and distributing the broker truststore/cert to clients (documented blocker)."
  type        = bool
  default     = false
}

variable "kafka_tls_secret_arn" {
  description = "Secrets Manager ARN/name holding keystore_password, sasl_username, sasl_password for the Kafka broker and ECS clients (INF-06). Empty = unset."
  type        = string
  default     = ""
}

variable "kafka_ssl_cafile" {
  description = "Path in ECS tasks to the Kafka CA file (INF-06). Empty = unset."
  type        = string
  default     = ""
}

variable "openrouter_api_key" {
  description = "OpenRouter API key written to the RAG secret (INF-24). Sensitive; set in tfvars (gitignored). Empty = unset."
  type        = string
  sensitive   = true
  default     = ""
}

variable "ollama_api_key" {
  description = "Ollama API key written to the RAG secret (INF-24). Sensitive; set in tfvars. Empty = unset."
  type        = string
  sensitive   = true
  default     = ""
}

variable "allow_open_registration" {
  description = "Public self-service signup (FE-10): true = POST /auth/register open (matches frontend /signup); false = admin-only. Wired to the ecs module; set false in tfvars to lock registration down."
  type        = bool
  default     = true
}
