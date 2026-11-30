"""Expected values are worked out by hand; there is no reference engine to compare with."""
import math

import pytest

from tinyolly_common.promql.errors import ExecutionError, PromQLError, QueryTimeout, UnsupportedError
from tinyolly_common.promql.evaluator import Limits, Series, evaluate
from tinyolly_common.promql.parser import parse


def series(name, ts, values, delta=False, **labels):
    return Series({"__name__": name, **labels}, ts, values, delta)


def run(query, data, at=60.0, **kwargs):
    def fetch(name, matchers, start, end):
        return [s for s in data if s.labels["__name__"] == name and all(m.matches(s.labels) for m in matchers)]

    return evaluate(parse(query), fetch, kwargs.pop("start", at), at, **kwargs)


def one(query, data, **kwargs):
    result = run(query, data, **kwargs)
    assert len(result.series) == 1, result.series
    return result.series[0][1][-1]


T = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0]


def test_increase_extrapolates_to_the_window_start():
    # raw 50 over 50 s, first sample 10 s into the window (< 1.1 intervals): 50 * 60/50
    data = [series("c", T, [100.0, 110, 120, 130, 140, 150])]
    assert one("increase(c[60s])", data) == pytest.approx(60)
    assert one("rate(c[60s])", data) == pytest.approx(1.0)


def test_extrapolation_stops_at_zero():
    data = [series("c", T, [0.0, 10, 20, 30, 40, 50])]
    assert one("increase(c[60s])", data) == pytest.approx(50)


def test_far_edge_extrapolates_half_an_interval():
    data = [series("c", [40.0, 50, 60], [100.0, 110, 120])]
    assert one("increase(c[60s])", data) == pytest.approx(20 * 25 / 20)


def test_counter_reset():
    data = [series("c", [30.0, 40, 50, 60], [100.0, 110, 5, 15])]
    assert one("increase(c[60s])", data) == pytest.approx(25 * 35 / 30)


def test_only_the_ends_and_resets_of_a_window_matter():
    # As Prometheus: increase is last - first plus what resets lost, so a NaN in between changes nothing.
    data = [series("c", T, [100.0, 110, math.nan, 130, 140, 150])]
    assert one("increase(c[60s])", data) == pytest.approx(60)
    data = [series("c", T, [math.nan, 110, 120, 130, 140, 150])]
    assert math.isnan(one("increase(c[60s])", data))
    assert one("increase(c[40s])", data) == pytest.approx(30 * 40 / 30)  # window (20, 60]
    assert math.isnan(one("irate(c[60s])", [series("c", [50.0, 60], [math.nan, 5.0])]))


def test_window_is_left_open():
    data = [series("c", T, [100.0, 110, 120, 130, 140, 150])]
    assert one("irate(c[20s])", data) == 1.0
    assert run("irate(c[10s])", data).series == []  # only t=60 is inside (50, 60]


@pytest.mark.parametrize("func", ["rate", "irate", "increase"])
def test_fewer_than_two_samples(func):
    assert run(f"{func}(c[60s])", [series("c", [50.0], [5.0])]).series == []


def test_irate_uses_last_two_and_handles_reset():
    assert one("irate(c[60s])", [series("c", [30.0, 50, 60], [0.0, 10, 40])]) == 3.0
    assert one("irate(c[60s])", [series("c", [50.0, 60], [100.0, 5])]) == 0.5


def test_delta_temporality_sums_the_deltas():
    data = [series("c", [40.0, 50, 60], [3.0, 4, 5], delta=True)]
    assert one("increase(c[60s])", data) == 12
    assert one("rate(c[60s])", data) == pytest.approx(0.2)
    assert one("irate(c[60s])", data) == 0.5


def test_lookback_is_five_minutes():
    data = [series("g", [10.0], [7.0])]
    assert one("g", data, at=309.0) == 7
    assert run("g", data, at=310.0).series == []


def test_range_query_steps():
    result = run("g", [series("g", [10.0, 30], [1.0, 2])], at=40.0, start=0.0, step=10.0)
    assert result.steps == [0, 10, 20, 30, 40]
    assert result.series[0][1] == [None, 1, 1, 2, 2]


def histogram(counts, **labels):
    return [series("h_bucket", [60.0], [float(c)], le=le, **labels) for le, c in zip(["0.1", "0.5", "+Inf"], counts, strict=True)]


