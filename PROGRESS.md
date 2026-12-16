# PROGRESS — clickstream-live

| Task | Status | Date | Notes |
|---|---|---|---|
| P0-T2 Scaffold | done | 2026-11-28 | Skeleton, .gitattributes (LF), .env.example, pre-commit, Makefile, CI. Pushed to GitHub. |
| P2-T1 Compose + LocalStack | done | 2026-11-28 | localstack, producer, dashboard all running. |
| P2-T2 Terraform | done | 2026-11-28 | `make deploy-local`: 10 resources added; `list-streams` → clickstream; ESM Enabled, batch 100, window 5 s, bisect, ReportBatchItemFailures. Locked: aws 6.74.0, archive 2.8.1. |
| P2-T3 Producer | done | 2026-11-28 | get-records read 1000 records from the shard. |
| P2-T4 Lambda + DQ gate | done | 2026-11-28 | 20 tests pass (moto). After 2 min: metrics_minute 22 items, dlq/ 217 files. |
| P2-T5 Streamlit | done | 2026-11-28 | localhost:8501 HTTP 200. `delivery/demo.gif` (20 frames, 361 KB) + `delivery/dashboard.png` captured by `.agent/gif.ps1` with Playwright on the compose network (waits for rendered KPIs). Commit f7febf6. |
| P2-T6 Real AWS demo | blocked (account policy) | 2026-11-28 | Approved by Mauricio. AWS Free-plan SCP explicitly denies Kinesis (`AddTagsToStream`, even `ListStreams`). Run 1 (17:36–17:37): apply created 6 resources, failed on the stream; `finally` destroyed all 6, nothing left, $0. Run 2: pre-flight detects the deny and skips deploy; demo recorded on LocalStack: 216 invocations, 20,805 processed, 475 quarantined (2.2%), 0 failed, latency p50 5.9 s / p95 6.3 s. Removed `default_tags`. Real-AWS path kept: `docker-compose.aws.yml` + boto3 1.42.21 / `botocore[crt]` for `aws login`. |
| P2-T7 README + CI | done | 2026-11-28 | README (pitch, Mermaid, run in 3 commands, DQ, demo numbers, cost, real-AWS story, Streamlit vs Power BI, at scale). CI: ruff, pytest (moto), `terraform validate`, gitleaks. |
| P3-T1 BI vs app note | done | 2026-11-28 | `docs/BI_VS_APP.md`: 8-row comparison, 90-second script (Salesland source-of-truth story), 4 Q&As. |
| P3-T2 LinkedIn posts | drafted | 2026-11-28 | `docs/LINKEDIN_POSTS.md` with real numbers from both repos. Mauricio publishes them himself. Link from chile-fx-medallion README still to add (no folder access). |
| P3-T3 Final checklist | in progress | 2026-11-28 | AWS: no stream/Lambda left. gitleaks history scan of both repos run by the commit runner. GIF done (f7febf6). Pending (Mauricio): pin repos, LinkedIn Featured, confirm Snowflake `WH_XS` suspended. |
| P2-T8 Dashboard visual refresh | done | 2026-12-16 | `dashboard/charts.py` holds the Altair builders + dark theme (`.streamlit/config.toml`): KPI cards, area line with hover crosshair, horizontal funnel labelled with count and share of views, top-10 bars with end labels. Units chart uses integer ticks (`integer_ticks`), `,d` labels and tooltips, so no decimals. Same 5 s refresh; dashboard still presentation-only. `delivery/demo.gif` + `dashboard.png` re-recorded in dark mode from the full LocalStack pipeline. 26 tests pass, ruff clean. No "ui ux pro max" skill was available, so modern dataviz practice (CVD-validated dark-mode accent, recessive grid, direct labels) was applied instead. |

## Decisions
- Region **us-east-2**. Develop against LocalStack; real AWS only for the demo, then `make destroy`.
- **LocalStack pinned to `localstack/localstack:4.14`.** Since 2026-03-23 newer tags require a LocalStack account + `LOCALSTACK_AUTH_TOKEN`; 4.14 is the last Community tag that starts without one (repo archived, no longer maintained — fine for dev). Swap to the current image + a free Hobby token if 4.14 misbehaves.
- **Terraform workspaces `local` and `aws`** keep LocalStack and real-AWS state apart. The provider uses dummy `test` keys and LocalStack endpoints only when `use_localstack=true`. Exact provider versions are locked in `infra/.terraform.lock.hcl` (committed).
- **DLQ bucket name is deterministic:** `clickstream-dlq-<account id>` (`clickstream-dlq-000000000000` on LocalStack), so the dashboard needs no Terraform output.
- **Lambda stops at the first failed record.** With `ReportBatchItemFailures`, Kinesis retries from the lowest failed sequence number, so processing records after it would double-count them on retry. Validation runs first (pure), the DLQ write happens before any DynamoDB update, and a DLQ failure fails the whole batch (bisect) before anything is counted.
- **DLQ counter on the dashboard** lists `dlq/dt=<today|yesterday>/` and caches per-key line counts (objects are immutable), so each object is read once.
- **Tests and lint run in Docker** (`make test`, `make lint`) with `requirements-dev.txt`; CI uses the same file.
- **Runner:** `.agent/p2_local.ps1` runs every Verify step and commits only when all pass; the agent reads `.agent/logs/p2_local.log` directly (no manual confirmation needed).
- **Headless screenshots:** Chromium `--virtual-time-budget` freezes Streamlit's websocket (only the loading skeleton renders); `gif.ps1` uses a real-time `--timeout` instead.
- **Known limit (interview material):** ADD-based aggregates are at-least-once; a Lambda retry after a partial write can double-count. At scale: idempotency keys (event_id conditional writes) or Flink/KDA with exactly-once state.
