# Windows: install make once with `scoop install make` (or use Git Bash).
# One command per line in every recipe (works with scoop's make + cmd.exe).
TF = terraform -chdir=infra

.PHONY: up up-local down logs test lint deploy-local destroy-local deploy destroy

## LocalStack + producer + dashboard (development)
up-local:
	docker compose --profile local up -d --build

## producer + dashboard against REAL AWS (blank AWS_ENDPOINT_URL in .env)
up:
	docker compose up -d --build

down:
	docker compose --profile local down

logs:
	docker compose --profile local logs --tail=50

## Quality gates run inside Docker: pytest (moto) and ruff
test:
	docker compose --profile test run --rm --build tests pytest

lint:
	docker compose --profile test run --rm --build tests ruff check .
	docker compose --profile test run --rm tests ruff format --check .

## Infrastructure on LocalStack (Terraform workspace "local" = separate state)
deploy-local:
	$(TF) init -input=false
	$(TF) workspace select -or-create local
	$(TF) apply -input=false -auto-approve -var="use_localstack=true"

destroy-local:
	$(TF) workspace select -or-create local
	$(TF) destroy -input=false -auto-approve -var="use_localstack=true"

## Real AWS (us-east-2): costs credits (Kinesis shard-hours). Ask first; always `make destroy` after the demo.
deploy:
	$(TF) init -input=false
	$(TF) workspace select -or-create aws
	$(TF) apply -input=false -var="use_localstack=false"

destroy:
	$(TF) workspace select -or-create aws
	$(TF) destroy -input=false -auto-approve -var="use_localstack=false"
