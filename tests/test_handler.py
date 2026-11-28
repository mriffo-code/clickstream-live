from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from moto import mock_aws

from conftest import load

handler = load("handler", "lambda/handler.py")

VALID = {
    "event_id": "e-1",
    "session_id": "s-1",
    "event_type": "purchase",
    "product_id": "SKU-007",
    "price_clp": 19990,
    "ts": "2026-11-28T19:30:12.345+00:00",
}
CTX = SimpleNamespace(aws_request_id="req-123")


def rec(payload: Any, seq: str, raw: bytes | None = None) -> dict[str, Any]:
    data = raw if raw is not None else json.dumps(payload).encode()
    return {"kinesis": {"data": base64.b64encode(data).decode(), "sequenceNumber": seq}}


@pytest.fixture
def aws() -> Iterator[dict[str, Any]]:
    with mock_aws():
        handler._dynamodb.cache_clear()
        handler._s3.cache_clear()
        ddb = boto3.resource("dynamodb")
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
        handler._dynamodb.cache_clear()
        handler._s3.cache_clear()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"session_id": None}, "missing_field:session_id"),
        ({"event_type": "hover"}, "bad_event_type"),
        ({"price_clp": 0}, "price_out_of_range"),
        ({"price_clp": 10_000_000}, "price_out_of_range"),
        ({"price_clp": "19990"}, "price_not_numeric"),
    ],
)
def test_validate_rejects(change: dict[str, Any], reason: str) -> None:
    event = {**VALID, **change}
    if change.get("session_id", "x") is None:
        del event["session_id"]
    assert handler.validate(event) == reason


def test_validate_accepts_valid() -> None:
    assert handler.validate(VALID) is None


def test_one_valid_four_invalid(aws: dict[str, Any]) -> None:
    missing = {k: v for k, v in VALID.items() if k != "product_id"}
    records = [
        rec(VALID, "1"),
        rec(missing, "2"),
        rec({**VALID, "event_type": "hover"}, "3"),
        rec({**VALID, "price_clp": -5}, "4"),
        rec(None, "5", raw=b"{not json"),
    ]
    out = handler.lambda_handler({"Records": records}, CTX)
    assert out == {"batchItemFailures": []}

    item = aws["ddb"].Table("metrics_minute").get_item(Key={"pk": "minute#2026-11-28T19:30"})["Item"]
    assert item["purchase"] == 1
    assert item["revenue_clp"] == 19990
    assert "page_view" not in item
    assert int(item["expires_at"]) > 0
    units = aws["ddb"].Table("product_counts").get_item(Key={"product_id": "SKU-007"})["Item"]["units"]
    assert units == 1

    objs = aws["s3"].list_objects_v2(Bucket="clickstream-dlq-test", Prefix="dlq/dt=")["Contents"]
    assert len(objs) == 1 and objs[0]["Key"].endswith("/req-123.json")
    body = aws["s3"].get_object(Bucket="clickstream-dlq-test", Key=objs[0]["Key"])["Body"].read()
    reasons = [json.loads(line)["_reason"] for line in body.decode().splitlines()]
    assert reasons == ["missing_field:product_id", "bad_event_type", "price_out_of_range", "malformed_json"]


def test_non_purchase_adds_no_revenue(aws: dict[str, Any]) -> None:
    view = {**VALID, "event_type": "page_view"}
    handler.lambda_handler({"Records": [rec(view, "1"), rec(view, "2")]}, CTX)
    item = aws["ddb"].Table("metrics_minute").get_item(Key={"pk": "minute#2026-11-28T19:30"})["Item"]
    assert item["page_view"] == 2 and item["revenue_clp"] == 0
    assert "Item" not in aws["ddb"].Table("product_counts").get_item(Key={"product_id": "SKU-007"})
    assert "Contents" not in aws["s3"].list_objects_v2(Bucket="clickstream-dlq-test")


def test_partial_failure_reports_first_failed_sequence(aws: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    real = handler.apply_event
    calls: list[str] = []

    def flaky(e: dict[str, Any], now_epoch: int) -> None:
        calls.append(e["event_id"])
        if e["event_id"] == "boom":
            raise RuntimeError("throttled")
        real(e, now_epoch)

    monkeypatch.setattr(handler, "apply_event", flaky)
    records = [rec(VALID, "10"), rec({**VALID, "event_id": "boom"}, "11"), rec({**VALID, "event_id": "e-3"}, "12")]
    out = handler.lambda_handler({"Records": records}, CTX)

    assert out == {"batchItemFailures": [{"itemIdentifier": "11"}]}
    assert calls == ["e-1", "boom"]  # stops: record 12 is retried with 11, never double-counted
    item = aws["ddb"].Table("metrics_minute").get_item(Key={"pk": "minute#2026-11-28T19:30"})["Item"]
    assert item["purchase"] == 1


def test_dlq_failure_raises_before_counting(aws: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DLQ_BUCKET", "missing-bucket")
    with pytest.raises(Exception):  # noqa: B017 - any S3 error must fail the whole batch
        handler.lambda_handler({"Records": [rec(VALID, "1"), rec({**VALID, "price_clp": 0}, "2")]}, CTX)
    assert "Item" not in aws["ddb"].Table("metrics_minute").get_item(Key={"pk": "minute#2026-11-28T19:30"})


def test_max_lag_ms() -> None:
    from datetime import UTC, datetime

    now = datetime(2026, 11, 28, 19, 30, 15, tzinfo=UTC)
    events = [VALID, {**VALID, "ts": "2026-11-28T19:30:14.000+00:00"}, {**VALID, "ts": "garbage"}]
    assert handler.max_lag_ms(events, now) == 2655
    assert handler.max_lag_ms([], now) is None
