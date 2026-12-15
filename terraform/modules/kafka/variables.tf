# Kafka Module Variables

variable "project_name" {
  description = "Project name used for resource naming and tagging"
  type        = string
  default     = "laad"
}

variable "environment" {
  description = "Environment tag for resource identification"
  type        = string
  default     = "production"
}

variable "private_subnet_id" {
  description = "The private subnet ID from the VPC module for the Kafka EC2 instance placement (Kafka is not publicly addressable)"
  type        = string
}

variable "kafka_sasl_ssl_enabled" {
  description = "Enable SASL_SSL on the client listener (INF-06). When true, user-data fetches a JSON secret (keystore_password, sasl_username, sasl_password — alphanumeric only) from Secrets Manager, generates a self-signed keystore with SAN=private IP via keytool, and configures PLAIN-over-TLS. Default false (PLAINTEXT on the private subnet) until the operator provisions that secret and distributes the broker truststore/cert to ECS clients; see terraform.tfvars.example."
  type        = bool
  default     = false
}

variable "kafka_tls_secret_arn" {
  description = "ARN (or name) of the Secrets Manager secret holding the Kafka TLS/SASL material (INF-06). Required when kafka_sasl_ssl_enabled=true; empty = unset and user-data fails fast if SASL_SSL is enabled without it."
  type        = string
  default     = ""
}

variable "kafka_sg_id" {
  description = "Pre-existing Kafka security group ID from the VPC module"
  type        = string
}
