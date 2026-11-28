"""Kinesis -> Lambda transform with a data quality gate.

Valid events are aggregated into DynamoDB with atomic ADD updates.
Invalid events are quarantined to S3 with a `_reason`.
Unexpected errors are reported through `batchItemFailures` so only the
failed record (and the ones after it) are retried.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from typing import Any

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REQUIRED_KEYS = ("event_id", "session_id", "event_type", "product_id", "price_clp", "ts")
EVENT_TYPES = frozenset({"page_view", "add_to_cart", "checkout", "purchase"})
MAX_PRICE_CLP = 10_000_000
TTL_SECONDS = 24 * 3600


@cache
def _dynamodb() -> Any:
    return boto3.resource("dynamodb")


@cache
def _s3() -> Any:
    return boto3.client("s3")


def validate(e: dict[str, Any]) -> str | None:
    """Return the rejection reason, or None when the event is valid."""
    missing = [k for k in REQUIRED_KEYS if k not in e or e[k] in (None, "")]
    if missing:
        return f"missing_field:{','.join(missing)}"
    if e["event_type"] not in EVENT_TYPES:
        return "bad_event_type"
    price = e["price_clp"]
    if isinstance(price, bool) or not isinstance(price, int | float):
        return "price_not_numeric"
    if not 0 < price < MAX_PRICE_CLP:
        return "price_out_of_range"
    if not isinstance(e["ts"], str) or len(e["ts"]) < 16:
        return "bad_ts"
    return None


def decode(record: dict[str, Any]) -> dict[str, Any] | None:
    """Decode a Kinesis record payload; None if it is not a JSON object."""
    try:
        data = json.loads(base64.b64decode(record["kinesis"]["data"]))
    except (ValueError, KeyError):
        return None
    return data if isinstance(data, dict) else None


def apply_event(e: dict[str, Any], now_epoch: int) -> None:
    """Atomically add one valid event to the per-minute and per-product aggregates."""
    is_purchase = e["event_type"] == "purchase"
    revenue = Decimal(str(e["price_clp"])) if is_purchase else Decimal(0)
    _dynamodb().Table(os.environ["METRICS_TABLE"]).update_item(
        Key={"pk": f"minute#{e['ts'][:16]}"},
        UpdateExpression="ADD #et :one, revenue_clp :rev SET expires_at = :exp",
        ExpressionAttributeNames={"#et": e["event_type"]},
        ExpressionAttributeValues={":one": 1, ":rev": revenue, ":exp": now_epoch + TTL_SECONDS},
    )
    if is_purchase:
        _dynamodb().Table(os.environ["PRODUCTS_TABLE"]).update_item(
            Key={"product_id": e["product_id"]},
            UpdateExpression="ADD units :one",
            ExpressionAttributeValues={":one": 1},
        )


def quarantine(bad: list[dict[str, Any]], request_id: str, now: datetime) -> str:
    """Write rejected events as JSON lines to the DLQ prefix and return the key."""
    key = f"dlq/dt={now:%Y-%m-%d}/{request_id}.json"
    body = "\n".join(json.dumps(b, default=str) for b in bad) + "\n"
    _s3().put_object(Bucket=os.environ["DLQ_BUCKET"], Key=key, Body=body.encode())
    return key


def max_lag_ms(events: list[dict[str, Any]], now: datetime) -> int | None:
    """End-to-end latency: now minus the oldest producer timestamp in the batch."""
    stamps = []
    for e in events:
        try:
            stamps.append(datetime.fromisoformat(e["ts"]))
        except (ValueError, TypeError):
            continue
    if not stamps:
        return None
    return int((now - min(stamps)).total_seconds() * 1000)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, list[dict[str, str]]]:
    now = datetime.now(UTC)
    now_epoch = int(time.time())
    valid: list[tuple[str, dict[str, Any]]] = []
    bad: list[dict[str, Any]] = []

    # Pass 1 is pure: classify every record before any side effect.
    for record in event.get("Records", []):
        seq = record["kinesis"]["sequenceNumber"]
        payload = decode(record)
        if payload is None:
            bad.append({"_reason": "malformed_json", "_sequence_number": seq})
            continue
        reason = validate(payload)
        if reason:
            bad.append({**payload, "_reason": reason, "_sequence_number": seq})
        else:
            valid.append((seq, payload))

    # A DLQ write failure raises: nothing was counted yet, so the whole batch can retry/bisect.
    if bad:
        quarantine(bad, getattr(context, "aws_request_id", "local"), now)

    # Pass 2: stop at the first failure. Kinesis retries from the lowest failed sequence
    # number, so processing records after it would double-count them on the retry.
    failures: list[dict[str, str]] = []
    processed = 0
    for seq, payload in valid:
        try:
            apply_event(payload, now_epoch)
            processed += 1
        except Exception:  # noqa: BLE001 - any error must be reported, not swallowed
            logger.exception("record failed")
            failures.append({"itemIdentifier": seq})
            break

    summary = {"processed": processed, "quarantined": len(bad), "failed": len(failures)}
    summary["max_lag_ms"] = max_lag_ms([p for _, p in valid], datetime.now(UTC))
    logger.info(json.dumps(summary))
    return {"batchItemFailures": failures}
