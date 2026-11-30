"""Evaluates a parsed query over series supplied by a `fetch` callable. Pure Python, no storage access.

A vector is a list of (labels, values) with one value per evaluation step; None means no sample at that step
(NaN is a real value). Scalars are plain floats, since the subset only builds them from literals.
"""
import math
import time
from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate
from typing import Callable, List, Optional

from .ast import Aggregation, Binary, Call, Expr, Number, Selector, String
from .errors import ExecutionError, PromQLError, QueryTimeout, UnsupportedError
from .quantile import bucket_quantile

LOOKBACK = 300.0
NAME = "__name__"


@dataclass
class Series:
    labels: dict
    ts: list  # ascending seconds; histogram buckets of one series share the same list
    values: list
    delta: bool = False


@dataclass(frozen=True)
class Limits:
    max_steps: int = 11_000
    max_series: int = 5_000
    max_samples: int = 5_000_000
    max_range: float = 86_400.0
    timeout: float = 10.0


@dataclass
class Result:
    type: str  # "scalar" or "vector"
    steps: list
    series: list  # [(labels, values)]
    scalar: Optional[float] = None


def evaluate(expr: Expr, fetch: Callable, start: float, end: float, step: float = 1.0,
             limits: Optional[Limits] = None) -> Result:
    """`fetch(name, matchers, start, end)` returns the matching Series with samples in that time span."""
    limits = limits or Limits()
    if not all(math.isfinite(v) for v in (start, end, step)) or step <= 0 or end < start:
        raise PromQLError("bad time range: need start <= end and a positive step")
    if end - start > limits.max_range:
        raise PromQLError(f"time range exceeds {int(limits.max_range)} seconds")
    count = int((end - start) / step + 1e-9) + 1
    if count > limits.max_steps:
        raise PromQLError(f"query would return more than {limits.max_steps} points per series; increase the step")
    if expr.type not in ("scalar", "vector"):
        raise UnsupportedError(f"a {expr.type} as the query result")
    steps = [start + i * step for i in range(count)]
    value = _Evaluation(fetch, steps, limits).eval(expr)
    if expr.type == "scalar":
        return Result("scalar", steps, [], value)
    series = [(labels, values) for labels, values in value if any(v is not None for v in values)]
    series.sort(key=lambda s: sorted(s[0].items()))
    return Result("vector", steps, series)


def _divide(a: float, b: float) -> float:
    if b != 0:
        return a / b
    if a == 0 or math.isnan(a):
        return math.nan
    return math.copysign(math.inf, a) * math.copysign(1.0, b)


ARITHMETIC = {"*": lambda a, b: a * b, "/": _divide}


def _key(labels: dict) -> tuple:
    return tuple(sorted(labels.items()))


def _without_name(labels: dict) -> dict:
    return {k: v for k, v in labels.items() if k != NAME}


def _add(output: dict, labels: dict, step: int, value: float, size: int):
    """Set one point of an output series; two points for the same labels and step are an error."""
    key = _key(labels)
    if key not in output:
        output[key] = (labels, [None] * size)
    values = output[key][1]
    if values[step] is not None:
        raise ExecutionError(f"several series would have the same labels {labels}")
    values[step] = value


def _unique(vector: list) -> list:
    """Merge series that ended up with identical labels, failing if they overlap."""
    if len({_key(labels) for labels, _ in vector}) == len(vector):
        return vector
    output: dict = {}
    for labels, values in vector:
        for i, v in enumerate(values):
            if v is not None:
                _add(output, labels, i, v, len(values))
    return list(output.values())


