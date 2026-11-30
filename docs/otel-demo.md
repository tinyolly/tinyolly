---
title: "2. Add the Demo"
description: "Add the OpenTelemetry Demo (Astronomy Shop), a web shop of many services with a load generator, sending to TinyOlly."
---

# 2. Add the Demo

This page adds the OpenTelemetry Demo (Astronomy Shop). It is a web shop of many services with a load generator, sending to TinyOlly.

```bash
./k8s-otel-demo/01-deploy-otel-demo-helm.sh
kubectl get pods
kubectl port-forward svc/frontend-proxy 8080:8080 >/tmp/pf-shop.log 2>&1 &
```

When you are done, stop the port-forward:

```bash
pkill -f "port-forward svc/frontend-proxy"
```

The first run pulls images for a few minutes. The shop is at [http://localhost:8080](http://localhost:8080).

## What you should see

Within a couple of minutes, services, traces and the service map fill in at [http://localhost:5005](http://localhost:5005).

[![TinyOlly service map of the OpenTelemetry Demo](images/ui-otel-service-map.png)](images/full/ui-otel-service-map.png)

A few errors in the first minutes are normal while pods start.

Next: [Add AI SRE](ai-sre.md)
