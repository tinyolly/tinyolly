"""Prometheus-shaped query API over the stored metrics (a PromQL subset)."""

import asyncio
import math
import re
import sqlite3
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import ORJSONResponse

from tinyolly_common import Storage
from tinyolly_common.promql.ast import Selector
from tinyolly_common.promql.errors import ExecutionError, PromQLError
from tinyolly_common.promql.evaluator import LOOKBACK, Limits, evaluate
from tinyolly_common.promql.format import format_value
from tinyolly_common.promql.lexer import tokenize
from tinyolly_common.promql.parser import parse
from tinyolly_common.promql.source import SQLiteSource

from ..dependencies import get_storage

router = APIRouter(prefix="/api/v1", tags=["Metrics"])

LIMITS = Limits()
MAX_FORM_BYTES = 100_000
MAX_OUTPUT_POINTS = 1_000_000
MAX_SELECTORS = 10
_LABEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Queries are CPU-bound Python in worker threads: a few at a time keeps the rest of the UI responsive.
_slots = asyncio.Semaphore(2)
_STATUS = {"bad_data": 400, "execution": 422, "timeout": 503}


async def _params(request: Request) -> list:
    pairs = list(request.query_params.multi_items())
    if request.method == "POST":
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_FORM_BYTES:
                raise HTTPException(status_code=413, detail="Payload too large")
        pairs += parse_qsl(body.decode("utf-8", "replace"))
    return pairs


def _required(params: dict, name: str) -> str:
    value = params.get(name, "").strip()
    if not value:
        raise PromQLError(f"missing parameter {name!r}")
    return value


def _time(text: str) -> float:
    """Unix seconds or RFC 3339."""
    try:
        value = float(text)
    except ValueError:
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            raise PromQLError(f"bad time {text!r}") from None
        value = (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()
    if not math.isfinite(value):
        raise PromQLError(f"bad time {text!r}")
    return value


def _step(text: str) -> float:
    """Seconds or a PromQL duration."""
    try:
        return float(text)
    except ValueError:
        tokens = tokenize(text)
        if len(tokens) == 2 and tokens[0].kind == "DURATION":
            return tokens[0].value
        raise PromQLError(f"bad step {text!r}") from None


def _query(db_path: str, text: str, start: float, end: float, step: float, instant: bool) -> dict:
    result = evaluate(parse(text), SQLiteSource(db_path).fetch, start, end, step, LIMITS)
    if result.type == "scalar":
        value = format_value(result.scalar)
        if instant:
            return {"resultType": "scalar", "result": [start, value]}
        return {"resultType": "matrix", "result": [{"metric": {}, "values": [[t, value] for t in result.steps]}]}
    if len(result.series) * len(result.steps) > MAX_OUTPUT_POINTS:
        raise ExecutionError("result too large; aggregate the query or increase the step")
    if instant:
        return {"resultType": "vector", "result": [
            {"metric": labels, "value": [start, format_value(values[0])]} for labels, values in result.series]}
    return {"resultType": "matrix", "result": [
        {"metric": labels,
         "values": [[t, format_value(v)] for t, v in zip(result.steps, values, strict=True) if v is not None]}
        for labels, values in result.series]}


async def respond(storage: Storage, work) -> ORJSONResponse:
    """Run `work()` in a thread and wrap its result or error the way the Prometheus HTTP API does."""
    try:
        await storage._ensure_initialized()
        async with _slots:
            data = await asyncio.to_thread(work)
    except PromQLError as e:
        return ORJSONResponse({"status": "error", "errorType": e.error_type, "error": str(e)},
                              status_code=_STATUS[e.error_type])
    except sqlite3.OperationalError as e:
        return ORJSONResponse({"status": "error", "errorType": "unavailable", "error": f"storage: {e}"},
                              status_code=503)
    return ORJSONResponse({"status": "success", "data": data})


@router.api_route("/query", methods=["GET", "POST"], operation_id="promql_query", summary="Instant PromQL query")
async def query(request: Request, storage: Storage = Depends(get_storage)):
    params = dict(await _params(request))

    def work():
        text = _required(params, "query")
        at = _time(params["time"]) if params.get("time") else time.time()
        return _query(storage.db_path, text, at, at, 1.0, instant=True)

    return await respond(storage, work)


@router.api_route("/query_range", methods=["GET", "POST"], operation_id="promql_query_range",
                  summary="Range PromQL query")
async def query_range(request: Request, storage: Storage = Depends(get_storage)):
    params = dict(await _params(request))

    def work():
        text = _required(params, "query")
        start, end = _time(_required(params, "start")), _time(_required(params, "end"))
        step = _step(_required(params, "step"))
        return _query(storage.db_path, text, start, end, step, instant=False)

    return await respond(storage, work)


@router.api_route("/label/{label}/values", methods=["GET"], operation_id="promql_label_values",
                  summary="Values of a metric label")
async def label_values(label: str, request: Request, storage: Storage = Depends(get_storage)):
    pairs = await _params(request)
    params = dict(pairs)

    def work():
        if not _LABEL.fullmatch(label):
            raise PromQLError(f"bad label name {label!r}")
        texts = [value for key, value in pairs if key == "match[]"]
        if len(texts) > MAX_SELECTORS:
            raise PromQLError(f"more than {MAX_SELECTORS} selectors")
        selectors = [parse(text) for text in texts]
        if any(not isinstance(s, Selector) or s.range is not None for s in selectors):
            raise PromQLError("match[] must be a series selector")
        end = _time(params["end"]) if params.get("end") else time.time()
        start = _time(params["start"]) if params.get("start") else end - LOOKBACK
        if not 0 <= end - start <= LIMITS.max_range:
            raise PromQLError("bad time range")
        return SQLiteSource(storage.db_path).label_values(label, selectors, start, end)

    return await respond(storage, work)