class _Evaluation:
    def __init__(self, fetch: Callable, steps: list, limits: Limits):
        self.fetch = fetch
        self.steps = steps
        self.size = len(steps)
        self.limits = limits
        self.deadline = time.monotonic() + limits.timeout
        self.cache: dict = {}
        self.samples = 0

    def check_time(self):
        if time.monotonic() > self.deadline:
            raise QueryTimeout(f"query ran longer than {self.limits.timeout:g} seconds")

    def select(self, selector: Selector) -> list:
        span = selector.range if selector.range is not None else LOOKBACK
        key = (selector.name, selector.matchers, span)
        if key not in self.cache:
            self.check_time()
            found = self.fetch(selector.name, selector.matchers, self.steps[0] - span, self.steps[-1])
            if len(found) > self.limits.max_series:
                raise ExecutionError(f"{selector.name} selects more than {self.limits.max_series} series")
            self.samples += sum(len(s.ts) for s in found)
            if self.samples > self.limits.max_samples:
                raise ExecutionError(f"query loads more than {self.limits.max_samples} samples")
            self.cache[key] = found
        return self.cache[key]

    def eval(self, expr: Expr):
        self.check_time()
        if isinstance(expr, (Number, String)):
            return expr.value
        if isinstance(expr, Selector):
            return self.instant(expr)
        if isinstance(expr, Aggregation):
            return self.aggregate(expr)
        if isinstance(expr, Binary):
            return self.binary(expr)
        if isinstance(expr, Call):
            if expr.func == "histogram_quantile":
                return self.histogram_quantile(self.eval(expr.args[0]), self.eval(expr.args[1]))
            if expr.func == "label_join":
                return self.label_join(self.eval(expr.args[0]), *(a.value for a in expr.args[1:]))
            return self.over_range(expr.func, expr.args[0])
        raise UnsupportedError(type(expr).__name__)

    # --- selectors and range functions ---

    def instant(self, selector: Selector) -> list:
        vector = []
        for s in self.select(selector):
            self.check_time()
            values = []
            for t in self.steps:
                i = bisect_right(s.ts, t) - 1
                values.append(s.values[i] if i >= 0 and s.ts[i] > t - LOOKBACK else None)
            vector.append((s.labels, values))
        return vector

    def over_range(self, func: str, selector: Selector) -> list:
        window = selector.range
        shared: dict = {}  # id(ts) -> per-step windows, so histogram buckets compute them once
        vector = []
        for s in self.select(selector):
            self.check_time()
            if id(s.ts) not in shared:
                shared[id(s.ts)] = _windows(s.ts, self.steps, window, s.delta)
            windows = shared[id(s.ts)]
            if func == "irate":
                values = [None if w is None else _irate(s, w[0], w[1]) for w in windows]
            else:
                values = _increase(s, windows, window if func == "rate" else 1.0)
            vector.append((_without_name(s.labels), values))
        return _unique(vector)

    # --- functions over instant vectors ---

    def histogram_quantile(self, q: float, vector: list) -> list:
        groups: dict = {}
        for labels, values in vector:
            try:
                bound = float(labels["le"])
            except (KeyError, ValueError):
                continue
            rest = {k: v for k, v in labels.items() if k not in ("le", NAME)}
            groups.setdefault(_key(rest), (rest, []))[1].append((bound, values))
        output = []
        for labels, buckets in groups.values():
            self.check_time()
            values = []
            for i in range(self.size):
                present = [(bound, v[i]) for bound, v in buckets if v[i] is not None]
                values.append(bucket_quantile(q, present) if present else None)
            output.append((labels, values))
        return output

    def label_join(self, vector: list, target: str, separator: str, *sources: str) -> list:
        output = []
        for labels, values in vector:
            joined = separator.join(labels.get(s, "") for s in sources)
            new = {k: v for k, v in labels.items() if k != target}
            if joined:
                new[target] = joined
            output.append((new, values))
        return _unique(output)

    def aggregate(self, expr: Aggregation) -> list:
        groups: dict = {}
        for labels, values in self.eval(expr.expr):
            self.check_time()
            kept = {k: labels[k] for k in expr.by if labels.get(k)}
            _, columns = groups.setdefault(_key(kept), (kept, [[] for _ in self.steps]))
            for column, v in zip(columns, values, strict=True):
                if v is not None:
                    column.append(v)
        return [(labels, [_reduce(expr.op, c) if c else None for c in columns]) for labels, columns in groups.values()]

    # --- binary operators ---

    def binary(self, expr: Binary):
        lhs, rhs = self.eval(expr.lhs), self.eval(expr.rhs)
        left_vector, right_vector = expr.lhs.type == "vector", expr.rhs.type == "vector"
        if not left_vector and not right_vector:
            return ARITHMETIC[expr.op](lhs, rhs)
        if left_vector and right_vector:
            return self.match(expr, lhs, rhs)
        output = []
        for labels, values in lhs if left_vector else rhs:
            self.check_time()
            if expr.op == "==":  # a filter: keeps the vector's own value and name
                other = rhs if left_vector else lhs
                output.append((labels, [v if v is not None and v == other else None for v in values]))
                continue
            op = ARITHMETIC[expr.op]
            output.append((_without_name(labels), [
                None if v is None else op(v, rhs) if left_vector else op(lhs, v) for v in values]))
        return _unique(output)

    def match(self, expr: Binary, lhs: list, rhs: list) -> list:
        def signature(labels: dict) -> tuple:
            if expr.on is not None:
                return tuple(labels.get(k, "") for k in expr.on)
            return _key(_without_name(labels))

        one: dict = {}
        for labels, values in rhs:
            one.setdefault(signature(labels), []).append((labels, values))

        output: dict = {}
        used: set = set()  # (signature, step) already matched, for one-to-one
        for labels, values in lhs:
            self.check_time()
            sig = signature(labels)
            candidates = one.get(sig, [])
            for i, a in enumerate(values):
                if a is None:
                    continue
                present = [(other, v[i]) for other, v in candidates if v[i] is not None]
                if not present:
                    continue
                if len(present) > 1:
                    raise ExecutionError("many-to-many matching: the right side has several series for one match group")
                other, b = present[0]
                if expr.group_left is None:
                    if (sig, i) in used:
                        raise ExecutionError("several left-side series match one right-side series; use group_left")
                    used.add((sig, i))
                if expr.op == "==":
                    if a != b:
                        continue
                    value, result = a, dict(labels)
                else:
                    value, result = ARITHMETIC[expr.op](a, b), _without_name(labels)
                if expr.group_left is None:
                    if expr.on is not None:
                        result = {k: v for k, v in result.items() if k in expr.on}
                else:
                    for name in expr.group_left:
                        if other.get(name):
                            result[name] = other[name]
                        else:
                            result.pop(name, None)
                _add(output, result, i, value, self.size)
        return list(output.values())


