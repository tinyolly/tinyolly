"""Settings read from the environment, shared by the SQLite storage modules."""

import logging
import os

import zstandard as zstd

logger = logging.getLogger("tinyolly_common.storage_sqlite")

logger = logging.getLogger(__name__)

SQLITE_DB_PATH = os.getenv("SQLITE_DB_PATH", "/data/tinyolly.db")
TTL_SECONDS = int(os.getenv("SQLITE_TTL_SECONDS", os.getenv("REDIS_TTL", "1800")))
MAX_METRIC_CARDINALITY = int(os.getenv("MAX_METRIC_CARDINALITY", "1000"))
# Distinct resource + attribute combinations stored per metric name.
MAX_SERIES_PER_METRIC = int(os.getenv("MAX_SERIES_PER_METRIC", "2000"))
COMPRESSION_THRESHOLD = int(os.getenv("COMPRESSION_THRESHOLD_BYTES", "512"))
SERVICE_GRAPH_CACHE_TTL = int(os.getenv("SERVICE_GRAPH_CACHE_TTL", "5"))
SERVICE_VIEW_CACHE_TTL = int(os.getenv("SERVICE_VIEW_CACHE_TTL", "20"))
SERVICE_SNAPSHOT_TTL_SECONDS = int(os.getenv("SERVICE_SNAPSHOT_TTL_SECONDS", "3600"))
SERVICE_RESET_TTL_SECONDS = int(os.getenv("SERVICE_RESET_TTL_SECONDS", "86400"))
MAX_DB_SIZE_MB = int(os.getenv("MAX_DB_SIZE_MB", "256"))
# Share of the size cap reserved for metric samples, so high-volume spans cannot evict metric history.
METRICS_SIZE_SHARE = float(os.getenv("METRICS_SIZE_SHARE", "0.25"))
SQLITE_PAGE_SIZE = 4096
# Hard ceiling 10% above the cap: trimming starts at 90% of the cap but only runs once a minute, so a burst
# needs room above it instead of failing with SQLITE_FULL.
MAX_PAGE_COUNT = max(int(MAX_DB_SIZE_MB * 1024 * 1024 * 1.1) // SQLITE_PAGE_SIZE, 1)
# Idle connections kept open per process, and the size the WAL file is cut back to after a checkpoint.
POOL_SIZE = 4
WAL_SIZE_LIMIT_BYTES = 64 * 1024 * 1024
# Free pages returned to the file system per cleanup cycle (8 MB). New data reuses free pages anyway.
VACUUM_PAGES_PER_CLEANUP = 2000
# Write transactions held longer than this are logged: they starve the other process.
SLOW_WRITE_SECONDS = 2.0

zstd_compressor = zstd.ZstdCompressor(level=3)
zstd_decompressor = zstd.ZstdDecompressor()