def test_histogram_quantile_groups_by_other_labels():
    data = histogram([10, 30, 40], r="a") + histogram([0, 0, 0], r="b")
    result = run("histogram_quantile(0.5, h_bucket)", data)
    values = {labels["r"]: v[0] for labels, v in result.series}
    assert values["a"] == pytest.approx(0.3) and math.isnan(values["b"])
    assert all("le" not in labels and "__name__" not in labels for labels, _ in result.series)


def test_self_equality_drops_nan():
    data = histogram([10, 30, 40], r="a") + histogram([0, 0, 0], r="b")
    q = "histogram_quantile(0.5, h_bucket)"
    assert [labels for labels, _ in run(f"({q}) == ({q})", data).series] == [{"r": "a"}]


G = [series("g", [60.0], [v], ns=ns, pod=pod) for v, ns, pod in [(1.0, "x", "a"), (5.0, "x", "b"), (7.0, "y", "c")]]


@pytest.mark.parametrize("op,expected", [("sum", 6), ("avg", 3), ("min", 1), ("max", 5), ("count", 2)])
def test_aggregations(op, expected):
    result = run(f"{op} by (ns) (g)", G)
    assert [(labels, v[0]) for labels, v in result.series][0] == ({"ns": "x"}, expected)


def test_aggregation_without_by_and_missing_label():
    assert run("sum(g)", G).series == [({}, [13.0])]
    assert run("sum by (nope) (g)", G).series == [({}, [13.0])]


def test_divide_by_zero():
    data = [series("g", [60.0], [v], i=str(i)) for i, v in enumerate([1.0, -1.0, 0.0])]
    values = [v[0] for _, v in run("g / 0", data).series]
    assert values[:2] == [math.inf, -math.inf] and math.isnan(values[2])


def test_scalar_arithmetic_and_filter():
    assert run("2 * 3 / 4", []).scalar == 1.5
    assert [v for _, v in run("g == 5", G).series] == [[5.0]]
    assert run("g == 5", G).series[0][0]["__name__"] == "g"
    assert "__name__" not in run("g * 2", G).series[0][0]


def test_group_left_copies_labels():
    info = [series("info", [60.0], [1.0], ns="x", pod=p, gw=f"gw-{p}") for p in "ab"]
    result = run("sum by (ns, pod) (g) * on(pod, ns) group_left(gw) info", G + info)
    assert [(labels, v[0]) for labels, v in result.series] == [
        ({"ns": "x", "pod": "a", "gw": "gw-a"}, 1.0), ({"ns": "x", "pod": "b", "gw": "gw-b"}, 5.0)]
    many = run("g * on(ns) group_left sum by (ns) (g)", G)
    assert sorted(v[0] for _, v in many.series) == [6.0, 30.0, 49.0]


def test_one_to_one_matching():
    result = run("g / g", G)
    assert [v[0] for _, v in result.series] == [1.0, 1.0, 1.0]
    assert [labels for labels, _ in run("g * on(pod) g", G).series] == [{"pod": "a"}, {"pod": "b"}, {"pod": "c"}]


@pytest.mark.parametrize("query", ["g * on(ns) g", "g * on(ns) sum by (ns) (g)"])
def test_ambiguous_matching_is_an_error(query):
    with pytest.raises(ExecutionError):
        run(query, G)


def test_label_join():
    result = run('label_join(g, "id", "/", "ns", "pod")', G)
    assert [labels["id"] for labels, _ in result.series] == ["x/a", "x/b", "y/c"]
    with pytest.raises(ExecutionError):
        run('label_join(g * 1, "pod", "", "ns")', [*G[:2], series("g", [60.0], [1.0], ns="x", pod="a")])


def test_limits():
    with pytest.raises(PromQLError, match="points"):
        run("g", G, at=100000.0, start=50000.0, step=1.0)
    with pytest.raises(PromQLError, match="range"):
        run("g", G, at=100000.0, start=0.0, step=100.0)
    with pytest.raises(PromQLError):
        run("g", G, step=0.0)
    with pytest.raises(ExecutionError):
        run("g", G, limits=Limits(max_series=1))
    with pytest.raises(ExecutionError):
        run("g", G, limits=Limits(max_samples=1))
    with pytest.raises(QueryTimeout):
        run("g", G, limits=Limits(timeout=-1))
    with pytest.raises(UnsupportedError):
        run("g[5m]", G)
