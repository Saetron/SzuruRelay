import time
from collections import OrderedDict
from typing import Any, Optional, Tuple

from config import config


class TTLCache:
    """Lightweight in-memory LRU cache with per-entry TTL expiration."""

    def __init__(self, max_size: int = 256):
        self._max_size = max_size
        self._store: "OrderedDict[Any, Tuple[float, Any]]" = OrderedDict()

    def get(self, key: Any) -> Any:
        if config.CACHE_TTL <= 0:
            return None
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: Any, value: Any, ttl: Optional[float] = None) -> None:
        effective_ttl = config.CACHE_TTL if ttl is None else ttl
        if effective_ttl <= 0:
            return
        now = time.monotonic()
        if key in self._store:
            self._store.move_to_end(key)
        elif len(self._store) >= self._max_size:
            self._store.popitem(last=False)
        self._store[key] = (now + effective_ttl, value)

    def clear(self) -> None:
        self._store.clear()


api_cache = TTLCache(max_size=256)
