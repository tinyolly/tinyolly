# What's next

Written 2026-11-29. The older plans were removed; `git log --diff-filter=D --stat -- plans/` finds them.

## Just finished
PromQL subset, query box, query API and dashboards (see `docs/promql.md`, `dashboards/`). Collector at 0.166.0.
Imported dashboards live in memory on purpose. Metrics have their own share of the size cap.

## Check first
1. `./scripts/test-all.sh --stack` has not run since the retention and collector changes (~8 min; applies every preset
   to the running stack and may clear stored data, so ask first).
2. `database is locked` while ingesting (seen once in ~26 min on the demo, 2026-12-01). Mitigated, not root-caused: the
   receiver now answers lock errors with `UNAVAILABLE` so the collector resends, and only the receiver runs cleanup
   (the UI passes `cleanup=False`). 35 min clean afterwards. Still unknown: what held the lock (likely size trimming);
   add cleanup duration logging if it recurs.
3. `agentgateway-demo/manifests/telemetry/metrics-collector.yaml` has collector 0.166.0 but not the agentgateway
   dashboard changes made in `agentgateway-demo/tinyolly/manifests/metrics-collector.yaml`.

## Open, not started
- **Trace waterfall accuracy:** fixtures; BigInt span timestamps; nest spans by parent; show spans beyond the first
  100; mark incomplete traces; minimum bar width; undefined CSS variable check; Jaeger diff; render test.
  `scripts/check-trace-integrity.py` already checks the stored data.
- **SRE agent:** `MAX_INVESTIGATIONS_PER_HOUR` (12) runs out during a demo shift (proposal: raise it in demo mode for
  the local model only; not agreed). Rerun the catalog-lock, catalog-bad-product and traffic-flood scenarios live.
- **Docs review:** pages beyond quickstart, otel-demo, ai-sre, ai-sre-details, scenarios and the new PromQL ones.
- **PromQL extras:** `+ -`, other comparisons, `topk`, `without`; stat and table panels; container CPU/memory metrics.
- **Security:** the UI API allows any web origin (`allow_origins=["*"]`) with no auth. Local use only.
- **Code review leftovers:** 2026-11-09 reviews listed about 50 reported, unverified findings (see git history).

## Gotchas
- `tinyolly-common` is baked into the `tinyolly/python-base` image: rebuild it, not just the UI or receiver
  (`misc/k8s/04-rebuild+deploy-ui.sh` does for the UI; the receiver needs its own build).
- Before an SRE demo shift, let old errors age out or clear telemetry, or they cause false positives.
- The SRE agent pod has a 256Mi limit: don't run heavy scripts inside it.
- `scripts/make-otel-demo-images.py` injects `paymentFailure` into the running demo.
