# clickstream-live

Real-time e-commerce clickstream on AWS, built to show the streaming half of a data engineering skill set:
a Python **producer** pushes ~20 events/s into **Kinesis**, a **Lambda** validates every event and keeps
per-minute aggregates in **DynamoDB** with atomic counters, bad events are **quarantined to S3** with a reason,
and a **Streamlit** dashboard refreshes every 5 seconds. Everything is Terraform, runs locally on LocalStack
for $0, and targets real AWS with the same code (only `AWS_ENDPOINT_URL` changes). Measured end to end: **~5.9 s median (6.3 s p95)** from event creation to the DynamoDB counter, most of it the deliberate 5-second batching window.

![Live dashboard on LocalStack](delivery/demo.gif)

## Architecture

```mermaid
flowchart LR
  P[Producer container ~20 ev/s, 2% bad] -->|put_records, PK=session_id| K[Kinesis 1 shard]
  K -->|ESM batch 100, window 5s, bisect, partial failures| L[Lambda transform + DQ gate]
  L -->|valid: atomic ADD per minute| D[(DynamoDB metrics_minute / product_counts)]
  L -->|invalid + reason| Q[S3 dlq/]
  D -->|batch_get_item every 5s| S[Streamlit]
  Q -->|count last hour| S
```

| Layer | What | Where |
|---|---|---|
| Ingest | Synthetic events (`page_view` → `add_to_cart` → `checkout` → `purchase`), 1 `put_records` batch/s, retries only failed records | `producer/app.py` |
| Stream | Kinesis, **provisioned, 1 shard**, 24 h retention | `infra/main.tf` |
| Transform + DQ | Validate → `ADD` counters per minute and per product; invalid → S3; errors → `batchItemFailures` | `lambda/handler.py` |
| Serve | `metrics_minute` (TTL 24 h) read by key with `batch_get_item`, never scanned | `dashboard/data.py` |
| Present | Streamlit fragment, 5 s refresh: KPIs, revenue line, funnel, top-10, quarantine counter | `dashboard/app.py` |

## Run in 3 commands

Needs Docker Desktop, `make` and Terraform (`scoop install make terraform` on Windows).

```bash
cp .env.example .env     # defaults target LocalStack
make up-local            # LocalStack + producer + dashboard
make deploy-local        # Terraform → LocalStack; open http://localhost:8501
```

`make test` (pytest + moto) and `make lint` (ruff) run in Docker. `make down` stops everything.
Real AWS: `make deploy`, run `docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d producer dashboard`,
then **`make destroy`**.

## Data quality

The Lambda is the gate between the stream and anything a user sees.

1. **Validation (pure, first pass):** required keys, `event_type` in the allowed set, `0 < price_clp < 10,000,000`,
   ISO timestamp, valid JSON. The producer drops a required field from 2% of events on purpose.
2. **Quarantine:** rejected events are written as JSON lines to `s3://clickstream-dlq-<account>/dlq/dt=YYYY-MM-DD/<request_id>.json`
   with `_reason` (e.g. `missing_field:product_id`, `bad_event_type`, `price_out_of_range`, `malformed_json`).
   The dashboard shows the last hour's count.
3. **Partial batch failures:** an exception on one record returns its sequence number in `batchItemFailures`
   and **stops** the batch — Kinesis retries from that record, so records after it are not counted twice.
   The event source mapping also bisects failing batches and gives up after 3 retries.
4. **Tests:** 21 pytest tests with moto cover 1 valid + 4 kinds of invalid event, the DynamoDB counts, the DLQ object,
   the partial-failure response, the producer's retry of failed records, and the dashboard reads (including a check
   that `metrics_minute` is never scanned).

## Real AWS: what happened

The plan was a 30-minute demo on real AWS, then `make destroy`. On this account (AWS **Free plan**) a
service control policy explicitly denies Kinesis — `kinesis:CreateStream` tagging and even
`kinesis:ListStreams` return `AccessDeniedException ... explicit deny in a service control policy`.
The first `terraform apply` created the DynamoDB tables, bucket, log group and IAM role, failed on the stream,
and the runner's `finally` block destroyed all 6 resources. Nothing was left running and nothing was billed.

So the demo below runs on LocalStack. The Terraform, Lambda and app code are identical for real AWS; on a
paid account the path is `make deploy` → `docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d producer dashboard`
→ `make destroy`. Lessons kept in the code: no `default_tags` (tagging is also denied), a pre-flight check
that skips the deploy when Kinesis is blocked, and a teardown that always runs.

### Demo run (LocalStack, 2026-11-28, ~4 min of traffic)

| Metric | Value | Source |
|---|---|---|
| Lambda invocations | 216 | Lambda JSON log lines |
| Events processed | 20,805 | sum of `processed` |
| Events quarantined | 475 (2.2%, producer bad rate 2%) | sum of `quarantined`, files in `dlq/` |
| Failed records | 0 | sum of `failed` |
| Latency, event → DynamoDB | p50 5.9 s · p95 6.3 s | `max_lag_ms` (oldest event in each batch) |

Latency is dominated by `maximum_batching_window_in_seconds = 5`; lowering it trades cost (more invocations) for freshness.

## Cost

| Item | How it stays at ~$0 |
|---|---|
| Development | 100% on LocalStack (pinned `localstack/localstack:4.14`, the last tag without an auth token) |
| Kinesis | Provisioned, **1 shard** (~$0.015/h); on-demand mode is never used. Up only during the demo |
| Lambda, DynamoDB, S3, CloudWatch | Always-free quotas; DynamoDB on-demand + 24 h TTL; log retention 1 day |
| Real AWS | `make deploy` / `make destroy` exist, but the demo runs on LocalStack — see below |
| Never created | NAT gateways, EC2, RDS, MWAA, Kinesis on-demand |

## Why Streamlit here and Power BI in Project 1

Choose by audience and lifecycle. [chile-fx-medallion](https://github.com/mriffo-code/chile-fx-medallion) serves
governed, recurring numbers (FX indicators) to business users, so it ends in Power BI on a tested dbt gold layer.
This project is a live operational view with a 5-second refresh, which a scheduled BI refresh can't do cheaply,
so it ends in a small app. In both, the business logic lives upstream (dbt / the Lambda), so swapping the
presentation tool is cheap. Full comparison, a 90-second interview script and Q&A: [docs/BI_VS_APP.md](docs/BI_VS_APP.md).

## What I'd change at scale

- **Throughput:** more shards or on-demand mode, Lambda `parallelization_factor`, enhanced fan-out for many consumers.
- **Hot keys:** one counter item per minute becomes a hot partition — shard it (`minute#…#n`) or aggregate in
  Managed Service for Apache Flink with exactly-once state.
- **Idempotency:** today counters are at-least-once (a retry after a partial write can double-count). Use
  `event_id` conditional writes or Flink state.
- **Replay and analytics:** also land raw events in S3 via Firehose (Parquet/Iceberg) for backfills and the warehouse.
- **Serving:** Streamlit on ECS Fargate behind an ALB with Cognito/OIDC, IAM task role, no keys.

## Repo map

```
producer/   event generator (Docker)          lambda/     transform + DQ gate
dashboard/  Streamlit app + data access       infra/      Terraform (LocalStack or AWS)
tests/      pytest + moto                     docs/       BI vs app note, LinkedIn posts
delivery/   GIF and screenshots               .github/    CI: ruff, pytest, terraform validate, gitleaks
```

Progress log: [PROGRESS.md](PROGRESS.md).
