"""Every supported language feature against every stored metric type, from OTLP through SQLite to a result.

The data is perfectly regular (a sample every 10 s, two series per metric, series B twice series A), so every
expected number can be worked out by hand. In a 60 s window there are 6 samples spanning 50 s, and rate
extrapolates the 10 s to the window edge: a series growing by k per sample has rate k/10 and increase 6k.
"""
import math
import time

import pytest
import pytest_asyncio

from tinyolly_common.promql.evaluator import evaluate
from tinyolly_common.promql.parser import parse
from tinyolly_common.promql.source import SQLiteSource
from tinyolly_common.storage_sqlite import StorageSQLite

NOW = float(int(time.time()))
CUMULATIVE = "AGGREGATION_TEMPORALITY_CUMULATIVE"
DELTA = "AGGREGATION_TEMPORALITY_DELTA"
SAMPLES = 12


def attrs(d):
    return [{"key": k, "value": {"stringValue": v}} for k, v in d.items()]


def metrics_for(series: str, weight: int):
    """All metric types for one series; `weight` scales every value."""

    def points(make):
        return [{"timeUnixNano": str(int((NOW - 10 * (SAMPLES - n)) * 1e9)), "attributes": attrs({"s": series}),
                 **make(n)} for n in range(1, SAMPLES + 1)]

    def histogram(n):  # per sample: 1 value <= 1, 2 in (1, 2], 1 in (2, 4], none above
        k = n * weight
        return {"count": str(4 * k), "sum": 7.0 * k, "explicitBounds": [1, 2, 4],
                "bucketCounts": [str(k), str(2 * k), str(k), "0"]}

    def exponential(n):  # scale 0: buckets (1, 2] and (2, 4]
        k = n * weight
        return {"count": str(4 * k), "sum": 7.0 * k, "scale": 0, "zeroCount": str(k),
                "positive": {"offset": 0, "bucketCounts": [str(2 * k), str(k)]}}

    def metric(name, kind, make, temporality=None):
        body = {"dataPoints": points(make)}
        if temporality:
            body["aggregationTemporality"] = temporality
        return {"name": name, kind: body}

    return {"resourceMetrics": [{
        "resource": {"attributes": attrs({"service.name": "svc", "k8s.namespace.name": "ns",
                                          "k8s.pod.name": f"pod-{series}"})},
        "scopeMetrics": [{"metrics": [
            metric("m.gauge", "gauge", lambda n: {"asDouble": 5.0 * weight}),
            metric("m.counter", "sum", lambda n: {"asInt": str(1000 + 10 * weight * n)}, CUMULATIVE),
            metric("m.delta", "sum", lambda n: {"asInt": str(10 * weight)}, DELTA),
            metric("m.hist", "histogram", histogram, CUMULATIVE),
            metric("m.dhist", "histogram", lambda n: histogram(1), DELTA),
            metric("m.exp", "exponentialHistogram", exponential, CUMULATIVE),
            metric("m.summary", "summary", lambda n: {
                "count": str(4 * weight * n), "sum": 7.0 * weight * n,
                "quantileValues": [{"quantile": 0.5, "value": 1.5 * weight}, {"quantile": 0.9, "value": 3.0 * weight}]}),
            metric("m.info", "gauge", lambda n: {"asInt": "1"}),
        ]}]}]}


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def source(tmp_path_factory):
    storage = StorageSQLite(db_path=str(tmp_path_factory.mktemp("matrix") / "t.db"), ttl=3600)
    for series, weight in (("a", 1), ("b", 2)):
        await storage.store_metrics(metrics_for(series, weight))
    if storage._cleanup_task:
        storage._cleanup_task.cancel()
    return SQLiteSource(storage.db_path)


def run(source, text):
    """{value of label s (or the whole label set): value} at NOW."""
    result = evaluate(parse(text), source.fetch, NOW, NOW)
    if result.type == "scalar":
        return result.scalar
    return {labels.get("s", tuple(sorted(labels.items()))): values[0] for labels, values in result.series}


