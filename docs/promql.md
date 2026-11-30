---
title: "PromQL Queries & Dashboards"
description: "The PromQL subset TinyOlly supports, how OTLP metrics map to series, the query box, the query API, accuracy testing and limits"
---

# PromQL queries and dashboards

TinyOlly answers a **subset** of PromQL over the metrics it already stores in SQLite. There is no Prometheus server: the parser, evaluator and charts are TinyOlly's own. Anything outside the subset returns an `unsupported: …` error instead of an approximate answer.

## Query box

Open the **Metrics** tab and expand **Explore with PromQL**.

[![A PromQL query graphed in the Metrics tab](images/ui-promql-graph.png)](images/full/ui-promql-graph.png)

- **Enter** runs the query; **Shift+Enter** adds a line.
- **Graph** draws up to 8 series. **Table** shows the latest value of up to 500.
- Typing a metric name suggests matching metrics: arrows to move, **Enter** or **Tab** to pick, **Esc** to close.

[![Table view of a histogram quantile per service](images/ui-promql-table.png)](images/full/ui-promql-table.png)

With the box empty (or from **Examples**), a list of sample queries opens. Arrow to one, then **Tab** to put it in the box or **Enter** to run it. A sample is listed only when its metric is stored; most need the OpenTelemetry Demo or an agentgateway setup.

[![Sample queries in a dropdown](images/ui-promql-samples.png)](images/full/ui-promql-samples.png)

## Dashboards

The **Dashboards** tab draws Grafana dashboard JSON with TinyOlly's own grid and charts. Three are built in. To add your own, choose **Import JSON** and pick a file (1 MB at most), for example the one shipped in the agentgateway Helm chart.

To create one, see [Build a dashboard](dashboards.md): there is no editor, an AI assistant writes the JSON.

### Built in

These are the files in the repository's `dashboards/` folder. They are always listed and cannot be deleted.

