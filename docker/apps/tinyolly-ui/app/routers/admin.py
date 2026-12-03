"""Admin endpoints"""

import datetime
import time

import psutil
from fastapi import APIRouter, Depends
from models import AdminStatsResponse

from tinyolly_common import Storage

from ..dependencies import get_storage

router = APIRouter(prefix="/admin", tags=["System"])


@router.get(
    '/stats',
    response_model=AdminStatsResponse,
    operation_id="admin_stats",
    summary="Get detailed system statistics",
    description="""
    Get comprehensive TinyOlly performance and health metrics:

    - **Telemetry counts**: Traces, spans, logs, metrics
    - **DB usage**: SQLite file size, pages, limits
    - **Metric cardinality**: Current vs max, dropped count
    - **Process uptime**: Runtime duration

    Useful for monitoring TinyOlly's resource usage and performance.
    """
)
async def admin_stats(storage: Storage = Depends(get_storage)):
    """Get detailed admin statistics including DB and performance metrics"""
    stats = await storage.get_admin_stats()

    # Add uptime calculation
    process = psutil.Process()
    uptime_seconds = time.time() - process.create_time()
    uptime_str = str(datetime.timedelta(seconds=int(uptime_seconds)))
    stats['uptime'] = uptime_str

    return stats


@router.post(
    '/reset',
    operation_id="admin_reset",
    summary="Delete all stored telemetry",
    description="Testing/demo hook: removes every stored trace, span, log and metric (and cached service views) "
                "so a run or demo starts from a clean slate. Collector config is untouched.",
)
async def admin_reset(storage: Storage = Depends(get_storage)):
    removed = await storage.clear_all()
    return {"status": "ok", "removed": removed}
