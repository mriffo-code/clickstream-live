# Power BI vs Streamlit — when I pick which

Project 1 ([chile-fx-medallion](https://github.com/mriffo-code/chile-fx-medallion)) delivers to **Power BI**.
Project 2 (this repo) delivers to **Streamlit**. That is a deliberate choice, not a preference.

## Comparison

| Dimension | Power BI (on a dbt gold layer) | Streamlit (on DynamoDB aggregates) |
|---|---|---|
| Primary user | Business users, managers, finance: self-service, recurring reporting | Ops / product / data team watching a live process, or users of a custom tool |
| Governance | Row-level security, certified/endorsed semantic models, workspace roles, lineage view, sensitivity labels | Whatever you build: auth, RLS and audit are your code (or your platform: ALB + Cognito, IAM) |
| Semantic layer | Built in: model relationships, DAX measures, one definition of "revenue" reused by every report | None by default; metrics are Python functions (fine when upstream already defines them) |
| Real-time | Import refresh is scheduled (8/day on Pro); DirectQuery/streaming exist but cost latency, capacity and modelling limits | Native: a fragment re-reads point lookups every 5 s; seconds-level freshness is cheap |
| Custom logic | DAX + Power Query; hard to add arbitrary interaction or ML inference | Any Python: model scoring, what-if inputs, write-back, custom workflows |
| Cost model | Per-user licence (Pro / PPU) or capacity (Fabric F-SKU); Desktop is free | Open source; you pay for compute (container on ECS/Fargate, App Runner) and your time |
| Maintenance | Low code; report authors can maintain it; Microsoft runs the service | You own the app: dependencies, deployment, uptime, security patches |
| Version control | `.pbip` / TMDL makes it diff-able, but reviews are still awkward | Plain Python in Git, unit-tested with pytest + moto, CI like any service |

## The rule I use

**Choose by audience and lifecycle.** Numbers that must be governed, auditable and reused across the business
go to Power BI on a dbt gold layer. Views that are live, interactive, or driven by a model go to an app.

**Business logic always lives upstream** — in dbt (Project 1) or in the Lambda (Project 2). The dashboard only
presents. That keeps the delivery tool replaceable: switching from Streamlit to Power BI (or back) is a
presentation change, not a re-implementation of the metrics.

## 90-second spoken script

> "When someone asks me Power BI or Streamlit, I don't answer with a tool — I ask who the user is and how long
> the thing will live.
>
> If it's a number that finance or management will use every week, that has to match across reports and be
> auditable, it goes to Power BI on top of a governed gold layer. That's what I did in my batch project: dbt
> builds and tests silver and gold in Snowflake, and Power BI only imports gold through a read-only role.
>
> If it's a live operational view — like the clickstream project, where events land in seconds — or something
> interactive with custom Python, I build an app. Streamlit reads pre-aggregated DynamoDB items every five
> seconds; a scheduled BI refresh can't do that cheaply.
>
> In both cases the business logic lives upstream: dbt in one, the Lambda in the other. The dashboard only
> presents, so changing the tool is cheap.
>
> I learned why that matters at Salesland. Sales reported by our internal team didn't match the client
> provider's database. I set one rule — only sales registered by the client count — added a validation after
> every load, and a daily report of transactions found or missing in the client's base. The mismatches stopped
> because there was one governed source of truth, not because of the dashboard tool. That's the principle I
> apply in both projects."

## Follow-up Q&A

**Why not DirectQuery for real-time?**
DirectQuery pushes every visual interaction down as a query, so latency and cost depend on the source; DAX and
modelling features are restricted, and against DynamoDB you'd need a connector layer anyway. For a 5-second
operational view, pre-aggregating in the stream and reading point lookups is simpler and cheaper. If the
audience were business users, I'd land the stream in the warehouse and accept minutes of latency.

**How would you secure Streamlit in production?**
Run it on ECS Fargate in private subnets behind an Application Load Balancer with Cognito (or the company's
OIDC IdP) authentication on the listener, HTTPS only. The task gets an IAM task role allowed only
`dynamodb:BatchGetItem`/`Scan` on these two tables and `s3:ListBucket`/`GetObject` on `dlq/`. No keys in the
container; secrets, if any, from Secrets Manager.

**Where do data quality failures go?**
Two places, by type. Bad *data* (missing field, unknown event type, price out of range, malformed JSON) is
quarantined to `s3://…/dlq/dt=YYYY-MM-DD/<request_id>.json` with a `_reason`, and the dashboard counts it.
Processing *errors* are returned as `batchItemFailures`, so Lambda retries from the failed record (bisecting
the batch, max 3 retries) without re-counting the records before it. In Project 1 the gate is Pydantic at
extract plus dbt tests that stop `dbt build` before gold.

**What changes at 100x volume?**
More shards (or on-demand mode) and a higher Lambda parallelization factor; partition keys stay on
`session_id`. Atomic `ADD` on one item per minute becomes a hot key, so I'd shard the counter
(`minute#…#n`) or move aggregation to Managed Flink with exactly-once state. Idempotency via `event_id`
conditional writes to stop retry double-counts. Raw events also to S3 via Firehose for replay and the
warehouse.
