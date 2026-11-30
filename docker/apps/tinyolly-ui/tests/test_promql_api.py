"""The Prometheus-shaped query API over a real SQLite store."""
import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tinyolly_common.storage_sqlite import StorageSQLite


def attrs(d):
    return [{"key": k, "value": {"stringValue": v}} for k, v in d.items()]


def otlp(name, kind, points, resource):
    body = {"dataPoints": points}
    if kind != "gauge":
        body["aggregationTemporality"] = "AGGREGATION_TEMPORALITY_CUMULATIVE"
    return {"resourceMetrics": [{"resource": {"attributes": attrs(resource)},
                                 "scopeMetrics": [{"metrics": [{"name": name, kind: body}]}]}]}


NOW = float(int(time.time()))


def point(age, labels, **fields):
    return {"timeUnixNano": str(int((NOW - age) * 1e9)), "attributes": attrs(labels), **fields}


@pytest.fixture
def client(tmp_path):
    from app.dependencies import get_storage
    from app.routers import promql

    storage = StorageSQLite(db_path=str(tmp_path / "t.db"), ttl=3600)
    resource = {"service.name": "svc", "k8s.namespace.name": "ns", "k8s.pod.name": "p1"}

    async def fill():
        await storage.store_metrics(otlp("req_total", "sum", [
            point(age, {"code": code}, asInt=str(value))
            for code in ("200", "500") for age, value in [(30, 10), (20, 20), (10, 30)]], resource))
        await storage.store_metrics(otlp("up.time", "gauge", [point(5, {}, asDouble=1.5)], resource))
        await storage.store_metrics(otlp("lat", "histogram", [point(
            5, {}, count="1", sum=1.0, explicitBounds=[1], bucketCounts=["1", "0"])], resource))
        if storage._cleanup_task:
            storage._cleanup_task.cancel()

    asyncio.run(fill())
    app = FastAPI()
    app.include_router(promql.router)
    app.dependency_overrides[get_storage] = lambda: storage
    with TestClient(app) as c:
        yield c


def data(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "success"
    return body["data"]


def test_instant_query(client):
    d = data(client.get("/api/v1/query", params={"query": 'req_total{code="200"}', "time": NOW}))
    assert d["resultType"] == "vector"
    assert d["result"] == [{"metric": {"__name__": "req_total", "code": "200", "namespace": "ns", "pod": "p1",
                                       "job": "svc"}, "value": [NOW, "30"]}]


def test_range_query_and_value_formatting(client):
    d = data(client.get("/api/v1/query_range", params={
        "query": "sum(up_time) / 0", "start": NOW - 20, "end": NOW, "step": "10s"}))
    assert d == {"resultType": "matrix", "result": [{"metric": {}, "values": [[NOW, "+Inf"]]}]}
    d = data(client.get("/api/v1/query_range", params={
        "query": "up_time", "start": NOW - 20, "end": NOW, "step": 10}))
    assert d["result"][0]["values"] == [[NOW, "1.5"]]


def test_scalar_post_form_and_rfc3339(client):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW))
    d = data(client.post("/api/v1/query", data={"query": "2 * 3", "time": stamp}))
    assert d == {"resultType": "scalar", "result": [NOW, "6"]}
    d = data(client.get("/api/v1/query_range", params={"query": "2", "start": NOW - 10, "end": NOW, "step": 10}))
    assert d["result"] == [{"metric": {}, "values": [[NOW - 10, "2"], [NOW, "2"]]}]


@pytest.mark.parametrize("params,status,kind", [
    ({}, 400, "bad_data"),
    ({"query": "sum("}, 400, "bad_data"),
    ({"query": "abs(up_time)"}, 400, "bad_data"),
    ({"query": "up_time", "time": "yesterday"}, 400, "bad_data"),
    ({"query": "up_time", "time": "nan"}, 400, "bad_data"),
    ({"query": "req_total * on(pod) req_total"}, 422, "execution"),
])
def test_errors(client, params, status, kind):
    response = client.get("/api/v1/query", params=params)
    assert response.status_code == status
    assert response.json()["status"] == "error" and response.json()["errorType"] == kind


@pytest.mark.parametrize("params", [
    {"start": NOW - 10, "end": NOW},
    {"start": NOW - 10, "end": NOW, "step": 0},
    {"start": NOW - 10, "end": NOW, "step": "abc"},
    {"start": NOW, "end": NOW - 10, "step": 5},
    {"start": 0, "end": NOW, "step": 60},
    {"start": NOW - 40000, "end": NOW, "step": 1},
])
def test_range_limits(client, params):
    response = client.get("/api/v1/query_range", params={"query": "up_time", **params})
    assert response.status_code == 400 and response.json()["errorType"] == "bad_data"


def test_oversized_body_is_refused(client):
    assert client.post("/api/v1/query", data={"query": "x" * 200_000}).status_code == 413


def test_label_values(client):
    names = data(client.get("/api/v1/label/__name__/values"))
    assert names == ["lat_bucket", "lat_count", "lat_sum", "req_total", "up_time"]
    assert data(client.get("/api/v1/label/code/values")) == ["200", "500"]
    assert data(client.get("/api/v1/label/namespace/values")) == ["ns"]
    assert data(client.get("/api/v1/label/code/values", params={"match[]": 'req_total{code=~"5.."}'})) == ["500"]
    assert data(client.get("/api/v1/label/code/values", params={"match[]": "up_time"})) == []
    assert client.get("/api/v1/label/code/values", params={"match[]": "sum(up_time)"}).status_code == 400
    assert client.get("/api/v1/label/bad-name/values").status_code == 400
