# The service in ECS on Fargate, with its log, its rights, more copies under load, an alarm and a limit for costs. It takes the network, the target group of your
# load balancer and the image that buildspec.yml makes as given. terraform init, then terraform plan, and a person reads the plan before apply.
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = ">= 5.60" }
  }
}

variable "name" { default = "company-papers" }
variable "image" { description = "The image with its digest, so that the same thing runs tomorrow" }
variable "subnets" { type = list(string) }
variable "security_groups" { type = list(string) }
variable "target_group" { description = "ARN of the target group, of the kind ip, that asks /health" }
variable "model" { description = "ARN of the one Bedrock model or inference profile that it may ask" }
variable "secret" { description = "ARN of a secret with TOKEN for programs and PERSON_TOKEN for people, and the two differ" }
variable "alarm_topic" { description = "ARN of the SNS topic that reaches whoever is on duty" }
variable "email" { description = "Who hears that the money of this month runs out" }
variable "dollars" { default = 200 }

data "aws_region" "here" {}

resource "aws_cloudwatch_log_group" "log" {
  name              = "/ecs/${var.name}"
  retention_in_days = 30
}

data "aws_iam_policy_document" "ecs" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

# One role starts the container, and another one is what the service itself may do. Neither has a star.
resource "aws_iam_role" "start" {
  name               = "${var.name}-start"
  assume_role_policy = data.aws_iam_policy_document.ecs.json
}
resource "aws_iam_role_policy_attachment" "start" {
  role       = aws_iam_role.start.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}
resource "aws_iam_role_policy" "secret" {
  role   = aws_iam_role.start.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = "secretsmanager:GetSecretValue", Resource = var.secret }] })
}
resource "aws_iam_role" "work" {
  name               = "${var.name}-work"
  assume_role_policy = data.aws_iam_policy_document.ecs.json
}
resource "aws_iam_role_policy" "model" {
  role   = aws_iam_role.work.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{ Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], Resource = var.model }] })
}

resource "aws_ecs_cluster" "all" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
}

resource "aws_ecs_task_definition" "service" {
  family                   = var.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.start.arn
  task_role_arn            = aws_iam_role.work.arn
  container_definitions = jsonencode([{
    name         = var.name
    image        = var.image
    essential    = true
    portMappings = [{ containerPort = 8080 }]
    secrets      = [for name in ["TOKEN", "PERSON_TOKEN"] : { name = name, valueFrom = "${var.secret}:${name}::" }]
    logConfiguration = {
      logDriver = "awslogs"
      options   = { awslogs-group = aws_cloudwatch_log_group.log.name, awslogs-region = data.aws_region.here.name, awslogs-stream-prefix = "service" }
    }
  }])
}

resource "aws_ecs_service" "service" {
  name            = var.name
  cluster         = aws_ecs_cluster.all.id
  task_definition = aws_ecs_task_definition.service.arn
  desired_count   = 2
  launch_type     = "FARGATE"
  deployment_circuit_breaker { # A release that doesn't come up goes back by itself.
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets         = var.subnets
    security_groups = var.security_groups
  }
  load_balancer {
    target_group_arn = var.target_group
    container_name   = var.name
    container_port   = 8080
  }
  lifecycle { ignore_changes = [desired_count, task_definition] } # The load sets the one, and the pipeline the other.
}

resource "aws_appautoscaling_target" "copies" {
  service_namespace  = "ecs"
  resource_id        = "service/${aws_ecs_cluster.all.name}/${aws_ecs_service.service.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  min_capacity       = 2
  max_capacity       = 6
}
resource "aws_appautoscaling_policy" "load" {
  name               = "${var.name}-load"
  policy_type        = "TargetTrackingScaling"
  service_namespace  = aws_appautoscaling_target.copies.service_namespace
  resource_id        = aws_appautoscaling_target.copies.resource_id
  scalable_dimension = aws_appautoscaling_target.copies.scalable_dimension
  target_tracking_scaling_policy_configuration {
    target_value = 60
    predefined_metric_specification { predefined_metric_type = "ECSServiceAverageCPUUtilization" }
  }
}

resource "aws_cloudwatch_metric_alarm" "failed" { # The numbers come from trace.py.
  alarm_name          = "${var.name}-failed"
  namespace           = "Agents"
  metric_name         = "Failed"
  dimensions          = { Agent = var.name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alarm_topic]
}

resource "aws_budgets_budget" "month" {
  name         = var.name
  budget_type  = "COST"
  limit_amount = tostring(var.dollars)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.email]
  }
}
