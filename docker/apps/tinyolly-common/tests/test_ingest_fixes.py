"""Smaller ingest and stats fixes: observed time, non-string log bodies, resource identity, DB size, log tailing."""
import json
import sqlite3
import time

import pytest


def _logs(*records):
    return {"resourceLogs": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "s"}}]},
                              "scopeLogs": [{"logRecords": list(records)}]}]}


def test_log_time_falls_back_to_observed_time(storage):
    [log] = storage.parse_otlp_logs(_logs({"observedTimeUnixNano": "5000000000", "body": {"stringValue": "x"}}))
    assert log["timestamp"] == 5.0


@pytest.mark.parametrize("body,expected", [
    ({"stringValue": "plain"}, "plain"),
    ({"intValue": "42"}, "42"),
    ({"boolValue": False}, "false"),
    ({"doubleValue": 1.5}, "1.5"),
    ({"kvlistValue": {"values": [{"key": "a", "value": {"intValue": "1"}},
                                 {"key": "b", "value": {"arrayValue": {"values": [{"stringValue": "c"}]}}}]}},
     {"a": 1, "b": ["c"]}),
    ({"arrayValue": {"values": [{"boolValue": True}]}}, [True]),
    ({}, ""),
])
def test_log_bodies_of_every_type_are_kept(storage, body, expected):
    [log] = storage.parse_otlp_logs(_logs({"body": body}))
    if isinstance(expected, str):
        assert log["message"] == expected
    else:
        assert json.loads(log["message"]) == expected


def _point(resource):
    return {"name": "m", "type": "gauge", "resource": resource, "attributes": {}, "value": 1.0,
            "timestamp": time.time()}


@pytest.mark.asyncio
async def test_resource_key_order_does_not_create_duplicate_resources(storage):
    await storage._write_datapoints([_point({"a": "1", "b": "2"})])
    await storage._write_datapoints([_point({"b": "2", "a": "1"})])
    c = sqlite3.connect(storage.db_path)
    assert c.execute("SELECT COUNT(*) FROM metrics_resources").fetchone()[0] == 1
    c.close()


@pytest.mark.asyncio
async def test_admin_stats_size_excludes_free_pages(storage):
    await storage.store_logs([{"message": "x" * 2000, "timestamp": time.time()} for _ in range(3000)])
    full = (await storage.get_admin_stats())["db"]["size_bytes"]
    await storage.clear_all()
    assert (await storage.get_admin_stats())["db"]["size_bytes"] < full / 5


def _log(i):
    return {"message": str(i), "timestamp": time.time(), "log_id": f"id{i}"}


@pytest.mark.asyncio
async def test_tail_returns_every_new_log_once_in_order(storage):
    await storage.store_logs([_log(i) for i in range(30)])
    first, cursor = await storage.tail_logs(None)
    assert [x["message"] for x in first] == [str(i) for i in range(20, 30)]
    await storage.store_logs([_log(i) for i in range(30, 2530)])      # a burst far above the old 10-per-poll window
    seen = []
    while True:
        batch, cursor = await storage.tail_logs(cursor)
        if not batch:
            break
        seen += [x["message"] for x in batch]
    assert seen == [str(i) for i in range(30, 2530)]


@pytest.mark.asyncio
async def test_tail_starts_over_after_a_reset_and_on_an_empty_store(storage):
    assert await storage.tail_logs(None) == ([], 0)
    await storage.store_logs([_log(i) for i in range(20)])
    _, cursor = await storage.tail_logs(0)
    await storage.clear_all()
    await storage.store_logs([_log(99)])
    batch, _ = await storage.tail_logs(cursor)
    assert [x["message"] for x in batch] == ["99"]
