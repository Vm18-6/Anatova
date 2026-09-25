"""Sliding-window rate limiting. In-memory per process; swap `RateLimiter` for a Redis-backed one when scaling out."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.netutil import client_ip

AI_PATHS = ("/api/chat", "/api/research", "/api/search", "/api/mcq/generate", "/api/flashcards/generate", "/api/cases/", "/api/osce/", "/api/study-plan/generate", "/api/drugs/ask")


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False, int(window - (now - q[0])) + 1
            q.append(now)
            if len(self._hits) > 50_000:  # bound memory
                for k in [k for k, v in self._hits.items() if not v][:10_000]:
                    self._hits.pop(k, None)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        if not settings.RATE_LIMIT_ENABLED or request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        ip = client_ip(request) or "unknown"
        if path.startswith("/api/billing/webhook"):
            bucket, limit = "webhook", max(settings.RATE_LIMIT_DEFAULT_PER_MIN * 4, 600)  # provider retries can burst; signatures are verified before any work
        elif path.startswith("/api/auth/login") or path.startswith("/api/auth/register") or path.startswith("/api/auth/refresh"):
            bucket, limit = "auth", settings.RATE_LIMIT_AUTH_PER_MIN
        elif path.startswith(AI_PATHS) and request.method in ("POST", "PUT"):
            bucket, limit = "ai", settings.RATE_LIMIT_AI_PER_MIN
        elif path.startswith("/api"):
            bucket, limit = "default", settings.RATE_LIMIT_DEFAULT_PER_MIN
        else:
            return await call_next(request)
        ok, retry = limiter.allow(f"{bucket}:{ip}", limit)
        if not ok:
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429, headers={"Retry-After": str(retry)})
        return await call_next(request)
