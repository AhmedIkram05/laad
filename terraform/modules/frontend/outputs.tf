# Frontend Module Outputs

output "s3_bucket_name" {
  description = "Name of the S3 bucket hosting the frontend"
  value       = aws_s3_bucket.frontend.id
}

output "s3_bucket_arn" {
  description = "ARN of the S3 bucket hosting the frontend"
  value       = aws_s3_bucket.frontend.arn
}

output "cloudfront_distribution_id" {
  description = "ID of the CloudFront distribution"
  value       = aws_cloudfront_distribution.main.id
}

output "cloudfront_domain_name" {
  description = "Domain name of the CloudFront distribution"
  value       = aws_cloudfront_distribution.main.domain_name
}

output "cloudfront_log_bucket_name" {
  description = "S3 bucket receiving CloudFront access logs (INF-34)"
  value       = aws_s3_bucket.cloudfront_logs.id
}

output "cloudfront_waf_enabled" {
  description = "Whether the optional CloudFront WAF is created (INF-34)"
  value       = var.create_cloudfront_waf
}

output "cloudfront_distribution_arn" {
  description = "ARN of the CloudFront distribution"
  value       = aws_cloudfront_distribution.main.arn
}
