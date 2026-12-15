# LAAD Root Terraform Module
# Modules are added per batch — this file is populated incrementally

# Batch 1a: VPC module
module "vpc" {
  source = "./modules/vpc"

  vpc_cidr           = var.vpc_cidr
  environment        = var.environment
  project_name       = var.project_name
  availability_zones = var.availability_zones
  aws_region         = var.aws_region
}

# Batch 1a: IAM module
module "iam" {
  source = "./modules/iam"

  project_name = var.project_name
  environment  = var.environment
  aws_region   = var.aws_region
}

# Batch 1a: ECR module
module "ecr" {
  source = "./modules/ecr"

  project_name = var.project_name
  environment  = var.environment
}

# Batch 1a: Secrets module
module "secrets" {
  source = "./modules/secrets"

  project_name        = var.project_name
  environment         = var.environment
  mlflow_db_host      = var.mlflow_db_host
  mlflow_tracking_uri = var.mlflow_tracking_uri
  openrouter_api_key  = var.openrouter_api_key
  ollama_api_key      = var.ollama_api_key
  cors_origins        = var.cors_origins
}

# Batch 2a: RDS module
module "rds" {
  source = "./modules/rds"

  project_name            = var.project_name
  environment             = var.environment
  vpc_id                  = module.vpc.vpc_id
  private_subnet_ids      = module.vpc.private_subnet_ids
  rds_sg_id               = module.vpc.rds_sg_id
  multi_az                = var.rds_multi_az
  backup_retention_period = var.rds_backup_retention_period
}

# Batch 2a: EC2 Kafka module
module "kafka" {
  source = "./modules/kafka"

  project_name           = var.project_name
  environment            = var.environment
  private_subnet_id      = module.vpc.private_subnet_ids[0]
  kafka_sg_id            = module.vpc.kafka_sg_id
  kafka_sasl_ssl_enabled = var.kafka_sasl_ssl_enabled
  kafka_tls_secret_arn   = var.kafka_tls_secret_arn
}

# Batch 2a: ECS module
module "ecs" {
  source = "./modules/ecs"

  project_name               = var.project_name
  environment                = var.environment
  vpc_id                     = module.vpc.vpc_id
  public_subnet_ids          = module.vpc.public_subnet_ids
  private_subnet_ids         = module.vpc.private_subnet_ids
  alb_sg_id                  = module.vpc.alb_sg_id
  ecs_api_sg_id              = module.vpc.ecs_api_sg_id
  ecs_consumer_sg_id         = module.vpc.ecs_consumer_sg_id
  ecs_generator_sg_id        = module.vpc.ecs_generator_sg_id
  redis_sg_id                = module.vpc.redis_sg_id
  chromadb_sg_id             = module.vpc.chromadb_sg_id
  ecs_execution_role_arn     = module.iam.ecs_execution_role_arn
  ecs_task_role_arn          = module.iam.ecs_task_role_arn
  ecr_repository_url         = module.ecr.repository_url
  kafka_bootstrap_servers    = "${module.kafka.kafka_private_ip}:9092"
  rds_endpoint               = module.rds.rds_endpoint
  rds_port                   = module.rds.rds_port
  rds_db_name                = module.rds.rds_db_name
  db_master_secret_arn       = module.rds.db_master_secret_arn
  alb_certificate_arn        = var.alb_certificate_arn
  jwt_secret_arn             = module.secrets.jwt_secret_arn
  sagemaker_secret_arn       = module.secrets.sagemaker_secret_arn
  mlflow_tracking_secret_arn = module.secrets.mlflow_secret_arn
  rag_ollama_secret_arn      = module.secrets.rag_ollama_secret_arn
  redis_password_secret_arn  = module.secrets.redis_secret_arn
  aws_region                 = var.aws_region
  cors_origins               = var.cors_origins
  allow_open_registration    = var.allow_open_registration
  allowed_hosts              = var.allowed_hosts
  api_image_tag              = var.api_image_tag
  consumer_image_tag         = var.api_image_tag
  generator_image_tag        = var.api_image_tag
  kafka_security_protocol    = module.kafka.kafka_security_protocol
  kafka_sasl_secret_arn      = var.kafka_tls_secret_arn
  kafka_ssl_cafile           = var.kafka_ssl_cafile
  alb_waf_web_acl_arn        = var.alb_waf_web_acl_arn
}

# Batch 2a: Frontend infra module (S3 + CloudFront)
module "frontend" {
  source = "./modules/frontend"

  project_name          = var.project_name
  environment           = var.environment
  alb_dns_name          = module.ecs.alb_dns_name
  create_cloudfront_waf = var.create_cloudfront_waf
}

# Batch 2a: Monitoring module (budget alerts + alarms)
module "monitoring" {
  source = "./modules/monitoring"

  project_name = var.project_name
  environment  = var.environment
  alert_email  = var.alert_email
}

# Batch 3: SageMaker module (gated by sagemaker_enabled — requires model upload first)
module "sagemaker" {
  count  = var.sagemaker_enabled ? 1 : 0
  source = "./modules/sagemaker"

  project_name                 = var.project_name
  environment                  = var.environment
  aws_region                   = var.aws_region
  sagemaker_execution_role_arn = module.iam.sagemaker_execution_role_arn
  sagemaker_enabled            = var.sagemaker_enabled
  model_data_url               = var.sagemaker_model_data_url
}