- **TinyOlly RED** (`tinyolly-red.json`): requests, errors and duration per service, from the span metrics TinyOlly's collector derives from traces. Server and consumer spans only. Each panel draws the 8 services with the highest peaks; pick services in the variable to see others.
- **agentgateway add-on** (`agentgateway.json`): requests, errors and duration through the gateway, LLM tokens and latency, MCP and tool calls. It stays empty unless the [AI agents add-on](ai-sre.md#optional-ai-agents-next-to-the-shop) is deployed.
- **OTel Collector** (`otel-collector.json`): what TinyOlly's collector accepts, sends, refuses and queues, plus its CPU, memory and uptime. It reads the collector's own `otelcol_*` metrics, which the default collector config sends every 10 seconds.

[![The built-in OTel Collector dashboard](images/ui-promql-collector.png)](images/full/ui-promql-collector.png)

[![An imported dashboard in the Dashboards tab](images/ui-promql-dashboard.png)](images/full/ui-promql-dashboard.png)

| Part | Support |
|---|---|
| Panels | `timeseries`, laid out by `gridPos`, and `row` (collapsible) |
| Units | `reqps`, `tps`, `bytes`, `s`, `ms`, `currencyUSD`, none; others show as plain numbers |
| Legends | `{{label}}` templates; each panel draws the 8 series with the highest peaks |
| Variables | `query` variables using `label_values(...)` or `query_result(...)` with a regex, multi-value and All; `datasource` is ignored |
| Macros | `$name`, `$__rate_interval`, `$__interval`, `$__range` |
| Time | range picker and refresh interval |

A panel that cannot be shown says why: an unsupported panel type, transformations or field overrides, an unsupported query, a variable with no values, or a metric that is not stored. There is no dashboard editor; **Export** downloads the JSON you imported.

### agentgateway

The agentgateway dashboard needs more than a default scrape setup may forward:

- **`agentgateway_build_info`** supplies its variables. The OpenTelemetry Prometheus receiver renames this info metric to `agentgateway_build`, so rename it back in the collector.
- **A `gateway_networking_k8s_io_gateway_name` label** on the scraped series, copied from the pod label.
- **The `xds`, `cgroup`, `process`, `tokio` and `request_duration` families** if your collector filters by name.

Its CPU and Memory panels use container metrics that TinyOlly's setup does not collect. Cost, time-to-first-token, per-token and inter-chunk panels stay empty unless the gateway emits those metrics, which needs a cost catalog and streaming requests. Each such panel names the metric that is not stored.

Imported dashboards are held in memory, not saved: they last until TinyOlly restarts (including a rebuild of the UI), then you import them again. Up to 20 can be loaded. The JSON is treated as untrusted: its text is only ever displayed as text, and nothing it names is fetched.

## What is supported

| Feature | Supported |
|---|---|
| Selectors | `name{label="v"}`, matchers `=` `!=` `=~` `!~`, range `[5m]` |
| Range functions | `rate`, `irate`, `increase` |
| Other functions | `histogram_quantile`, `label_join` |
| Aggregation | `sum`, `avg`, `min`, `max`, `count`, with optional `by (...)` |
| Operators | `*`, `/`, `==`, number literals, parentheses |
| Vector matching | `on (...)`, `group_left (...)` |

Not supported, among others: `+` `-` and the other comparisons, `and`/`or`/`unless`, `without`, `ignoring`, `group_right`, `bool`, `offset`, `@`, subqueries, `topk`, other functions, and selectors without a metric name.

Regular expressions are fully anchored, as in Prometheus, but use Python's syntax rather than RE2.

## How stored metrics become series

Dots and other characters that PromQL does not allow become underscores: `http.server.duration` is `http_server_duration`.

| OTLP type | Series |
|---|---|
| Gauge | `name` |
| Sum | `name` (no `_total` is added) |
| Histogram | `name_bucket{le}`, `name_sum`, `name_count`; there is no bare `name` |
| Exponential histogram | the same three, converted to explicit buckets |
| Summary | `name{quantile}`, `name_sum`, `name_count` |

Labels are the datapoint attributes, plus these from the resource:

| Label | Resource attribute |
|---|---|
| `namespace` | `k8s.namespace.name` |
| `pod` | `k8s.pod.name` |
| `job` | `service.name` (prefixed by `service.namespace/` when set) |
| `instance` | `service.instance.id` |

Things that behave differently from what you might expect:

- **Delta temporality:** `rate` and `increase` add up the deltas. A plain selector shows the latest delta, not a running total.
- **Exponential histograms:** if the bucket resolution changes within the queried range, the query returns an error.
- **Identical labels:** when two sources overlap in time with the same labels, each gets an extra `series_id` label so their values are not mixed.
- **Warm-up:** `rate(x[5m])` climbs for the first 5 minutes of data, while the window fills.
- **Lookback:** a plain selector shows a sample for up to 5 minutes.
- **History:** queries only reach as far back as retention does (30 minutes by default).
- **No variables here:** the query box and the query API do not expand `$__rate_interval` or `$name` (imported dashboards do). Write `[1m]` or similar.

## Query API

The endpoints follow the shape of the Prometheus HTTP API.

```bash
curl -s http://localhost:5005/api/v1/query --data-urlencode 'query=sum by (job) (rate(http_server_duration_count[5m]))'

curl -s http://localhost:5005/api/v1/query_range \
  --data-urlencode 'query=sum(rate(traces_span_metrics_calls[1m]))' \
  -d start=$(($(date +%s) - 900)) -d end=$(date +%s) -d step=15

curl -s http://localhost:5005/api/v1/label/__name__/values
curl -s -G http://localhost:5005/api/v1/label/pod/values --data-urlencode 'match[]=k8s_container_ready'
```

Errors return `{"status": "error", "errorType": ..., "error": ...}` with HTTP 400 (bad query), 422 (cannot be evaluated) or 503 (timeout or storage unavailable).

| Limit | Value |
|---|---|
| Time range | 24 hours |
| Points per series | 11,000 |
| Series per selector | 5,000 |
| Samples loaded per query | 5 million |
| Points in a response | 1 million |
| Run time | 10 s, checked between evaluation steps, so one large load can overrun it |
| Query text | 10,000 characters, 100 operators |
| Queries running at once | 2 (others wait) |

## Accuracy

- **Compared with Prometheus:** `scripts/promql-compare.py` loads identical samples into a throwaway Prometheus (a pinned release, checksum verified, run only on localhost) and into TinyOlly's evaluator, then compares every point. The data is deliberately awkward: jitter, gaps, counter resets, late and single samples, NaN, infinities and empty histograms. With 3.16.0 over 32 random seeds (22,400 queries), 22,335 gave the same values to within a relative 1e-9, 64 were rejected by both, and 1 differed. A snapshot of a running demo matched on all 15 queries.
- **The one difference:** floating-point results can differ in the last bit, so an exact `==` against a computed value, here a quantile landing on a bucket edge, can match at different points.
- **Not covered by that comparison:** delta temporality (Prometheus has no equivalent), the mapping from OTLP to series, and the query API's own formatting.
- **Feature by metric type:** `tests/test_promql_matrix.py` stores gauges, cumulative and delta sums, cumulative, delta and exponential histograms, and summaries, then checks results against values worked out by hand.
- **Edge cases:** `tests/test_promql_evaluator.py` covers counter resets, window-edge extrapolation, too few samples, quantile interpolation, divide by zero and matching errors.

```bash
python3 -m pytest docker/apps/tinyolly-common/tests -q -k promql
python3 scripts/promql-compare.py     # needs tinyolly-common importable; downloads Prometheus once (~110 MB)
```
