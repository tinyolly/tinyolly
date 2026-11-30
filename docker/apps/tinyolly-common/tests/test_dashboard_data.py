"""Variables and panels of a dashboard, over a real store."""
import time

import pytest
import pytest_asyncio

from tinyolly_common.dashboard_data import ALL, dashboard_data, legend
from tinyolly_common.dashboard_model import normalize

NOW = float(int(time.time()))


def attrs(d):
    return [{"key": k, "value": {"stringValue": v}} for k, v in d.items()]


@pytest_asyncio.fixture
async def db(storage):
    for ns, pod in (("a", "p1"), ("a", "p2"), ("b.c", "p3")):
        await storage.store_metrics({"resourceMetrics": [{
            "resource": {"attributes": attrs({"k8s.namespace.name": ns, "k8s.pod.name": pod})},
            "scopeMetrics": [{"metrics": [
                {"name": name, "gauge": {"dataPoints": [
                    {"timeUnixNano": str(int((NOW - 5) * 1e9)), "asInt": "1"}]}} for name in ("build_info", "up")]}]}]})
    return storage.db_path


def query_var(name, query, **extra):
    return {"name": name, "type": "query", "query": query, "multi": True, "includeAll": True, **extra}


def model(variables, *exprs, legend_format="{{pod}}"):
    return normalize({"templating": {"list": variables}, "panels": [
        {"type": "timeseries", "title": e, "gridPos": {"y": i}, "targets": [{"expr": e, "legendFormat": legend_format}]}
        for i, e in enumerate(exprs)]})


VARIABLES = [
    query_var("namespace", "label_values(build_info,namespace)"),
    query_var("gateway", 'query_result(label_join(build_info{namespace=~"$namespace"}, "gw", "/", "namespace", "pod"))',
              regex='/.*gw="([^"]+).*/'),
]


def run(db, m, selections=None):
    return dashboard_data(db, m, selections or {}, {1, 2, 3}, NOW - 60, NOW, 15)


@pytest.mark.asyncio
async def test_variables_chain_and_default_to_all(db):
    result = run(db, model(VARIABLES, 'up{namespace=~"$namespace"}'))
    assert [(v["name"], v["options"], v["selected"]) for v in result["variables"]] == [
        ("namespace", ["a", "b.c"], ALL), ("gateway", ["a/p1", "a/p2", "b.c/p3"], ALL)]
    assert [s["name"] for s in result["panels"]["1"]["series"]] == ["p1", "p2", "p3"]
    assert result["panels"]["1"]["series"][0]["values"][-1] == [NOW, "1"]


@pytest.mark.asyncio
async def test_selection_filters_later_variables_and_panels(db):
    result = run(db, model(VARIABLES, 'up{namespace=~"$namespace"}'), {"namespace": ["b.c", "nope"]})
    assert result["variables"][0]["selected"] == ["b.c"]
    assert result["variables"][1]["options"] == ["b.c/p3"]
    assert [s["name"] for s in result["panels"]["1"]["series"]] == ["p3"]


@pytest.mark.asyncio
async def test_panels_say_why_they_are_empty(db):
    variables = [query_var("ns", "label_values(missing_metric,namespace)"), {"name": "c", "type": "custom"}]
    result = run(db, model(variables, 'up{namespace=~"$ns"}', 'rate(nothing_total[1m])', 'up{pod="$c"}'))
    panels = result["panels"]
    assert panels["1"]["errors"] == ["variable $ns has no values (label_values(missing_metric,namespace))"]
    assert panels["2"] == {"series": [], "errors": [], "notes": ["not stored: nothing_total"]}
    assert "unsupported: 'custom' variables" in panels["3"]["errors"][0]


@pytest.mark.asyncio
async def test_bad_and_unsupported_queries_are_reported_per_panel(db):
    panels = run(db, model([], "abs(up)", "up{", "up"))["panels"]
    assert panels["1"]["errors"] == ["unsupported: function 'abs'"]
    assert panels["2"]["errors"] and panels["3"]["series"]


def test_legend():
    assert legend("{{ ns }}/{{pod}} x", {"ns": "a"}) == "a/ x"
    assert legend("", {"__name__": "up", "a": "1"}) == 'up{a="1"}'
    assert legend("__auto", {}) == "{}"
