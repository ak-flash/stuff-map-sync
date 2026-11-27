"""Small single-process LAN rate limiter.

Docker MVP runs one worker. Production multi-worker deployment should put a
shared limiter/reverse proxy in front of this service.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

from .config import settings


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(status_code=429, detail="Слишком много запросов")
            hits.append(now)


write_limiter = RateLimiter(limit=settings.write_rate_limit, window_seconds=60)
read_limiter = RateLimiter(limit=settings.read_rate_limit, window_seconds=60)


def request_key(request: Request) -> str:
    # LAN-сервис single-user; токен не включаем, чтобы не хранить секрет в памяти.
    return request.client.host if request.client else "unknown"
