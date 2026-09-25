from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware

from app.ai.providers import RedactingFilter
from app.api import admin, auth, billing, cases, chat, drugs, flashcards, mcq, osce, profile, provenance, research, sources, studyplan
from app.core.config import ROOT_DIR, settings
from app.core.ratelimit import RateLimitMiddleware
from app.core.security import hash_password, validate_password_strength
from app.db import session as dbsession
from app.db.models import Profile, Subscription, User
from app.db.session import Base

logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("anatova")
for _handler in logging.getLogger().handlers:
    _handler.addFilter(RedactingFilter())  # no log line from any library may contain a credential

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def ensure_admin() -> None:
    if not (settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD):
        return
    err = validate_password_strength(settings.ADMIN_PASSWORD)
    if err:
        logger.error("ADMIN_PASSWORD rejected: %s", err)
        return
    with dbsession.SessionLocal() as db:
        email = settings.ADMIN_EMAIL.lower()
        u = db.scalar(select(User).where(User.email == email))
        if u:
            return
        u = User(email=email, password_hash=hash_password(settings.ADMIN_PASSWORD), role="admin")
        db.add(u)
        db.flush()
        db.add(Profile(user_id=u.id, full_name="Administrator", level="doctor"))
        db.add(Subscription(user_id=u.id, plan="PREMIUM", status="active", source="admin"))
        db.commit()
        logger.info("Admin account created for %s", email)


def _background_reindex() -> None:
    try:
        from app.rag.ingest import reindex_missing

        with dbsession.SessionLocal() as db:
            res = reindex_missing(db, limit=1500)
            if res["embedded"]:
                logger.info("Re-embedded %d chunks with %s", res["embedded"], res["embedder"])
    except Exception as e:  # noqa: BLE001
        logger.warning("background reindex skipped: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(dbsession.engine)
    ensure_admin()
    if not settings.is_test:
        threading.Thread(target=_background_reindex, daemon=True).start()
    yield


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
        path = request.url.path
        if not path.startswith(("/api", "/docs", "/redoc", "/openapi.json")):
            resp.headers.setdefault("Content-Security-Policy", CSP)
        if settings.is_production:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if path.startswith("/api"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME, version="2.0.0", lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs", redoc_url=None, openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.add_middleware(SecurityHeaders)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"], max_age=600,
    )
    for r in (auth.router, profile.router, chat.router, research.router, sources.router, provenance.router, billing.router, mcq.router, cases.router, osce.router, flashcards.router, studyplan.router, drugs.router, admin.router):
        app.include_router(r, prefix=settings.API_PREFIX)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # noqa: ANN001
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()

__all__ = ["app", "Path"]

