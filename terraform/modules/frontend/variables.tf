# Frontend Module Variables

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

variable "create_cloudfront_waf" {
  description = "Create and attach a CloudFront-scoped WAFv2 web ACL with the AWS managed Common rule set (INF-34). Default false: WAF costs ~$5/mo plus per-request fees — set true in tfvars to enable."
  type        = bool
  default     = false
}

variable "cloudfront_log_retention_days" {
  description = "Days to keep CloudFront access logs before lifecycle expiration (INF-34)"
  type        = number
  default     = 90
}

variable "alb_dns_name" {
  description = "DNS name of the ALB for proxying API requests"
  type        = string
}
