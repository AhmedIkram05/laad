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

variable "openrouter_api_key" {
  description = "OpenRouter API key for the RAG secret (INF-24). Sensitive; set in tfvars (gitignored) — empty = unset, never a committed PLACEHOLDER."
  type        = string
  sensitive   = true
  default     = ""
}

variable "ollama_api_key" {
  description = "Ollama API key for the RAG secret (INF-24). Sensitive; set in tfvars — empty = unset."
  type        = string
  sensitive   = true
  default     = ""
}

variable "cors_origins" {
  description = "CORS_ORIGINS recorded in the backend-env secret (INF-24). Empty = unset (the ECS task def carries the real value)."
  type        = string
  default     = ""
}

variable "kafka_bootstrap_servers" {
  description = "KAFKA_BOOTSTRAP_SERVERS recorded in the backend-env secret (INF-24). Empty = unset."
  type        = string
  default     = ""
}

variable "sagemaker_endpoint_name" {
  description = "SageMaker endpoint name recorded in the sagemaker/backend-env secrets (INF-24). Empty = unset."
  type        = string
  default     = ""
}

variable "mlflow_tracking_uri" {
  description = "MLflow tracking URI — set to the MLflow tracking URI if you provision one outside this stack; empty = unset and must be filled post-deploy like the other PLACEHOLDER secrets"
  type        = string
  default     = ""
}
