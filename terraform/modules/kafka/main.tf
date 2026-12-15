# LAAD Kafka EC2 Module
# Provisions a single EC2 instance running Apache Kafka in KRaft mode
# (no Zookeeper). Uses a static Elastic IP for stable addressing.
# The kafka_sg security group is created by the VPC module and passed in
# as var.kafka_sg_id - only security group rules are managed here.

# ---------------------------------------------------------------------------
# Data sources
# ---------------------------------------------------------------------------

data "aws_ami" "amazon_linux_2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-arm64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}

# ---------------------------------------------------------------------------
# IAM role — instance profile so user-data fetches S3 artifacts without
# pre-signed URLs (long-lived key IDs must never be embedded in user-data)
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "kafka_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "kafka" {
  name               = "${var.project_name}-kafka-instance-role"
  description        = "EC2 instance role for the Kafka broker (S3 artifact fetch)"
  assume_role_policy = data.aws_iam_policy_document.kafka_assume.json

  tags = {
    Name        = "${var.project_name}-kafka-instance-role"
    Environment = var.environment
    Project     = var.project_name
  }
}

data "aws_iam_policy_document" "kafka_s3" {
  statement {
    effect = "Allow"
    actions = [
      "s3:GetObject"
    ]
    resources = [
      "arn:aws:s3:::${var.project_name}-mlflow-artifacts/kafka/*"
    ]
  }
}

resource "aws_iam_role_policy" "kafka_s3" {
  name   = "${var.project_name}-kafka-s3"
  role   = aws_iam_role.kafka.id
  policy = data.aws_iam_policy_document.kafka_s3.json
}

# INF-06: broker may fetch its TLS/SASL secret at boot when SASL_SSL is on.
resource "aws_iam_role_policy" "kafka_tls_secret" {
  count = var.kafka_sasl_ssl_enabled && var.kafka_tls_secret_arn != "" ? 1 : 0

  name = "${var.project_name}-kafka-tls-secret"
  role = aws_iam_role.kafka.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [var.kafka_tls_secret_arn]
    }]
  })
}

resource "aws_iam_instance_profile" "kafka" {
  name = "${var.project_name}-kafka-instance-profile"
  role = aws_iam_role.kafka.name
}

# ---------------------------------------------------------------------------
# EC2 Kafka Instance (KRaft mode - no Zookeeper)
# ---------------------------------------------------------------------------

# checkov:skip=CKV2_AWS_41:EC2 instance does not require IMDSv2 for dev single-instance Kafka
# checkov:skip=CKV_AWS_126:EC2 detailed monitoring not required for dev Kafka instance
# checkov:skip=CKV_AWS_135:EC2 EBS encryption not enforced for dev ephemeral Kafka storage
resource "aws_instance" "kafka" {
  ami                    = data.aws_ami.amazon_linux_2023.id
  instance_type          = "t4g.small"
  subnet_id              = var.private_subnet_id
  vpc_security_group_ids = [var.kafka_sg_id]
  iam_instance_profile   = aws_iam_instance_profile.kafka.name
  key_name               = null

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  # Placeholders __KAFKA_SASL_SSL_ENABLED__ / __KAFKA_TLS_SECRET_ID__ in the
  # shell script are substituted here (templatefile would clash with bash ${}).
  user_data = replace(
    replace(file("${path.module}/user-data.sh"), "__KAFKA_TLS_SECRET_ID__", var.kafka_tls_secret_arn),
    "__KAFKA_SASL_SSL_ENABLED__", var.kafka_sasl_ssl_enabled ? "true" : "false",
  )

  tags = {
    Name        = "laad-kafka"
    Environment = var.environment
    Project     = var.project_name
  }
}
