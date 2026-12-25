from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app.api import public_glossary
from app.services import runtime_settings
from app.api import admin, admin_community, admin_content, admin_fsp, admin_growth, admin_settings, auth, billing, cases, challenge, chat, daily, drugs, feedback, flashcards, fsp, groups, guides, lessons, mcq, notebook, ops, osce, profile, provenance, referrals, reports, research, sources, studyplan, telegram
from app.core.config import ROOT_DIR, settings
from app.core.observability import BodySizeLimitMiddleware, RequestContextMiddleware, configure_logging
from app.core.ratelimit import RateLimitMiddleware
from app.core.security import hash_password, validate_password_strength
from app.db import session as dbsession
from app.db.session import get_db
from app.db.models import Profile, Subscription, User
from app.db.session import Base

configure_logging()
logger = logging.getLogger("anatova")

# The first path segment of every page the web app knows (frontend/src/App.tsx; tests/test_site_files.py keeps the two lists in step).
SPA_ROOTS = {
    "", "login", "register", "preview", "forgot-password", "reset-password", "verify-email", "privacy", "terms", "welcome", "dashboard", "tutor", "search", "research", "conversations",
    "subjects", "mcq", "exams", "cases", "osce", "fsp", "challenge", "notebook", "daily", "groups", "invite", "editor", "flashcards", "plan", "progress", "feedback", "lessons", "guides", "drugs", "profile", "settings", "subscription", "admin",
}
NL = chr(10)
PUBLIC_PAGES = ("/", "/preview", "/login", "/register", "/privacy", "/terms")
FRONTEND_DIST = Path(settings.FRONTEND_DIST_DIR) if settings.FRONTEND_DIST_DIR else ROOT_DIR / "frontend" / "dist"


def _origin(url: str) -> str:
    from urllib.parse import urlparse

    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else ""


# script-src stays 'self' only: the application ships no inline scripts. connect-src also allows the API origin when the SPA is served
# from a different host (split deployment) - set BACKEND_URL for that case.
_GSI = "https://accounts.google.com/gsi/"  # Google Identity Services (the "Continue with Google" button); allowed only while GOOGLE_CLIENT_ID is set


_TURNSTILE = "https://challenges.cloudflare.com"


def build_csp(google: bool, captcha: bool = False) -> str:
    return (
        f"default-src 'self'; script-src 'self'{' ' + _GSI + 'client' if google else ''}{' ' + _TURNSTILE if captcha else ''}; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com{' ' + _GSI + 'style' if google else ''}; "
        f"font-src 'self' https://fonts.gstatic.com; img-src 'self' data: https://*.googleusercontent.com https://upload.wikimedia.org; connect-src 'self' {_origin(settings.BACKEND_URL)}{' ' + _GSI if google else ''}; "
        f"{'frame-src ' + (_GSI if google else '') + (' ' + _TURNSTILE if captcha else '') + '; ' if (google or captcha) else ''}frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
    ).replace("  ", " ")


CSP = build_csp(bool(settings.GOOGLE_CLIENT_ID), bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY))


def ensure_roadmap() -> None:
    try:
        from app.services import roadmap

        with dbsession.SessionLocal() as db:
            roadmap.ensure_defaults(db)
    except Exception as e:  # noqa: BLE001 - a missing table (migration not applied yet) must not stop the service
        logger.warning("roadmap not seeded: %s", e)


def ensure_editable_content() -> None:
    """Copy the shipped lessons, glossary terms and conversation stations into the database at start-up, so the first visitors do not all do it at once."""
    try:
        from app.services import fsp, glossary, lessons

        with dbsession.SessionLocal() as db:
            lessons.ensure_seeded(db)
            glossary.ensure_seeded(db)
            fsp.ensure_seeded(db)
    except Exception as e:  # noqa: BLE001 - a missing table (migration not applied yet) must not stop the service
        logger.warning("editable content not copied: %s", e)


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


def _background_translations() -> None:
    """Load the shipped study-content translations into the database (only the missing ones are inserted)."""
    try:
        from app.services.translate import load_bundle

        with dbsession.SessionLocal() as db:
            added = load_bundle(db)
            if any(added.values()):
                logger.info("Loaded study-content translations: %s", added)
    except Exception as e:  # noqa: BLE001
        logger.warning("translation bundle not loaded: %s", e)


