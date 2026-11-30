import json

import pytest

from tinyolly_common.dashboard_model import DashboardError, normalize


def panel(title="p", y=0, x=0, **extra):
    return {"type": "timeseries", "title": title, "gridPos": {"x": x, "y": y, "w": 12, "h": 8},
            "fieldConfig": {"defaults": {"unit": "bytes"}, "overrides": []},
            "targets": [{"refId": "A", "expr": "up", "legendFormat": "{{pod}}"}], **extra}


def test_basic_shape():
    d = normalize({"title": "T", "time": {"from": "now-15m", "to": "now"}, "refresh": "30s",
                   "panels": [panel(description="d")]})
    assert d == {"title": "T", "time": 900, "refresh": 30, "variables": [], "sections": [
        {"title": None, "collapsed": False, "panels": [{
            "id": 1, "title": "p", "type": "timeseries", "description": "d", "unit": "bytes",
            "grid": {"x": 0, "y": 0, "w": 12, "h": 8},
            "targets": [{"refId": "A", "expr": "up", "legend": "{{pod}}", "instant": False}],
            "unsupported": None}]}]}


def test_defaults_and_wrapper():
    d = normalize({"dashboard": {"panels": []}})
    assert (d["title"], d["time"], d["refresh"], d["sections"], d["variables"]) == ("Untitled", 1800, 0, [], [])


@pytest.mark.parametrize("text,seconds", [("now-90s", 90), ("now-5m", 300), ("now-2h", 7200), ("now-1d", 86400),
                                          ("2020-01-01", 1800), (None, 1800), (5, 1800)])
def test_time(text, seconds):
    assert normalize({"panels": [], "time": {"from": text}})["time"] == seconds


@pytest.mark.parametrize("text,seconds", [("10s", 10), ("1m", 60), ("", 0), (False, 0), ("often", 0)])
def test_refresh(text, seconds):
    assert normalize({"panels": [], "refresh": text})["refresh"] == seconds


def test_rows_make_sections_in_grid_order():
    d = normalize({"panels": [
        panel("late", y=20),
        {"type": "row", "title": "R2", "collapsed": True, "gridPos": {"x": 0, "y": 30, "w": 24, "h": 1},
         "panels": [panel("hidden-b", y=31, x=12), panel("hidden-a", y=31)]},
        panel("top", y=0),
        {"type": "row", "title": "R1", "gridPos": {"x": 0, "y": 10, "w": 24, "h": 1}, "panels": []},
    ]})
    assert [(s["title"], s["collapsed"], [p["title"] for p in s["panels"]]) for s in d["sections"]] == [
        (None, False, ["top"]), ("R1", False, ["late"]), ("R2", True, ["hidden-a", "hidden-b"])]
    assert sorted(p["id"] for s in d["sections"] for p in s["panels"]) == [1, 2, 3, 4]


def test_unsupported_panels_say_why():
    cases = [
        ({"type": "stat"}, "panel type 'stat' is not supported"),
        ({"transformations": [{"id": "merge"}]}, "transformations are not supported"),
        ({"fieldConfig": {"overrides": [{"matcher": {}}]}}, "field overrides are not supported"),
        ({"targets": []}, "panel has no query"),
        ({"targets": [{"expr": "up", "hide": True}]}, "panel has no query"),
    ]
    for extra, reason in cases:
        result = normalize({"panels": [panel(**extra)]})["sections"][0]["panels"][0]
        assert result["unsupported"] == reason, extra


def test_grid_is_clamped():
    def grid(g):
        return normalize({"panels": [panel() | {"gridPos": g}]})["sections"][0]["panels"][0]["grid"]

    assert grid({"x": 30, "y": -1, "w": 99, "h": 0}) == {"x": 23, "y": 0, "w": 1, "h": 1}
    assert grid({"x": 4, "y": 10**9, "w": 40, "h": 10**9}) == {"x": 4, "y": 10000, "w": 20, "h": 100}
    assert grid("junk") == {"x": 0, "y": 0, "w": 12, "h": 8}
    assert grid({"x": "a", "w": None}) == {"x": 0, "y": 0, "w": 12, "h": 8}


def test_variables():
    d = normalize({"panels": [], "templating": {"list": [
        {"name": "datasource", "type": "datasource", "query": "prometheus"},
        {"name": "ns", "type": "query", "query": {"query": "label_values(x,ns)"}, "multi": True, "includeAll": True,
         "label": "Namespace"},
        {"name": "gw", "type": "query", "query": "query_result(x)", "regex": "/a/", "allValue": ".*", "hide": 2},
        {"name": "c", "type": "custom", "query": "a,b"},
        {"name": "bad name", "type": "query"},
        "junk",
    ]}})
    assert d["variables"] == [
        {"name": "ns", "type": "query", "label": "Namespace", "query": "label_values(x,ns)", "regex": "",
         "multi": True, "includeAll": True, "allValue": None, "hide": False},
        {"name": "gw", "type": "query", "label": "gw", "query": "query_result(x)", "regex": "/a/",
         "multi": False, "includeAll": False, "allValue": ".*", "hide": True},
        {"name": "c", "type": "custom", "label": "c", "query": "a,b", "regex": "",
         "multi": False, "includeAll": False, "allValue": None, "hide": False},
    ]


def test_wrong_types_are_tolerated_and_strings_truncated():
    d = normalize({"title": "x" * 500, "templating": "no", "time": [], "panels": [
        None, 5, panel(title=7, description=None, fieldConfig=None, targets=["x", {"expr": 3}, {"expr": "e" * 20000}])]})
    assert len(d["title"]) == 200
    p = d["sections"][0]["panels"][0]
    assert (p["title"], p["description"], p["unit"]) == ("", "", "")
    assert [len(t["expr"]) for t in p["targets"]] == [10000]
    json.dumps(d)


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"panels": "no"}, {"panels": [panel()] * 201},
                                 {"panels": [], "templating": {"list": [{}] * 31}},
                                 {"panels": [{"type": "row", "panels": [panel()] * 201}]}])
def test_rejected(bad):
    with pytest.raises(DashboardError):
        normalize(bad)
