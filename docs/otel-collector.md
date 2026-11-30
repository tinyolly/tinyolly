---
title: "OpenTelemetry Collector"
description: "The bundled collector, its config files, applying changes, bringing your own collector, OpAMP setup"
---

# OpenTelemetry Collector

<div align="center">
  <a href="../images/full/ui-collector.png"><img src="../images/ui-collector.png" alt="OpenTelemetry Collector Configuration" width="700"></a>
  <p><em>OpenTelemetry Collector configuration management via OpAMP</em></p>
</div>

---

TinyOlly uses the [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/) as the telemetry ingestion and shipping layer. The collector receives telemetry from your applications and forwards it to TinyOlly's OTLP receiver.

## OpenTelemetry Collector + OpAMP Config Page

TinyOlly includes a web interface for managing OpenTelemetry Collector configurations via the OpAMP (Open Agent Management Protocol). Access this page through the **"OpenTelemetry Collector + OpAMP Config"** tab in the TinyOlly UI.

**Features:**
- View current configuration from connected collectors
- Apply configuration changes with real-time validation
- Browse configuration templates for common use cases
- Monitor OpAMP server status and connected agents
- Preview configuration diffs before applying

**Requirements:**
- Your collector must be configured with the OpAMP extension (see [OpAMP Configuration](#opamp-configuration-optional) below)
- Collector must be connected to the OpAMP server

## Configuration

TinyOlly includes a sample collector configuration that you can customize for your needs. The configuration files are located at:

- Source of truth: `docker/otelcol-configs/config.yaml`
- `k8s/otelcol-configs/config.yaml` is a ConfigMap generated from it by `scripts/sync-k8s-configs.sh`

## Default Configuration

The default configuration includes:

- **OTLP Receivers**: Accepts telemetry on ports 4317 (gRPC) and 4318 (HTTP)
- **OpAMP Extension**: Enables remote configuration management via TinyOlly UI
- **Self-metrics**: the collector sends its own `otelcol_*` metrics to TinyOlly ([details](#the-collectors-own-metrics))
- **Span Metrics Connector**: Automatically generates RED metrics from traces
- **OTLP Exporter**: Forwards all telemetry to TinyOlly's OTLP receiver, batching it in the exporter's own `sending_queue` (the `batch` processor is deprecated; see [the OpenTelemetry migration guide](https://opentelemetry.io/blog/2026/collector-batching-migration/))

## The collector's own metrics

The built-in [OTel Collector dashboard](promql.md#dashboards) reads the collector's internal metrics, which the default config sends straight to TinyOlly every 10 seconds, outside the pipelines:

```yaml
service:
  telemetry:
    metrics:
      level: normal
      readers:
        - periodic:
            interval: 10000
            exporter:
              otlp:
                protocol: grpc
                endpoint: http://tinyolly-otlp-receiver:4343
```

If you replace the default config or run your own collector without this, the dashboard is empty. With your own collector, point `endpoint` at the TinyOlly receiver.

## Customization Examples

You can extend the collector configuration to add additional capabilities. The collector uses the `otel/opentelemetry-collector-contrib` image which includes:

- **Receivers**: OTLP, Prometheus, Jaeger, Zipkin, and many more
- **Processors**: Batch, Memory Limiter, Resource Detection, Tail Sampling, Filtering
- **Connectors**: Span Metrics, Service Graph
- **Exporters**: OTLP, Prometheus, Logging, and many more

For a complete list of available components, see the [OpenTelemetry Collector Contrib documentation](https://github.com/open-telemetry/opentelemetry-collector-contrib).

## Applying Changes

Either apply a config from the UI tab above (over OpAMP), or edit `docker/otelcol-configs/config.yaml`, regenerate the ConfigMaps and restart the collector:

```bash
./scripts/sync-k8s-configs.sh
kubectl apply -f k8s/otelcol-configs/
kubectl rollout restart deployment/otel-collector
```

## Using Your Own Collector

You can use your own OpenTelemetry Collector instance instead of the one bundled with TinyOlly. This is useful if you have an existing collector setup or want to test specific collector configurations.

Deploy the **core-only** version of TinyOlly (no bundled collector, with the OpAMP server for remote config):

```bash
cd misc/k8s-core-only
./01-deploy.sh        # ./02-cleanup.sh removes it
```

Then, configure your collector's OTLP exporter to send data to the TinyOlly Receiver:

- **Endpoint**: `tinyolly-otlp-receiver:4343` inside the cluster
- **Protocol**: gRPC
- **TLS**: Insecure (or configured as needed)

Example Exporter Configuration:
```yaml
exporters:
  otlp:
    endpoint: "tinyolly-otlp-receiver:4343"
    tls:
      insecure: true
```

## OpAMP Configuration (Optional)

The **OpenTelemetry Collector + OpAMP Config** page in the TinyOlly UI allows you to view and manage collector configurations remotely. To enable this feature, add the OpAMP extension to your collector config:

```yaml
extensions:
  opamp:
    server:
      ws:
        endpoint: ws://tinyolly-opamp-server:4320/v1/opamp

service:
  extensions: [opamp]
```

The default configuration template (located at `docker/otelcol-configs/config.yaml`) shows a complete example with OTLP receivers, OpAMP extension, exporter-side batching, and spanmetrics connector. Your collector will connect to the OpAMP server and receive configuration updates through the TinyOlly UI.