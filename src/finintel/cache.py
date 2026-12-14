"""Response cache and rate limiting backends (in-memory or Redis).

Redis is used when the API runs with several workers/replicas so that cache entries and
rate-limit counters are shared; the in-memory backends keep single-process development
dependency-free.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from typing import Any, Protocol

from finintel.config import Settings


class Cache(Protocol):
    def get(self, key: str) -> Any | None: ...
    def set(self, key: str, value: Any, ttl: int) -> None: ...


class NullCache:
    def get(self, key: str) -> Any | None:
        return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        return None


class MemoryCache:
    def __init__(self, max_items: int = 512):
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.max_items = max_items

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expires, value = item
            if expires < time.time():
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: str, value: Any, ttl: int) -> None:
        with self._lock:
            self._data[key] = (time.time() + ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self.max_items:
                self._data.popitem(last=False)


class RedisCache:
    def __init__(self, client: Any, prefix: str = "finintel:cache:"):
        self.client = client
        self.prefix = prefix

    def get(self, key: str) -> Any | None:
        raw = self.client.get(self.prefix + key)
        return json.loads(raw) if raw else None

    def set(self, key: str, value: Any, ttl: int) -> None:
        self.client.set(self.prefix + key, json.dumps(value, default=str), ex=ttl)


def cache_key(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def make_cache(settings: Settings, redis_client: Any = None) -> Cache:
    if settings.cache_backend == "none":
        return NullCache()
    if settings.cache_backend == "redis":
        if redis_client is None:
            import redis

            redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        return RedisCache(redis_client)
    return MemoryCache()


# ------------------------------------------------------------------------- rate limiting
class RateLimiter(Protocol):
    def allow(self, key: str) -> tuple[bool, int]: ...


class MemoryRateLimiter:
    """Fixed-window counter per key. Returns (allowed, retry_after_seconds)."""

    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self._windows: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = int(time.time())
        window = now // 60
        with self._lock:
            w, count = self._windows.get(key, (window, 0))
            if w != window:
                w, count = window, 0
            count += 1
            self._windows[key] = (w, count)
        if count > self.limit:
            return False, 60 - (now % 60)
        return True, 0


class RedisRateLimiter:
    def __init__(self, client: Any, limit_per_minute: int, prefix: str = "finintel:rl:"):
        self.client = client
        self.limit = limit_per_minute
        self.prefix = prefix

    def allow(self, key: str) -> tuple[bool, int]:
        now = int(time.time())
        k = f"{self.prefix}{key}:{now // 60}"
        pipe = self.client.pipeline()
        pipe.incr(k)
        pipe.expire(k, 61)
        count, _ = pipe.execute()
        if int(count) > self.limit:
            return False, 60 - (now % 60)
        return True, 0


def make_rate_limiter(settings: Settings, redis_client: Any = None) -> RateLimiter:
    if settings.rate_limit_backend == "redis":
        if redis_client is None:
            import redis

            redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        return RedisRateLimiter(redis_client, settings.rate_limit_per_minute)
    return MemoryRateLimiter(settings.rate_limit_per_minute)
