from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import boto3
import pytest
from moto import mock_aws

from conftest import load

data = load("dashboard_data", "dashboard/data.py")
NOW = datetime(2026, 11, 28, 19, 30, 40, tzinfo=UTC)


@pytest.fixture
def aws() -> Iterator[dict[str, Any]]:
    with mock_aws():
        data._dynamodb.cache_clear()
        data._s3.cache_clear()
        data._count_lines.cache_clear()
        ddb = boto3.client("dynamodb")
        for name, key in (("metrics_minute", "pk"), ("product_counts", "product_id")):
            ddb.create_table(
                TableName=name,
                KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="clickstream-dlq-test", CreateBucketConfiguration={"LocationConstraint": "us-east-2"})
        yield {"ddb": ddb, "s3": s3}


def test_minute_keys_oldest_first() -> None:
    assert data.minute_keys(3, NOW) == ["2026-11-28T19:28", "2026-11-28T19:29", "2026-11-28T19:30"]


def test_last_n_minutes_uses_batch_get_and_fills_zeros(aws: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    aws["ddb"].put_item(
        TableName="metrics_minute",
        Item={
            "pk": {"S": "minute#2026-11-28T19:29"},
            "page_view": {"N": "40"},
            "purchase": {"N": "2"},
            "revenue_clp": {"N": "50000"},
        },
    )
    client = data._dynamodb()
    monkeypatch.setattr(client, "scan", lambda **_: pytest.fail("metrics must never be scanned"))
    df = data.last_n_minutes(3, NOW)
    assert list(df.columns) == ["minute", *data.METRIC_COLUMNS]
    assert len(df) == 3
    assert df["page_view"].tolist() == [0, 40, 0]
    assert df["revenue_clp"].tolist() == [0, 50000, 0]
    assert df["checkout"].sum() == 0


def test_last_n_minutes_handles_more_than_100_keys(aws: dict[str, Any]) -> None:
    df = data.last_n_minutes(150, NOW)
    assert len(df) == 150 and df["page_view"].sum() == 0


def test_top_products(aws: dict[str, Any]) -> None:
    for sku, units in (("SKU-001", 3), ("SKU-002", 9), ("SKU-003", 9), ("SKU-004", 1)):
        aws["ddb"].put_item(TableName="product_counts", Item={"product_id": {"S": sku}, "units": {"N": str(units)}})
    top = data.top_products(3)
    assert top["product_id"].tolist() == ["SKU-002", "SKU-003", "SKU-001"]
    assert top["units"].tolist() == [9, 9, 3]


def test_quarantined_last_hour_counts_lines(aws: dict[str, Any]) -> None:
    today = datetime.now(UTC)
    aws["s3"].put_object(
        Bucket="clickstream-dlq-test", Key=f"dlq/dt={today:%Y-%m-%d}/a.json", Body=b'{"_reason":"x"}\n{"_reason":"y"}\n'
    )
    aws["s3"].put_object(
        Bucket="clickstream-dlq-test", Key=f"dlq/dt={today:%Y-%m-%d}/b.json", Body=b'{"_reason":"z"}\n'
    )
    assert data.quarantined_last_hour() == 3