def warn_about_placeholder_admins() -> None:
    """An administrator account on a reserved or example domain (admin@anatova.local, @example.com) is a leftover from setup, not a person: say so
    in the log of a production start, so it is disabled or given a strong password."""
    if not settings.is_production:
        return
    try:
        with dbsession.SessionLocal() as db:
            odd = [u.email for u in db.scalars(select(User).where(User.role == "admin")) if u.email.rsplit("@", 1)[-1].lower().endswith((".local", ".test", ".invalid", ".example")) or u.email.lower().endswith("@example.com")]
    except Exception as e:  # noqa: BLE001
        logger.warning("admin account check skipped: %s", e)
        return
    if odd:
        logger.warning("Production has administrator account(s) on a placeholder domain: %s. Disable them (Admin > Users) or give them a strong, unique password.", ", ".join(odd))


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(dbsession.engine)
    if settings.auto_migrate and not settings.is_test:
        from app.db.migrate import upgrade_to_head

        upgrade_to_head()  # a failing migration stops the start-up: better a visible error than a half-migrated schema
    ensure_admin()
    ensure_roadmap()
    ensure_editable_content()
    try:
        with dbsession.SessionLocal() as db:
            runtime_settings.apply_overrides(db)  # what the administrator set in the console wins over the environment
    except Exception as e:  # noqa: BLE001 - the table does not exist yet during a rollout
        logger.warning("settings overrides not applied: %s", type(e).__name__)
    warn_about_placeholder_admins()
    if not settings.is_test:
        threading.Thread(target=_background_reindex, daemon=True).start()
        threading.Thread(target=_background_translations, daemon=True).start()
    yield


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=(), payment=()")
        # the Google sign-in popup needs the page that opens it to allow popups; API responses (and every page when Google sign-in is off) stay strict
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups" if settings.GOOGLE_CLIENT_ID and not request.url.path.startswith("/api") else "same-origin")
        resp.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        path = request.url.path
        if not path.startswith(("/api", "/docs", "/redoc", "/openapi.json")):
            resp.headers.setdefault("Content-Security-Policy", CSP)
        if settings.is_production:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if path.startswith("/api") or path.rstrip("/") in {"/verify-email", "/reset-password"}:
            resp.headers.setdefault("Cache-Control", "no-store")
        if path.rstrip("/") in {"/verify-email", "/reset-password"}:
            resp.headers["Referrer-Policy"] = "no-referrer"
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
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Content-Language"], expose_headers=["X-Request-ID", "Retry-After"], max_age=600,
    )
    if settings.ALLOWED_HOSTS.strip():
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in settings.ALLOWED_HOSTS.split(",") if h.strip()])
    app.add_middleware(BodySizeLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)  # outermost: every request gets an id, an access-log line and metrics
    for r in (ops.router, auth.router, profile.router, chat.router, research.router, sources.router, provenance.router, billing.router, mcq.router, cases.router, osce.router, fsp.router, challenge.router, notebook.router, daily.router, groups.router, referrals.router, telegram.router, reports.router, reports.editor_router, flashcards.router, studyplan.router, drugs.router, lessons.router, guides.router, feedback.router, feedback.roadmap_router, admin.router, admin_fsp.router, admin_growth.router, admin_settings.router, admin_content.router, admin_community.router):
        app.include_router(r, prefix=settings.API_PREFIX)

    app.include_router(public_glossary.router)  # /glossary: public pages that search engines can read (before the single-page-app fallback)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):  # noqa: ARG001
        # Keep field hints without echoing submitted passwords, tokens or raw request bodies.
        return JSONResponse({"detail": [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # noqa: ANN001
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        def site_url(request: Request) -> str:
            return settings.frontend_url or str(request.base_url).rstrip("/")

        @app.get("/robots.txt", include_in_schema=False)
        def robots(request: Request):
            return PlainTextResponse(NL.join(["User-agent: *","Allow: /", "Disallow: /api/", "Disallow: /admin", f"Sitemap: {site_url(request)}/sitemap.xml", ""]))

        @app.get("/sitemap.xml", include_in_schema=False)
        def sitemap(request: Request, db: Session = Depends(get_db)):
            base = site_url(request)
            urls = "".join(f"<url><loc>{base}{p}</loc></url>" for p in [*PUBLIC_PAGES, *public_glossary.paths(db)])  # only what a visitor can see without signing in
            return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', media_type="application/xml")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str, request: Request):
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and FRONTEND_DIST.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            html = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8").replace("__SITE_URL__", site_url(request))
            known = full_path.strip("/").split("/", 1)[0] in SPA_ROOTS
            return HTMLResponse(html, status_code=200 if known else 404)  # the page says "not found"; search engines are told so too

    return app


app = create_app()

__all__ = ["app", "Path"]

