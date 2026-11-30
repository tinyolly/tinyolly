import pytest

from tinyolly_common.promql.ast import Aggregation, Binary, Call, Number, Selector
from tinyolly_common.promql.errors import PromQLError, UnsupportedError
from tinyolly_common.promql.macros import builtin_variables, expand
from tinyolly_common.promql.parser import parse

SEL = 'namespace=~"$namespace",gateway=~"$gateway"'
HQ = "histogram_quantile(0.5, sum by (le,gateway) (rate(d_bucket{%s}[$__rate_interval])))" % SEL
# One of each expression shape in the agentgateway dashboard (the upstream file itself is not committed).
DASHBOARD_SHAPES = [
    'sum by (pod,namespace) (m{image="",namespace=~"$namespace"}) * on(pod, namespace) group_left(g) info{g=~"$gateway"}',
    'sum by (pod) (irate(c{image=""}[$__rate_interval]) * on(pod, namespace) group_left(g) info{g=~"$gateway"})',
    "sum by (gateway,status) (rate(r_total{%s}[$__rate_interval]))" % SEL,
    "sum by (m) (increase(cost_total{%s}[$__rate_interval]))" % SEL,
    HQ,
    "1 / " + HQ,
    f"({HQ}) == ({HQ})",
    "sum by (url) (rate(b[$__rate_interval])) / sum by (url) (rate(t[$__rate_interval]))",
    'cgroup{namespace=~"$namespace",pod=~"$pod"}',
    'label_join(info{namespace=~"$namespace"}, "gateway", "/", "namespace", "name")',
]


@pytest.mark.parametrize("text", DASHBOARD_SHAPES)
def test_dashboard_expression_shapes_parse(text):
    variables = {"namespace": ["a", "b-c"], "gateway": ["ns/gw"], "pod": "p", **builtin_variables(15, 1800)}
    assert parse(expand(text, variables)).type == "vector"


def test_precedence_and_left_associativity():
    e = parse("a == b * 2 / c")
    assert (e.op, e.lhs, e.rhs.op, e.rhs.lhs.op, e.rhs.rhs) == ("==", Selector("a"), "/", "*", Selector("c"))
    assert parse("(a == b) * c").op == "*"
    assert parse("-1 * a").lhs == Number(-1.0)


def test_aggregation_modifier_before_or_after():
    assert parse("sum by (a, b,) (m)") == parse("sum(m) by (a, b)") == Aggregation("sum", Selector("m"), ("a", "b"))
    assert parse("count(m)") == Aggregation("count", Selector("m"))


def test_selector_and_call():
    e = parse('rate(m{a="1", b!~"x|y",}[1m30s])')
    assert isinstance(e, Call) and e.args[0].range == 90
    assert [(m.label, m.op, m.value) for m in e.args[0].matchers] == [("a", "=", "1"), ("b", "!~", "x|y")]
    assert isinstance(parse("a * on(x) group_left b"), Binary)


def test_regexes_are_anchored_and_missing_labels_are_empty():
    m = parse('m{a=~"ab|cd"}').matchers[0]
    assert m.matches({"a": "ab"}) and not m.matches({"a": "abz"}) and not m.matches({})
    assert parse('m{a=""}').matchers[0].matches({})


@pytest.mark.parametrize("text", [
    "abs(m)", "topk(1, m)", "sum without (a) (m)", "a + b", "a - 1", "a > 1", "a and b", "a == bool 1",
    "a * ignoring(x) b", "a * on(x) group_right b", "m offset 5m", "m @ 100", "rate(m[5m:1m])", "-m",
    '{__name__="m"}', 'm{__name__=~"x"}', "sum(m)[5m]",
])
def test_unsupported_is_named(text):
    with pytest.raises(UnsupportedError, match="^unsupported: "):
        parse(text)


@pytest.mark.parametrize("text", [
    "", "(", "m)", "m{", "m{a}", "m{a=1}", "m[]", "m[0s]", "rate(m)", "rate(m[1m], 2)", "sum(m[1m])", "sum(1)",
    "histogram_quantile(m, m)", "label_join(m, 1, 2, 3)", "m[1m] * 2", "1 == 1", "a b", 'm{a=~"("}',
    "1 * on(a) m", "a * on(x) group_left(x) b", "(" * 100 + "m" + ")" * 100, "m" * 20000, "*".join("m" * 2000),
])
def test_bad_input(text):
    with pytest.raises(PromQLError):
        parse(text)


def test_expand_escapes_values():
    assert expand('m{a="$v"}', {"v": 'x"y'}) == 'm{a="x\\"y"}'
    selector = parse(expand('m{a=~"${v}"}', {"v": ["a.b", "c|d"]}))
    matcher = selector.matchers[0]
    assert matcher.matches({"a": "a.b"}) and matcher.matches({"a": "c|d"}) and not matcher.matches({"a": "aXb"})
    assert expand('m{a=~"x$"}', {}) == 'm{a=~"x$"}'
    with pytest.raises(PromQLError):
        expand("m{a=$nope}", {})


def test_rate_interval():
    assert builtin_variables(15, 60)["__rate_interval"] == "60000ms"
    assert builtin_variables(120, 60)["__rate_interval"] == "135000ms"
