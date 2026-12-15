# LAAD Frontend Infrastructure
# S3 bucket for static hosting + CloudFront distribution with OAC

data "aws_caller_identity" "current" {}

locals {
  cloudfront_cache_policy_caching_disabled_id    = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
  cloudfront_cache_policy_caching_optimized_id   = "658327ea-f89d-4fab-a63d-7e88639e58f6"
  cloudfront_origin_request_policy_all_viewer_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
}

# S3 bucket for frontend static files
# checkov:skip=CKV2_AWS_61:S3 bucket logging not required for dev/test static hosting
# checkov:skip=CKV2_AWS_62:S3 bucket does not require event notifications for static hosting
# checkov:skip=CKV_AWS_144:S3 cross-region replication not needed for frontend bucket
# checkov:skip=CKV_AWS_145:S3 bucket KMS encryption not required behind CloudFront OAC
# checkov:skip=CKV_AWS_18:S3 access logging not required for frontend bucket
resource "aws_s3_bucket" "frontend" {
  bucket        = "${var.project_name}-frontend-${data.aws_caller_identity.current.account_id}"
  force_destroy = false

  tags = {
    Name        = "laad-frontend"
    Environment = var.environment
    Project     = var.project_name
  }
}

# Enable versioning for rollback capability
resource "aws_s3_bucket_versioning" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Block all public access — CloudFront OAC is the only way in
resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Origin Access Control for CloudFront -> S3
resource "aws_cloudfront_origin_access_control" "main" {
  name                              = "laad-cloudfront-oac"
  description                       = "OAC for LAAD frontend S3 bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "api_path_rewrite" {
  name    = "${var.project_name}-${var.environment}-api-path-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite frontend API paths to backend route prefixes"
  publish = true
  code    = <<-EOT
function handler(event) {
  var request = event.request;
  var uri = request.uri;

  if (hasPathPrefix(uri, '/api/insights')) {
    request.uri = '/api/analytics' + uri.substring('/api/insights'.length);
  } else if (hasPathPrefix(uri, '/api/rag') || hasPathPrefix(uri, '/api/analytics')) {
    request.uri = uri;
  } else if (uri === '/api') {
    request.uri = '/';
  } else if (uri.indexOf('/api/') === 0) {
    request.uri = uri.substring(4);
  }

  return request;
}

function hasPathPrefix(uri, prefix) {
  return uri === prefix || uri.indexOf(prefix + '/') === 0;
}
EOT
}

resource "aws_cloudfront_function" "spa_path_rewrite" {
  name    = "${var.project_name}-${var.environment}-spa-path-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Serve React SPA routes from index.html"
  publish = true
  code    = <<-EOT
function handler(event) {
  var request = event.request;
  var uri = request.uri;
  var lastSegment = uri.substring(uri.lastIndexOf('/') + 1);

  if (uri === '/' || uri.slice(-1) === '/' || lastSegment.indexOf('.') === -1) {
    request.uri = '/index.html';
  }

  return request;
}
EOT
}

