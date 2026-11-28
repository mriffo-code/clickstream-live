"""Synthetic clickstream producer: one Kinesis put_records batch per second."""

from __future__ import annotations

import json
import logging
import os
import random
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import ClientError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("producer")

EVENT_WEIGHTS = {"page_view": 1.0, "add_to_cart": 0.30, "checkout": 0.12, "purchase": 0.08}
REQUIRED_KEYS = ("event_id", "session_id", "event_type", "product_id", "price_clp", "ts")
PRODUCTS = [f"SKU-{i:03d}" for i in range(1, 51)]
MAX_RETRIES = 5


def make_event(rng: random.Random, bad_rate: float, sessions: list[str]) -> dict[str, Any]:
    """Build one event; with probability `bad_rate` drop a required field."""
    event: dict[str, Any] = {
        "event_id": str(uuid.UUID(int=rng.getrandbits(128))),
        "session_id": rng.choice(sessions),
        "event_type": rng.choices(list(EVENT_WEIGHTS), weights=list(EVENT_WEIGHTS.values()))[0],
        "product_id": rng.choice(PRODUCTS),
        "price_clp": rng.randint(5_000, 250_000),
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
    }
    if rng.random() < bad_rate:
        event.pop(rng.choice(REQUIRED_KEYS))
    return event


def to_records(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Partition by session so one session's events stay ordered within a shard.
    return [
        {"Data": json.dumps(e).encode(), "PartitionKey": e.get("session_id") or e.get("event_id") or "na"}
        for e in events
    ]


def send(client: Any, stream: str, records: list[dict[str, Any]]) -> tuple[int, int]:
    """Send records, retrying only the failed ones. Returns (sent, dropped)."""
    pending, sent = records, 0
    for attempt in range(MAX_RETRIES):
        resp = client.put_records(StreamName=stream, Records=pending)
        failed = [r for r, res in zip(pending, resp["Records"], strict=True) if "ErrorCode" in res]
        sent += len(pending) - len(failed)
        if resp.get("FailedRecordCount", 0) == 0:
            return sent, 0
        pending = failed
        time.sleep(min(0.1 * 2**attempt, 1.0))
    return sent, len(pending)


def wait_for_stream(client: Any, stream: str) -> None:
    while True:
        try:
            status = client.describe_stream_summary(StreamName=stream)
            if status["StreamDescriptionSummary"]["StreamStatus"] == "ACTIVE":
                return
        except ClientError:
            pass
        log.info("stream %s not ready yet, retrying in 5s", stream)
        time.sleep(5)


def main() -> None:
    stream = os.environ["STREAM_NAME"]
    per_sec = int(os.environ.get("EVENTS_PER_SEC", "20"))
    bad_rate = float(os.environ.get("BAD_EVENT_RATE", "0.02"))
    rng = random.Random()
    sessions = [str(uuid.uuid4()) for _ in range(200)]
    client = boto3.client("kinesis")  # endpoint comes from AWS_ENDPOINT_URL when set
    wait_for_stream(client, stream)
    total_sent = total_dropped = 0
    tick = 0
    while True:
        started = time.monotonic()
        if tick % 20 == 0:  # rotate some sessions so funnels look realistic
            sessions[rng.randrange(len(sessions))] = str(uuid.uuid4())
        events = [make_event(rng, bad_rate, sessions) for _ in range(per_sec)]
        sent, dropped = send(client, stream, to_records(events))
        total_sent, total_dropped, tick = total_sent + sent, total_dropped + dropped, tick + 1
        if tick % 10 == 0:
            log.info(json.dumps({"sent_total": total_sent, "dropped_total": total_dropped}))
        time.sleep(max(0.0, 1.0 - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
