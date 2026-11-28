# clickstream-live

Real-time e-commerce clickstream:
**Python producer (Docker) → Kinesis → Lambda (validate + aggregate) → DynamoDB → Streamlit**, with bad events quarantined to S3.

> Work in progress — see [PROGRESS.md](PROGRESS.md).
