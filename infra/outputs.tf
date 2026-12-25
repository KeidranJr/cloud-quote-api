output "api_endpoint" {
  description = "Base URL of the HTTP API (POST /quotes, GET /quotes/{id})."
  value       = aws_apigatewayv2_api.this.api_endpoint
}

output "lambda_function_name" {
  description = "Name of the Lambda function."
  value       = aws_lambda_function.this.function_name
}

output "dynamodb_table_name" {
  description = "Name of the DynamoDB table storing quote requests."
  value       = aws_dynamodb_table.quotes.name
}

output "log_group_name" {
  description = "CloudWatch log group for the Lambda function."
  value       = aws_cloudwatch_log_group.lambda.name
}
