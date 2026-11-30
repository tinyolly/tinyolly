"""OTLP in, through the real store, out through a query."""
import time

import pytest

from tinyolly_common.promql.errors import ExecutionError
from tinyolly_common.promql.evaluator import evaluate
from tinyolly_common.promql.parser import parse
from tinyolly_common.promql.source import SQLiteSource

NOW = time.time()


def attrs(d):
    return [{"key": k, "value": {"stringValue": v}} for k, v in d.items()]


def otlp(name, kind, points, temporality="AGGREGATION_TEMPORALITY_CUMULATIVE", resource=None):
    body = {"dataPoints": points}
    if kind != "gauge":
        body["aggregationTemporality"] = temporality
    resource = resource or {"service.name": "svc", "k8s.namespace.name": "ns", "k8s.pod.name": "p1"}
    return {"resourceMetrics": [{"resource": {"attributes": attrs(resource)},
                                 "scopeMetrics": [{"metrics": [{"name": name, kind: body}]}]}]}


def point(age, labels=None, **fields):
    return {"timeUnixNano": str(int((NOW - age) * 1e9)), "attributes": attrs(labels or {}), **fields}


def query(storage, text):
    result = evaluate(parse(text), SQLiteSource(storage.db_path).fetch, NOW, NOW)
    return [(labels, values[0]) for labels, values in result.series]


@pytest.mark.asyncio
async def test_counter_names_and_resource_labels(storage):
    await storage.store_metrics(otlp("req.count", "sum", [
        point(age, {"http.method": "GET"}, asInt=str(v)) for age, v in [(30, 10), (20, 20), (10, 30)]]))
    labels, value = query(storage, 'irate(req_count{http_method="GET", namespace="ns"}[1m])')[0]
    assert value == pytest.approx(1.0)
    assert labels == {"http_method": "GET", "namespace": "ns", "pod": "p1", "job": "svc"}
    assert query(storage, 'req_count{pod="other"}') == []


@pytest.mark.asyncio
async def test_histogram_series(storage):
    await storage.store_metrics(otlp("lat", "histogram", [point(
        1, count="6", sum=2.5, explicitBounds=[0.1, 1], bucketCounts=["1", "2", "3"])]))
    assert [(lbl["le"], v) for lbl, v in query(storage, "lat_bucket")] == [("+Inf", 6), ("0.1", 1), ("1", 3)]
    assert query(storage, 'lat_bucket{le="1"}')[0][1] == 3
    assert query(storage, "lat_count")[0][1] == 6
    assert query(storage, "lat_sum")[0][1] == 2.5
    assert query(storage, "lat") == []


@pytest.mark.asyncio
async def test_summary_series(storage):
    await storage.store_metrics(otlp("s", "summary", [point(1, count="2", sum=3.0, quantileValues=[
        {"quantile": 0.5, "value": 1.0}, {"quantile": 0.99, "value": 2.0}])]))
    assert query(storage, 's{quantile="0.99"}')[0][1] == 2
    assert query(storage, "s_count")[0][1] == 2


@pytest.mark.asyncio
async def test_delta_sum(storage):
    await storage.store_metrics(otlp("d", "sum", [point(20, asInt="3"), point(10, asInt="4")],
                                     temporality="AGGREGATION_TEMPORALITY_DELTA"))
    assert query(storage, "increase(d[1m])")[0][1] == 7


@pytest.mark.asyncio
async def test_overlapping_sources_with_equal_labels_stay_separate(storage):
    for uid in ("one", "two"):
        resource = {"service.name": "svc", "k8s.pod.uid": uid}
        await storage.store_metrics(otlp("g", "gauge", [point(20, asInt="1"), point(10, asInt="2")], resource=resource))
    result = query(storage, "g")
    assert len(result) == 2 and len({labels["series_id"] for labels, _ in result}) == 2


def exponential(age, counts, offset, scale=0):
    return point(age, count=str(sum(counts) + 1), sum=1.0, scale=scale, zeroCount="1",
                 positive={"offset": offset, "bucketCounts": [str(c) for c in counts]})


@pytest.mark.asyncio
async def test_exponential_histogram_bounds_are_aligned(storage):
    # scale 0: edges are powers of two. First sample covers (2, 4], the second (1, 4].
    await storage.store_metrics(otlp("e", "exponentialHistogram", [exponential(20, [5], 1), exponential(10, [2, 5], 0)]))
    assert [(lbl["le"], v) for lbl, v in query(storage, "e_bucket")] == [("+Inf", 8), ("1", 1), ("2", 3), ("4", 8)]
    assert query(storage, 'increase(e_bucket{le="1"}[1m])')[0][1] == pytest.approx(0)


@pytest.mark.asyncio
async def test_changed_bucket_resolution_is_refused(storage):
    await storage.store_metrics(otlp("e", "exponentialHistogram", [exponential(20, [5], 1), exponential(10, [2], 0, 1)]))
    with pytest.raises(ExecutionError, match="bucket bounds"):
        query(storage, "e_bucket")
