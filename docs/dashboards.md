---
title: "Build a Dashboard"
description: "How an AI assistant builds a TinyOlly dashboard: find metrics, write the Grafana-style JSON, import it, check every panel returns data, make it built in"
---

# Build a dashboard

TinyOlly has no dashboard editor. A dashboard is a Grafana-style JSON file, and the expected way to make one is to ask an AI assistant to write it. This page is what the assistant needs.

Give it this page and a request such as:

> Read docs/dashboards.md. Build a TinyOlly dashboard for the checkout service: request rate, errors and p95 duration. Import it into http://localhost:5005 and check every panel returns data.

The assistant needs to call TinyOlly's HTTP API (for example with `curl`). The [MCP server](mcp.md) is read-only and cannot import dashboards.

## 1. Find the metrics

Use only metric and label names that are stored. Do not guess them.

```bash
curl -s http://localhost:5005/api/v1/label/__name__/values                      # metric names
curl -s http://localhost:5005/api/v1/query --data-urlencode 'query=<metric>'    # labels and current values
```

[How stored metrics become series](promql.md#how-stored-metrics-become-series) explains the names: a histogram is `name_bucket`, `name_sum` and `name_count`.

## 2. Write the JSON

A complete example with one variable, one row and one panel:

```json
{
  "title": "Service requests",
  "time": {"from": "now-15m", "to": "now"},
  "refresh": "30s",
  "templating": {"list": [
    {"name": "service", "label": "Service", "type": "query", "multi": true, "includeAll": true,
     "query": "label_values(traces_span_metrics_calls, service_name)"}
  ]},
  "panels": [
    {"type": "row", "title": "Rate", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 1}, "panels": []},
    {"type": "timeseries", "title": "Requests per second", "gridPos": {"x": 0, "y": 1, "w": 12, "h": 8},
     "fieldConfig": {"defaults": {"unit": "reqps"}, "overrides": []},
     "targets": [
       {"refId": "A",
        "expr": "sum by (service_name) (rate(traces_span_metrics_calls{service_name=~\"$service\"}[$__rate_interval]))",
        "legendFormat": "{{service_name}}"}
     ]}
  ]
}
```

Rules:

- **Panels:** `timeseries` and `row` only. No `transformations`, and `fieldConfig.overrides` must be empty.
- **Layout:** `gridPos` on a grid 24 columns wide.
- **Queries:** a [subset of PromQL](promql.md#what-is-supported). There is no `+`, `-`, `or`, `topk`, `without` or `offset`.
- **Units, legends, variables, macros:** see [what dashboards support](promql.md#dashboards).
- **Series:** each panel draws only the 8 with the highest peaks, so aggregate with `sum by (...)`.

## 3. Import and check

Importing does not mean the panels work. Import, then ask TinyOlly for each panel's data:

```bash
python3 - dashboard.json <<'PY'
import json, sys, time, urllib.request
base = "http://localhost:5005/api/dashboards"
def call(url, body=None):
    data = None if body is None else json.dumps(body).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"})))
new = call(base, json.load(open(sys.argv[1])))["id"]
panels = [p for s in call(f"{base}/{new}")["sections"] for p in s["panels"]]
now = time.time()
data = call(f"{base}/{new}/data", {"start": now - 900, "end": now, "step": 15, "panels": [p["id"] for p in panels]})["panels"]
for p in panels:
    got = data.get(str(p["id"]), {})
    print(p["title"], "|", p["unsupported"] or got.get("errors") or got.get("notes") or f'{len(got["series"])} series')
print("id:", new)
PY
```

Every line should show a series count. Anything else says why the panel is empty: an unsupported feature, a bad query, a variable with no values or a metric that is not stored. A panel of errors can be empty simply because nothing has failed.

Each import adds a new copy (20 at most). Remove the old one with `curl -X DELETE http://localhost:5005/api/dashboards/<id>`. Imports are held in memory and are lost when TinyOlly restarts.

## 4. Make it built in

To keep a dashboard across restarts, ship it with TinyOlly:

1. Save it as `dashboards/<name>.json`. Its ID becomes `builtin-<name>`.
2. Run `./scripts/sync-dashboards.sh`.
3. Add it to the tables in `dashboards/README.md` and [PromQL & Dashboards](promql.md#built-in).
4. In `docker/apps/tinyolly-ui/tests/test_dashboards_api.py`, add the ID to the list of built-ins (ordered by title). If it has a variable not named `service`, add a sample value to `values` in the panel parsing test.
5. Run `(cd docker/apps/tinyolly-ui && pytest tests)`.
6. Rebuild the UI image and [redeploy](development.md#redeploy-on-kind).
