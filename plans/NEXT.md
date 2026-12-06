# What's next

Written 2026-12-05. Full plan: `../../tinyolly-plan.md` (outside the repo: decisions in §0, bugs in §3, order in §8).
Older plans were removed; `git log --diff-filter=D --stat -- plans/` finds them.

## Where things stand
Cleanup phases 1-6 are done. Phases 1-5 are on `main`; phase 6 is on `cleanup/phase6` until merged.
`agentgateway-demo` and `istio-ambient-demo` have the TinyOlly script renames on their `main`.

2026-12-05: `./scripts/test-all.sh --stack` passed (88/88 stack checks) on `cleanup/phase6`.

Phase 6: demo-visible bugs (plan §3 #15-24), per-metric series cap (`MAX_SERIES_PER_METRIC`, 2000), dead code,
metrics filtered by service with a Service column.

## Remaining cleanup phases
7. Consolidate and optimize (plan §4). Includes what phase 6 left from §2: drop the redundant `span_index` and
   `trace_logs` tables, legacy ingest key fallbacks, Chart.js (use `timeseries.js`), move CSS to `static/app.css`.
8. Document the code and docs.
9. agentgateway add-on as that repo's front door; remove its hard-coded LAN IP.
10. Industry catch-up (plan §7, ranked).

## Known filter limits
- The time window passed to metrics from a trace view is ignored; the "N total" header counts all metrics.
- Traces and Logs filter only the latest 1000 entries; Spans also filters in the API (latest 3000).
- Inferred (dashed) map nodes send no spans, so their filtered lists are empty.
- A filtered trace row keeps the whole trace's time and span count.

## Check first
1. Cleanup on a nearly full database can still take several seconds (up to 9.1 s seen on 2026-12-05); ingest in the
   receiver waits behind it. Trimming in smaller batches is the next step.
2. One `POST /admin/reset` returned 500 (`database is locked`) on 2026-12-05 before the Phase 5 changes. Cause not
   confirmed; later full stack runs passed. Look for `SQLite ... took` warnings if it recurs.
3. `agentgateway-demo/manifests/telemetry/metrics-collector.yaml` has collector 0.166.0 but not the agentgateway
   dashboard changes made in `agentgateway-demo/tinyolly/manifests/metrics-collector.yaml`.
4. The release workflow and a real image push have never run; a local multi-arch push needs QEMU in Colima.

## Open, not started
- **Decide:** `misc/k8s-core-only/` was marked "cut" in the plan (D1) but is still kept, documented and tested.
- Common tests sometimes print `Event loop is closed` thread warnings (tests that don't close pooled connections).
- Docs screenshots of the Metrics tab predate the Service column.
- **Trace waterfall accuracy:** fixtures; BigInt span timestamps; nest spans by parent; show spans beyond the first
  100; mark incomplete traces; minimum bar width; undefined CSS variable check; Jaeger diff; render test.
  `scripts/check-trace-integrity.py` already checks the stored data.
- **SRE agent:** `MAX_INVESTIGATIONS_PER_HOUR` (12) runs out during a demo shift (proposal: raise it in demo mode for
  the local model only; not agreed). Rerun the catalog-lock, catalog-bad-product and traffic-flood scenarios live.
- **Docs review:** pages beyond quickstart, otel-demo, ai-sre, ai-sre-details, scenarios and the new PromQL ones.
- **PromQL extras:** `+ -`, other comparisons, `topk`, `without`; stat and table panels; container CPU/memory metrics.
- **Security:** the UI API has no auth. Local use only.
- **Code review leftovers:** 2026-11-09 reviews listed about 50 reported, unverified findings (see git history).

## Gotchas
- `tinyolly-common` is baked into the `tinyolly/python-base` image: rebuild it, not just the UI or receiver
  (`k8s/04-rebuild-ui.sh` does for the UI; the receiver needs its own build).
- Before an SRE demo shift, let old errors age out or clear telemetry, or they cause false positives.
- The SRE agent pod has a 256Mi limit: don't run heavy scripts inside it.
- `scripts/make-otel-demo-images.py` injects `paymentFailure` into the running demo.
