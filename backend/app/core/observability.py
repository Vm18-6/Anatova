"""Structured logging, request IDs, access logs, metrics and request-size limits."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.netutil import client_ip

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
_REQ_ID = re.compile(r"^[A-Za-z0-9._\-]{8,64}$")
_SEVERITY = {"DEBUG": "DEBUG", "INFO": "INFO", "WARNING": "WARNING", "ERROR": "ERROR", "CRITICAL": "CRITICAL"}


class JsonFormatter(logging.Formatter):
    """One JSON object per line; `severity` and `message` are understood by Google Cloud Logging. Secrets are redacted by the handler filter."""

    def format(self, record: logging.LogRecord) -> str:
        out = {
            "severity": _SEVERITY.get(record.levelname, "DEFAULT"), "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "logger": record.name,
            "message": record.getMessage(),
        }
        rid = request_id_var.get()
        if rid:
            out["request_id"] = rid
        for k in ("method", "path", "status", "duration_ms", "client_ip"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["exception"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging() -> None:
    from app.ai.providers import RedactingFilter

    level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=level)
    root.setLevel(level)
    for h in root.handlers:
        h.setFormatter(JsonFormatter() if settings.LOG_FORMAT.lower() == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        if not any(isinstance(f, RedactingFilter) for f in h.filters):
            h.addFilter(RedactingFilter())  # no log line from any library may contain a credential
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs of outbound calls can carry query parameters
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# ------------------------------------------------------------------ metrics (per process; scrape every instance)


class Metrics:
    BUCKETS = (0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self.latency_sum: dict[str, float] = defaultdict(float)
        self.latency_count: dict[str, int] = defaultdict(int)
        self.latency_bucket: dict[tuple[str, float], int] = defaultdict(int)
        self.started = time.time()

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        with self._lock:
            self.requests[(method, route, str(status))] += 1
            self.latency_sum[route] += seconds
            self.latency_count[route] += 1
            for b in self.BUCKETS:
                if seconds <= b:
                    self.latency_bucket[(route, b)] += 1

    def render(self) -> str:
        lines = ["# TYPE anatova_http_requests_total counter"]
        with self._lock:
            for (m, r, s), n in sorted(self.requests.items()):
                lines.append(f'anatova_http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}')
            lines.append("# TYPE anatova_http_request_duration_seconds histogram")
            for r in sorted(self.latency_count):
                for b in self.BUCKETS:
                    lines.append(f'anatova_http_request_duration_seconds_bucket{{route="{r}",le="{b}"}} {self.latency_bucket.get((r, b), 0)}')
                lines.append(f'anatova_http_request_duration_seconds_bucket{{route="{r}",le="+Inf"}} {self.latency_count[r]}')
                lines.append(f'anatova_http_request_duration_seconds_sum{{route="{r}"}} {self.latency_sum[r]:.6f}')
                lines.append(f'anatova_http_request_duration_seconds_count{{route="{r}"}} {self.latency_count[r]}')
        lines += ["# TYPE anatova_uptime_seconds gauge", f"anatova_uptime_seconds {time.time() - self.started:.0f}"]
        return "\n".join(lines) + "\n"


metrics = Metrics()
_METHODS = frozenset(("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"))


def route_label(path: str, template: str | None = None) -> str:
    """Use router-owned labels only; unmatched request text never becomes a metric label."""
    if not path.startswith(f"{settings.API_PREFIX}/"):
        return "/static"
    if not template or template == "/{full_path}":
        return f"{settings.API_PREFIX}/unmatched"
    # FastAPI exposes the included route's template without the app's common API prefix.
    return template if template.startswith(f"{settings.API_PREFIX}/") else f"{settings.API_PREFIX}{template}"


class RequestContextMiddleware:
    """Assigns/propagates X-Request-ID, records metrics and writes one access-log line per request (no query string, no bodies)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.log = logging.getLogger("anatova.access")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        rid = headers.get("x-request-id", "")
        if not _REQ_ID.match(rid):
            rid = uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status = {"code": 500}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", []).append((b"x-request-id", rid.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            dur = time.perf_counter() - start
            path = scope.get("path", "")
            method = scope.get("method", "")
            template = getattr(scope.get("route"), "path_format", None)
            metrics.observe(method if method in _METHODS else "OTHER", route_label(path, template), status["code"], dur)
            if path.startswith("/api") and path != "/api/health/live":
                from starlette.requests import Request

                self.log.info("%s %s -> %s", scope.get("method"), path, status["code"], extra={"method": scope.get("method"), "path": path, "status": status["code"], "duration_ms": int(dur * 1000), "client_ip": client_ip(Request(scope))})
            request_id_var.reset(token)


class BodySizeLimitMiddleware:
    """Rejects oversized request bodies before they are read into memory (Content-Length and chunked streams)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _limit(self, path: str) -> int:
        if path.startswith("/api/admin/documents"):
            return (settings.MAX_UPLOAD_MB + 1) * 1024 * 1024
        return settings.MAX_REQUEST_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        limit = self._limit(scope.get("path", ""))
        declared = next((v for k, v in scope["headers"] if k == b"content-length"), None)
        if declared and declared.isdigit() and int(declared) > limit:
            await self._reject(send)
            return
        state = {"received": 0, "overflow": False, "started": False}

        async def limited_receive() -> Message:
            msg = await receive()
            if msg["type"] == "http.request":
                state["received"] += len(msg.get("body", b""))
                if state["received"] > limit:  # chunked / undeclared bodies: stop reading and abort the handler
                    state["overflow"] = True
                    return {"type": "http.disconnect"}
            return msg

        async def guarded_send(message: Message) -> None:
            if state["overflow"]:
                return  # the aborted handler's output is discarded; a 413 is sent instead
            if message["type"] == "http.response.start":
                state["started"] = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not state["overflow"]:
                raise
        if state["overflow"] and not state["started"]:
            await self._reject(send)

    @staticmethod
    async def _reject(send: Send) -> None:
        body = b'{"detail":"Request body too large"}'
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
