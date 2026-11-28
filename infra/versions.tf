terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0" # exact version is locked in .terraform.lock.hcl (committed)
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.7"
    }
  }
}

provider "aws" {
  region = var.region

  # LocalStack accepts any credentials; real AWS uses the normal credential chain (`aws login`).
  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_requesting_account_id  = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  s3_use_path_style           = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [1] : []
    content {
      kinesis  = var.localstack_endpoint
      lambda   = var.localstack_endpoint
      dynamodb = var.localstack_endpoint
      s3       = var.localstack_endpoint
      iam      = var.localstack_endpoint
      sts      = var.localstack_endpoint
      logs     = var.localstack_endpoint
    }
  }

  # No default_tags: the AWS Free-plan SCP denies kinesis:AddTagsToStream, so a tagged stream can't be created.
}
