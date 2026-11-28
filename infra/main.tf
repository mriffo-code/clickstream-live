data "aws_caller_identity" "current" {}

locals {
  # Deterministic and unique per account: clickstream-dlq-000000000000 on LocalStack.
  account_id = var.use_localstack ? "000000000000" : data.aws_caller_identity.current.account_id
  dlq_bucket = "clickstream-dlq-${local.account_id}"
}

# ---------- Stream: provisioned, exactly 1 shard (cost rule) ----------
resource "aws_kinesis_stream" "clickstream" {
  name             = var.stream_name
  shard_count      = 1
  retention_period = 24

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }
}

# ---------- Aggregates ----------
resource "aws_dynamodb_table" "metrics_minute" {
  name         = var.metrics_table
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"

  attribute {
    name = "pk"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

resource "aws_dynamodb_table" "product_counts" {
  name         = var.products_table
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "product_id"

  attribute {
    name = "product_id"
    type = "S"
  }
}

# ---------- Quarantine bucket ----------
resource "aws_s3_bucket" "dlq" {
  bucket        = local.dlq_bucket
  force_destroy = true # demo bucket: `make destroy` must leave nothing behind
}

resource "aws_s3_bucket_public_access_block" "dlq" {
  bucket                  = aws_s3_bucket.dlq.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------- Lambda role: least privilege ----------
data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda" {
  name               = "clickstream-transform"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid = "ReadThisStream"
    actions = [
      "kinesis:DescribeStream",
      "kinesis:DescribeStreamSummary",
      "kinesis:GetRecords",
      "kinesis:GetShardIterator",
      "kinesis:ListShards",
    ]
    resources = [aws_kinesis_stream.clickstream.arn]
  }
  statement {
    sid       = "ListStreams"
    actions   = ["kinesis:ListStreams"]
    resources = ["*"] # ListStreams has no resource-level scoping
  }
  statement {
    sid       = "UpdateAggregates"
    actions   = ["dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.metrics_minute.arn, aws_dynamodb_table.product_counts.arn]
  }
  statement {
    sid       = "WriteQuarantine"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.dlq.arn}/dlq/*"]
  }
  statement {
    sid       = "OwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.lambda.arn}:*"]
  }
}

resource "aws_iam_role_policy" "lambda" {
  name   = "clickstream-transform"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

# ---------- Function ----------
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/clickstream-transform"
  retention_in_days = 1
}

data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../lambda"
  output_path = "${path.module}/build/lambda.zip"
  excludes    = ["__pycache__"]
}

resource "aws_lambda_function" "transform" {
  function_name    = "clickstream-transform"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  memory_size      = 128
  timeout          = 30
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256

  environment {
    variables = {
      METRICS_TABLE  = aws_dynamodb_table.metrics_minute.name
      PRODUCTS_TABLE = aws_dynamodb_table.product_counts.name
      DLQ_BUCKET     = aws_s3_bucket.dlq.bucket
    }
  }

  depends_on = [aws_iam_role_policy.lambda, aws_cloudwatch_log_group.lambda]
}

resource "aws_lambda_event_source_mapping" "kinesis" {
  event_source_arn                   = aws_kinesis_stream.clickstream.arn
  function_name                      = aws_lambda_function.transform.arn
  starting_position                  = "LATEST"
  batch_size                         = 100
  maximum_batching_window_in_seconds = 5
  bisect_batch_on_function_error     = true
  maximum_retry_attempts             = 3
  function_response_types            = ["ReportBatchItemFailures"]
}
