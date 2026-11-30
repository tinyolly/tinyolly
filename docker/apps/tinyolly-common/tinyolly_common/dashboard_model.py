"""Turns an untrusted Grafana dashboard JSON object into the small dict the renderer uses."""
import re

MAX_PANELS = 200
MAX_VARIABLES = 30
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_VARIABLE_NAME = re.compile(r"[A-Za-z_]\w*")


class DashboardError(ValueError):
    pass


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _text(value, limit: int = 500, default: str = "") -> str:
    return value[:limit] if isinstance(value, str) and value else default


def _seconds(value, pattern: str, default: int) -> int:
    match = re.fullmatch(pattern, value) if isinstance(value, str) else None
    return int(match.group(1)) * _UNIT_SECONDS[match.group(2)] if match else default


def _grid(value) -> dict:
    grid = _dict(value)

    def number(key: str, default: int, low: int, high: int) -> int:
        found = grid.get(key)
        return max(low, min(found if type(found) is int else default, high))

    x = number("x", 0, 0, 23)
    return {"x": x, "y": number("y", 0, 0, 10_000), "w": number("w", 12, 1, 24 - x), "h": number("h", 8, 1, 100)}


def _panel(raw: dict) -> dict:
    fields = _dict(raw.get("fieldConfig"))
    targets = [{"refId": _text(t.get("refId")), "expr": _text(t.get("expr"), 10_000),
                "legend": _text(t.get("legendFormat")), "instant": bool(t.get("instant"))}
               for t in _list(raw.get("targets"))
               if isinstance(t, dict) and _text(t.get("expr")) and not t.get("hide")]
    kind = _text(raw.get("type"))
    if kind != "timeseries":
        reason = f"panel type '{kind}' is not supported"
    elif raw.get("transformations"):
        reason = "transformations are not supported"
    elif fields.get("overrides"):
        reason = "field overrides are not supported"
    else:
        reason = None if targets else "panel has no query"
    return {"id": 0, "title": _text(raw.get("title"), 200), "type": kind,
            "description": _text(raw.get("description")), "unit": _text(_dict(fields.get("defaults")).get("unit")),
            "grid": _grid(raw.get("gridPos")), "targets": targets, "unsupported": reason}


def _position(raw: dict) -> tuple:
    grid = _grid(raw.get("gridPos"))
    return grid["y"], grid["x"]


def _sections(panels: list) -> list:
    sections = [{"title": None, "collapsed": False, "panels": []}]
    for raw in sorted((p for p in panels if isinstance(p, dict)), key=_position):
        if raw.get("type") == "row":
            nested = sorted((p for p in _list(raw.get("panels")) if isinstance(p, dict)), key=_position)
            sections.append({"title": _text(raw.get("title"), 200), "collapsed": bool(raw.get("collapsed")),
                             "panels": [_panel(p) for p in nested]})
        else:
            sections[-1]["panels"].append(_panel(raw))
    sections = [s for s in sections if s["panels"] or s["title"] is not None]
    number = 0
    for section in sections:
        for panel in section["panels"]:
            number += 1
            panel["id"] = number
    return sections


def _variable(raw: dict) -> dict:
    query = raw.get("query")
    if isinstance(query, dict):
        query = query.get("query")
    name = raw["name"]
    all_value = raw.get("allValue")
    return {"name": name, "type": _text(raw.get("type")), "label": _text(raw.get("label"), default=name),
            "query": _text(query, 10_000), "regex": _text(raw.get("regex")), "multi": bool(raw.get("multi")),
            "includeAll": bool(raw.get("includeAll")),
            "allValue": all_value[:500] if isinstance(all_value, str) else None, "hide": bool(raw.get("hide"))}


def normalize(raw) -> dict:
    if isinstance(raw, dict) and isinstance(raw.get("dashboard"), dict):
        raw = raw["dashboard"]
    if not isinstance(raw, dict) or not isinstance(raw.get("panels"), list):
        raise DashboardError("not a dashboard: expected an object with a 'panels' list")
    panels = raw["panels"]
    nested = sum(len(_list(p.get("panels"))) for p in panels if isinstance(p, dict))
    if len(panels) + nested > MAX_PANELS:
        raise DashboardError(f"more than {MAX_PANELS} panels")
    variables = _list(_dict(raw.get("templating")).get("list"))
    if len(variables) > MAX_VARIABLES:
        raise DashboardError(f"more than {MAX_VARIABLES} variables")
    return {
        "title": _text(raw.get("title"), 200, "Untitled"),
        "time": _seconds(_dict(raw.get("time")).get("from"), r"now-(\d{1,9})([smhd])", 1800),
        "refresh": _seconds(raw.get("refresh"), r"(\d{1,9})([smhd])", 0),
        "variables": [_variable(v) for v in variables
                      if isinstance(v, dict) and v.get("type") != "datasource"
                      and isinstance(v.get("name"), str) and _VARIABLE_NAME.fullmatch(v["name"])],
        "sections": _sections(panels),
    }
