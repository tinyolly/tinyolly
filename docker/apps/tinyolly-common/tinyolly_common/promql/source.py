"""The only PromQL code that touches SQLite: turns stored datapoints into Prometheus-shaped series."""
import math
import re
import sqlite3
import time
from bisect import bisect_right
from itertools import accumulate

import msgpack
import orjson
import zstandard

from .errors import ExecutionError
from .evaluator import NAME, Series

_METRIC_CHARS = re.compile(r"[^A-Za-z0-9_:]")
_LABEL_CHARS = re.compile(r"[^A-Za-z0-9_]")


def metric_name(stored: str) -> str:
    name = _METRIC_CHARS.sub("_", stored)
    return f"_{name}" if name[:1].isdigit() else name


def label_name(stored: str) -> str:
    name = _LABEL_CHARS.sub("_", stored)
    return f"_{name}" if name[:1].isdigit() else name


def label_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return orjson.dumps(value, default=str).decode()


def format_bound(bound: float) -> str:
    if math.isinf(bound):
        return "+Inf"
    text = repr(float(bound))
    return text[:-2] if text.endswith(".0") else text


def series_labels(name: str, resource: dict, attributes: dict) -> dict:
    labels = {label_name(k): label_value(v) for k, v in attributes.items()}
    service = label_value(resource.get("service.name"))
    namespace = label_value(resource.get("service.namespace"))
    mapped = {
        "namespace": label_value(resource.get("k8s.namespace.name")),
        "pod": label_value(resource.get("k8s.pod.name")),
        "job": f"{namespace}/{service}" if namespace and service else service,
        "instance": label_value(resource.get("service.instance.id")),
    }
    for key, value in mapped.items():
        if not labels.get(key):
            labels[key] = value
    labels = {k: v for k, v in labels.items() if v}  # an empty label is an absent label
    labels[NAME] = name
    return labels