def check(source, text, expected):
    got = run(source, text)
    assert got == pytest.approx(expected, nan_ok=True), f"{text}: {got}"


ALL = ()  # the key of a result with no labels

# Selectors: the value of the newest sample, for every metric type's series names.
SELECTORS = {
    "m_gauge": {"a": 5, "b": 10},
    "m_counter": {"a": 1120, "b": 1240},
    "m_delta": {"a": 10, "b": 20},
    "m_hist_count": {"a": 48, "b": 96},
    "m_hist_sum": {"a": 84, "b": 168},
    'm_hist_bucket{le="2"}': {"a": 36, "b": 72},
    'm_dhist_bucket{le="2"}': {"a": 3, "b": 6},
    'm_exp_bucket{le="2"}': {"a": 36, "b": 72},
    "m_exp_count": {"a": 48, "b": 96},
    'm_summary{quantile="0.9"}': {"a": 3, "b": 6},
    "m_summary_count": {"a": 48, "b": 96},
    "m_summary_sum": {"a": 84, "b": 168},
    'm_gauge{s="a"}': {"a": 5},
    'm_gauge{s!="a"}': {"b": 10},
    'm_gauge{pod=~"pod-(a|z)"}': {"a": 5},
    'm_gauge{pod!~"pod-a"}': {"b": 10},
    'm_gauge{namespace="ns", job="svc", s="b"}': {"b": 10},
}

# Range functions: per-second rate of series a; b is exactly twice that.
RATES = {
    "m_counter": 1.0,
    "m_delta": 1.0,
    "m_hist_count": 0.4,
    "m_hist_sum": 0.7,
    'm_hist_bucket{le="1"}': 0.1,
    'm_hist_bucket{le="+Inf"}': 0.4,
    "m_dhist_count": 0.4,
    'm_dhist_bucket{le="2"}': 0.3,
    "m_exp_count": 0.4,
    'm_exp_bucket{le="2"}': 0.3,
    "m_summary_count": 0.4,
    "m_summary_sum": 0.7,
}


@pytest.mark.parametrize("text,expected", SELECTORS.items(), ids=SELECTORS)
def test_selectors(source, text, expected):
    check(source, text, expected)


@pytest.mark.parametrize("func,factor", [("rate", 1), ("irate", 1), ("increase", 60)])
@pytest.mark.parametrize("selector,per_second", RATES.items(), ids=RATES)
def test_range_functions(source, selector, per_second, func, factor):
    name, brace, matchers = selector.partition("{")
    text = f"{func}({name}{brace}{matchers}[60s])"
    check(source, text, {"a": per_second * factor, "b": 2 * per_second * factor})


# Cumulative bounds <=1, <=2, <=4 hold 1/4, 3/4 and all of the observations.
@pytest.mark.parametrize("name", ["m_hist", "m_dhist"])
@pytest.mark.parametrize("q,expected", [(0.25, 1.0), (0.5, 1.5), (0.75, 2.0), (0.875, 3.0), (1.0, 4.0)])
def test_histogram_quantile(source, name, q, expected):
    check(source, f"histogram_quantile({q}, rate({name}_bucket[60s]))", {"a": expected, "b": expected})


# The exponential histogram: 1/4 at zero (edge 1), 2/4 in (1, 2], 1/4 in (2, 4].
@pytest.mark.parametrize("q,expected", [(0.5, 1.5), (0.875, 3.0)])
def test_histogram_quantile_exponential(source, q, expected):
    check(source, f"histogram_quantile({q}, rate(m_exp_bucket[60s]))", {"a": expected, "b": expected})


def test_histogram_quantile_aggregated(source):
    check(source, "histogram_quantile(0.5, sum by (le) (rate(m_hist_bucket[60s])))", {ALL: 1.5})