def _reduce(op: str, values: List[float]) -> float:
    if op == "count":
        return float(len(values))
    if op in ("sum", "avg"):
        # Correctly rounded, so equal totals compare equal whatever order the series arrive in.
        total = math.fsum(values) if all(map(math.isfinite, values)) else float(sum(values))
        return total if op == "sum" else total / len(values)
    numbers = [v for v in values if not math.isnan(v)]  # min/max ignore NaN unless there is nothing else
    if not numbers:
        return math.nan
    return min(numbers) if op == "min" else max(numbers)


def _step_up(previous: float, current: float) -> float:
    # A drop is a counter reset to zero. A NaN on either side is not a drop, so the result is NaN.
    return current if current < previous else current - previous


def _ms(seconds: float) -> float:
    """Durations in whole milliseconds, Prometheus's time resolution: float epoch seconds do not subtract exactly."""
    return round(seconds, 3)


def _irate(s: Series, lo: int, hi: int) -> Optional[float]:
    if hi - lo < 2:
        return None
    elapsed = _ms(s.ts[hi - 1] - s.ts[hi - 2])
    if elapsed <= 0:
        return None
    change = s.values[hi - 1] if s.delta else _step_up(s.values[hi - 2], s.values[hi - 1])
    return change / elapsed


def _windows(ts: list, steps: list, window: float, delta: bool) -> list:
    """Per step: None, or (lo, hi, sampled seconds, extrapolation before, extrapolation after) for ts[lo:hi]."""
    output = []
    for t in steps:
        lo, hi = bisect_right(ts, t - window), bisect_right(ts, t)  # the window is (t - window, t]
        if delta:  # each sample is already an increase; nothing to extrapolate
            output.append((lo, hi, 0.0, 0.0, 0.0) if hi > lo else None)
            continue
        if hi - lo < 2 or ts[hi - 1] <= ts[lo]:
            output.append(None)
            continue
        sampled = _ms(ts[hi - 1] - ts[lo])
        interval = sampled / (hi - lo - 1)
        # Extrapolate to the window edges, but only half an interval when the samples stop well short of one.
        before = _ms(ts[lo] - (t - window))
        after = _ms(t - ts[hi - 1])
        if before >= interval * 1.1:
            before = interval / 2
        if after >= interval * 1.1:
            after = interval / 2
        output.append((lo, hi, sampled, before, after))
    return output


def _increase(s: Series, windows: list, per: float) -> list:
    """The extrapolated increase in each window, divided by `per` (the range for rate, 1 for increase)."""
    values = s.values
    if s.delta:  # each sample is already an increase: add them up, nothing to extrapolate
        total = list(accumulate(values, initial=0.0)) if all(map(math.isfinite, values)) else None
        return [None if w is None else
                (total[w[1]] - total[w[0]] if total is not None else sum(values[w[0]:w[1]])) / per
                for w in windows]

    # A counter's increase is last - first, plus what each reset inside the window lost. Resets are rare, so they
    # are added per window, in time order: a running total would leave rounding noise that breaks exact results.
    resets = [i for i in range(1, len(values)) if values[i] < values[i - 1]]
    output = []
    for w in windows:
        if w is None:
            output.append(None)
            continue
        lo, hi, sampled, before, after = w
        raw = values[hi - 1] - values[lo]
        if resets:
            for i in resets[bisect_right(resets, lo):bisect_right(resets, hi - 1)]:
                raw += values[i - 1]
        # A counter cannot have been negative: do not extrapolate back past where it would reach zero.
        if raw > 0 and values[lo] >= 0:
            before = min(before, sampled * (values[lo] / raw))
        output.append(raw * ((sampled + before + after) / sampled / per))
    return output
