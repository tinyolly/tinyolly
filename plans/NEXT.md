# What's next

Written 2026-12-05. Full plan: `../../tinyolly-plan.md` (outside the repo: decisions in §0, bugs in §3, order in §8).
Older plans were removed; `git log --diff-filter=D --stat -- plans/` finds them.

## Where things stand
Cleanup phases 1-4 are done. Nothing is pushed or merged to `main`; stay on branches until fully tested.

| Repo (in `/Volumes/Code`) | Branch | HEAD |
|---|---|---|
| tinyolly | `cleanup/phase2` | 9ce067a |
| agentgateway-demo | `cleanup/tinyolly-renames` | 8dccfed |
| istio-ambient-demo (moved 2026-12-05, old copy kept) | `cleanup/tinyolly-renames` | 275fb74 |

2026-12-05: stack started on kind from fresh builds, all pods ready, UI answered 200. Browser checks: reported as
seeming to work; the service filter, metric dropdowns and template apply (403) checks were not confirmed one by one.

`istio-ambient-demo/docs/DELEGATION.md` still points to old `/Volumes/external/code/` paths.

## Cleanup phases (on hold)
5. SQLite: plan #7 and #9 look covered by 4bf0a85. Left: PASSIVE WAL checkpoint, long-lived connections, cache out of
   the kv table, `max_page_count` headroom, `_cache_set_json` lock, multi-process test.
6. Demo-visible bugs and dead code.
7. Consolidate and optimize.
8. Document the code and docs.
9. agentgateway add-on as that repo's front door; remove its hard-coded LAN IP.
10. Industry catch-up (plan §7, ranked).

## Known filter limits
- Traces and Logs filter only the latest 1000 entries; Spans also filters in the API (latest 3000).
- Inferred (dashed) map nodes send no spans, so their filtered lists are empty.
- A filtered trace row keeps the whole trace's time and span count.

## Check first
1. `./scripts/test-all.sh --stack` has not run since the retention and collector changes (~8 min; applies every preset
   to the running stack and may clear stored data, so ask first).
2. `database is locked` while ingesting (seen once in ~26 min on the demo, 2026-12-01). Mitigated, not root-caused: the
   receiver now answers lock errors with `UNAVAILABLE` so the collector resends, and only the receiver runs cleanup
   (the UI passes `cleanup=False`). 35 min clean afterwards. Still unknown: what held the lock (likely size trimming);
   add cleanup duration logging if it recurs.
3. `agentgateway-demo/manifests/telemetry/metrics-collector.yaml` has collector 0.166.0 but not the agentgateway
   dashboard changes made in `agentgateway-demo/tinyolly/manifests/metrics-collector.yaml`.
4. The release workflow and a real image push have never run; a local multi-arch push needs QEMU in Colima.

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
  (`k8s/04-rebuild-ui.sh` does for the UI; the receiver needs its own build).
- Before an SRE demo shift, let old errors age out or clear telemetry, or they cause false positives.
- The SRE agent pod has a 256Mi limit: don't run heavy scripts inside it.
- `scripts/make-otel-demo-images.py` injects `paymentFailure` into the running demo.
