# LAAD IAM Module
# Creates 4 least-privilege IAM roles and the GitHub OIDC identity provider.

# ---------------------------------------------------------------------------
# GitHub OIDC Identity Provider
# ---------------------------------------------------------------------------

data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

# ---------------------------------------------------------------------------
# Role 1: GitHub Actions OIDC Role
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "github_actions_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:AhmedIkram05/laad:ref:refs/heads/main"
      ]
    }
  }
}

resource "aws_iam_role" "github_actions" {
  name               = "${var.project_name}-github-actions-role"
  description        = "IAM role assumed by GitHub Actions OIDC for LAAD CI/CD"
  assume_role_policy = data.aws_iam_policy_document.github_actions_assume.json

  tags = {
    Name        = "${var.project_name}-github-actions-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

# --- GitHub Actions: ECR inline policy ---

data "aws_iam_policy_document" "github_actions_ecr" {
  statement {
    effect = "Allow"
    actions = [
      "ecr:GetAuthorizationToken"
    ]
    resources = ["*"]
  }

  statement {
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage"
    ]
    resources = [
      "arn:aws:ecr:${var.aws_region}:${data.aws_caller_identity.current.account_id}:repository/${var.project_name}-app"
    ]
  }
}

resource "aws_iam_role_policy" "github_actions_ecr" {
  name   = "${var.project_name}-github-ecr"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_ecr.json
}

# --- GitHub Actions: ECS inline policy ---

data "aws_iam_policy_document" "github_actions_ecs" {
  statement {
    effect = "Allow"
    actions = [
      "ecs:UpdateService",
      "ecs:DescribeServices",
      "ecs:RegisterTaskDefinition",
      "ecs:RunTask",
      "ecs:DescribeTaskDefinition",
      "ecs:DescribeTasks",
      "ecs:ListTaskDefinitions"
    ]
    resources = [
      "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:service/${var.project_name}-*",
      "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:cluster/${var.project_name}-*",
      "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:task-definition/${var.project_name}-*",
      "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:task-definition/${var.project_name}-*:*",
      "arn:aws:ecs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:task/*",
    ]
  }

  # iam:PassRole is required by aws ecs run-task (schema init) to pass the
  # ECS execution and task roles to the new task.
  statement {
    effect  = "Allow"
    actions = ["iam:PassRole"]
    resources = [
      "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-ecs-*"
    ]
  }
}

resource "aws_iam_role_policy" "github_actions_ecs" {
  name   = "${var.project_name}-github-ecs"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_ecs.json
}

# --- GitHub Actions: S3 inline policy (frontend bucket) ---

data "aws_iam_policy_document" "github_actions_s3" {
  statement {
    effect = "Allow"
    actions = [
      "s3:PutObject",
      "s3:GetObject",
      "s3:DeleteObject"
    ]
    resources = [
      "arn:aws:s3:::${var.project_name}-frontend-${data.aws_caller_identity.current.account_id}",
      "arn:aws:s3:::${var.project_name}-frontend-${data.aws_caller_identity.current.account_id}/*"
    ]
  }

  statement {
    effect = "Allow"
    actions = [
      "s3:ListBucket"
    ]
    resources = [
      "arn:aws:s3:::${var.project_name}-frontend-${data.aws_caller_identity.current.account_id}"
    ]
  }
}

resource "aws_iam_role_policy" "github_actions_s3" {
  name   = "${var.project_name}-github-s3"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_s3.json
}

# --- GitHub Actions: CloudFront inline policy ---

# checkov:skip=CKV_AWS_111:IAM policy document uses resources = ["*"] intentionally for CloudFront operations
# checkov:skip=CKV_AWS_356:IAM policy document does not use wildcard actions but wildcard resource is acceptable for CloudFront
data "aws_iam_policy_document" "github_actions_cloudfront" {
  statement {
    effect = "Allow"
    actions = [
      "cloudfront:CreateInvalidation",
      "cloudfront:GetDistribution",
      "cloudfront:ListDistributions"
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_actions_cloudfront" {
  name   = "${var.project_name}-github-cloudfront"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_cloudfront.json
}

# --- GitHub Actions: Terraform read-only (state refresh) ---
# Broad read-only access so Terraform can refresh state for all managed resources.

# checkov:skip=CKV_AWS_108:IAM policy document should not use wildcard in action list — intentional for Terraform read access
# checkov:skip=CKV_AWS_109:IAM policy document should not use wildcard in resource — intentional across managed services
# checkov:skip=CKV_AWS_111:IAM policy document uses resources = ["*"] intentionally for Terraform state refresh
# checkov:skip=CKV_AWS_356:IAM policy uses wildcard resources — required for Terraform to manage all resources in the stack
data "aws_iam_policy_document" "github_actions_terraform_readonly" {
  statement {
    effect = "Allow"
    actions = [
      # EC2 — wildcard: Terraform reads many instance/bucket/network attributes
      "ec2:Describe*",
      # NOTE (INF-02): no EC2 write actions here. Stop/Start/ModifyInstanceAttribute
      # (needed by apply to rewrite Kafka user_data) live in
      # github_actions_deploy_ec2 on the separate deploy role below.
      # ECR
      "ecr:BatchGetImage",
      "ecr:DescribeRepositories",
      "ecr:GetLifecyclePolicy",
      "ecr:ListImages",
      "ecr:ListTagsForResource",
      # ECS
      "ecs:DescribeClusters",
      "ecs:DescribeTaskDefinition",
      "ecs:DescribeTasks",
      "ecs:ListClusters",
      "ecs:ListServices",
      "ecs:ListTaskDefinitions",
      # CloudWatch Logs — wildcard: Terraform reads metric filters, streams, etc.
      "logs:Describe*",
      "logs:List*",
      # S3 — wildcard: Terraform reads many bucket attributes
      # Note: GetAccelerateConfiguration, GetEncryptionConfiguration,
      # GetLifecycleConfiguration, and GetReplicationConfiguration do NOT
      # use the GetBucket prefix, so add them separately.
      "s3:GetAccelerateConfiguration",
      "s3:GetBucket*",
      "s3:GetEncryptionConfiguration",
      "s3:GetLifecycleConfiguration",
      "s3:GetReplicationConfiguration",
      "s3:ListAllMyBuckets",
      # CloudFront
      "cloudfront:DescribeFunction",
      "cloudfront:GetDistribution",
      "cloudfront:GetFunction",
      "cloudfront:GetDistributionConfig",
      "cloudfront:GetOriginAccessControl",
      "cloudfront:ListDistributions",
      "cloudfront:ListOriginAccessControls",
      "cloudfront:ListTagsForResource",
      # IAM
      "iam:GetOpenIDConnectProvider",
      "iam:GetRole",
      "iam:GetRolePolicy",
      "iam:ListAttachedRolePolicies",
      "iam:ListOpenIDConnectProviders",
      "iam:ListRolePolicies",
      # Deliberately no iam:PutRolePolicy: CI must never be able to grant
      # itself new permissions. Changes to this role's own policies are a
      # manual/bootstrap operation.
      # Service Discovery — wildcard: Terraform reads namespace/service properties
      "servicediscovery:Get*",
      "servicediscovery:List*",
      # SageMaker — wildcard: Terraform reads endpoint/model/config properties
      "sagemaker:Describe*",
      "sagemaker:List*",
      # SNS
      "sns:GetTopicAttributes",
      "sns:ListSubscriptionsByTopic",
      "sns:ListTagsForResource",
      "sns:ListTopics",
      # Secrets Manager — metadata only. Terraform never reads secret
      # values, and GetSecretValue here would let any main-branch workflow
      # exfiltrate every application credential.
      "secretsmanager:DescribeSecret",
      "secretsmanager:GetResourcePolicy",
      "secretsmanager:ListSecrets",
      # RDS
      "rds:DescribeDBInstances",
      "rds:DescribeDBParameterGroups",
      "rds:DescribeDBParameters",
      "rds:DescribeDBSubnetGroups",
      "rds:ListTagsForResource",
      # ELB (ALB) — wildcard: Terraform reads listener attributes, target groups, etc.
      "elasticloadbalancing:Describe*",
      # CloudWatch — wildcard not safe here; add specific dashboard read
      "cloudwatch:DescribeAlarms",
      "cloudwatch:GetDashboard",
      "cloudwatch:GetMetricData",
      "cloudwatch:ListTagsForResource",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_actions_terraform_readonly" {
  name   = "${var.project_name}-github-terraform-readonly"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_terraform_readonly.json
}

# ---------------------------------------------------------------------------
# Role 2: ECS Task Execution Role
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "ecs_execution_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_execution" {
  name               = "${var.project_name}-ecs-execution-role"
  description        = "ECS task execution role for LAAD services"
  assume_role_policy = data.aws_iam_policy_document.ecs_execution_assume.json

  tags = {
    Name        = "${var.project_name}-ecs-execution-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

# Attach the AWS managed ECS task execution policy
resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Custom inline policy for Secrets Manager read on laad/* secrets
data "aws_iam_policy_document" "ecs_execution_secrets" {
  statement {
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret"
    ]
    resources = [
      "arn:aws:secretsmanager:${var.aws_region}:${data.aws_caller_identity.current.account_id}:secret:${var.project_name}/*"
    ]
  }
}

resource "aws_iam_role_policy" "ecs_execution_secrets" {
  name   = "${var.project_name}-ecs-execution-secrets"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.ecs_execution_secrets.json
}

# ---------------------------------------------------------------------------
# Role 3: ECS Task Role
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_task" {
  name               = "${var.project_name}-ecs-task-role"
  description        = "ECS task role for LAAD services running in ECS"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json

  tags = {
    Name        = "${var.project_name}-ecs-task-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

# --- ECS Task: SageMaker inference inline policy ---

data "aws_iam_policy_document" "ecs_task_sagemaker" {
  statement {
    effect = "Allow"
    actions = [
      "sagemaker:InvokeEndpoint"
    ]
    resources = [
      "arn:aws:sagemaker:${var.aws_region}:${data.aws_caller_identity.current.account_id}:endpoint/${var.project_name}-*"
    ]
  }
}

resource "aws_iam_role_policy" "ecs_task_sagemaker" {
  name   = "${var.project_name}-ecs-task-sagemaker"
  role   = aws_iam_role.ecs_task.id
  policy = data.aws_iam_policy_document.ecs_task_sagemaker.json
}

# --- ECS Task: S3 GetObject on MLflow artifacts bucket ---

data "aws_iam_policy_document" "ecs_task_s3" {
  statement {
    effect = "Allow"
    actions = [
      "s3:GetObject"
    ]
    resources = [
      "arn:aws:s3:::${var.project_name}-mlflow-artifacts",
      "arn:aws:s3:::${var.project_name}-mlflow-artifacts/*"
    ]
  }
}

resource "aws_iam_role_policy" "ecs_task_s3" {
  name   = "${var.project_name}-ecs-task-s3"
  role   = aws_iam_role.ecs_task.id
  policy = data.aws_iam_policy_document.ecs_task_s3.json
}

# --- ECS Task: CloudWatch logs inline policy ---

data "aws_iam_policy_document" "ecs_task_logs" {
  statement {
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents"
    ]
    resources = [
      "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/ecs/${var.project_name}-*"
    ]
  }
}

resource "aws_iam_role_policy" "ecs_task_logs" {
  name   = "${var.project_name}-ecs-task-logs"
  role   = aws_iam_role.ecs_task.id
  policy = data.aws_iam_policy_document.ecs_task_logs.json
}

# ---------------------------------------------------------------------------
# Role 4: SageMaker Execution Role
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "sagemaker_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sagemaker_execution" {
  name               = "${var.project_name}-sagemaker-execution-role"
  description        = "SageMaker execution role for LAAD model endpoints"
  assume_role_policy = data.aws_iam_policy_document.sagemaker_assume.json

  tags = {
    Name        = "${var.project_name}-sagemaker-execution-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

# --- SageMaker: Endpoint management inline policy ---

data "aws_iam_policy_document" "sagemaker_endpoints" {
  statement {
    effect = "Allow"
    actions = [
      "sagemaker:CreateEndpoint",
      "sagemaker:CreateEndpointConfig",
      "sagemaker:DescribeEndpoint",
      "sagemaker:InvokeEndpoint"
    ]
    resources = [
      "arn:aws:sagemaker:${var.aws_region}:${data.aws_caller_identity.current.account_id}:endpoint-config/${var.project_name}-*",
      "arn:aws:sagemaker:${var.aws_region}:${data.aws_caller_identity.current.account_id}:endpoint/${var.project_name}-*"
    ]
  }
}

resource "aws_iam_role_policy" "sagemaker_endpoints" {
  name   = "${var.project_name}-sagemaker-endpoints"
  role   = aws_iam_role.sagemaker_execution.id
  policy = data.aws_iam_policy_document.sagemaker_endpoints.json
}

# --- SageMaker: S3 GetObject on MLflow models path ---

data "aws_iam_policy_document" "sagemaker_s3" {
  statement {
    effect = "Allow"
    actions = [
      "s3:GetObject"
    ]
    resources = [
      "arn:aws:s3:::${var.project_name}-mlflow-artifacts/sagemaker-models/*"
    ]
  }
}

resource "aws_iam_role_policy" "sagemaker_s3" {
  name   = "${var.project_name}-sagemaker-s3"
  role   = aws_iam_role.sagemaker_execution.id
  policy = data.aws_iam_policy_document.sagemaker_s3.json
}

# --- SageMaker: CloudWatch Logs ---

data "aws_iam_policy_document" "sagemaker_logs" {
  statement {
    effect = "Allow"
    actions = [
      "logs:CreateLogGroup",
      "logs:CreateLogStream",
      "logs:PutLogEvents"
    ]
    resources = [
      "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/sagemaker/*"
    ]
  }
}

resource "aws_iam_role_policy" "sagemaker_logs" {
  name   = "${var.project_name}-sagemaker-logs"
  role   = aws_iam_role.sagemaker_execution.id
  policy = data.aws_iam_policy_document.sagemaker_logs.json
}

# --- GitHub Actions: Terraform State (S3 + DynamoDB) inline policy ---

data "aws_iam_policy_document" "github_actions_tfstate" {
  statement {
    effect = "Allow"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject"
    ]
    resources = [
      "arn:aws:s3:::laad-terraform-state-ahmedikram",
      "arn:aws:s3:::laad-terraform-state-ahmedikram/*"
    ]
  }

  statement {
    effect = "Allow"
    actions = [
      "s3:ListBucket"
    ]
    resources = [
      "arn:aws:s3:::laad-terraform-state-ahmedikram"
    ]
  }

  statement {
    effect = "Allow"
    actions = [
      "dynamodb:GetItem",
      "dynamodb:PutItem",
      "dynamodb:DeleteItem",
      "dynamodb:Query",
      "dynamodb:Scan",
      "dynamodb:UpdateItem"
    ]
    resources = [
      "arn:aws:dynamodb:${var.aws_region}:${data.aws_caller_identity.current.account_id}:table/laad-terraform-lock"
    ]
  }
}

resource "aws_iam_role_policy" "github_actions_tfstate" {
  name   = "${var.project_name}-github-tfstate"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_tfstate.json
}

# The plan (read-only) role also needs state read + lock access to run
# `terraform plan`; it gets the same tfstate doc, nothing writable beyond
# the lock/state objects themselves.
resource "aws_iam_role_policy" "github_actions_tfstate_readonly" {
  name   = "${var.project_name}-github-tfstate-plan"
  role   = aws_iam_role.github_actions.id
  policy = data.aws_iam_policy_document.github_actions_tfstate.json
}

# ---------------------------------------------------------------------------
# Role 1b: GitHub Actions deploy (apply) subclass. Split from the plan role
# (INF-02) so PR/plan credentials can never mutate infrastructure: this
# role carries every write policy the old single role had, plus EC2
# instance lifecycle for user_data updates. The apply job assumes it via
# the AWS_DEPLOY_ROLE_ARN secret; the plan job keeps AWS_ROLE_ARN.
# ---------------------------------------------------------------------------

resource "aws_iam_role" "github_actions_deploy" {
  name               = "${var.project_name}-github-actions-deploy-role"
  description        = "IAM role assumed by the Terraform apply job only (INF-02 split from the read-only plan role)"
  assume_role_policy = data.aws_iam_policy_document.github_actions_assume.json

  tags = {
    Name        = "${var.project_name}-github-actions-deploy-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

data "aws_iam_policy_document" "github_actions_deploy_ec2" {
  statement {
    effect = "Allow"
    actions = [
      # Required by apply to update user_data on existing EC2 instances
      # (e.g. Kafka): stop, modify instance attribute, start.
      "ec2:ModifyInstanceAttribute",
      "ec2:StartInstances",
      "ec2:StopInstances",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_actions_deploy_ec2" {
  name   = "${var.project_name}-github-deploy-ec2"
  role   = aws_iam_role.github_actions_deploy.id
  policy = data.aws_iam_policy_document.github_actions_deploy_ec2.json
}

# ---------------------------------------------------------------------------
# Data source: current AWS account ID
# ---------------------------------------------------------------------------

data "aws_caller_identity" "current" {}
