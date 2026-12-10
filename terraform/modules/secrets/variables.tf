# ---------------------------------------------------------------------------
# Variables — Secrets Manager module
# ---------------------------------------------------------------------------

variable "project_name" {
  description = "Project name used as a prefix for secret names"
  type        = string
  default     = "laad"
}

variable "environment" {
  description = "Deployment environment (e.g. production, staging)"
  type        = string
  default     = "production"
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