# Aggregations over a = x and b = 2x, for each metric type.
INPUTS = {"m_gauge": 5.0, "rate(m_counter[60s])": 1.0, "rate(m_delta[60s])": 1.0, "rate(m_hist_count[60s])": 0.4,
          "rate(m_exp_sum[60s])": 0.7, "m_summary_sum": 84.0}
AGGREGATIONS = {"sum": lambda x: 3 * x, "avg": lambda x: 1.5 * x, "min": lambda x: x, "max": lambda x: 2 * x,
                "count": lambda x: 2}


@pytest.mark.parametrize("operator", AGGREGATIONS)
@pytest.mark.parametrize("text", INPUTS)
def test_aggregations(source, text, operator):
    value = AGGREGATIONS[operator](INPUTS[text])
    check(source, f"{operator}({text})", {ALL: value})
    check(source, f"{operator} by (namespace) ({text})", {(("namespace", "ns"),): value})
    check(source, f"{operator}({text}) by (s)",
          {"a": 1 if operator == "count" else INPUTS[text], "b": 1 if operator == "count" else 2 * INPUTS[text]})


@pytest.mark.parametrize("text,expected", [
    ("2 * 3 / 4", 1.5),
    ("-2 * 3", -6),
    ("(1 / 0)", math.inf),
    ("m_gauge * 2", {"a": 10, "b": 20}),
    ("100 / m_gauge", {"a": 20, "b": 10}),
    ("m_gauge / 0", {"a": math.inf, "b": math.inf}),
    ("(m_gauge * 0) / 0", {"a": math.nan, "b": math.nan}),
    ("m_gauge == 10", {"b": 10}),
    ("10 == m_gauge", {"b": 10}),
    ("m_gauge * m_gauge", {"a": 25, "b": 100}),
    ("m_hist_sum / m_hist_count", {"a": 1.75, "b": 1.75}),
    ("rate(m_counter[60s]) / rate(m_delta[60s])", {"a": 1, "b": 1}),
    ("m_summary_sum / m_summary_count", {"a": 1.75, "b": 1.75}),
    ("m_gauge == m_gauge", {"a": 5, "b": 10}),
    ('m_gauge == m_summary{quantile="0.9"}', {}),
    ("m_gauge * on(pod) m_info", {"pod-a": 5, "pod-b": 10}),
    ("m_gauge * on(pod, namespace) group_left(job) m_info", {"a": 5, "b": 10}),
    ("sum(m_gauge) * 2", {ALL: 30}),
    ("m_gauge / on(namespace) group_left sum by (namespace) (m_gauge)", {"a": 1 / 3, "b": 2 / 3}),
])
def test_operators(source, text, expected):
    if text == "m_gauge * on(pod) m_info":  # one-to-one with on() keeps only the 'on' labels
        expected = {(("pod", k),): v for k, v in expected.items()}
    check(source, text, expected)


def test_group_left_copies_a_label(source):
    result = evaluate(parse("sum by (pod) (m_gauge) * on(pod) group_left(s) m_info"), source.fetch, NOW, NOW)
    assert [(labels, v[0]) for labels, v in result.series] == [
        ({"pod": "pod-a", "s": "a"}, 5), ({"pod": "pod-b", "s": "b"}, 10)]


def test_label_join(source):
    result = evaluate(parse('label_join(m_gauge, "id", "/", "namespace", "pod")'), source.fetch, NOW, NOW)
    assert [labels["id"] for labels, _ in result.series] == ["ns/pod-a", "ns/pod-b"]


@pytest.mark.parametrize("text,expected", [
    ("m_gauge", 5), ("rate(m_counter[60s])", 1.0), ("sum(rate(m_hist_count[60s]))", 1.2)])
def test_range_query_is_steady(source, text, expected):
    result = evaluate(parse(text), source.fetch, NOW - 40, NOW, 10)
    assert result.series[0][1] == pytest.approx([expected] * 5)


@pytest.mark.parametrize("name", ["m_hist", "m_exp", "m_dhist"])
def test_a_histogram_has_no_bare_series(source, name):
    assert run(source, name) == {}
