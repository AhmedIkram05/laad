# LAAD Terraform Variables

variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "eu-west-2"
}

variable "environment" {
  description = "Deployment environment (production, staging)"
  type        = string
  default     = "production"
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

variable "allow_open_registration" {
  description = "Public self-service signup (FE-10): true = POST /auth/register open (matches frontend /signup); false = admin-only. Wired to the ecs module; set false in tfvars to lock registration down."
  type        = bool
  default     = true
}