class SQLiteSource:
    """Synchronous and read-only; call it from a worker thread."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._zstd = zstandard.ZstdDecompressor()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5)
        conn.execute("PRAGMA query_only=1")
        return conn

    def _decode(self, blob: bytes) -> dict:
        if blob[:5] == b"ZSTD:":
            blob = self._zstd.decompress(blob[5:])
        return msgpack.unpackb(blob)

    def _resolve(self, conn: sqlite3.Connection, name: str) -> list:
        """[(stored name, metadata, part)] where part is '', 'bucket', 'sum', 'count' or 'quantile'."""
        now = time.time()
        stored: dict = {}
        for (original,) in conn.execute("SELECT name FROM metrics_names WHERE expires_at > ?", (now,)):
            stored.setdefault(metric_name(original), []).append(original)

        def meta(original: str) -> dict:
            row = conn.execute("SELECT data FROM metrics_meta WHERE name = ?", (original,)).fetchone()
            return orjson.loads(row[0]) if row else {}

        found = []
        for original in stored.get(name, []):
            info = meta(original)
            kind = info.get("type")
            if kind == "summary":
                found.append((original, info, "quantile"))
            elif kind != "histogram":  # a histogram has no bare series, only _bucket, _sum and _count
                found.append((original, info, ""))
        if found:
            return found
        base, _, part = name.rpartition("_")
        for original in stored.get(base, []):
            info = meta(original)
            if (part in ("sum", "count") and info.get("type") in ("histogram", "summary")) or (
                    part == "bucket" and info.get("type") == "histogram"):
                found.append((original, info, part))
        return found

    def label_values(self, label: str, selectors: list, start: float, end: float) -> list:
        """Values of one label: of the series matching any selector, or of everything stored."""
        if selectors:
            found = (s for sel in selectors for s in self.fetch(sel.name, sel.matchers, start, end))
            return sorted({s.labels[label] for s in found if s.labels.get(label)})
        conn = self._connect()
        try:
            return sorted(self._all_names(conn) if label == NAME else self._all_values(conn, label))
        finally:
            conn.close()

    def _all_names(self, conn: sqlite3.Connection) -> set:
        rows = conn.execute(
            "SELECT n.name, m.data FROM metrics_names n LEFT JOIN metrics_meta m ON m.name = n.name "
            "WHERE n.expires_at > ?", (time.time(),))
        names: set = set()
        for original, meta in rows:
            kind = orjson.loads(meta).get("type") if meta else None
            name = metric_name(original)
            if kind != "histogram":
                names.add(name)
            if kind == "histogram":
                names.add(f"{name}_bucket")
            if kind in ("histogram", "summary"):
                names.update((f"{name}_sum", f"{name}_count"))
        return names

    def _all_values(self, conn: sqlite3.Connection, label: str) -> set:
        now = time.time()
        values = set()
        for (raw,) in conn.execute("SELECT DISTINCT attr_json FROM metrics_attributes WHERE expires_at > ?", (now,)):
            values.add(series_labels("", {}, orjson.loads(raw)).get(label))
        for (raw,) in conn.execute("SELECT DISTINCT resource_json FROM metrics_resources WHERE expires_at > ?", (now,)):
            values.add(series_labels("", orjson.loads(raw), {}).get(label))
        return values - {None, ""}

    def fetch(self, name: str, matchers: tuple, start: float, end: float) -> list:
        conn = self._connect()
        try:
            result = []
            for original, info, part in self._resolve(conn, name):
                result.extend(self._load(conn, original, info, part, name, matchers, start, end))
            return result
        finally:
            conn.close()

    def _load(self, conn, original, info, part, name, matchers, start, end) -> list:
        rows = conn.execute(
            "SELECT resource_hash, attr_hash, ts, data FROM metrics_series "
            "WHERE name = ? AND expires_at > ? AND ts >= ? AND ts <= ? ORDER BY ts",
            (original, time.time(), start, end))
        # le/quantile only exist on the expanded series, so those matchers apply after expansion
        expanded = {"bucket": "le", "quantile": "quantile"}.get(part)
        early = [m for m in matchers if m.label != expanded]
        late = [m for m in matchers if m.label == expanded]

        groups: dict = {}  # storage key -> (labels, samples), or None when the matchers reject it
        for resource_hash, attr_hash, ts, blob in rows:
            key = resource_hash + attr_hash
            point = None
            if key not in groups:
                point = self._decode(blob)
                labels = series_labels(name, point.get("resource") or {}, point.get("attributes") or {})
                groups[key] = (labels, []) if all(m.matches(labels) for m in early) else None
            if groups[key] is None:
                continue  # rejected series are decoded once, not once per sample
            point = point or self._decode(blob)
            if part == "bucket":
                sample = point.get("histogram")
            elif part == "quantile":
                sample = point.get("summary")
            elif part:
                source = point.get("histogram") or point.get("summary") or {}
                sample = source.get(part)
            else:
                sample = point.get("value")
            if sample is not None:
                groups[key][1].append((round(ts, 3), sample))  # milliseconds, as Prometheus keeps time

        delta = str(info.get("temporality")).upper() in ("1", "DELTA", "AGGREGATION_TEMPORALITY_DELTA")
        result = []
        for labels, samples in _combine(groups):
            ts = [t for t, _ in samples]
            if part == "bucket":
                columns = _buckets(original, [s for _, s in samples])
            elif part == "quantile":
                columns = _quantiles([s for _, s in samples])
            else:
                result.append(Series(labels, ts, [float(s) for _, s in samples], delta))
                continue
            for bound, values in columns.items():
                full = {**labels, expanded: format_bound(bound)}
                if not all(m.matches(full) for m in late):
                    continue
                if part == "quantile":  # a quantile can be absent from some samples
                    kept = [(t, v) for t, v in zip(ts, values, strict=True) if v is not None]
                    result.append(Series(full, [t for t, _ in kept], [v for _, v in kept]))
                else:
                    result.append(Series(full, ts, values, delta))
        return result


def _combine(groups: dict) -> list:
    """Different stored series can map to one label set: join them if disjoint in time, else keep them apart."""
    by_labels: dict = {}
    for key, group in groups.items():
        if group and group[1]:
            by_labels.setdefault(tuple(sorted(group[0].items())), []).append((key, group))
    result = []
    for members in by_labels.values():
        members.sort(key=lambda m: m[1][1][0][0])
        overlap = any(a[1][1][-1][0] >= b[1][1][0][0] for a, b in zip(members, members[1:], strict=False))
        if overlap:  # joining would interleave two counters and invent resets
            result.extend(({**labels, "series_id": key}, samples) for key, (labels, samples) in members)
        else:
            result.append((members[0][1][0], [s for _, (_, samples) in members for s in samples]))
    return result


def _buckets(original: str, histograms: list) -> dict:
    """{upper bound: [cumulative count per sample]}."""
    first = histograms[0].get("explicitBounds") if histograms else None
    changed = any(h.get("explicitBounds") != first for h in histograms)
    rows = [list(map(float, accumulate(map(int, h.get("bucketCounts") or [])))) for h in histograms]
    counts = [float(h.get("count") or 0) for h in histograms]
    if not changed:  # the usual case: the bounds line up, so the rows only need transposing
        bounds = [float(b) for b in first or []]
        columns = {bound: [row[i] if i < len(row) else 0.0 for row in rows] for i, bound in enumerate(bounds)
                   if math.isfinite(bound)}
        columns[math.inf] = counts
        return columns

    # Exponential samples of one scale share bucket edges, and empty ends are trimmed, so a missing edge has an
    # exact count. A change of scale or of explicit bounds does not.
    scales = {(h.get("exponential") or {}).get("scale") for h in histograms}
    if len(scales) != 1 or None in scales:
        raise ExecutionError(f"unsupported: histogram {original} changed its bucket bounds within the range")
    all_bounds = [[float(b) for b in h.get("explicitBounds") or []] for h in histograms]
    columns = {bound: [] for bound in sorted({b for bounds in all_bounds for b in bounds if math.isfinite(b)})}
    for bounds, cumulative, count in zip(all_bounds, rows, counts, strict=True):
        for bound, column in columns.items():
            i = bisect_right(bounds, bound) - 1
            if not cumulative:
                column.append(0.0)
            elif i < 0:
                column.append(cumulative[0])
            elif i == len(bounds) - 1 and bound > bounds[-1]:
                column.append(count)
            else:
                column.append(cumulative[min(i, len(cumulative) - 1)])
    columns[math.inf] = counts
    return columns


def _quantiles(summaries: list) -> dict:
    columns: dict = {}
    for i, summary in enumerate(summaries):
        for qv in summary.get("quantileValues") or []:
            column = columns.setdefault(float(qv.get("quantile") or 0), [None] * len(summaries))
            column[i] = float(qv.get("value") or 0)
    return columns
