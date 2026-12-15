# LAAD RDS Module Variables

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

variable "vpc_id" {
  description = "VPC ID for the RDS subnet group"
  type        = string
}

variable "private_subnet_ids" {
  description = "List of private subnet IDs for the DB subnet group"
  type        = list(string)
}

variable "backup_retention_period" {
  description = "RDS automated backup retention in days (INF-21). Default 7 (was 1)."
  type        = number
  default     = 7
}

variable "multi_az" {
  description = "Run the RDS instance Multi-AZ (INF-21). Default false = single-AZ (cost decision: Multi-AZ roughly doubles instance cost). Set true in tfvars for production-grade availability."
  type        = bool
  default     = false
}

variable "performance_insights_enabled" {
  description = "Enable RDS Performance Insights (INF-21)"
  type        = bool
  default     = true
}

variable "monitoring_interval" {
  description = "Enhanced Monitoring interval in seconds (INF-21): 0, 1, 5, 10, 15, 30 or 60. >0 requires the module-managed enhanced-monitoring role."
  type        = number
  default     = 60
}

variable "rds_sg_id" {
  description = "Pre-created RDS security group ID from vpc module"
  type        = string
}
