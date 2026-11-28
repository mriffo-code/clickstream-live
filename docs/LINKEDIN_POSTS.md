# LinkedIn posts (drafts — Mauricio publishes them himself)

Repos: [chile-fx-medallion](https://github.com/mriffo-code/chile-fx-medallion) (batch) ·
[clickstream-live](https://github.com/mriffo-code/clickstream-live) (streaming).
Numbers come from each repo's PROGRESS.md.

---

## Post A — batch project (chile-fx-medallion)

From consuming data to building the pipeline behind it.

For three years I've built BI on top of other people's pipelines. This month I built one end to end:
Chilean economic indicators (UF, USD, EUR, UTM, TPM) from a public API to a Power BI report, on AWS + Snowflake.

🔹 **Extract:** Python + Pydantic pulls the mindicador.cl API and lands raw JSON in S3 (bronze). 1,045 data points in the first load.
🔹 **Load:** idempotent COPY into Snowflake RAW — a second run loads 0 rows.
🔹 **Transform:** dbt builds silver (incremental, deduplicated) and gold (daily facts with % change, monthly mart).
🔹 **Deliver:** Power BI in Import mode, read-only role on the gold schema only.
🔹 **Orchestrate:** Airflow 3 in Docker, weekdays at 22:00 Santiago; a full run takes ~46 s.

✅ Two data quality gates: Pydantic rejects bad API payloads before they land, and 20 dbt tests stop `dbt build` before gold. I injected a negative USD value on purpose: silver failed, every gold model was skipped, Power BI never saw it.

💸 $0 cloud cost: S3 free tier, Snowflake trial with an X-Small warehouse that auto-suspends after 60 s, Power BI Desktop.

Everything is in code: Terraform, Docker Compose, CI with ruff, pytest, dbt parse and gitleaks.

Repo in the comments 👇

#DataEngineering #dbt #Snowflake #AWS #Airflow #PowerBI #Python #AnalyticsEngineering

---

## Post B — streaming project (clickstream-live)

Batch tells you what happened yesterday. This one shows what's happening right now.

I built a real-time e-commerce clickstream on AWS:

🔹 A Python producer sends ~20 events/s to Kinesis (1 shard).
🔹 A Lambda validates every event and updates per-minute counters in DynamoDB with atomic writes.
🔹 A Streamlit dashboard refreshes every 5 seconds: revenue, funnel, conversion, top products.

⏱️ ~6 seconds from event to dashboard counter (p50 5.9 s, p95 6.3 s) — and 5 of those seconds are a deliberate batching window. 20,805 events in a 4-minute test run, 0 failed records.

✅ 2% of events are broken on purpose (a missing field). The Lambda quarantines each one to S3 with the reason, and the dashboard counts them. A processing error retries only from the failed record, so nothing is counted twice.

🏗️ All Terraform, run on LocalStack for $0. When I pointed it at my AWS Free-plan account, an org policy blocked Kinesis outright: the deploy failed safely and the teardown removed everything it had created. Same code, one variable away from real AWS.

Why Streamlit here when my batch project uses Power BI? Different audience and lifecycle — I wrote a short note on how I choose (linked in the repo: docs/BI_VS_APP.md).

Repo in the comments 👇

#DataEngineering #AWS #Kinesis #Lambda #DynamoDB #Terraform #Streaming #Python

---

## Short version (Featured section / recruiter DMs)

BI analyst moving into data engineering: I built a batch pipeline (API → S3 → Snowflake → dbt → Power BI, Airflow, 20 dbt tests) and a real-time one (Kinesis → Lambda → DynamoDB → Streamlit, ~6 s event-to-counter latency, 2% bad events quarantined).
Both are Terraform + Docker with data quality gates, at $0: github.com/mriffo-code
