"""Dashboard variable and macro substitution, applied to the query text before parsing."""
import re
from typing import Mapping, Sequence, Union

from .errors import PromQLError, UnsupportedError

DEFAULT_SCRAPE_INTERVAL = 15.0
_VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)(:\w+)?\}|([A-Za-z_]\w*))")


def duration(seconds: float) -> str:
    return f"{max(int(round(seconds * 1000)), 1)}ms"


def builtin_variables(step: float, range_seconds: float, scrape_interval: float = DEFAULT_SCRAPE_INTERVAL) -> dict:
    # Grafana documents $__rate_interval as max($__interval + scrape interval, 4 * scrape interval).
    return {
        "__rate_interval": duration(max(step + scrape_interval, 4 * scrape_interval)),
        "__interval": duration(step),
        "__range": duration(range_seconds),
    }


def _in_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("'", "\\'").replace("\n", "\\n")


def expand(text: str, variables: Mapping[str, Union[str, Sequence[str]]]) -> str:
    """Replace $name and ${name}. A list value (multi-value or All) becomes an escaped regex alternation."""

    def replace(match: re.Match) -> str:
        name = match.group(1) or match.group(3)
        if match.group(2):
            raise UnsupportedError(f"variable format {match.group(0)!r}")
        if name not in variables:
            raise PromQLError(f"unknown variable ${name}")
        value = variables[name]
        if name.startswith("__"):
            return value
        if isinstance(value, str):
            return _in_string(value)
        options = [re.escape(v) for v in value]
        return _in_string(options[0] if len(options) == 1 else f"({'|'.join(options)})")

    return _VARIABLE.sub(replace, text)
