# Dashboards

Every `*.json` here is built into TinyOlly: it is always listed in the **Dashboards** tab and cannot be deleted there.
They are ordinary Grafana-style JSON, using only what [TinyOlly supports](../docs/promql.md#dashboards).

| File | Shows |
|---|---|
| `tinyolly-red.json` | Requests, errors and duration per service |
| `agentgateway.json` | agentgateway add-on: traffic, LLM tokens and latency, MCP calls (empty without the add-on) |
| `otel-collector.json` | TinyOlly's own collector: received, exported, refused, queue, CPU and memory |

To write a new one, see [Build a dashboard](../docs/dashboards.md). After editing or adding one, run `scripts/sync-dashboards.sh` (the UI image is built from `docker/`, so it needs its
own copy), then rebuild the UI. `misc/k8s/04-rebuild+deploy-ui.sh` runs the sync for you.
