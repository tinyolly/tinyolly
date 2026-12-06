"""
Pydantic models for TinyOlly API request/response validation and OpenAPI schema generation.
"""
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standard error response"""
    detail: str = Field(..., description="Error message describing what went wrong")
    
    class Config:
        json_schema_extra = {
            "example": {
                "detail": "Trace not found"
            }
        }


class HealthResponse(BaseModel):
    """Health check response"""
    status: Literal["healthy", "unhealthy"]
    storage: Literal["connected", "disconnected"]
    
    class Config:
        json_schema_extra = {
            "example": {
                "status": "healthy",
                "storage": "connected"
            }
        }


class IngestResponse(BaseModel):
    """Response for ingestion endpoints"""
    status: Literal["ok"]
    
    class Config:
        json_schema_extra = {
            "example": {
                "status": "ok"
            }
        }


class TraceDetail(BaseModel):
    """Complete trace with all spans"""
    trace_id: str = Field(..., description="Unique trace identifier")
    spans: List[Dict[str, Any]] = Field(..., description="All spans in the trace")
    span_count: int = Field(..., description="Total number of spans")
    
    class Config:
        json_schema_extra = {
            "example": {
                "trace_id": "trace-xyz",
                "spans": [{"span_id": "abc123", "name": "GET /api/users"}],
                "span_count": 1
            }
        }


class MetricMetadata(BaseModel):
    """Metric metadata"""
    name: str = Field(..., description="Metric name")
    type: str = Field(..., description="Metric type (gauge, counter, histogram, etc.)")
    unit: str = Field(default="", description="Metric unit")
    description: str = Field(default="", description="Metric description")
    resource_count: int = Field(..., description="Number of unique resource combinations")
    attribute_combinations: int = Field(..., description="Number of unique attribute combinations")
    label_count: int = Field(..., description="Number of label dimension keys")
    services: List[str] = Field(default=[], description="List of service names emitting this metric")

    class Config:
        json_schema_extra = {
            "example": {
                "name": "http.server.duration",
                "type": "histogram",
                "unit": "ms",
                "description": "HTTP request duration",
                "resource_count": 3,
                "attribute_combinations": 10,
                "services": ["frontend", "backend"]
            }
        }


class MetricDetail(BaseModel):
    """Detailed metric information with time series"""
    name: str = Field(..., description="Metric name")
    type: str = Field(..., description="Metric type")
    unit: str = Field(default="", description="Metric unit")
    description: str = Field(default="", description="Metric description")
    series: List[Dict[str, Any]] = Field(..., description="Time series data")


class MetricQueryResult(BaseModel):
    """Result of metric query with filters"""
    name: str
    type: str
    unit: str
    description: str
    series: List[Dict[str, Any]]
    filters: Dict[str, Dict[str, Any]] = Field(..., description="Applied filters")


class ServiceMap(BaseModel):
    """Service dependency graph"""
    nodes: List[Dict[str, Any]] = Field(..., description="Service nodes")
    edges: List[Dict[str, Any]] = Field(..., description="Service connections")


class AdminStatsResponse(BaseModel):
    """Detailed admin statistics including DB and performance metrics"""
    telemetry: Dict[str, int] = Field(..., description="Telemetry data counts (traces, spans, logs, metrics)")
    db: Dict[str, Any] = Field(..., description="SQLite database size and page stats")
    cardinality: Dict[str, float] = Field(..., description="Metric cardinality stats (percent_used is fractional)")
    uptime: Optional[str] = Field(None, description="TinyOlly uptime")