# Dedicated CloudFront access-log bucket (INF-34)
# checkov:skip=CKV_AWS_18:S3 access logging for the log bucket itself is not required (it is the log sink)
# checkov:skip=CKV_AWS_144:Cross-region replication not needed for access logs
# checkov:skip=CKV_AWS_145:S3 bucket KMS encryption not required for access logs
# checkov:skip=CKV2_AWS_61:S3 bucket does not require event notifications for access logs
# checkov:skip=CKV2_AWS_62:S3 bucket logging not required for the log sink itself
resource "aws_s3_bucket" "cloudfront_logs" {
  bucket = "${var.project_name}-cloudfront-logs-${data.aws_caller_identity.current.account_id}"
  tags = {
    Name        = "${var.project_name}-cloudfront-logs"
    Environment = var.environment
    Project     = var.project_name
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "cloudfront_logs" {
  bucket = aws_s3_bucket.cloudfront_logs.id
  rule {
    id     = "expire-cloudfront-logs"
    status = "Enabled"
    expiration { days = var.cloudfront_log_retention_days }
    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
}

resource "aws_s3_bucket_versioning" "cloudfront_logs" {
  bucket = aws_s3_bucket.cloudfront_logs.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_public_access_block" "cloudfront_logs" {
  bucket                  = aws_s3_bucket.cloudfront_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Optional CloudFront WAF (INF-34): created only when create_cloudfront_waf.
resource "aws_wafv2_web_acl" "cloudfront" {
  count = var.create_cloudfront_waf ? 1 : 0

  name  = "${var.project_name}-cloudfront-waf"
  scope = "CLOUDFRONT"

  default_action {
    allow {}
  }

  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 0
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesCommonRuleSet"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "AWSManagedRulesCommonRuleSet"
      sampled_requests_enabled   = true
    }
  }

  # Log4Shell / known-bad-inputs managed rules (CKV_AWS_192, CKV2_AWS_76)
  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 10
    override_action {
      none {}
    }
    statement {
      managed_rule_group_statement {
        vendor_name = "AWS"
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "AWSManagedRulesKnownBadInputsRuleSet"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.project_name}-cloudfront-waf"
    sampled_requests_enabled   = true
  }

  tags = {
    Name        = "${var.project_name}-cloudfront-waf"
    Environment = var.environment
    Project     = var.project_name
  }
}

# WAF logging to CloudWatch (CKV2_AWS_31), only when the WAF is created.
resource "aws_cloudwatch_log_group" "waf" {
  count             = var.create_cloudfront_waf ? 1 : 0
  name              = "/waf/${var.project_name}-cloudfront"
  retention_in_days = 90
}

resource "aws_wafv2_web_acl_logging_configuration" "cloudfront" {
  count = var.create_cloudfront_waf ? 1 : 0

  resource_arn            = aws_wafv2_web_acl.cloudfront[0].arn
  log_destination_configs = [aws_cloudwatch_log_group.waf[0].arn]
}

# CloudFront distribution serving the frontend
# checkov:skip=CKV2_AWS_32:CloudFront WAF gated off by default (create_cloudfront_waf, INF-34 cost decision)
# checkov:skip=CKV2_AWS_42:CloudFront origin failover not configured for single-origin setup
# checkov:skip=CKV2_AWS_47:CloudFront response headers policy not enforced for dev
# checkov:skip=CKV_AWS_310:CloudFront geo restriction not required for LAAD dev
# checkov:skip=CKV_AWS_374:CloudFront origin shield disabled for cost reasons
# checkov:skip=CKV_AWS_68:CloudFront WAF gated off by default (create_cloudfront_waf, INF-34 cost decision)
# checkov:skip=CKV_AWS_86:CloudFront custom SSL cert not configured for dev
# checkov:skip=CKV_AWS_174:Cloudfront default certificate in use until a custom domain + ACM cert is provisioned (INF-07 operator step); TLSv1.2_2021 minimum enforced below
resource "aws_cloudfront_distribution" "main" {
  enabled    = true
  web_acl_id = var.create_cloudfront_waf ? aws_wafv2_web_acl.cloudfront[0].arn : null

  logging_config {
    include_cookies = false
    bucket          = aws_s3_bucket.cloudfront_logs.bucket_domain_name
    prefix          = "cloudfront/"
  }
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  comment             = "LAAD frontend distribution"
  default_root_object = "index.html"
  aliases             = []

  origin {
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_id                = "S3Frontend"
    origin_access_control_id = aws_cloudfront_origin_access_control.main.id
  }

  # ALB origin for API requests (auth, admin, insights, health)
  # http-only is deliberate: the ALB has no HTTPS:443 listener because the
  # stack has no ACM cert or custom domain (ACM cannot issue for
  # *.elb.amazonaws.com). Do not switch to https-only until the ALB has an
  # HTTPS listener backed by an ACM certificate.
  origin {
    domain_name = var.alb_dns_name
    origin_id   = "ALB"

    custom_origin_config {
      http_port  = 80
      https_port = 443
      # CloudFront's maximum is 60s; the RAG client aborts at 55s.
      origin_read_timeout    = 60
      origin_protocol_policy = "http-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  # API routes → ALB (no caching, forward all methods)
  ordered_cache_behavior {
    path_pattern     = "/auth/*"
    allowed_methods  = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods   = ["GET", "HEAD"]
    target_origin_id = "ALB"
    compress         = true

    viewer_protocol_policy = "redirect-to-https"

    cache_policy_id          = local.cloudfront_cache_policy_caching_disabled_id
    origin_request_policy_id = local.cloudfront_origin_request_policy_all_viewer_id
  }

  ordered_cache_behavior {
    path_pattern     = "/api/*"
    allowed_methods  = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods   = ["GET", "HEAD"]
    target_origin_id = "ALB"
    compress         = true

    viewer_protocol_policy = "redirect-to-https"

    cache_policy_id          = local.cloudfront_cache_policy_caching_disabled_id
    origin_request_policy_id = local.cloudfront_origin_request_policy_all_viewer_id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.api_path_rewrite.arn
    }
  }

  ordered_cache_behavior {
    path_pattern     = "/health*"
    allowed_methods  = ["GET", "HEAD", "OPTIONS"]
    cached_methods   = ["GET", "HEAD"]
    target_origin_id = "ALB"
    compress         = true

    viewer_protocol_policy = "redirect-to-https"

    cache_policy_id          = local.cloudfront_cache_policy_caching_disabled_id
    origin_request_policy_id = local.cloudfront_origin_request_policy_all_viewer_id
  }

  default_cache_behavior {
    allowed_methods  = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"]
    cached_methods   = ["GET", "HEAD"]
    target_origin_id = "S3Frontend"

    viewer_protocol_policy = "redirect-to-https"
    compress               = true

    cache_policy_id = local.cloudfront_cache_policy_caching_optimized_id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_path_rewrite.arn
    }
  }

  price_class      = "PriceClass_100"
  retain_on_delete = false

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
    minimum_protocol_version       = "TLSv1.2_2021"
  }

  tags = {
    Name        = "laad-frontend"
    Environment = var.environment
    Project     = var.project_name
  }
}

# IAM policy document granting CloudFront OAC access to S3 objects
data "aws_iam_policy_document" "frontend_bucket_policy" {
  statement {
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::${aws_s3_bucket.frontend.id}/*"]

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.main.arn]
    }
  }
}

# CloudFront logging service may write access logs to the log bucket.
resource "aws_s3_bucket_policy" "cloudfront_logs" {
  bucket = aws_s3_bucket.cloudfront_logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "logging.cloudfront.amazonaws.com" }
      Action    = ["s3:PutObject"]
      Resource  = ["${aws_s3_bucket.cloudfront_logs.arn}/*"]
      Condition = {
        ArnLike = {
          "aws:SourceArn" = aws_cloudfront_distribution.main.arn
        }
      }
    }]
  })
}

# Attach the bucket policy
resource "aws_s3_bucket_policy" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  policy = data.aws_iam_policy_document.frontend_bucket_policy.json
}
