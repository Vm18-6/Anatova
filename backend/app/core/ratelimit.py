"""Sliding-window rate limiting. In-memory per process; swap `RateLimiter` for a Redis-backed one when scaling out."""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.netutil import client_ip

AI_PATHS = ("/api/chat", "/api/research", "/api/search", "/api/mcq/generate", "/api/flashcards/generate", "/api/cases/", "/api/osce/", "/api/study-plan/generate", "/api/drugs/ask")


class RateLimiter:
    def __init__(self, *, max_keys: int = 50_000, cleanup_interval: float = 30.0) -> None:
        self._hits: dict[str, tuple[deque[float], float]] = {}
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._cleanup_interval = cleanup_interval
        self._next_cleanup = 0.0

    def allow(self, key: str, limit: int, window: float = 60.0) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            if now >= self._next_cleanup:
                expired = [k for k, (q, ttl) in self._hits.items() if not q or q[-1] + ttl <= now]
                for k in expired:
                    del self._hits[k]
                self._next_cleanup = now + self._cleanup_interval
            bucket = self._hits.get(key)
            if bucket is None:
                if len(self._hits) >= self._max_keys:
                    # Preserve valid counters rather than evicting live limits or allowing unbounded growth.
                    return False, max(1, int(self._next_cleanup - now) + 1)
                q: deque[float] = deque()
            else:
                q = bucket[0]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit and q:
                return False, int(window - (now - q[0])) + 1
            if limit <= 0:
                return False, max(1, int(window))
            q.append(now)
            self._hits[key] = (q, window)
            return True, 0

    def refund(self, key: str) -> None:
        """Give back the most recent hit of `key` (an attempt that failed through no fault of the caller must not start the cooldown)."""
        with self._lock:
            bucket = self._hits.get(key)
            if bucket:
                q, _ = bucket
                q.pop()
                if not q:
                    del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._next_cleanup = 0.0


limiter = RateLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        if not settings.RATE_LIMIT_ENABLED or request.method == "OPTIONS":
            return await call_next(request)
        path = request.url.path
        ip = client_ip(request) or "unknown"
        if path.startswith(("/api/auth/login", "/api/auth/register", "/api/auth/refresh", "/api/auth/password-reset", "/api/auth/google", "/api/auth/verify-email", "/api/auth/resend-verification")):
            bucket, limit = "auth", settings.RATE_LIMIT_AUTH_PER_MIN
        elif path.startswith(AI_PATHS) and request.method in ("POST", "PUT"):
            bucket, limit = "ai", settings.RATE_LIMIT_AI_PER_MIN
        elif path.startswith("/api"):
            bucket, limit = "default", settings.RATE_LIMIT_DEFAULT_PER_MIN
        elif path.startswith(("/glossary", "/sitemap.xml")):  # public pages that read the database: a script must not be able to keep it busy
            bucket, limit = "public", settings.RATE_LIMIT_DEFAULT_PER_MIN
        else:
            return await call_next(request)
        ok, retry = limiter.allow(f"{bucket}:{ip}", limit)
        if not ok:
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429, headers={"Retry-After": str(retry)})
        return await call_next(request)
