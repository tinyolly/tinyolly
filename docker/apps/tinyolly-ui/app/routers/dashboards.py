"""Import and show Grafana-style dashboards. Imported JSON is untrusted: size limited, never fetched from.

The JSON files in dashboards/ are built in and always listed. Imported dashboards are held in memory on purpose: they
last as long as this process, and are imported again after a restart.
"""

import json
import math
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from tinyolly_common import Storage
from tinyolly_common.dashboard_data import dashboard_data
from tinyolly_common.dashboard_model import DashboardError, normalize

from ..core.request_limits import read_json_body
from ..dependencies import get_storage
from .promql import respond

router = APIRouter(prefix="/api/dashboards", tags=["Metrics"])

MAX_DASHBOARDS = 20
MAX_DASHBOARD_BYTES = 1024 * 1024
MAX_REQUEST_BYTES = 100_000
MAX_POINTS = 2000


async def _body(request: Request, limit: int):
    try:
        return await read_json_body(request, limit)
    except (ValueError, RecursionError):
        raise HTTPException(status_code=400, detail="Invalid JSON") from None


BUILTIN_DIR = Path(__file__).resolve().parents[2] / "dashboards"
_dashboards: dict = {}  # imported: id -> (original JSON text, normalized model)


def _read_builtins() -> dict:
    found = {}
    for path in sorted(BUILTIN_DIR.glob("*.json")):
        text = path.read_text()
        found[f"builtin-{path.stem}"] = (text, normalize(json.loads(text)))
    return found


_builtins = _read_builtins()  # a broken built-in file is a packaging error: fail at startup


def _load(dashboard_id: str) -> tuple:
    found = _builtins.get(dashboard_id) or _dashboards.get(dashboard_id)
    if not found:
        raise HTTPException(status_code=404, detail="No such dashboard")
    return found


@router.get("", operation_id="list_dashboards", summary="Imported dashboards")
async def list_dashboards():
    """Built-in ones first, then imported, each group by title."""
    return [entry for source, builtin in ((_builtins, True), (_dashboards, False))
            for entry in sorted(({"id": i, "title": model["title"], "builtin": builtin}
                                 for i, (_, model) in source.items()), key=lambda d: d["title"])]


@router.post("", operation_id="import_dashboard", summary="Import a dashboard JSON")
async def import_dashboard(request: Request):
    raw = await _body(request, MAX_DASHBOARD_BYTES)
    try:
        model = normalize(raw)
        text = json.dumps(raw)
    except (DashboardError, ValueError, RecursionError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if len(_dashboards) >= MAX_DASHBOARDS:
        raise HTTPException(status_code=400, detail=f"at most {MAX_DASHBOARDS} dashboards; delete one first")
    dashboard_id = uuid.uuid4().hex[:12]
    _dashboards[dashboard_id] = (text, model)
    return {"id": dashboard_id, "title": model["title"]}


@router.get("/{dashboard_id}", operation_id="get_dashboard", summary="A dashboard's panels and variables")
async def get_dashboard(dashboard_id: str):
    return {"id": dashboard_id, "builtin": dashboard_id in _builtins, **_load(dashboard_id)[1]}


@router.get("/{dashboard_id}/export", operation_id="export_dashboard", summary="The imported JSON")
async def export_dashboard(dashboard_id: str):
    return Response(_load(dashboard_id)[0], media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="dashboard-{dashboard_id}.json"'})


@router.delete("/{dashboard_id}", operation_id="delete_dashboard", summary="Delete a dashboard")
async def delete_dashboard(dashboard_id: str):
    _load(dashboard_id)
    if dashboard_id in _builtins:
        raise HTTPException(status_code=400, detail="Built-in dashboards cannot be deleted")
    del _dashboards[dashboard_id]
    return {"deleted": dashboard_id}


@router.post("/{dashboard_id}/data", operation_id="dashboard_data", summary="Variables and panel data")
async def data(dashboard_id: str, request: Request, storage: Storage = Depends(get_storage)):
    """Body: {start, end, step, panels: [id], selections: {variable: [values] | "$__all"}}."""
    _, model = _load(dashboard_id)
    body = await _body(request, MAX_REQUEST_BYTES)
    try:
        start, end, step = float(body["start"]), float(body["end"]), float(body["step"])
        panels = {int(i) for i in body.get("panels", [])}
        selections = dict(body.get("selections") or {})
    except (KeyError, TypeError, ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Need numeric start, end, step") from None
    if not (all(map(math.isfinite, (start, end, step))) and 0 < end - start <= 86400 and step >= 1
            and (end - start) / step <= MAX_POINTS):
        raise HTTPException(status_code=400, detail="Bad time range or step")
    return await respond(storage, lambda: dashboard_data(
        storage.db_path, model, selections, panels, start, end, step))
