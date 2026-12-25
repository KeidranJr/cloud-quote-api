# cloud-quote-api infrastructure.
#
# STATUS: written and reviewed locally, NOT deployed. Nothing in this file
# has been applied to an AWS account. See README.md for the deploy steps.

locals {
  name_prefix = "${var.project_name}-${var.environment}"

  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# ---------------------------------------------------------------------------
# DynamoDB: one table, on-demand billing, point-in-time recovery.
# ---------------------------------------------------------------------------

resource "aws_dynamodb_table" "quotes" {
  name         = "${local.name_prefix}-quotes"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# Lambda package: only the src/ package, zipped by Terraform at plan time.
# Handler imports use the src package (e.g. "src.handler"), so the zip keeps
# the src/ prefix.
# ---------------------------------------------------------------------------

data "archive_file" "lambda" {
  type        = "zip"
  output_path = "${path.module}/build/lambda.zip"

  source {
    content  = file("${path.module}/../src/__init__.py")
    filename = "src/__init__.py"
  }

  source {
    content  = file("${path.module}/../src/handler.py")
    filename = "src/handler.py"
  }

  source {
    content  = file("${path.module}/../src/validation.py")
    filename = "src/validation.py"
  }

  source {
    content  = file("${path.module}/../src/repository.py")
    filename = "src/repository.py"
  }
}

# ---------------------------------------------------------------------------
# IAM: least privilege. The function can write its own logs and PutItem /
# GetItem on the one quotes table. Nothing else.
# ---------------------------------------------------------------------------

data "aws_iam_policy_document" "lambda_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "${local.name_prefix}-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
  tags               = local.common_tags
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid    = "WriteOwnLogs"
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    # The log group itself is created by Terraform below, so the function
    # does not need logs:CreateLogGroup.
    resources = ["${aws_cloudwatch_log_group.lambda.arn}:*"]
  }

  statement {
    sid    = "QuoteTableAccess"
    effect = "Allow"
    actions = [
      "dynamodb:PutItem",
      "dynamodb:GetItem",
    ]
    resources = [aws_dynamodb_table.quotes.arn]
  }
}

resource "aws_iam_role_policy" "lambda" {
  name   = "${local.name_prefix}-lambda"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

# ---------------------------------------------------------------------------
# CloudWatch: log group with retention, plus an error alarm.
# ---------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.name_prefix}"
  retention_in_days = var.log_retention_days
  tags              = local.common_tags
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  alarm_name          = "${local.name_prefix}-lambda-errors"
  alarm_description   = "Fires when the quote API Lambda reports any error in a 5 minute window. Add an SNS topic action to receive notifications."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  dimensions = {
    FunctionName = aws_lambda_function.this.function_name
  }

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# Lambda function.
# ---------------------------------------------------------------------------

resource "aws_lambda_function" "this" {
  function_name = local.name_prefix
  role          = aws_iam_role.lambda.arn
  handler       = "src.handler.lambda_handler"
  runtime       = "python3.12"
  memory_size   = var.lambda_memory_size
  timeout       = var.lambda_timeout

  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256

  environment {
    variables = {
      REPOSITORY_BACKEND = "dynamodb"
      TABLE_NAME         = aws_dynamodb_table.quotes.name
      LOG_LEVEL          = "INFO"
    }
  }

  # Create the log group (with retention) before the function so Lambda
  # does not create one with indefinite retention.
  depends_on = [aws_cloudwatch_log_group.lambda]

  tags = local.common_tags
}

# ---------------------------------------------------------------------------
# API Gateway HTTP API (payload format 2.0) with two routes.
# ---------------------------------------------------------------------------

resource "aws_apigatewayv2_api" "this" {
  name          = local.name_prefix
  protocol_type = "HTTP"
  description   = "Quote request API: POST /quotes and GET /quotes/{id}."

  cors_configuration {
    allow_origins = var.cors_allowed_origins
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["content-type"]
    max_age       = 300
  }

  tags = local.common_tags
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.this.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.this.invoke_arn
  integration_method     = "POST"
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "create_quote" {
  api_id    = aws_apigatewayv2_api.this.id
  route_key = "POST /quotes"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_route" "get_quote" {
  api_id    = aws_apigatewayv2_api.this.id
  route_key = "GET /quotes/{id}"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.this.id
  name        = "$default"
  auto_deploy = true

  # Basic throttling so a public form endpoint cannot be hammered.
  default_route_settings {
    throttling_burst_limit = 20
    throttling_rate_limit  = 10
  }

  tags = local.common_tags
}

resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.this.execution_arn}/*/*"
}
