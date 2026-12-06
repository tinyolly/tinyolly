---
title: "Metrics & Cardinality explorer"
description: "Metrics tab, cardinality explorer, exporting series, cardinality protection"
---

# Metrics & Cardinality explorer

TinyOlly provides a powerful interface for analyzing OpenTelemetry metrics, with specific tools designed to help you understand the shape and cardinality of your telemetry data.

## PromQL queries

The **Explore with PromQL** box at the top of the tab graphs or tabulates a query, suggests metric names and offers samples. See [PromQL Queries](promql.md).

## Metrics Table

The metrics table offers a dense, high-information view of all ingested metrics.

[![Metrics Table](images/metrics.png)](images/metrics.png)

Click the **Chart** button to visualize metric data over time:

[![Metrics Chart](images/metrics2.png)](images/metrics2.png)

Search `service:<name>` to list one service's metrics and chart only its data. The **Metrics** action on a service (map, catalog, trace and span views) fills this in for you.

### Key Columns

- **Name**: The full OTel metric name (e.g., `http.server.response.size`).
- **Service**: The service sending the metric; `+N` means N more (hover to list them).
- **Unit**: The unit of measurement (e.g., `By`, `ms`).
- **Type**: The metric type (Histogram, Sum, Gauge, etc.).
- **Resources**: Click to view the unique resource combinations associated with this metric.
- **Cardinality**: Shows the number of label dimensions vs the total number of unique time series (e.g., `8 labels / 185 series`).

---

## Cardinality Explorer

Clicking on the blue **Cardinality** link for any metric opens the **Cardinality Explorer**. This tool is essential for understanding "high cardinality" issues and exploring your data's dimensions.

### 1. Header Stats
- **Total Series (Historic)**: The total number of unique time series seen for this metric since startup (persisted in SQLite).
- **Active Series (1h)**: The count of series seen in the last hour.
- **Label Dimensions**: The number of unique label keys (e.g., `http.method`, `http.status_code`).

### 2. Label Analysis Table
This table helps you identify which labels are contributing most to your cardinality.

- **Label Name**: The key of the label.
- **Cardinality**: The number of unique values for this label.
- **Values (Top 5)**: A preview of the most common values.
    - If there are more than 5 values, a clickable **`...`** link expands the list to show all values inline.

### 3. Raw Active Series
A scrollable view of all active series in a PromQL-like syntax:

```promql
{container.id="...", http.method="GET", http.route="/api/traces", http.status_code="200", service.name="tinyolly-ui"}
{container.id="...", http.method="GET", http.route="/health", http.status_code="200", service.name="tinyolly-ui"}
```

### Export Actions
Use the buttons in the "Raw Active Series" section to export data for offline analysis:

- **Copy PromQL**: Copies the visible series list to your clipboard.
- **Download JSON**: Downloads the full series object as a JSON file.

---

## Cardinality Protection

TinyOlly includes built-in protection against cardinality explosions to prevent memory exhaustion during local development.

- **Hard Limit**: 1000 unique metric names (`MAX_METRIC_CARDINALITY`).
- **Visual Warning**: the Metrics tab shows `count/1000`, which turns red with a ⚠️ at 80% of the limit (the display assumes the default 1000).
- **Series Limit**: 2000 series per metric, meaning distinct resource and attribute combinations (`MAX_SERIES_PER_METRIC`). A metric labeled by something like a user ID stops growing there; other metrics are not affected.
- **Behavior**: new metric names, and new series of a full metric, are dropped and counted (`metrics_dropped` in `/api/stats`). Existing series keep updating.

See [Cardinality Protection](CARDINALITY-PROTECTION.md) for more details.
