# Kafka Module Outputs

output "kafka_private_ip" {
  description = "Private IP address of the Kafka EC2 instance"
  value       = aws_instance.kafka.private_ip
}

output "kafka_instance_id" {
  description = "ID of the Kafka EC2 instance"
  value       = aws_instance.kafka.id
}

output "kafka_security_protocol" {
  description = "Broker client-listener security protocol (INF-06): SASL_SSL when kafka_sasl_ssl_enabled, else PLAINTEXT"
  value       = var.kafka_sasl_ssl_enabled ? "SASL_SSL" : "PLAINTEXT"
}

output "kafka_sg_id" {
  description = "ID of the Kafka security group (passed through from input)"
  value       = var.kafka_sg_id
}
