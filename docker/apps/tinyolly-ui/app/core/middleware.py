"""HTTP middleware configuration"""

import os
import time
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from .telemetry import get_metrics


def endpoint_label(request: Request) -> str:
    """Low-cardinality endpoint label: the matched route template ("/api/traces/{trace_id}"), never the raw
    path, so scanners or per-id URLs cannot create unbounded metric series."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    if request.url.path.startswith("/static/"):
        return "/static/*"
    return "unmatched"


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Extra browser origins allowed to call mutating endpoints (comma-separated, e.g. "http://localhost:3000").
EXTRA_ORIGINS = {o.strip().rstrip("/") for o in os.getenv("TINYOLLY_ALLOWED_ORIGINS", "").split(",") if o.strip()}


def cross_site_rejection(request: Request) -> str | None:
    """Why a state-changing request must be refused as cross-site, or None to allow it.

    TinyOlly has no auth, so any web page open in the presenter's browser could otherwise POST to it (push a
    collector config that exports telemetry elsewhere, reset data). Browsers always send Origin (and
    Sec-Fetch-Site) on cross-origin POSTs; curl, the MCP server and the SRE agent send neither and pass.
    The UI itself is same-origin. There is no CORS middleware, so other origins cannot read responses either.
    """
    if request.method in SAFE_METHODS:
        return None
    origin = request.headers.get("origin")
    if origin and origin != "null":
        if origin.rstrip("/") in EXTRA_ORIGINS:
            return None
        if urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower():
            return f"cross-origin request from {origin} refused"
    elif origin == "null":
        return "request from an opaque origin refused"
    if request.headers.get("sec-fetch-site") == "cross-site":
        return "cross-site request refused"
    return None


def setup_middleware(app):
    """Setup all middleware for the FastAPI app"""
    metrics = get_metrics()
    
    # Add custom metrics middleware
    @app.middleware("http")
    async def metrics_middleware(request: Request, call_next):
        """Track request metrics for all HTTP endpoints"""
        start_time = time.time()

        try:
            response = await call_next(request)
            endpoint = endpoint_label(request)   # resolved after routing so the template is available

            metrics["request_counter"].add(1, {"method": request.method, "endpoint": endpoint})
            
            # Track response time
            duration_ms = (time.time() - start_time) * 1000
            metrics["response_time_histogram"].record(duration_ms, {
                "method": request.method,
                "endpoint": endpoint,
                "status": response.status_code
            })
            
            # Track errors
            if response.status_code >= 400:
                metrics["error_counter"].add(1, {
                    "method": request.method,
                    "endpoint": endpoint,
                    "status": response.status_code
                })
            
            # Prevent browser caching of static JS/CSS so deploys pick up immediately
            if request.url.path.startswith("/static/") and request.url.path.endswith((".js", ".css")):
                response.headers["Cache-Control"] = "no-cache"
            
            return response
        except Exception as e:
            # Track exceptions
            metrics["request_counter"].add(1, {"method": request.method, "endpoint": endpoint_label(request)})
            metrics["error_counter"].add(1, {
                "method": request.method,
                "endpoint": endpoint_label(request),
                "error_type": type(e).__name__
            })
            raise
    
    @app.middleware("http")
    async def same_origin_guard(request: Request, call_next):
        """Refuse state-changing requests that a browser sent from another site (see cross_site_rejection)."""
        reason = cross_site_rejection(request)
        if reason:
            return JSONResponse({"detail": reason}, status_code=403)
        return await call_next(request)
    
    # Add GZip compression middleware
    app.add_middleware(GZipMiddleware, minimum_size=1000)
