terraform {
  required_providers {
    aws = { source = "hashicorp/aws" }
  }
}

variable "project_name" { type = string }
variable "environment" { type = string }
variable "private_subnet_id" { type = string }
variable "kafka_sg_id" { type = string }
variable "kafka_sasl_ssl_enabled" { type = bool }

module "kafka" {
  source = "../../../modules/kafka"

  project_name           = var.project_name
  environment            = var.environment
  private_subnet_id      = var.private_subnet_id
  kafka_sg_id            = var.kafka_sg_id
  kafka_sasl_ssl_enabled = var.kafka_sasl_ssl_enabled
}

output "kafka_private_ip" { value = module.kafka.kafka_private_ip }
output "kafka_instance_id" { value = module.kafka.kafka_instance_id }
output "kafka_sg_id" { value = module.kafka.kafka_sg_id }
output "kafka_security_protocol" { value = module.kafka.kafka_security_protocol }
