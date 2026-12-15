# ECS Module Outputs

output "ecs_cluster_name" {
  description = "Name of the ECS cluster"
  value       = aws_ecs_cluster.main.name
}

output "ecs_cluster_id" {
  description = "ID of the ECS cluster"
  value       = aws_ecs_cluster.main.id
}

output "alb_arn" {
  description = "ARN of the Application Load Balancer"
  value       = aws_lb.main.arn
}

output "alb_dns_name" {
  description = "DNS name of the Application Load Balancer"
  value       = aws_lb.main.dns_name
}

output "alb_zone_id" {
  description = "Route 53 zone ID of the Application Load Balancer"
  value       = aws_lb.main.zone_id
}

output "target_group_arn" {
  description = "ARN of the API target group"
  value       = aws_lb_target_group.api.arn
}

output "alb_log_bucket_name" {
  description = "S3 bucket receiving ALB access logs (INF-07)"
  value       = local.alb_log_bucket_name
}

output "api_desired_count" {
  description = "Desired count of the api service (INF-17, asserted in ecs_test)"
  value       = aws_ecs_service.api.desired_count
}

output "api_autoscaling_min_capacity" {
  description = "Min capacity of the api autoscaling target (INF-17)"
  value       = aws_appautoscaling_target.api.min_capacity
}

output "consumer_autoscaling_max_capacity" {
  description = "Max capacity of the consumer autoscaling target (INF-17)"
  value       = aws_appautoscaling_target.consumer.max_capacity
}

output "api_container_definitions" {
  description = "Container definitions JSON of the api task (asserted in ecs_test)"
  value       = aws_ecs_task_definition.api.container_definitions
}
