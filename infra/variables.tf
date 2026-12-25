variable "aws_region" {
  description = "AWS region to deploy into."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Name prefix for all resources."
  type        = string
  default     = "cloud-quote-api"
}

variable "environment" {
  description = "Deployment environment name (used in names and tags)."
  type        = string
  default     = "dev"
}

variable "lambda_memory_size" {
  description = "Lambda memory in MB."
  type        = number
  default     = 256
}

variable "lambda_timeout" {
  description = "Lambda timeout in seconds."
  type        = number
  default     = 10
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the Lambda log group."
  type        = number
  default     = 14
}

variable "cors_allowed_origins" {
  description = "Origins allowed by the HTTP API CORS configuration. Restrict this to the real site origin before any production use."
  type        = list(string)
  default     = ["*"]
}
