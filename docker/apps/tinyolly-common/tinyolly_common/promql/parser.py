"""Recursive-descent parser for the supported PromQL subset, written from the public PromQL documentation."""
import math

from .ast import Aggregation, Binary, Call, Expr, Matcher, Number, Selector, String
from .errors import PromQLError, UnsupportedError
from .lexer import Token, tokenize

MAX_QUERY_LENGTH = 10_000
MAX_DEPTH = 60
MAX_OPERATORS = 100  # a flat chain a*a*a... builds a tree as deep as it is long

AGGREGATIONS = {"sum", "avg", "min", "max", "count"}
UNSUPPORTED_AGGREGATIONS = {"group", "stddev", "stdvar", "topk", "bottomk", "count_values", "quantile",
                            "limitk", "limit_ratio"}
# name -> argument types; a trailing "..." repeats the type before it zero or more times
FUNCTIONS = {
    "rate": ("matrix",),
    "irate": ("matrix",),
    "increase": ("matrix",),
    "histogram_quantile": ("scalar", "vector"),
    "label_join": ("vector", "string", "string", "string", "..."),
}
# Higher binds tighter. The whole PromQL table, so unsupported operators are reported as such.
PRECEDENCE = {"or": 1, "and": 2, "unless": 2, "==": 3, "!=": 3, "<": 3, ">": 3, "<=": 3, ">=": 3,
              "+": 4, "-": 4, "*": 5, "/": 5, "%": 5, "atan2": 5, "^": 6}
SUPPORTED_OPERATORS = {"*", "/", "=="}


def parse(text: str) -> Expr:
    if len(text) > MAX_QUERY_LENGTH:
        raise PromQLError(f"query longer than {MAX_QUERY_LENGTH} characters")
    p = _Parser(tokenize(text))
    expr = p.expression()
    if p.peek.kind != "EOF":
        p.fail("unexpected input")
    return expr


