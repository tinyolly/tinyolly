"""Variables and panel data of an imported dashboard. Synchronous: call from a worker thread."""
import re
import time

from .promql.ast import MAX_REGEX_LENGTH, Aggregation, Binary, Call, Selector
from .promql.errors import PromQLError
from .promql.evaluator import NAME, Limits, evaluate
from .promql.format import format_value, series_name
from .promql.macros import builtin_variables, expand
from .promql.parser import parse
from .promql.source import SQLiteSource

ALL = "$__all"
MAX_OPTIONS = 1000
MAX_SERIES_PER_PANEL = 200
DEADLINE = 20.0  # for a whole dashboard refresh
_LABEL_VALUES = re.compile(r"^\s*label_values\(\s*(?:(.*),\s*)?([A-Za-z_]\w*)\s*\)\s*$", re.DOTALL)
_QUERY_RESULT = re.compile(r"^\s*query_result\((.*)\)\s*$", re.DOTALL)
_REFERENCE = re.compile(r"\$\{?([A-Za-z_]\w*)")
_LEGEND = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")


def _filter(options: list, pattern: str) -> list:
    """Apply a variable's regex: keep matching options, taking the first capture group if there is one."""
    if not pattern:
        return options
    flags = 0
    wrapped = re.fullmatch(r"/(.*)/([a-z]*)", pattern, re.DOTALL)
    if wrapped:
        pattern, flags = wrapped.group(1), re.IGNORECASE if "i" in wrapped.group(2) else 0
    if len(pattern) > MAX_REGEX_LENGTH:
        raise PromQLError("variable regex is too long")
    try:
        compiled = re.compile(pattern, flags)
    except re.error as e:
        raise PromQLError(f"bad variable regex: {e}") from None
    found = []
    for option in options:
        match = compiled.search(option)
        if match:
            found.append((match.group(1) if compiled.groups else match.group(0)) or "")
    return found


def _options(source: SQLiteSource, query: str, values: dict, start: float, end: float) -> list:
    match = _LABEL_VALUES.match(query)
    if match:
        text, label = match.groups()
        selectors = []
        if text:
            selector = parse(expand(text, values))
            if not isinstance(selector, Selector) or selector.range is not None:
                raise PromQLError("unsupported: label_values() needs a plain series selector")
            selectors = [selector]
        return source.label_values(label, selectors, start, end)
    match = _QUERY_RESULT.match(query)
    if match:
        result = evaluate(parse(expand(match.group(1), values)), source.fetch, end, end)
        return [f"{series_name(labels)} {format_value(v[0])} {int(end * 1000)}" for labels, v in result.series]
    raise PromQLError("unsupported: variable query (only label_values and query_result)")


def resolve_variables(source: SQLiteSource, variables: list, selections: dict, start: float, end: float):
    """(what the UI shows, values for expand(), {name: why it has no value})."""
    shown, values, missing = [], {}, {}
    builtins = builtin_variables(max((end - start) / 250, 5), end - start)
    for variable in variables:
        name, options, error = variable["name"], [], None
        try:
            if variable["type"] != "query":
                raise PromQLError(f"unsupported: {variable['type']!r} variables")
            found = _options(source, variable["query"], {**builtins, **values}, start, end)
            options = list(dict.fromkeys(o for o in _filter(found, variable["regex"]) if o))[:MAX_OPTIONS]
        except PromQLError as e:
            error = str(e)

        requested = selections.get(name)
        chosen = [v for v in requested if v in options] if isinstance(requested, list) else []
        if not variable["multi"]:
            chosen = chosen[:1]
        use_all = variable["includeAll"] and (requested == ALL or not chosen)
        if not use_all and not chosen:
            chosen = options[:1]

        if use_all and variable["allValue"]:
            values[name] = variable["allValue"]
        elif use_all:
            values[name] = options
        elif variable["multi"]:
            values[name] = chosen
        else:
            values[name] = chosen[0] if chosen else ""
        if error:
            missing[name] = f"variable ${name}: {error}"
        elif not options and not (use_all and variable["allValue"]):
            missing[name] = f"variable ${name} has no values ({variable['query'][:120]})"
        shown.append({"name": name, "label": variable["label"], "options": options,
                      "selected": ALL if use_all else chosen, "multi": variable["multi"],
                      "includeAll": variable["includeAll"], "hide": variable["hide"], "error": error})
    return shown, values, missing


def _metric_names(expr) -> set:
    if isinstance(expr, Selector):
        return {expr.name}
    if isinstance(expr, Call):
        return set().union(*(_metric_names(a) for a in expr.args))
    if isinstance(expr, Aggregation):
        return _metric_names(expr.expr)
    if isinstance(expr, Binary):
        return _metric_names(expr.lhs) | _metric_names(expr.rhs)
    return set()


def legend(template: str, labels: dict) -> str:
    if not template or template == "__auto":
        return series_name(labels)
    return _LEGEND.sub(lambda m: labels.get(m.group(1), ""), template)


def panel_data(source: SQLiteSource, panel: dict, values: dict, missing: dict, start: float, end: float,
               step: float, stored: set, limits: Limits) -> dict:
    """{"series": [{name, values}], "errors": [...], "notes": [...]} for one supported panel."""
    series, errors, notes = [], [], []
    builtins = builtin_variables(step, end - start)
    for target in panel["targets"]:
        absent = [missing[n] for n in dict.fromkeys(_REFERENCE.findall(target["expr"])) if n in missing]
        if absent:
            errors.extend(a for a in absent if a not in errors)
            continue
        try:
            expr = parse(expand(target["expr"], {**values, **builtins}))
            result = evaluate(expr, source.fetch, start, end, step, limits)
        except PromQLError as e:
            errors.append(str(e))
            continue
        if result.type == "scalar":
            result.series = [({}, [result.scalar] * len(result.steps))]
        if not result.series:
            unknown = sorted(_metric_names(expr) - stored)
            if unknown:
                notes.append(f"not stored: {', '.join(unknown)}")
        for labels, column in result.series:
            if len(series) >= MAX_SERIES_PER_PANEL:
                notes.append(f"only the first {MAX_SERIES_PER_PANEL} series are shown")
                break
            plain = {k: v for k, v in labels.items() if k != NAME} if target["legend"] else labels
            series.append({"name": legend(target["legend"], plain), "values": [
                [t, format_value(v)] for t, v in zip(result.steps, column, strict=True) if v is not None]})
    if not series and not errors and not notes:
        notes.append("no data in this time range")
    return {"series": series, "errors": errors, "notes": list(dict.fromkeys(notes))}


def dashboard_data(db_path: str, model: dict, selections: dict, panel_ids: set, start: float, end: float,
                   step: float) -> dict:
    deadline = time.monotonic() + DEADLINE
    source = SQLiteSource(db_path)
    variables, values, missing = resolve_variables(source, model["variables"], selections, start, end)
    stored = set(source.label_values(NAME, [], start, end))
    panels = {}
    for section in model["sections"]:
        for panel in section["panels"]:
            if panel["id"] not in panel_ids or panel["unsupported"]:
                continue
            left = deadline - time.monotonic()
            if left <= 0:
                panels[str(panel["id"])] = {"series": [], "notes": [], "errors": ["dashboard refresh took too long"]}
                continue
            panels[str(panel["id"])] = panel_data(source, panel, values, missing, start, end, step, stored,
                                                  Limits(timeout=min(left, 10.0)))
    return {"variables": variables, "panels": panels}
