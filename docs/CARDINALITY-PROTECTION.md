---
title: "Cardinality Protection"
description: "Limits on metric names and series, environment variables, Docker and Kubernetes configuration"
---

# Cardinality Protection

<div align="center">
  <a href="images/spans.png"><img src="images/spans.png" alt="Cardinality Protection" width="600"></a>
  <p><em>Span waterfall showing distributed trace complexity</em></p>
</div>

---

TinyOlly includes built-in protection against metric cardinality explosion with configurable limits on unique metric names and on the series of each metric.

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_METRIC_CARDINALITY` | 1000 | Maximum unique metric names |
| `MAX_SERIES_PER_METRIC` | 2000 | Maximum series (distinct resource and attribute combinations) per metric. New series beyond it are dropped; existing ones keep updating |
| `SQLITE_TTL_SECONDS` | 1800 | Data retention in seconds (alias: `REDIS_TTL`) |

### Kubernetes Deployment

Update `k8s/tinyolly-otlp-receiver.yaml`:

```yaml
env:
  - name: MAX_METRIC_CARDINALITY
    value: "2000"  # Increase limit
  - name: SQLITE_TTL_SECONDS
    value: "3600"  # 1 hour retention
```

## Monitoring

The UI displays cardinality warnings when approaching the limit:
- **Yellow Warning:** 70-90% of limit reached
- **Red Alert:** 90%+ of limit reached

Check current cardinality via the API:

```bash
curl http://localhost:5005/api/stats
```

Response:
```json
{
  "traces": 145,
  "logs": 892,
  "metrics": 850,
  "metrics_max": 1000,
  "metrics_dropped": 23
}
```
