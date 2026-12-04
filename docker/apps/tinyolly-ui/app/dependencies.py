"""Shared dependencies for dependency injection"""

from functools import lru_cache

from tinyolly_common import Storage

from .managers.websocket import ConnectionManager


@lru_cache()
def get_storage() -> Storage:
    """Get storage instance (singleton)."""
    # The OTLP receiver shares this database and runs expiry and size trimming; a second loop only adds lock contention.
    return Storage(cleanup=False)


# Singleton instances
_connection_manager = None


def get_connection_manager() -> ConnectionManager:
    """Get WebSocket connection manager (singleton)"""
    global _connection_manager
    if _connection_manager is None:
        _connection_manager = ConnectionManager()
    return _connection_manager

