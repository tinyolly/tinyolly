"""Write-lock contention between the UI and the OTLP receiver, which share one SQLite file."""
import asyncio
import multiprocessing
import os
import sqlite3
import time

from tinyolly_common import storage_common
from tinyolly_common.storage_common import VACUUM_PAGES_PER_CLEANUP
from tinyolly_common.storage_sqlite import StorageSQLite


def _span(prefix, i):
    now = time.time_ns()
    return {
        "traceId": f"{prefix}{i:031x}", "spanId": f"{prefix}{i:015x}", "name": f"op{i}", "kind": 1,
        "startTimeUnixNano": str(now), "endTimeUnixNano": str(now + 1000), "attributes": [],
        "status": {}, "serviceName": "svc", "resource": {"service.name": "svc"}, "scope": {},
    }


def _run(test, tmp_path, **kwargs):
    async def run():
        storage = StorageSQLite(db_path=str(tmp_path / "t.db"), cleanup=False, **kwargs)
        await storage._ensure_initialized()
        try:
            await test(storage)
        finally:
            await storage.close()

    asyncio.run(run())


def test_cache_does_not_need_the_database_write_lock(tmp_path):
    async def check(storage):
        writer = sqlite3.connect(storage.db_path, isolation_level=None)
        writer.execute("BEGIN IMMEDIATE")
        try:
            started = time.monotonic()
            await storage._cache_set_json("service_graph_cache_v5:x", {"a": 1}, 60)
            assert await storage._cache_get_json("service_graph_cache_v5:x") == {"a": 1}
            await storage._cache_delete_like("service_graph_cache_v%")
            assert await storage._cache_get_json("service_graph_cache_v5:x") is None
            assert time.monotonic() - started < 1
        finally:
            writer.execute("ROLLBACK")
            writer.close()

    _run(check, tmp_path)


def test_cache_expires_returns_copies_and_is_emptied_by_reset(tmp_path):
    async def check(storage):
        await storage._cache_set_json("gone", {"a": 1}, 0)
        assert await storage._cache_get_json("gone") is None
        await storage._cache_set_json("k", {"a": [1]}, 60)
        (await storage._cache_get_json("k"))["a"].append(2)
        assert await storage._cache_get_json("k") == {"a": [1]}
        await storage.clear_all()
        assert await storage._cache_get_json("k") is None

    _run(check, tmp_path)


def test_connections_are_reused_and_never_returned_inside_a_transaction(tmp_path):
    async def check(storage):
        first = await storage._connect()
        raw = first.raw
        await first.execute("BEGIN IMMEDIATE")
        await first.close()
        second = await storage._connect()
        assert second.raw is raw
        assert not second.raw.in_transaction
        await second.close()
        other = sqlite3.connect(storage.db_path, isolation_level=None, timeout=0)
        other.execute("BEGIN IMMEDIATE")      # raises if the first transaction leaked
        other.execute("ROLLBACK")
        other.close()

    _run(check, tmp_path)


def test_cleanup_does_not_wait_for_readers_and_leaves_no_lock(tmp_path):
    async def check(storage):
        await storage.store_spans([_span("a", i) for i in range(200)])
        reader = sqlite3.connect(storage.db_path, isolation_level=None)
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM spans").fetchone()
        try:
            await storage.store_spans([_span("b", i) for i in range(200)])   # WAL frames past the reader's snapshot
            started = time.monotonic()
            await storage._cleanup_expired_and_trim()
            assert time.monotonic() - started < 2      # a TRUNCATE checkpoint waited out the 5 s busy timeout
        finally:
            reader.execute("ROLLBACK")
            reader.close()
        other = sqlite3.connect(storage.db_path, isolation_level=None, timeout=0)
        other.execute("BEGIN IMMEDIATE")
        other.execute("ROLLBACK")
        other.close()

    _run(check, tmp_path)


def test_page_ceiling_leaves_headroom_above_the_size_cap():
    cap_pages = storage_common.MAX_DB_SIZE_MB * 1024 * 1024 // storage_common.SQLITE_PAGE_SIZE
    assert storage_common.MAX_PAGE_COUNT >= int(cap_pages * 1.1)


def _writer_process(path, prefix, batches, errors):
    async def run():
        storage = StorageSQLite(db_path=path, cleanup=False)
        try:
            for b in range(batches):
                await storage.store_spans([_span(prefix, b * 100 + i) for i in range(100)])
        finally:
            await storage.close()

    try:
        asyncio.run(run())
    except Exception as e:
        errors.put(f"writer {prefix}: {e!r}")


def test_two_writer_processes_with_cleanup_and_reads_lose_nothing(tmp_path):
    path = str(tmp_path / "t.db")
    ctx = multiprocessing.get_context("spawn")
    errors = ctx.Queue()

    async def run():
        storage = StorageSQLite(db_path=path, cleanup=False)
        await storage._ensure_initialized()
        writers = [ctx.Process(target=_writer_process, args=(path, p, 40, errors)) for p in "ab"]
        for w in writers:
            w.start()
        try:
            while any(w.is_alive() for w in writers):
                await storage._cleanup_expired_and_trim()
                await storage.get_recent_traces(100)
                await storage._cache_set_json("k", {"a": 1}, 5)
                await asyncio.sleep(0.05)
            conn = await storage._connect()
            async with conn.execute("SELECT COUNT(*) FROM spans") as cur:
                count = (await cur.fetchone())[0]
            await conn.close()
        finally:
            for w in writers:
                w.join(60)
            await storage.close()
        return count

    count = asyncio.run(run())
    assert errors.empty(), errors.get()
    assert count == 2 * 40 * 100


def _pragma(path, name):
    c = sqlite3.connect(path)
    try:
        return c.execute(f"PRAGMA {name}").fetchone()[0]
    finally:
        c.close()


def test_reset_does_not_vacuum_and_cleanup_reclaims_a_bounded_step(tmp_path):
    async def check(storage):
        pad = "".join(f"{i:08x}" for i in range(40000))
        spans = [_span("a", i) for i in range(200)]
        for i, s in enumerate(spans):
            s["attributes"] = [{"key": "pad", "value": {"stringValue": os.urandom(60000).hex() + pad[:i]}}]
        await storage.store_spans(spans)
        await storage.clear_all()
        free = _pragma(storage.db_path, "freelist_count")
        assert free > VACUUM_PAGES_PER_CLEANUP      # a full vacuum under the write lock took seconds on a full DB
        await storage._cleanup_expired_and_trim()
        reclaimed = free - _pragma(storage.db_path, "freelist_count")
        assert VACUUM_PAGES_PER_CLEANUP * 0.9 <= reclaimed <= VACUUM_PAGES_PER_CLEANUP * 1.1

    _run(check, tmp_path)
