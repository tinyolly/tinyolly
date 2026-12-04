"""Only one process runs cleanup: the UI and the receiver trimming one file at once contends for the write lock."""
import asyncio

import pytest

from tinyolly_common.storage_sqlite import StorageSQLite


@pytest.mark.parametrize("kwargs, runs", [({}, True), ({"cleanup": False}, False)])
def test_cleanup_task_follows_the_flag(tmp_path, kwargs, runs):
    async def run():
        storage = StorageSQLite(db_path=str(tmp_path / "t.db"), **kwargs)
        assert await storage.is_connected()
        assert (storage._cleanup_task is not None) is runs
        await storage.close()

    asyncio.run(run())
