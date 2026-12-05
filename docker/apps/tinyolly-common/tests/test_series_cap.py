"""Per-metric series cap: one noisy metric (say, labeled by user id) must not crowd out the others."""
import sqlite3
import time

import pytest

from tinyolly_common import storage_common
from tinyolly_common.storage_sqlite import StorageSQLite


def _point(name, user, value=1.0):
    return {"name": name, "type": "gauge", "resource": {"service.name": "s"}, "attributes": {"user": user},
            "value": value, "timestamp": time.time()}


def _count(storage, sql, *args):
    c = sqlite3.connect(storage.db_path)
    try:
        return c.execute(sql, args).fetchone()[0]
    finally:
        c.close()


def _series(storage, name):
    return _count(storage, "SELECT COUNT(DISTINCT resource_hash || attr_hash) FROM metrics_series WHERE name = ?", name)


def _samples(storage, name):
    return _count(storage, "SELECT COUNT(*) FROM metrics_series WHERE name = ?", name)


def test_default_cap():
    assert storage_common.MAX_SERIES_PER_METRIC == 2000


@pytest.mark.asyncio
async def test_new_series_over_the_cap_are_dropped_and_counted_but_others_continue(storage):
    storage.max_series_per_metric = 3
    await storage._write_datapoints([_point("noisy", str(i)) for i in range(10)])    # one batch over the cap
    await storage._write_datapoints([_point("noisy", "0"), _point("noisy", "new"), _point("quiet", "a")])
    assert _series(storage, "noisy") == 3
    assert _samples(storage, "noisy") == 4          # the existing series "0" keeps updating
    assert _series(storage, "quiet") == 1
    stats = await storage.get_cardinality_stats()
    assert stats["dropped_count"] == 8
    assert stats["dropped_names"] == ["noisy"]
    admin = await storage.get_admin_stats()
    assert admin["cardinality"]["max_series_per_metric"] == 3


@pytest.mark.asyncio
async def test_expired_series_and_reset_free_up_room(tmp_path):
    storage = StorageSQLite(db_path=str(tmp_path / "t.db"), ttl=60, cleanup=False)   # cleanup runs only when called
    storage.max_series_per_metric = 1
    await storage._write_datapoints([_point("m", "a")])
    c = sqlite3.connect(storage.db_path)
    for table in ("metrics_series", "metrics_series_keys"):
        c.execute(f"UPDATE {table} SET expires_at = 0")
    c.commit()
    c.close()
    await storage._write_datapoints([_point("m", "b")])     # "a" has expired, even before cleanup ran
    assert _samples(storage, "m") == 2
    await storage._cleanup_expired_and_trim()
    assert _count(storage, "SELECT COUNT(*) FROM metrics_series_keys") == 1
    await storage.clear_all()
    assert _count(storage, "SELECT COUNT(*) FROM metrics_series_keys") == 0
    await storage._write_datapoints([_point("m", "c")])
    assert _samples(storage, "m") == 1
    await storage.close()
