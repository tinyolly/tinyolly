#!/usr/bin/env python3
"""Differential test: TinyOlly's PromQL subset against a throwaway Prometheus holding the same samples.

  scripts/promql-compare.py                      # synthetic data, no stack needed
  scripts/promql-compare.py --series dump.json   # samples exported from a running TinyOlly (see --export)
  scripts/promql-compare.py --export out.json --db /data/tinyolly.db NAME...   # write such a dump

Prometheus is a test oracle only; nothing in TinyOlly uses it. The pinned release is downloaded once into
~/.cache/tinyolly-promql-compare, checked against the release's sha256sums, run on 127.0.0.1 over a temporary
data directory and stopped afterwards. Needs the tinyolly-common package importable.
Delta temporality is not compared (Prometheus has no such thing), nor is the mapping from OTLP to series.
"""
import argparse
import collections
import hashlib
import json
import math
import platform
import random
import re
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from tinyolly_common.promql.errors import PromQLError
from tinyolly_common.promql.evaluator import Series, evaluate
from tinyolly_common.promql.parser import parse
from tinyolly_common.promql.source import SQLiteSource

VERSION = "3.16.0"
CACHE = Path.home() / ".cache" / "tinyolly-promql-compare"
NAME = "__name__"


def fetch_prometheus() -> Path:
    system = {"Darwin": "darwin", "Linux": "linux"}[platform.system()]
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}[platform.machine()]
    folder = f"prometheus-{VERSION}.{system}-{arch}"
    target = CACHE / folder
    if (target / "prometheus").exists() and (target / "promtool").exists():
        return target
    base = f"https://github.com/prometheus/prometheus/releases/download/v{VERSION}"
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / f"{folder}.tar.gz"
    print(f"downloading {base}/{archive.name}")
    urllib.request.urlretrieve(f"{base}/{archive.name}", archive)
    sums = urllib.request.urlopen(f"{base}/sha256sums.txt", timeout=30).read().decode()
    expected = {line.split()[1]: line.split()[0] for line in sums.splitlines() if line.strip()}[archive.name]
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    if actual != expected:
        archive.unlink()
        raise SystemExit(f"checksum mismatch for {archive.name}: {actual} != {expected}")
    target.mkdir(exist_ok=True)
    with tarfile.open(archive) as tar:
        for binary in ("prometheus", "promtool"):  # only these two members, to fixed paths
            (target / binary).write_bytes(tar.extractfile(f"{folder}/{binary}").read())
            (target / binary).chmod(0o755)
    archive.unlink()
    return target


# --- data ---

def grid(t: float) -> float:
    """Snap to 1/8 s: promtool truncates float seconds to milliseconds, and eighths survive that exactly."""
    return round(t * 8) / 8

