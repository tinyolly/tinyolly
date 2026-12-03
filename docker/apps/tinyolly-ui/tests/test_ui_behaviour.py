"""Low-cardinality metric labels, websocket broadcast, admin stats."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.middleware import setup_middleware
from app.managers.websocket import ConnectionManager


class _M:
    def add(self, *a, **k):
        self.last = (a, k)


@pytest.fixture
def app_client(monkeypatch):
    from app.core import middleware
    rec = {k: _M() for k in ("request_counter", "response_time_histogram", "error_counter")}
    monkeypatch.setattr(middleware, "get_metrics", lambda: {**rec, "response_time_histogram": type("H", (), {"record": lambda *a, **k: None})()})
    app = FastAPI()
    setup_middleware(app)
    calls = []

    @app.post("/api/reset")
    async def reset():
        calls.append(1)
        return {"ok": True}

    @app.post("/v1/traces")
    async def ingest():
        return {"ok": True}

    @app.get("/api/traces/{trace_id}")
    async def trace(trace_id: str):
        return {"id": trace_id}

    return TestClient(app), calls, rec


def test_metric_endpoint_label_is_the_route_template(app_client):
    c, _, rec = app_client
    c.get("/api/traces/abc123")
    assert rec["request_counter"].last[0][1]["endpoint"] == "/api/traces/{trace_id}"
    c.get("/wp-admin/setup.php?x=1")
    assert rec["request_counter"].last[0][1]["endpoint"] == "unmatched"


# ---- cross-site guard -----------------------------------------------------------------------------------
def test_cross_site_posts_are_refused_but_scripts_and_same_origin_pass(app_client):
    c, calls, _ = app_client
    assert c.post("/api/reset", headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/reset", headers={"origin": "null"}).status_code == 403
    assert c.post("/api/reset", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert calls == []                                               # the handler never ran
    assert c.post("/api/reset").status_code == 200                   # curl / MCP / SRE: no Origin
    assert c.post("/api/reset", headers={"origin": "http://testserver"}).status_code == 200   # the UI itself
    assert c.get("/api/traces/x", headers={"origin": "https://evil.example"}).status_code == 200
    r = c.get("/api/traces/x", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers           # no CORS: other sites cannot read responses


# ---- websocket manager ----------------------------------------------------------------------------------
class _WS:
    def __init__(self, mgr=None, drop=None):
        self.mgr, self.drop = mgr, drop

    async def send_json(self, m):
        if self.mgr and self.drop:      # another task connects/disconnects while we are mid-broadcast
            self.mgr.active_connections.add(object())
            self.mgr.active_connections.discard(self.drop)


def test_broadcast_survives_set_mutation_during_iteration():
    mgr = ConnectionManager()
    a, b = _WS(), _WS()
    a.mgr, a.drop = mgr, b
    mgr.active_connections.update({a, b})
    asyncio.run(mgr.broadcast({"x": 1}))        # used to raise "Set changed size during iteration"


# ---- admin hooks ----------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_admin_stats_serialises_fractional_percent_and_reset_clears(tmp_path):
    """Regression: /admin/stats 500'd as soon as any metric existed (percent_used is a float, model said int)."""
    import time

    from app.routers import admin
    from tinyolly_common.storage_sqlite import StorageSQLite
    st = StorageSQLite(db_path=str(tmp_path / "t.db"), ttl=60)
    st.max_cardinality = 7
    await st.store_metrics([{"name": "m", "type": "gauge", "value": 1, "timestamp": time.time()}])
    stats = await admin.admin_stats(storage=st)
    assert stats["cardinality"]["percent_used"] == pytest.approx(14.29)
    from models import AdminStatsResponse
    AdminStatsResponse(**stats)                       # the response model must accept it
    out = await admin.admin_reset(storage=st)
    assert out["removed"]["metrics_series"] == 1
    assert (await st.get_metric_names()) == []
