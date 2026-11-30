"""How values and series are written out."""
import math


def format_value(value: float) -> str:
    """A sample value as the Prometheus HTTP API writes it."""
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    return str(int(value)) if value == int(value) and abs(value) < 1e15 else repr(float(value))


def series_name(labels: dict) -> str:
    """name{a="1", b="2"}"""
    body = ", ".join(f'{k}="{_quote(v)}"' for k, v in sorted(labels.items()) if k != "__name__")
    name = labels.get("__name__", "")
    return f"{name}{{{body}}}" if body or not name else name


def _quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