class _Parser:
    def __init__(self, tokens: list):
        self.tokens = tokens
        self.i = 0
        self.depth = 0
        self.operators = 0

    @property
    def peek(self) -> Token:
        return self.tokens[self.i]

    def next(self) -> Token:
        t = self.tokens[self.i]
        if t.kind != "EOF":
            self.i += 1
        return t

    def fail(self, message: str):
        t = self.peek
        found = "end of query" if t.kind == "EOF" else repr(t.value)
        raise PromQLError(f"{message}: found {found} at position {t.pos}")

    def at(self, op: str) -> bool:
        return self.peek.kind == "OP" and self.peek.value == op

    def accept(self, op: str) -> bool:
        if self.at(op):
            self.next()
            return True
        return False

    def expect(self, op: str):
        if not self.accept(op):
            self.fail(f"expected {op!r}")

    def keyword(self, word: str) -> bool:
        if self.peek.kind == "IDENT" and self.peek.value.lower() == word:
            self.next()
            return True
        return False

    def expression(self, min_precedence: int = 1) -> Expr:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise PromQLError("query is nested too deeply")
        lhs = self.unary()
        while True:
            t = self.peek
            op = t.value if t.kind == "OP" else t.value.lower() if t.kind == "IDENT" else None
            precedence = PRECEDENCE.get(op)
            if precedence is None or precedence < min_precedence:
                break
            if op not in SUPPORTED_OPERATORS:
                raise UnsupportedError(f"operator {op!r}")
            self.operators += 1
            if self.operators > MAX_OPERATORS:
                raise PromQLError(f"more than {MAX_OPERATORS} operators")
            self.next()
            on, group_left = self.vector_matching()
            rhs = self.expression(precedence + 1)  # every supported operator is left-associative
            lhs = self.binary(op, lhs, rhs, on, group_left)
        self.depth -= 1
        return lhs

    def vector_matching(self):
        if self.keyword("bool"):
            raise UnsupportedError("'bool' modifier")
        if self.keyword("ignoring"):
            raise UnsupportedError("'ignoring' vector matching")
        on = self.label_list() if self.keyword("on") else None
        group_left = None
        if self.keyword("group_right"):
            raise UnsupportedError("'group_right'")
        if self.keyword("group_left"):
            if on is None:
                raise UnsupportedError("'group_left' without 'on'")
            group_left = self.label_list() if self.at("(") else ()
        return on, group_left

    def binary(self, op, lhs, rhs, on, group_left) -> Binary:
        for side in (lhs, rhs):
            if side.type not in ("scalar", "vector"):
                raise PromQLError(f"operator {op!r} needs scalars or instant vectors, got a {side.type}")
        if lhs.type == rhs.type == "scalar" and op == "==":
            raise PromQLError("comparisons between scalars need the 'bool' modifier")
        if on is not None and not lhs.type == rhs.type == "vector":
            raise PromQLError("vector matching needs an instant vector on both sides")
        if group_left and set(group_left) & set(on):
            raise PromQLError("a label cannot be in both 'on' and 'group_left'")
        return Binary(op, lhs, rhs, on, group_left)

    def unary(self) -> Expr:
        t = self.peek
        if t.kind == "OP" and t.value in "+-":
            self.next()
            if self.peek.kind == "NUMBER" or (self.peek.kind == "IDENT" and self.peek.value.lower() == "inf"):
                value = self.unary().value
                return Number(-value if t.value == "-" else value)
            raise UnsupportedError("unary operator on an expression")
        expr = self.primary()
        if self.at("["):
            raise UnsupportedError("subquery or range on a non-selector")
        if self.at("@") or (self.peek.kind == "IDENT" and self.peek.value.lower() == "offset"):
            raise UnsupportedError(f"{self.peek.value!r} modifier")
        return expr

    def primary(self) -> Expr:
        t = self.peek
        if t.kind == "NUMBER":
            self.next()
            return Number(t.value)
        if t.kind == "STRING":
            self.next()
            return String(t.value)
        if self.accept("("):
            expr = self.expression()
            self.expect(")")
            return expr
        if self.at("{"):
            raise UnsupportedError("selector without a metric name")
        if t.kind != "IDENT":
            self.fail("expected an expression")
        self.next()
        word = t.value.lower()
        if word in ("inf", "nan") and not self.at("{") and not self.at("["):
            return Number(math.inf if word == "inf" else math.nan)
        if t.value in AGGREGATIONS | UNSUPPORTED_AGGREGATIONS and (self.at("(") or self.peek.value in ("by", "without")):
            if t.value in UNSUPPORTED_AGGREGATIONS:
                raise UnsupportedError(f"aggregation {t.value!r}")
            return self.aggregation(t.value)
        if self.at("("):
            return self.call(t.value)
        return self.selector(t.value)

    def label_name(self) -> str:
        t = self.peek
        if t.kind != "IDENT" or ":" in t.value:
            self.fail("expected a label name")
        self.next()
        return t.value

    def label_list(self) -> tuple:
        self.expect("(")
        labels = []
        while not self.accept(")"):
            labels.append(self.label_name())
            if not self.accept(","):
                self.expect(")")
                break
        return tuple(labels)

    def grouping(self):
        if self.keyword("without"):
            raise UnsupportedError("'without' grouping")
        return self.label_list() if self.keyword("by") else None

    def aggregation(self, op: str) -> Aggregation:
        by = self.grouping()
        self.expect("(")
        expr = self.expression()
        self.expect(")")
        if by is None:
            by = self.grouping()
        if expr.type != "vector":
            raise PromQLError(f"{op}() needs an instant vector, got a {expr.type}")
        return Aggregation(op, expr, by or ())

    def call(self, name: str) -> Call:
        if name not in FUNCTIONS:
            raise UnsupportedError(f"function {name!r}")
        self.expect("(")
        args = []
        while not self.accept(")"):
            args.append(self.expression())
            if not self.accept(","):
                self.expect(")")
                break
        expected = FUNCTIONS[name]
        if expected[-1] == "...":
            fixed = expected[:-2]
            expected = fixed + (expected[-2],) * max(len(args) - len(fixed), 0)
        if len(args) != len(expected):
            raise PromQLError(f"{name}() got {len(args)} arguments")
        for number, (arg, kind) in enumerate(zip(args, expected, strict=True), 1):
            if arg.type != kind:
                raise PromQLError(f"{name}() argument {number} must be a {kind}, got a {arg.type}")
        return Call(name, tuple(args))

    def selector(self, name: str) -> Selector:
        matchers = []
        if self.accept("{"):
            while not self.accept("}"):
                label = self.label_name()
                op = self.peek.value if self.peek.kind == "OP" else None
                if op not in ("=", "!=", "=~", "!~"):
                    self.fail("expected a label matching operator")
                self.next()
                if self.peek.kind != "STRING":
                    self.fail("expected a quoted label value")
                if label == "__name__":
                    raise UnsupportedError("matching on __name__")
                matcher = Matcher(label, op, self.next().value)
                if op in ("=~", "!~"):
                    matcher.regex  # noqa: B018 - reject a bad pattern at parse time
                matchers.append(matcher)
                if not self.accept(","):
                    self.expect("}")
                    break
        window = None
        if self.accept("["):
            if self.peek.kind != "DURATION":
                self.fail("expected a duration")
            window = self.next().value
            if self.at(":"):
                raise UnsupportedError("subquery")
            self.expect("]")
            if window <= 0:
                raise PromQLError("range must be positive")
        return Selector(name, tuple(matchers), window)
