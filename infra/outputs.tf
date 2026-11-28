output "stream_name" {
  value = aws_kinesis_stream.clickstream.name
}

output "metrics_table" {
  value = aws_dynamodb_table.metrics_minute.name
}

output "products_table" {
  value = aws_dynamodb_table.product_counts.name
}

output "dlq_bucket" {
  value = aws_s3_bucket.dlq.bucket
}

output "lambda_name" {
  value = aws_lambda_function.transform.function_name
}
