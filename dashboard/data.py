"""Read-side helpers for the dashboard. Presentation only: no business logic here."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from functools import cache, lru_cache
from typing import Any

import boto3
import pandas as pd

METRIC_COLUMNS = ["page_view", "add_to_cart", "checkout", "purchase", "revenue_clp"]


@cache
def _dynamodb() -> Any:
    return boto3.client("dynamodb")


@cache
def _s3() -> Any:
    return boto3.client("s3")


def minute_keys(n: int, now: datetime | None = None) -> list[str]:
    """The n most recent minute keys, oldest first, matching the Lambda's `ts[:16]`."""
    now = (now or datetime.now(UTC)).replace(second=0, microsecond=0)
    return [(now - timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M") for i in range(n - 1, -1, -1)]


def last_n_minutes(n: int, now: datetime | None = None) -> pd.DataFrame:
    """Per-minute metrics via batch_get_item (point reads, never a Scan)."""
    table = os.environ["METRICS_TABLE"]
    minutes = minute_keys(n, now)
    items: dict[str, dict[str, Any]] = {}
    for start in range(0, len(minutes), 100):  # batch_get_item takes at most 100 keys
        request = {table: {"Keys": [{"pk": {"S": f"minute#{m}"}} for m in minutes[start : start + 100]]}}
        while request:
            resp = _dynamodb().batch_get_item(RequestItems=request)
            for item in resp["Responses"].get(table, []):
                items[item["pk"]["S"].removeprefix("minute#")] = item
            request = resp.get("UnprocessedKeys") or {}
    rows = [
        {"minute": m, **{c: float(items.get(m, {}).get(c, {}).get("N", 0)) for c in METRIC_COLUMNS}} for m in minutes
    ]
    df = pd.DataFrame(rows, columns=["minute", *METRIC_COLUMNS])
    df["minute"] = pd.to_datetime(df["minute"], utc=True)
    return df


def top_products(k: int) -> pd.DataFrame:
    """Top-k products by units sold.

    A Scan is acceptable here: product_counts has at most 50 items (SKU-001..050),
    so one Scan reads a few KB. metrics_minute grows with time and is never scanned.
    """
    table = os.environ["PRODUCTS_TABLE"]
    rows: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {"TableName": table}
    while True:
        resp = _dynamodb().scan(**kwargs)
        rows += [
            {"product_id": i["product_id"]["S"], "units": int(i.get("units", {}).get("N", 0))} for i in resp["Items"]
        ]
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    df = pd.DataFrame(rows, columns=["product_id", "units"])
    return df.sort_values(["units", "product_id"], ascending=[False, True]).head(k).reset_index(drop=True)


@lru_cache(maxsize=4096)
def _count_lines(bucket: str, key: str) -> int:
    # DLQ objects are immutable (one per Lambda request id), so caching by key is safe.
    body = _s3().get_object(Bucket=bucket, Key=key)["Body"].read()
    return sum(1 for line in body.splitlines() if line.strip())


def quarantined_last_hour(now: datetime | None = None) -> int:
    """Count quarantined events written to dlq/ in the last 60 minutes."""
    bucket = os.environ["DLQ_BUCKET"]
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=1)
    total = 0
    for day in sorted({cutoff.date(), now.date()}):
        paginator = _s3().get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=f"dlq/dt={day:%Y-%m-%d}/"):
            for obj in page.get("Contents", []):
                if obj["LastModified"] >= cutoff:
                    total += _count_lines(bucket, obj["Key"])
    return total