def synthetic(rng: random.Random, start: int, end: int) -> list:
    """Awkward series: jitter, gaps, resets, late starts, single samples, NaN, infinities, empty histograms."""
    out = []

    def times():
        style = rng.choice(["regular", "jitter", "gaps", "late", "early_stop", "sparse", "one"])
        interval = rng.choice([5, 10, 15, 30])
        t = start + rng.random() * interval
        stop = end
        if style == "late":
            t = start + (end - start) * rng.uniform(0.3, 0.8)
        if style == "early_stop":
            stop = start + (end - start) * rng.uniform(0.3, 0.8)
        if style == "one":
            return [grid(rng.uniform(start, end))]
        result = []
        while t < stop:
            result.append(grid(t))
            step = interval
            if style == "jitter":
                step = interval * rng.uniform(0.5, 1.5)
            if style == "sparse":
                step = interval * rng.randint(4, 12)
            if style == "gaps" and rng.random() < 0.05:
                step = rng.uniform(60, 500)
            t += max(step, 0.5)
        return result

    def counter(n):
        value = rng.choice([0.0, 1.0, 5.0, 1e6, float(rng.randint(0, 1000))])
        values = []
        for _ in range(n):
            value += rng.choice([0, 1, rng.randint(0, 50), rng.random() * 10])
            if rng.random() < 0.03:
                value = float(rng.randint(0, 5))  # reset
            values.append(value)
        return values

    labels_for = [{"job": j, "inst": str(i), "code": c} for j in ("api", "web") for i in range(3) for c in ("200", "500")]
    for labels in labels_for:
        ts = times()
        out.append(({NAME: "c_total", **labels}, ts, counter(len(ts))))
        ts = times()
        gauge = [rng.choice([rng.uniform(-100, 100), float(rng.randint(-3, 3))]) for _ in ts]
        if labels["code"] == "500":
            gauge = [rng.choice([v, v, v, math.nan, math.inf, -math.inf]) if rng.random() < 0.1 else v for v in gauge]
        out.append(({NAME: "g", **labels}, ts, gauge))
    bounds = ["0.1", "0.5", "1.0", "2.5", "+Inf"]
    for job in ("api", "web"):
        for i in range(3):
            ts = times()
            running = [0.0] * len(bounds)
            columns = [[] for _ in bounds]
            idle = rng.random() < 0.2
            for _ in ts:
                per_bucket = [0 if idle else rng.choice([0, 0, 1, rng.randint(0, 9)]) for _ in bounds]
                if rng.random() < 0.02:
                    running = [0.0] * len(bounds)
                running = [r + sum(per_bucket[: k + 1]) for k, r in enumerate(running)]
                for column, value in zip(columns, running, strict=True):
                    column.append(value)
            for le, column in zip(bounds, columns, strict=True):
                out.append(({NAME: "h_bucket", "job": job, "inst": str(i), "le": le}, ts, column))
    for job in ("api", "web"):
        for i in range(3):
            ts = [grid(start + k * 15 + 0.25) for k in range((end - start) // 15)]
            out.append(({NAME: "info", "job": job, "inst": str(i), "zone": f"z{i % 2}"}, ts, [1.0] * len(ts)))
    return out


# --- queries ---

def queries(rng: random.Random, count: int) -> list:
    windows = ["10s", "30s", "45s", "1m", "90s", "2m", "5m", "10m"]
    quantiles = ["-0.5", "0", "0.1", "0.25", "0.5", "0.9", "0.95", "0.99", "1", "1.5"]

    def matchers():
        pool = ['job="api"', 'job!="api"', 'code=~"5.."', 'code!~"2.*"', 'inst=~"0|2"', 'inst=""', 'nope=""']
        chosen = rng.sample(pool, rng.choice([0, 0, 1, 1, 2]))
        return "{" + ",".join(chosen) + "}" if chosen else ""

    def by(labels):
        chosen = rng.sample(labels, rng.randint(0, len(labels)))
        return f" by ({', '.join(chosen)})" if chosen else ""

    def vector(depth=0):
        kinds = ["selector", "range", "range"] + (["agg", "agg", "scalar", "vv", "quantile", "join"] if depth < 2 else [])
        kind = rng.choice(kinds)
        if kind == "selector":
            return f"{rng.choice(['c_total', 'g'])}{matchers()}"
        if kind == "range":
            func = rng.choice(["rate", "irate", "increase"])
            return f"{func}({rng.choice(['c_total', 'c_total', 'g'])}{matchers()}[{rng.choice(windows)}])"
        if kind == "agg":
            return f"{rng.choice(['sum', 'avg', 'min', 'max', 'count'])}{by(['job', 'inst', 'code'])} ({vector(depth + 1)})"
        if kind == "scalar":
            op, number = rng.choice(["*", "/", "=="]), rng.choice(["0", "1", "2", "0.5", "100"])
            inner = vector(depth + 1)
            return f"({inner}) {op} {number}" if rng.random() < 0.6 else f"{number} {op} ({inner})"
        if kind == "join":
            return f'label_join({vector(depth + 1)}, "joined", "-", "job", "inst", "missing")'
        if kind == "quantile":
            window = rng.choice(windows)
            inner = f"rate(h_bucket[{window}])"
            if rng.random() < 0.7:
                inner = f"sum by (le{rng.choice(['', ', job', ', inst', ', job, inst'])}) ({inner})"
            return f"histogram_quantile({rng.choice(quantiles)}, {inner})"
        op = rng.choice(["*", "/", "=="])
        window = rng.choice(windows)
        shape = rng.choice(["same", "agg", "on", "group_left", "raw"])
        if shape == "same":
            inner = vector(depth + 1)
            return f"({inner}) {op} ({inner})"
        if shape == "agg":
            grouping = rng.choice(["job", "inst", "job, inst"])
            return (f"sum by ({grouping}) (rate(c_total[{window}])) {op} "
                    f"sum by ({grouping}) (increase(c_total[{window}]))")
        if shape == "on":
            return f"sum by (job, inst) (rate(c_total[{window}])) {op} on(inst, job) info"
        if shape == "group_left":
            extra = rng.choice(["(zone)", "", "()"])
            return f"rate(c_total[{window}]) {op} on(job, inst) group_left{extra} info"
        return f"c_total {op} g"

    fixed = ["c_total", "g", "h_bucket", "info", "g == g", "g / g", "g / 0", "(g * 0) / 0", "2 * 3 / 4", "-1 / 0",
             "c_total * on(job) info", "g * on(job, inst) info"]
    for window in windows:
        fixed += [f"rate(c_total[{window}])", f"irate(c_total[{window}])", f"increase(c_total[{window}])",
                  f"rate(g[{window}])", f"increase(h_bucket[{window}])",
                  f"histogram_quantile(0.95, rate(h_bucket[{window}]))"]
    fixed += [f"{op}(g)" for op in ("sum", "avg", "min", "max", "count")]
    fixed += [f"histogram_quantile({q}, sum by (le) (rate(h_bucket[1m])))" for q in quantiles]
    seen = dict.fromkeys(fixed)
    while len(seen) < count:
        seen[vector()] = None
    return list(seen)


LIVE_QUERIES = """
sum by (gateway, status) (rate(agentgateway_requests_total[1m]))
sum by (route) (increase(agentgateway_requests_total[5m]))
irate(agentgateway_requests_total[1m])
sum by (method) (rate(agentgateway_mcp_requests_total[1m]))
sum by (gen_ai_token_type) (rate(agentgateway_gen_ai_client_token_usage_sum[5m]))
histogram_quantile(0.95, sum by (le, route) (rate(agentgateway_gen_ai_server_request_duration_bucket[5m])))
sum by (service_name) (rate(traces_span_metrics_calls[5m]))
sum by (service_name) (rate(traces_span_metrics_calls{status_code="STATUS_CODE_ERROR"}[5m])) / sum by (service_name) (rate(traces_span_metrics_calls[5m]))
histogram_quantile(0.95, sum by (le, service_name) (rate(traces_span_metrics_duration_bucket[5m])))
histogram_quantile(0.5, sum by (le) (rate(traces_span_metrics_duration_bucket[1m])))
increase(traces_span_metrics_calls[90s])
max by (namespace) (k8s_container_restarts)
sum by (namespace) (k8s_container_ready)
rate(http_server_duration_count[2m])
histogram_quantile(0.9, rate(http_server_duration_bucket[5m]))
""".strip().splitlines()


# --- the two engines ---

def openmetrics(series: list, path: Path):
    def escape(value):
        return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')

    def number(v):
        return "NaN" if math.isnan(v) else "+Inf" if v == math.inf else "-Inf" if v == -math.inf else repr(float(v))

    by_name = collections.defaultdict(list)
    for labels, ts, values in series:
        by_name[labels[NAME]].append((labels, ts, values))
    with path.open("w") as out:
        for name, group in by_name.items():
            for labels, ts, values in group:
                text = ",".join(f'{k}="{escape(v)}"' for k, v in sorted(labels.items()) if k != NAME)
                for t, v in zip(ts, values, strict=True):
                    out.write(f"{name}{{{text}}} {number(v)} {t:.3f}\n")
        out.write("# EOF\n")


def tinyolly(series: list, text: str, start: int, end: int, step: int) -> dict:
    by_name = collections.defaultdict(list)
    for labels, ts, values in series:
        by_name[labels[NAME]].append(Series(labels, ts, values))

    def fetch(name, matchers, lo, hi):
        return [s for s in by_name.get(name, []) if all(m.matches(s.labels) for m in matchers)
                and any(lo <= t <= hi for t in s.ts)]

    result = evaluate(parse(text), fetch, start, end, step)
    if result.type == "scalar":
        return {(): {t: result.scalar for t in result.steps}}
    return {tuple(sorted(labels.items())): {t: v for t, v in zip(result.steps, values, strict=True) if v is not None}
            for labels, values in result.series}


def prometheus(url: str, text: str, start: int, end: int, step: int) -> dict:
    body = urllib.parse.urlencode({"query": text, "start": start, "end": end, "step": step}).encode()
    try:
        reply = json.load(urllib.request.urlopen(f"{url}/api/v1/query_range", body, timeout=60))
    except urllib.error.HTTPError as e:
        raise RuntimeError(json.load(e).get("error", str(e))) from None
    return {tuple(sorted(s["metric"].items())): {round(t): float(v) for t, v in s["values"]}
            for s in reply["data"]["result"]}


def difference(ours: dict, theirs: dict):
    """None when equal, else a short description of the first difference."""
    if ours.keys() != theirs.keys():
        return f"series differ: only ours {list(set(ours) - set(theirs))[:2]} only prometheus {list(set(theirs) - set(ours))[:2]}"
    for key in ours:
        a, b = ours[key], theirs[key]
        if a.keys() != b.keys():
            return f"{dict(key)}: points differ at {sorted(set(a) ^ set(b))[:3]} ({len(a)} vs {len(b)})"
        for t in a:
            x, y = a[t], b[t]
            if not (x == y or (math.isnan(x) and math.isnan(y)) or math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)):
                return f"{dict(key)} at {t}: ours {x!r} prometheus {y!r}"
    return None


def compare(series: list, texts: list, start: int, end: int, step: int) -> int:
    binaries = fetch_prometheus()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        openmetrics(series, work / "samples.om")
        subprocess.run([binaries / "promtool", "tsdb", "create-blocks-from", "openmetrics", work / "samples.om",
                        work / "data"], check=True, capture_output=True)
        (work / "prometheus.yml").write_text("global: {}\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        log = (work / "prometheus.log").open("w")
        server = subprocess.Popen([binaries / "prometheus", f"--config.file={work / 'prometheus.yml'}",
                                   f"--storage.tsdb.path={work / 'data'}", "--storage.tsdb.retention.time=10y",
                                   f"--web.listen-address=127.0.0.1:{port}"], stdout=log, stderr=log)
        try:
            for _ in range(150):
                try:
                    urllib.request.urlopen(f"{url}/-/ready", timeout=2)
                    break
                except OSError:
                    time.sleep(0.2)
            else:
                raise SystemExit("Prometheus did not start:\n" + (work / "prometheus.log").read_text()[-2000:])

            agreed = points = both_failed = 0
            problems = []
            for text in texts:
                ours = theirs = our_error = their_error = None
                try:
                    ours = tinyolly(series, text, start, end, step)
                except PromQLError as e:
                    our_error = str(e)
                try:
                    theirs = prometheus(url, text, start, end, step)
                except RuntimeError as e:
                    their_error = str(e)
                if our_error and their_error:
                    both_failed += 1
                    continue
                if our_error or their_error:
                    problems.append((text, f"ours error: {our_error}; prometheus error: {their_error}"))
                    continue
                found = difference(ours, theirs)
                if found:
                    problems.append((text, found))
                else:
                    agreed += 1
                    points += sum(map(len, theirs.values()))
        finally:
            server.terminate()
            server.wait(timeout=20)
            log.close()
    print(f"{len(texts)} queries over {len(series)} series: {agreed} identical ({points} points), "
          f"{both_failed} rejected by both, {len(problems)} different")
    grouped = collections.defaultdict(list)
    for text, why in problems:
        grouped[re.sub(r"[-\d.e+]+|\{.*?\}|\[.*?\]", "#", why)[:60]].append((text, why))
    for group in sorted(grouped.values(), key=len, reverse=True)[:8]:
        print(f"  [{len(group)}x] {group[0][0]}\n        {group[0][1][:260]}")
    return len(problems)


def export(db: str, names: list, path: str, minutes: float = 20):
    source, now = SQLiteSource(db), time.time()
    out = []
    for name in names:
        for s in source.fetch(name, (), now - minutes * 60, now):
            out.append((s.labels, s.ts, s.values))
    Path(path).write_text(json.dumps({"end": int(now), "series": out}))
    print(f"exported {len(out)} series")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, action="append", help="synthetic data seeds (default 1 2 3)")
    ap.add_argument("--queries", type=int, default=600, help="queries per seed")
    ap.add_argument("--series", help="compare over an exported dump instead of synthetic data")
    ap.add_argument("--export", help="write a dump of the named metrics from --db, then stop")
    ap.add_argument("--db", default="/data/tinyolly.db")
    ap.add_argument("names", nargs="*")
    args = ap.parse_args()
    if args.export:
        export(args.db, args.names, args.export)
        return 0
    if args.series:
        dump = json.loads(Path(args.series).read_text())
        end = dump["end"] - 15
        series = [(labels, [grid(t) for t in ts], values) for labels, ts, values in dump["series"]]
        return 1 if compare(series, LIVE_QUERIES, end - 900, end, 15) else 0
    different = 0
    end = int(time.time()) - 60
    start = end - 1800
    for seed in args.seed or [1, 2, 3]:
        rng = random.Random(seed)
        data = synthetic(rng, start, end)
        step = rng.choice([7, 15, 31])
        print(f"seed {seed}, step {step}s: ", end="", flush=True)
        different += compare(data, queries(rng, args.queries), start, end, step)
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
