# Windows: install make once with `scoop install make` (or use Git Bash).
TF = terraform -chdir=infra

.PHONY: up up-local down test lint deploy-local deploy destroy

up-local:
	docker compose --profile local up -d --build

up:
	docker compose up -d --build

down:
	docker compose --profile local down

test:
	python -m pytest -q

lint:
	ruff check . && ruff format --check .

deploy-local:
	$(TF) apply -var="use_localstack=true"

# Real AWS: costs credits (Kinesis shard-hours). Always run `make destroy` after the demo.
deploy:
	$(TF) apply -var="use_localstack=false"

destroy:
	$(TF) destroy
