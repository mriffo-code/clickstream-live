# PROGRESS — clickstream-live

| Task | Status | Date | Notes |
|---|---|---|---|
| P0-T2 Scaffold | done | 2026-11-28 | Skeleton, .gitattributes (LF), .env.example, pre-commit, Makefile, CI. Pushed to GitHub. |
| P2-T1 Compose + LocalStack | built, verify pending | 2026-11-28 | localstack (profile `local`), producer, dashboard, `tests` (profile `test`). |
| P2-T2 Terraform | built, verify pending | 2026-11-28 | Kinesis 1 shard PROVISIONED, 2 DynamoDB tables, DLQ bucket, least-privilege role, Lambda + ESM. |
| P2-T3 Producer | built, verify pending | 2026-11-28 | 20 ev/s, 2% bad (one required field dropped), retries failed records, logs counts only. |
| P2-T4 Lambda + DQ gate | built, verify pending | 2026-11-28 | validate → ADD aggregates; invalid → `dlq/dt=…/<request_id>.json`; partial batch failures. |
| P2-T5 Streamlit | built, verify pending | 2026-11-28 | batch_get_item for metrics (no Scan), 5 s fragment, KPIs, revenue line, funnel, top-10, DLQ counter. GIF pending (Mauricio). |
| P2-T6 Real AWS demo | waiting for approval | | Ask Mauricio before `make deploy`. |

## Decisions
- Region **us-east-2**. Develop against LocalStack; real AWS only for the demo, then `make destroy`.
- **LocalStack pinned to `localstack/localstack:4.14`.** Since 2026-03-23 newer tags require a LocalStack account + `LOCALSTACK_AUTH_TOKEN`; 4.14 is the last Community tag that starts without one (repo archived, no longer maintained — fine for dev). Swap to the current image + a free Hobby token if 4.14 misbehaves.
- **Terraform workspaces `local` and `aws`** keep LocalStack and real-AWS state apart. The provider uses dummy `test` keys and LocalStack endpoints only when `use_localstack=true`. Exact provider versions are locked in `infra/.terraform.lock.hcl` (committed).
- **DLQ bucket name is deterministic:** `clickstream-dlq-<account id>` (`clickstream-dlq-000000000000` on LocalStack), so the dashboard needs no Terraform output.
- **Lambda stops at the first failed record.** With `ReportBatchItemFailures`, Kinesis retries from the lowest failed sequence number, so processing records after it would double-count them on retry. Validation runs first (pure), the DLQ write happens before any DynamoDB update, and a DLQ failure fails the whole batch (bisect) before anything is counted.
- **DLQ counter on the dashboard** lists `dlq/dt=<today|yesterday>/` and caches per-key line counts (objects are immutable), so each object is read once.
- **Tests and lint run in Docker** (`make test`, `make lint`) with `requirements-dev.txt`; CI uses the same file.
- **Known limit (interview material):** ADD-based aggregates are at-least-once; a Lambda retry after a partial write can double-count. At scale: idempotency keys (event_id conditional writes) or Flink/KDA with exactly-once state.
