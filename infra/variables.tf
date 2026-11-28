variable "use_localstack" {
  description = "Point every AWS endpoint at LocalStack instead of real AWS."
  type        = bool
  default     = false
}

variable "localstack_endpoint" {
  type    = string
  default = "http://localhost:4566"
}

variable "region" {
  description = "Free-plan SCP only allows us-east-2."
  type        = string
  default     = "us-east-2"
}

variable "stream_name" {
  type    = string
  default = "clickstream"
}

variable "metrics_table" {
  type    = string
  default = "metrics_minute"
}

variable "products_table" {
  type    = string
  default = "product_counts"
}
