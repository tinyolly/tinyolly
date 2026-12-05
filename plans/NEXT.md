# What's next

Written 2026-12-05. Full plan: `../../tinyolly-plan.md` (outside the repo: decisions in §0, bugs in §3, order in §8).
Older plans were removed; `git log --diff-filter=D --stat -- plans/` finds them.

## Where things stand
Cleanup phases 1-5 are done.

| Repo (in `/Volumes/Code`) | Work |
|---|---|
| tinyolly | phases 1-5 |
| agentgateway-demo | TinyOlly script renames |
| istio-ambient-demo (moved 2026-12-05, old copy kept) | TinyOlly script renames |

2026-12-05: `./scripts/test-all.sh --stack` passed (88/88 stack checks) with the `full` demo load and a nearly full
database. Browser checks: reported as seeming to work; the service filter, metric dropdowns and template apply (403)
checks were not confirmed one by one.

Phase 5 (SQLite): pooled connections, response cache in process memory (`kv` table dropped, so a service map or
catalog view reset is forgotten when the UI restarts), PASSIVE checkpoint, page ceiling 10% above the cap, no vacuum
during reset, slow cleanup/reset logging, two-process test.

`istio-ambient-demo/docs/DELEGATION.md` still points to old `/Volumes/external/code/` paths.

## Remaining cleanup phases (on hold)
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
1. Cleanup on a nearly full database can still take several seconds (9.1 s and 4.7 s on 2026-12-05); ingest in the
   receiver waits behind it. Trimming in smaller batches is the next step.
2. One `POST /admin/reset` returned 500 (`database is locked`) on 2026-12-05 before the Phase 5 changes. Cause not
   confirmed; two full stack runs since then passed. Look for `SQLite ... took` warnings if it recurs.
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
