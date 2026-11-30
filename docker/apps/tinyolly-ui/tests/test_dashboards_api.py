"""Dashboard import, export, data and delete over HTTP."""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tinyolly_common.storage_sqlite import StorageSQLite

DASHBOARD = {"title": "T <b>", "panels": [
    {"type": "timeseries", "title": "two", "targets": [{"expr": "2"}]},
    {"type": "stat", "title": "s", "targets": [{"expr": "1"}], "gridPos": {"y": 9}}]}


@pytest.fixture
def client(tmp_path):
    from app.dependencies import get_storage
    from app.routers import dashboards

    storage = StorageSQLite(db_path=str(tmp_path / "t.db"), ttl=60)
    dashboards._dashboards.clear()
    app = FastAPI()
    app.include_router(dashboards.router)
    app.dependency_overrides[get_storage] = lambda: storage
    with TestClient(app) as c:
        yield c


def test_round_trip(client):
    created = client.post("/api/dashboards", json=DASHBOARD).json()
    assert created["title"] == "T <b>"
    url = f"/api/dashboards/{created['id']}"
    assert [d["id"] for d in client.get("/api/dashboards").json() if not d["builtin"]] == [created["id"]]
    model = client.get(url).json()
    assert [p["unsupported"] for p in model["sections"][0]["panels"]] == [None, "panel type 'stat' is not supported"]
    exported = client.get(url + "/export")
    assert exported.json() == DASHBOARD and "attachment" in exported.headers["content-disposition"]

    now = time.time()
    body = {"start": now - 60, "end": now, "step": 30, "panels": [1, 2]}
    data = client.post(url + "/data", json=body).json()["data"]
    assert list(data["panels"]) == ["1"] and [v for _, v in data["panels"]["1"]["series"][0]["values"]] == ["2"] * 3

    assert client.delete(url).status_code == 200
    assert client.get(url).status_code == 404 and client.delete(url).status_code == 404


@pytest.mark.parametrize("content,status", [
    (b"not json", 400), (b"[]", 400), (b'{"panels": 1}', 400), (b"[" * 100_000, 400), (b" " * (1024 * 1024 + 1), 413),
])
def test_bad_imports(client, content, status):
    assert client.post("/api/dashboards", content=content).status_code == status


def test_bad_data_requests(client):
    url = f"/api/dashboards/{client.post('/api/dashboards', json=DASHBOARD).json()['id']}/data"
    now = time.time()
    for body in ({}, {"start": now, "end": now - 1, "step": 5}, {"start": now - 60, "end": now, "step": 0},
                 {"start": now - 86000, "end": now, "step": 1}, {"start": "x", "end": now, "step": 5},
                 {"start": now - 60, "end": now, "step": 5, "selections": 3}):
        assert client.post(url, json=body).status_code == 400, body


def test_the_number_kept_is_limited(client):
    for _ in range(20):
        assert client.post("/api/dashboards", json=DASHBOARD).status_code == 200
    assert client.post("/api/dashboards", json=DASHBOARD).status_code == 400


def test_builtins_are_always_there_and_cannot_be_deleted(client):
    listed = client.get("/api/dashboards").json()
    assert [(d["id"], d["builtin"]) for d in listed] == [("builtin-otel-collector", True), ("builtin-tinyolly-red", True), ("builtin-agentgateway", True)]
    for entry in listed:
        url = f"/api/dashboards/{entry['id']}"
        model = client.get(url).json()
        assert model["builtin"] and client.get(url + "/export").status_code == 200
        assert client.delete(url).status_code == 400


def test_every_builtin_panel_is_supported_and_parses(client):
    from tinyolly_common.promql.macros import builtin_variables, expand
    from tinyolly_common.promql.parser import parse

    values = {"service": ["a", "b"], **builtin_variables(15, 900)}
    for entry in client.get("/api/dashboards").json():
        for section in client.get(f"/api/dashboards/{entry['id']}").json()["sections"]:
            for panel in section["panels"]:
                assert panel["unsupported"] is None, panel["title"]
                for target in panel["targets"]:
                    parse(expand(target["expr"], values))


def test_build_context_copy_matches_the_source_folder():
    from pathlib import Path

    app = Path(__file__).resolve().parents[1]
    source = app.parents[2] / "dashboards"
    copies = {p.name: p.read_text() for p in (app / "dashboards").glob("*.json")}
    assert copies == {p.name: p.read_text() for p in source.glob("*.json")}, "run scripts/sync-dashboards.sh"
