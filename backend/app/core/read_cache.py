"""Small in-process cache for expensive, read-only aggregate queries.

The cache deliberately has no database or business knowledge.  It only caches
completed values for a short time and coalesces concurrent misses for the same
key.  This keeps the first page load from opening several identical database
queries at once, while the short TTL keeps monitoring data fresh.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class _Entry:
    value: Any
    expires_at: float


class AsyncReadCache:
    """An event-loop local TTL cache with single-flight loading."""

    def __init__(self, max_entries: int = 128) -> None:
        self._entries: dict[str, _Entry] = {}
        self._inflight: dict[str, asyncio.Task[Any]] = {}
        self._lock = asyncio.Lock()
        self._max_entries = max_entries

    async def get_or_set(
        self,
        key: str,
        loader: Callable[[], Awaitable[Any]],
        ttl: float,
    ) -> Any:
        now = time.monotonic()
        async with self._lock:
            entry = self._entries.get(key)
            if entry and entry.expires_at > now:
                return entry.value

            task = self._inflight.get(key)
            if task is None:
                task = asyncio.create_task(loader())
                self._inflight[key] = task

        try:
            # The loader uses the request's AsyncSession, so it must finish
            # with that request.  The browser fetch layer already keeps the
            # shared HTTP request alive when an individual caller is aborted.
            value = await task
            async with self._lock:
                # A failed loader never reaches this branch, so stale values
                # are naturally discarded only after a successful refresh.
                self._entries[key] = _Entry(value=value, expires_at=time.monotonic() + ttl)
                if len(self._entries) > self._max_entries:
                    oldest_key = min(self._entries, key=lambda item: self._entries[item].expires_at)
                    self._entries.pop(oldest_key, None)
            return value
        finally:
            async with self._lock:
                if self._inflight.get(key) is task:
                    self._inflight.pop(key, None)

    async def invalidate(self, prefix: str | None = None) -> None:
        async with self._lock:
            if prefix is None:
                self._entries.clear()
                return
            for key in [key for key in self._entries if key.startswith(prefix)]:
                self._entries.pop(key, None)


READ_CACHE = AsyncReadCache()
