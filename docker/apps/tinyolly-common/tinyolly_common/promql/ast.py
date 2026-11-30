import re
from dataclasses import dataclass
from functools import cached_property
from typing import Optional, Tuple, Union

from .errors import PromQLError

MAX_REGEX_LENGTH = 1000


@dataclass(frozen=True)
class Matcher:
    label: str
    op: str  # = != =~ !~
    value: str

    @cached_property
    def regex(self) -> re.Pattern:
        if len(self.value) > MAX_REGEX_LENGTH:
            raise PromQLError(f"regular expression longer than {MAX_REGEX_LENGTH} characters")
        try:
            return re.compile(self.value, re.DOTALL)
        except re.error as e:
            raise PromQLError(f"bad regular expression {self.value!r}: {e}") from None

    def matches(self, labels: dict) -> bool:
        actual = labels.get(self.label, "")  # a missing label is the empty string
        if self.op == "=":
            return actual == self.value
        if self.op == "!=":
            return actual != self.value
        found = self.regex.fullmatch(actual) is not None  # PromQL regexes are fully anchored
        return found if self.op == "=~" else not found


@dataclass(frozen=True)
class Number:
    value: float
    type = "scalar"


@dataclass(frozen=True)
class String:
    value: str
    type = "string"


@dataclass(frozen=True)
class Selector:
    name: str
    matchers: Tuple[Matcher, ...] = ()
    range: Optional[float] = None  # seconds; set for a range vector

    @property
    def type(self) -> str:
        return "vector" if self.range is None else "matrix"


@dataclass(frozen=True)
class Call:
    func: str
    args: tuple
    type = "vector"


@dataclass(frozen=True)
class Aggregation:
    op: str
    expr: "Expr"
    by: Tuple[str, ...] = ()
    type = "vector"


@dataclass(frozen=True)
class Binary:
    op: str  # * / ==
    lhs: "Expr"
    rhs: "Expr"
    on: Optional[Tuple[str, ...]] = None
    group_left: Optional[Tuple[str, ...]] = None

    @property
    def type(self) -> str:
        return "vector" if "vector" in (self.lhs.type, self.rhs.type) else "scalar"


Expr = Union[Number, String, Selector, Call, Aggregation, Binary]
