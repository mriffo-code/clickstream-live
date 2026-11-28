from __future__ import annotations

import json
import random
from collections import Counter
from typing import Any

import boto3
from moto import mock_aws

from conftest import load

producer = load("producer_app", "producer/app.py")
SESSIONS = ["s-1", "s-2"]


def test_event_schema_and_ranges() -> None:
    rng = random.Random(1)
    events = [producer.make_event(rng, 0.0, SESSIONS) for _ in range(2000)]
    for e in events:
        assert set(e) == set(producer.REQUIRED_KEYS)
        assert 5_000 <= e["price_clp"] <= 250_000
        assert e["product_id"] in producer.PRODUCTS
        assert e["ts"].endswith("+00:00")
    share = Counter(e["event_type"] for e in events)
    assert share["page_view"] > share["add_to_cart"] > share["checkout"] > share["purchase"] > 0


def test_bad_rate_drops_one_required_field() -> None:
    rng = random.Random(2)
    events = [producer.make_event(rng, 0.5, SESSIONS) for _ in range(2000)]
    bad = [e for e in events if len(e) < len(producer.REQUIRED_KEYS)]
    assert 800 < len(bad) < 1200
    assert all(len(e) == len(producer.REQUIRED_KEYS) - 1 for e in bad)


def test_send_puts_records_in_stream() -> None:
    with mock_aws():
        client = boto3.client("kinesis")
        client.create_stream(StreamName="clickstream", ShardCount=1)
        events = [producer.make_event(random.Random(3), 0.0, SESSIONS) for _ in range(20)]
        sent, dropped = producer.send(client, "clickstream", producer.to_records(events))
        assert (sent, dropped) == (20, 0)
        shard = client.describe_stream(StreamName="clickstream")["StreamDescription"]["Shards"][0]["ShardId"]
        it = client.get_shard_iterator(StreamName="clickstream", ShardId=shard, ShardIteratorType="TRIM_HORIZON")
        got = client.get_records(ShardIterator=it["ShardIterator"])["Records"]
        assert len(got) == 20 and json.loads(got[0]["Data"])["event_id"] == events[0]["event_id"]


class FlakyKinesis:
    """Fails the first record once, to exercise the FailedRecordCount retry."""

    def __init__(self) -> None:
        self.calls: list[int] = []

    def put_records(self, StreamName: str, Records: list[Any]) -> dict[str, Any]:  # noqa: N803
        self.calls.append(len(Records))
        if len(self.calls) == 1:
            res = [{"ErrorCode": "ProvisionedThroughputExceededException"}] + [{"SequenceNumber": "1"}] * (
                len(Records) - 1
            )
            return {"FailedRecordCount": 1, "Records": res}
        return {"FailedRecordCount": 0, "Records": [{"SequenceNumber": "1"}] * len(Records)}


def test_send_retries_only_failed_records(monkeypatch: Any) -> None:
    monkeypatch.setattr(producer.time, "sleep", lambda _s: None)
    client = FlakyKinesis()
    records = producer.to_records([producer.make_event(random.Random(4), 0.0, SESSIONS) for _ in range(5)])
    assert producer.send(client, "clickstream", records) == (5, 0)
    assert client.calls == [5, 1]
