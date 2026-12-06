# Monitoring Module Variables

variable "project_name" {
  description = "Project name for resource naming"
  type        = string
  default     = "laad"
}

variable "environment" {
  description = "Environment tag"
  type        = string
  default     = "production"
}

variable "alert_email" {
  description = "Email address subscribed to the budget-alerts SNS topic. When empty, no subscription is created and alarms cannot deliver notifications."
  type        = string
  default     = ""
}
